#!/usr/bin/env python3
"""Read-only cost report over Claude Code transcripts for the ticket workflow.

Per session: total cost (the transcript's `cost-state`), main-session vs sub-agent
split, tokens by class. Per stage (one fresh sub-agent per stage): agent count,
calls and USD per agent, share, and the first-call cache read/write counters that
show whether the cached prefix was reused. Optionally counts fix loops from
`.ai/runs/*/status.json`.

Also classifies every tool call by type (read/search/edit/bash_*), splits each turn's
estimated cost across the calls it issued, and flags suspected rtk truncation and
workaround patterns (heuristic). Main-session transcripts appear as stage `orchestrator`
in those tables only.

Dollar splits use fitted rates (override with --rates); `totalCostUSD` is the only
ground truth. Stdlib only; never writes anything.

Usage:
    python .ai/bin/cost_report.py [--projects-dir DIR] [--session PREFIX]
                                  [--rates JSON|FILE] [--runs-dir .ai/runs] [--json]
"""

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path

DEFAULT_RATES = {"output": 15.0, "cache_write": 3.0, "cache_read": 0.063, "input": 3.0}
CLASSES = ("input", "output", "cache_write", "cache_read")
MAX_LINE_BYTES = 64 * 1024 * 1024

ROLE_TO_STAGE = {
    "architect": "architect_prompt",
    "architect reviewer": "architect_review_prompt",
    "developer": "dev_prompt",
    "reviewer": "review_prompt",
    "qa": "qa_prompt",
    "distiller": "distill_prompt",
}
FIX_LABELS = {"architect_prompt": "architect_fix_prompt", "dev_prompt": "dev_fix_prompt"}
PROMPT_RE = re.compile(r"\b([A-Za-z0-9]+(?:_[A-Za-z0-9]+)*_prompt)\.md")
ROLE_RE = re.compile(r"You are (.+?) agent", re.S)

TOOL_TYPES = ("read", "search", "edit", "bash_search", "bash_read", "bash_test", "bash_git",
              "bash_other", "agent", "mcp", "other")
NO_TOOL = "no_tool"
EXPLORE_TYPES = ("read", "search", "bash_search", "bash_read")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
AGENT_TOOLS = ("Agent", "Task", "SendMessage", "TaskStop", "SubagentHandback")
ORCHESTRATOR = "orchestrator"
MAX_COMMAND_CHARS = 2000
RETRY_WINDOW = 3

TEST_COMMANDS = {"pytest", "py.test", "jest", "vitest", "mocha", "phpunit", "tox"}
PACKAGE_RUNNERS = {"npm", "yarn", "pnpm"}
SEARCH_COMMANDS = {"grep", "egrep", "rg", "ag", "find", "fd", "ls", "tree"}
READ_COMMANDS = {"cat", "head", "tail", "sed", "read", "wc", "bat"}
# Commands that name a single file to read (wc is a read but not a content read).
FILE_READ_COMMANDS = {"cat", "head", "tail", "sed", "read", "bat"}
PATTERN_COMMANDS = {"grep", "egrep", "rg", "ag", "fd"}
FIND_NAME_FLAGS = {"-name", "-iname", "-path", "-ipath", "-regex"}
SED_QUIET_RE = re.compile(r"^-[A-Za-z]*n[A-Za-z]*$")
SED_SCRIPT_RE = re.compile(r"^['\"]?[\d,$]+[a-z]?['\"]?$")
# Second-level split of `bash_other`; order is the tie-break across the segments of one command.
OTHER_BUCKETS = ("shell_write", "script_run", "build_pkg", "media_tool", "fs_nav", "proc_env",
                 "net_cli", "unknown")
EDIT_LIKE_BUCKETS = ("shell_write",)
SCRIPT_COMMANDS = {"node", "ruby", "bash", "sh", "zsh", "php", "java", "deno", "bun"}
BUILD_COMMANDS = {"pip", "pip3", "make", "gradle", "gradlew", "mvn", "tsc", "docker", "ruff", "eslint",
                  "prettier", "black"}
BUILD_SUBCOMMANDS = {"uv": {"pip", "sync", "add"}, "cargo": {"build", "check", "clippy", "fmt"},
                     "dotnet": {"build", "restore"}, "go": {"build", "vet", "mod"}}
RUN_SUBCOMMANDS = {"go", "cargo", "dotnet"}
MEDIA_COMMANDS = {"ffmpeg", "ffprobe", "yt-dlp", "convert", "magick", "sox"}
FS_COMMANDS = {"mkdir", "rmdir", "rm", "cp", "mv", "touch", "chmod", "ln", "pwd", "stat", "du", "file",
               "realpath", "dirname", "basename", "mktemp"}
PROC_COMMANDS = {"ps", "kill", "pkill", "lsof", "env", "printenv", "export", "which", "type", "date",
                 "uname", "sleep", "caffeinate", "timeout", "echo", "printf", "true", "false"}
NET_COMMANDS = {"gh", "curl", "wget", "jq"}
IN_PLACE_RE = re.compile(r"^-[A-Za-z]*i|^--in-place")
UNKNOWN_TOP = 8
MAX_NAME_CHARS = 40
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# Anchored rtk-style markers only: bare "truncated"/"omitted" mostly hits ordinary source text.
TRUNCATION_RE = re.compile(
    r"\[full output:"
    r"|\[\+\d+ more\]"
    r"|\.\.\. ?\+\d+ (?:more|lines?)\b"
    r"|\b(?:output|results?|lines) (?:were |was |is |are )?truncated\b"
    r"|\[full diff:"
    r"|\[\d+ lines? omitted\]|\boutput omitted\b",
    re.I,
)


def read_jsonl(path):
    """Yield parsed records, skipping unreadable or malformed lines."""
    try:
        fh = open(path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return
    with fh:
        for line in fh:
            if len(line) > MAX_LINE_BYTES:
                continue
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                yield rec


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def usage_counts(usage):
    usage = usage if isinstance(usage, dict) else {}
    return {
        "input": _num(usage.get("input_tokens")),
        "output": _num(usage.get("output_tokens")),
        "cache_write": _num(usage.get("cache_creation_input_tokens")),
        "cache_read": _num(usage.get("cache_read_input_tokens")),
    }


def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                if isinstance(item.get("text"), str):
                    parts.append(item["text"])
                elif "content" in item:
                    parts.append(_text_of(item["content"]))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return ""


def _call_key(name, tool_input):
    """Small normalized view of a tool input; the raw input is never retained."""
    if not isinstance(tool_input, dict):
        return {}
    if name == "Bash":
        cmd = tool_input.get("command")
        return {"command": cmd[:MAX_COMMAND_CHARS]} if isinstance(cmd, str) else {}
    if name in ("Grep", "Glob"):
        fields = ("pattern", "path", "glob", "type", "head_limit") if name == "Grep" else ("pattern", "path")
    elif name == "Read":
        fields = ("file_path", "offset", "limit")
    elif name in EDIT_TOOLS:
        fields = ("file_path", "notebook_path")
    else:
        return {}
    return {f: tool_input[f] for f in fields
            if isinstance(tool_input.get(f), (str, int)) and not isinstance(tool_input.get(f), bool)}


def parse_transcript(path):
    """Return usage per message id (last wins), tool calls, first texts and cost-state."""
    messages = {}
    order = []
    tool_ids = set()
    tool_uses = []
    marked = {}
    first_user = None
    tool_results = []
    cost_state = None
    for rec in read_jsonl(path):
        kind = rec.get("type")
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        if kind == "cost-state":
            cost_state = rec
        elif kind == "assistant":
            mid = msg.get("id") or f"_anon{len(order)}"
            if mid not in messages:
                order.append(mid)
            messages[mid] = usage_counts(msg.get("usage"))
            content = msg.get("content")
            if isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "tool_use":
                        tid = item.get("id") or f"_tool{len(tool_ids)}"
                        if tid not in tool_ids:
                            tool_uses.append({"id": tid, "name": item.get("name"), "msg": mid,
                                              "key": _call_key(item.get("name"), item.get("input"))})
                        tool_ids.add(tid)
        elif kind == "user":
            content = msg.get("content")
            if first_user is None:
                first_user = _text_of(content)
            if isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "tool_result":
                        text = _text_of(item.get("content"))
                        if len(tool_results) < 3:
                            tool_results.append(text)
                        tid = item.get("tool_use_id")
                        if isinstance(tid, str) and TRUNCATION_RE.search(text):
                            marked[tid] = True
    totals = dict.fromkeys(CLASSES, 0)
    for mid in order:
        for key in CLASSES:
            totals[key] += messages[mid][key]
    for call in tool_uses:
        call["marked"] = marked.get(call["id"], False)
    return {
        "calls": len(order),
        "tool_calls": len(tool_ids),
        "tool_uses": tool_uses,
        "msg_order": order,
        "msg_tokens": messages,
        "tokens": totals,
        "first_call": messages[order[0]] if order else None,
        "first_user": first_user or "",
        "tool_results": tool_results,
        "cost_state": cost_state,
    }


REDIRECT_WORD_RE = re.compile(r"^\d*[<>&]")
HEREDOC_RE = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
WRAPPER_PREFIXES = (("uv", "run"), ("poetry", "run"), ("pipenv", "run"), ("pnpm", "exec"), ("npx",), ("bunx",))
WRAPPER_FLAGS = {"-y", "--yes", "--no-install", "--frozen", "--no-sync", "-q", "--quiet"}


def _split_command(command):
    """Split a shell command on && || ; | and newlines outside quotes.

    Heredoc bodies are skipped, not split. Returns (segment, after_pipe) pairs; after_pipe is True
    for a pipeline stage that is not the first.
    """
    segs, buf, quote, after_pipe, pending = [], [], None, False, []
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 1
                buf.append(command[i])
            elif ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        elif ch == "\\" and i + 1 < n:
            buf.append(ch)
            i += 1
            buf.append(command[i])
        elif command.startswith("<<", i) and not command.startswith("<<<", i):
            m = HEREDOC_RE.match(command, i)
            if m:
                pending.append(m.group(3))
                buf.append(m.group(0))
                i = m.end() - 1
            else:
                buf.append(ch)
        elif ch in ";|&\n" and (ch != "&" or command[i:i + 2] == "&&"):
            double = command[i:i + 2] in ("&&", "||")
            segs.append(("".join(buf), after_pipe))
            buf = []
            after_pipe = ch == "|" and not double
            i += 1 if double else 0
            if ch == "\n" and pending:
                i = _skip_heredoc_bodies(command, i + 1, pending) - 1
                pending = []
        else:
            buf.append(ch)
        i += 1
    segs.append(("".join(buf), after_pipe))
    return segs


def _skip_heredoc_bodies(command, pos, delimiters):
    """Index just past the heredoc bodies that start at pos, one per delimiter."""
    lines = command[pos:].split("\n")
    used = 0
    for delim in delimiters:
        while used < len(lines):
            line = lines[used].strip()
            used += 1
            if line == delim:
                break
    return min(len(command), pos + sum(len(line) + 1 for line in lines[:used]))


def _unwrap(words):
    """Drop launcher prefixes (uv run, poetry run, npx, ...) so the wrapped tool is classified."""
    for prefix in WRAPPER_PREFIXES:
        if tuple(words[:len(prefix)]) == prefix:
            words = words[len(prefix):]
            while words and (words[0] in WRAPPER_FLAGS):
                words = words[1:]
            break
    return words


def _segment_words(segment):
    """Words of one segment without env assignments, rtk / rtk proxy and launchers; returns (words, via_proxy)."""
    try:
        words = shlex.split(segment)
    except ValueError:
        words = segment.split()
    while words and ENV_ASSIGN_RE.match(words[0]):
        words = words[1:]
    proxy = False
    if words and os.path.basename(words[0]) == "rtk":
        words = words[1:]
        if words and words[0] == "proxy":
            words = words[1:]
            proxy = True
    return _unwrap(words), proxy


def _writes_file(words):
    """True when the segment redirects output to a file or feeds a heredoc."""
    for i, word in enumerate(words):
        if word.startswith("<<") and not word.startswith("<<<"):
            return True
        m = re.match(r"^\d*>>?(.*)$", word)
        if m:
            target = m.group(1) or (words[i + 1] if i + 1 < len(words) else "")
            if target and target != "/dev/null" and not target.startswith("&"):
                return True
    return False


def _segment_class(words):
    if not words:
        return None
    cmd, rest = os.path.basename(words[0]), words[1:]
    if cmd in TEST_COMMANDS:
        return "test"
    if cmd.startswith("python") and "-m" in rest[:-1] and rest[rest.index("-m") + 1] in ("pytest", "unittest"):
        return "test"
    if cmd in PACKAGE_RUNNERS and (rest[:1] == ["test"] or rest[:2] == ["run", "test"]):
        return "test"
    if cmd in ("go", "cargo", "dotnet", "make") and rest[:1] == ["test"]:
        return "test"
    if cmd == "git":
        return "git"
    if cmd in SEARCH_COMMANDS:
        return "search"
    if cmd == "sed":
        return "read" if any(SED_QUIET_RE.match(r) for r in rest) and not _writes_file(words) else None
    if cmd in READ_COMMANDS:
        return None if _writes_file(words) else "read"
    return None


BASH_CLASS_PRIORITY = ("test", "git", "search", "read")


def _bash_segments(command):
    """(words, class, via_proxy) per relevant segment: cd segments and piped read filters are dropped."""
    out = []
    for segment, after_pipe in _split_command(command):
        words, proxy = _segment_words(segment)
        if not words or os.path.basename(words[0]) == "cd":
            continue
        cls = _segment_class(words)
        if after_pipe and cls == "read":
            continue
        out.append((words, cls, proxy))
    return out


def classify_bash(command):
    """Class of a whole command: first match in priority test > git > search > read > other."""
    if not isinstance(command, str):
        return "bash_other"
    found = {cls for _, cls, _ in _bash_segments(command)}
    for cls in BASH_CLASS_PRIORITY:
        if cls in found:
            return f"bash_{cls}"
    return "bash_other"


def classify_call(name, key):
    """Map a tool call to one of TOOL_TYPES; never raises on odd input."""
    if not isinstance(name, str):
        return "other"
    if name == "Bash":
        return classify_bash(key.get("command") if isinstance(key, dict) else None)
    if name == "Read":
        return "read"
    if name in ("Grep", "Glob"):
        return "search"
    if name in EDIT_TOOLS:
        return "edit"
    if name in AGENT_TOOLS:
        return "agent"
    if name.startswith("mcp__"):
        return "mcp"
    return "other"


def _redirects_to_file(words):
    """True when the segment redirects output to a real file (not /dev/null or an fd)."""
    for i, word in enumerate(words):
        m = re.match(r"^\d*>>?(.*)$", word)
        if m:
            target = m.group(1) or (words[i + 1] if i + 1 < len(words) else "")
            if target and target != "/dev/null" and not target.startswith("&"):
                return True
    return False


def _other_segment_bucket(words):
    """Bucket of one segment; a heredoc alone is not a write, only a redirect, tee or in-place edit is."""
    cmd, rest = os.path.basename(words[0]), words[1:]
    if (_redirects_to_file(words) or cmd in ("tee", "patch")
            or (cmd in ("sed", "perl") and any(IN_PLACE_RE.match(r) for r in rest))):
        return "shell_write"
    sub = rest[0] if rest else ""
    if (words[0].startswith("./") or cmd.startswith("python") or cmd in SCRIPT_COMMANDS
            or (cmd in RUN_SUBCOMMANDS and sub == "run")):
        return "script_run"
    if cmd in BUILD_COMMANDS or sub in BUILD_SUBCOMMANDS.get(cmd, ()) or cmd in PACKAGE_RUNNERS:
        return "build_pkg"
    if cmd in MEDIA_COMMANDS:
        return "media_tool"
    if cmd in FS_COMMANDS:
        return "fs_nav"
    if cmd in PROC_COMMANDS:
        return "proc_env"
    if cmd in NET_COMMANDS:
        return "net_cli"
    return "unknown"


def _classify_other(command):
    """(bucket, command name) for a `bash_other` command; the name is only meaningful for `unknown`."""
    if not isinstance(command, str):
        return "unknown", "(none)"
    best, name = None, "(none)"
    for words, _, _ in _bash_segments(command):
        bucket = _other_segment_bucket(words)
        if best is None or OTHER_BUCKETS.index(bucket) < OTHER_BUCKETS.index(best):
            best = bucket
        if bucket == "unknown" and name == "(none)":
            name = os.path.basename(words[0])[:MAX_NAME_CHARS] or "(none)"
    return best or "unknown", name


def classify_other(command):
    """Bucket of OTHER_BUCKETS for a `bash_other` command: shell_write > table order; never raises."""
    return _classify_other(command)[0]


def _first_segment(command, cls):
    for words, seg_cls, _ in _bash_segments(command):
        if seg_cls == cls:
            return words
    return None


def _search_pattern(words):
    """Best-effort search pattern of one grep/rg/find/fd segment, else None."""
    cmd, rest = os.path.basename(words[0]), words[1:]
    if cmd in PATTERN_COMMANDS:
        for word in rest:
            if not word.startswith("-"):
                return word
    elif cmd == "find":
        for flag, value in zip(rest, rest[1:]):
            if flag in FIND_NAME_FLAGS:
                return value
    return None


def _read_path(words):
    """File named by a cat/head/tail/sed -n/read/bat segment, else None."""
    if os.path.basename(words[0]) not in FILE_READ_COMMANDS:
        return None
    paths = [w for w in words[1:] if not w.startswith("-") and not w.isdigit()
             and not SED_SCRIPT_RE.match(w) and not REDIRECT_WORD_RE.match(w)]
    return paths[-1] if paths else None


def _normalized_command(command):
    return " | ".join(" ".join(words) for words, _, _ in _bash_segments(command))


def _search_signature(call, ctype):
    """(family, pattern, normalized form) for a search call, else None."""
    key = call["key"]
    if call["name"] in ("Grep", "Glob"):
        norm = json.dumps(key, sort_keys=True)
        return call["name"], key.get("pattern") or None, norm
    if ctype == "bash_search":
        words = _first_segment(key["command"], "search")
        return "bash", _search_pattern(words) if words else None, _normalized_command(key["command"])
    return None


def _call_read_path(call, ctype):
    key = call["key"]
    if ctype == "read":
        return key.get("file_path")
    if ctype == "bash_read":
        words = _first_segment(key["command"], "read")
        return _read_path(words) if words else None
    return None


def _uses_rtk_proxy(call):
    command = call["key"].get("command") if call["name"] == "Bash" else None
    return isinstance(command, str) and any(proxy for _, _, proxy in _bash_segments(command))


SIGNAL_KEYS = ("truncated_results", "retry_after_truncation", "rtk_proxy", "rerun_same",
               "rerun_narrower", "repeat_reads", "suspect_calls", "suspect_usd")


def detect_signals(calls, call_usd=None):
    """Heuristic rtk truncation / retry signals over one transcript's ordered calls.

    Flagged calls are the extra (retry or duplicate) turns; truncated_results counts the marked call.
    """
    call_usd = call_usd or {}
    types = [classify_call(c["name"], c["key"]) for c in calls]
    flags = [set() for _ in calls]
    seen_reads = set()
    for i, call in enumerate(calls):
        ctype = types[i]
        if ctype == "edit":
            seen_reads.discard(call["key"].get("file_path") or call["key"].get("notebook_path"))
            continue
        if _uses_rtk_proxy(call):
            flags[i].add("rtk_proxy")
        sig = _search_signature(call, ctype)
        if sig:
            family, pattern, norm = sig
            kinds = set()
            for j in range(max(0, i - RETRY_WINDOW), i):
                prev = _search_signature(calls[j], types[j])
                if not prev or prev[0] != family:
                    continue
                if prev[2] == norm:
                    kinds.add("rerun_same")
                elif pattern is not None and prev[1] == pattern:
                    kinds.add("rerun_narrower")
            if kinds:
                flags[i].add("rerun_same" if "rerun_same" in kinds else "rerun_narrower")
        path = _call_read_path(call, ctype)
        if path:
            if path in seen_reads:
                flags[i].add("repeat_reads")
            seen_reads.add(path)
    result = dict.fromkeys(SIGNAL_KEYS, 0)
    result["truncated_results"] = sum(1 for c in calls if c.get("marked"))
    suspect_usd = 0.0
    for i, call_flags in enumerate(flags):
        if not call_flags:
            continue
        for name in call_flags:
            result[name] += 1
        if any(c.get("marked") for c in calls[max(0, i - RETRY_WINDOW):i]):
            result["retry_after_truncation"] += 1
        result["suspect_calls"] += 1
        suspect_usd += call_usd.get(calls[i]["id"], 0.0)
    result["suspect_usd"] = round(suspect_usd, 6)
    return result


def attribute_costs(parsed, rates):
    """Split each turn's estimated USD equally over its tool calls; turns without calls are `no_tool`."""
    by_msg = {}
    for call in parsed["tool_uses"]:
        by_msg.setdefault(call["msg"], []).append(call["id"])
    per_call, no_tool = {}, 0.0
    for mid in parsed["msg_order"]:
        usd = estimate_usd(parsed["msg_tokens"][mid], rates)
        ids = by_msg.get(mid)
        if not ids:
            no_tool += usd
            continue
        for tid in ids:
            per_call[tid] = usd / len(ids)
    return per_call, no_tool


def tool_summary(parsed, rates):
    """Per-transcript `tools` (calls and USD per type) and `signals` for the report."""
    per_call, no_tool = attribute_costs(parsed, rates)
    tools = {t: {"calls": 0, "usd": 0.0} for t in TOOL_TYPES}
    tools[NO_TOOL] = {"calls": 0, "usd": no_tool}
    for call in parsed["tool_uses"]:
        entry = tools[classify_call(call["name"], call["key"])]
        entry["calls"] += 1
        entry["usd"] += per_call.get(call["id"], 0.0)
    for entry in tools.values():
        entry["usd"] = round(entry["usd"], 6)
    return tools, detect_signals(parsed["tool_uses"], per_call)


def other_split(parsed, rates):
    """Per-transcript `bash_other_split`: calls and USD per bucket plus the top unknown command names."""
    per_call, _ = attribute_costs(parsed, rates)
    buckets = {b: {"calls": 0, "usd": 0.0} for b in OTHER_BUCKETS}
    names = {}
    for call in parsed["tool_uses"]:
        if classify_call(call["name"], call["key"]) != "bash_other":
            continue
        bucket, name = _classify_other(call["key"].get("command"))
        buckets[bucket]["calls"] += 1
        buckets[bucket]["usd"] += per_call.get(call["id"], 0.0)
        if bucket == "unknown":
            names[name] = names.get(name, 0) + 1
    for entry in buckets.values():
        entry["usd"] = round(entry["usd"], 6)
    return {"buckets": buckets, "unknown_commands": _top_unknown(names)}


def _top_unknown(names):
    top = sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))[:UNKNOWN_TOP]
    return [{"cmd": cmd, "calls": n} for cmd, n in top]


def stage_label(first_user, tool_results, description):
    """Label a sub-agent by stage; never returns the constant dispatch alias name."""
    for name in PROMPT_RE.findall(first_user):
        if name != "current_prompt":
            return name
    for text in tool_results:
        if "# Role Instruction" not in text:
            continue
        m = ROLE_RE.search(text)
        label = ROLE_TO_STAGE.get(m.group(1).strip().lower()) if m else None
        if label:
            fix = FIX_LABELS.get(label)
            if fix and fix in text:
                return fix
            return label
    if isinstance(description, str) and description.strip():
        return description.strip()
    return "other"


def estimate_usd(tokens, rates):
    return sum(tokens[k] * rates[k] for k in CLASSES) / 1_000_000


def load_meta(agent_file):
    try:
        data = json.loads(Path(str(agent_file)[: -len(".jsonl")] + ".meta.json").read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def analyze_session(session_file, rates):
    main = parse_transcript(session_file)
    cost = main["cost_state"] or {}
    agents = []
    sub_dir = session_file.with_suffix("") / "subagents"
    for agent_file in sorted(sub_dir.glob("agent-*.jsonl")) if sub_dir.is_dir() else []:
        parsed = parse_transcript(agent_file)
        meta = load_meta(agent_file)
        first = parsed["first_call"] or dict.fromkeys(CLASSES, 0)
        tools, signals = tool_summary(parsed, rates)
        agents.append({
            "agent": agent_file.stem,
            "stage": stage_label(parsed["first_user"], parsed["tool_results"], meta.get("description")),
            "calls": parsed["calls"],
            "tool_calls": parsed["tool_calls"],
            "tool_calls_per_message": round(parsed["tool_calls"] / parsed["calls"], 2) if parsed["calls"] else 0,
            "tokens": parsed["tokens"],
            "est_usd": round(estimate_usd(parsed["tokens"], rates), 4),
            "first_call_cache_read": first["cache_read"],
            "first_call_cache_write": first["cache_write"],
            "tools": tools,
            "signals": signals,
            "bash_other_split": other_split(parsed, rates),
        })
    sub_total = {k: sum(a["tokens"][k] for a in agents) for k in CLASSES}
    sub_est = sum(a["est_usd"] for a in agents)
    total = cost.get("totalCostUSD") if isinstance(cost.get("totalCostUSD"), (int, float)) else None
    main_tools, main_signals = tool_summary(main, rates)
    return {
        "session": session_file.stem,
        "total_cost_usd": total,
        "main": {"calls": main["calls"], "tokens": main["tokens"],
                 "est_usd": round(estimate_usd(main["tokens"], rates), 4),
                 "tools": main_tools, "signals": main_signals,
                 "bash_other_split": other_split(main, rates)},
        "subagents": {"count": len(agents), "tokens": sub_total, "est_usd": round(sub_est, 4)},
        "agents": agents,
    }


def stage_table(sessions):
    by_stage = {}
    for sess in sessions:
        for agent in sess["agents"]:
            by_stage.setdefault(agent["stage"], []).append(agent)
    grand = sum(a["est_usd"] for group in by_stage.values() for a in group)
    rows = []
    for stage, group in by_stage.items():
        n = len(group)
        usd = sum(a["est_usd"] for a in group)
        rows.append({
            "stage": stage,
            "agents": n,
            "calls_per_agent": round(sum(a["calls"] for a in group) / n, 1),
            "usd_per_agent": round(usd / n, 3),
            "share": round(usd / grand, 3) if grand else 0,
            **{f"{k}_per_agent": round(sum(a["tokens"][k] for a in group) / n)
               for k in ("output", "cache_write", "cache_read")},
        })
    rows.sort(key=lambda r: r["share"], reverse=True)
    return rows


def _tool_units(sessions):
    """(stage, tools, signals, split) for every sub-agent and every main session (as `orchestrator`)."""
    for sess in sessions:
        for agent in sess["agents"]:
            yield agent["stage"], agent["tools"], agent["signals"], agent["bash_other_split"]
        main = sess["main"]
        yield ORCHESTRATOR, main["tools"], main["signals"], main["bash_other_split"]


def _share(part, whole):
    return round(part / whole, 3) if whole else 0


def _sum_types(tools, types, field):
    return sum(tools[t][field] for t in types)


def tool_tables(sessions):
    """Aggregate per stage (orchestrator included): tool mix with cost shares, and rtk signals."""
    by_stage = {}
    for stage, tools, signals, split in _tool_units(sessions):
        acc = by_stage.setdefault(stage, {
            "tools": {t: {"calls": 0, "usd": 0.0} for t in (*TOOL_TYPES, NO_TOOL)},
            "signals": dict.fromkeys(SIGNAL_KEYS, 0),
            "other": {b: {"calls": 0, "usd": 0.0} for b in OTHER_BUCKETS},
            "unknown": {}})
        for t, entry in tools.items():
            acc["tools"][t]["calls"] += entry["calls"]
            acc["tools"][t]["usd"] += entry["usd"]
        for k in SIGNAL_KEYS:
            acc["signals"][k] += signals[k]
        for b, entry in split["buckets"].items():
            acc["other"][b]["calls"] += entry["calls"]
            acc["other"][b]["usd"] += entry["usd"]
        for item in split["unknown_commands"]:
            acc["unknown"][item["cmd"]] = acc["unknown"].get(item["cmd"], 0) + item["calls"]
    breakdown, rtk = [], []
    for stage, acc in by_stage.items():
        tools, sig = acc["tools"], acc["signals"]
        calls = sum(e["calls"] for e in tools.values())
        usd = sum(e["usd"] for e in tools.values())
        explore_calls, edit_calls = _sum_types(tools, EXPLORE_TYPES, "calls"), tools["edit"]["calls"]
        other = acc["other"]
        like_calls = edit_calls + sum(other[b]["calls"] for b in EDIT_LIKE_BUCKETS)
        like_usd = tools["edit"]["usd"] + sum(other[b]["usd"] for b in EDIT_LIKE_BUCKETS)
        breakdown.append({
            "stage": stage,
            "calls": calls,
            "usd": round(usd, 4),
            "types": {t: {"calls": e["calls"], "call_share": _share(e["calls"], calls),
                          "usd": round(e["usd"], 4), "cost_share": _share(e["usd"], usd)}
                      for t, e in tools.items()},
            "explore_share": _share(explore_calls, calls),
            "edit_share": _share(edit_calls, calls),
            "test_share": _share(tools["bash_test"]["calls"], calls),
            "explore_cost_share": _share(_sum_types(tools, EXPLORE_TYPES, "usd"), usd),
            "edit_cost_share": _share(tools["edit"]["usd"], usd),
            "test_cost_share": _share(tools["bash_test"]["usd"], usd),
            "explore_to_edit": round(explore_calls / edit_calls, 2) if edit_calls else None,
            "other_buckets": {b: {"calls": e["calls"], "call_share": _share(e["calls"], calls),
                                  "usd": round(e["usd"], 4), "cost_share": _share(e["usd"], usd)}
                              for b, e in other.items()},
            "edit_like_calls": like_calls,
            "edit_like_share": _share(like_calls, calls),
            "edit_like_cost_share": _share(like_usd, usd),
            "explore_to_edit_like": round(explore_calls / like_calls, 2) if like_calls else None,
            "unknown_commands": _top_unknown(acc["unknown"]),
        })
        rtk.append({
            "stage": stage,
            "tool_calls": calls,
            **{k: sig[k] for k in ("truncated_results", "retry_after_truncation", "rtk_proxy",
                                   "rerun_same", "rerun_narrower", "repeat_reads", "suspect_calls")},
            "suspect_call_share": _share(sig["suspect_calls"], calls),
            "suspect_usd": round(sig["suspect_usd"], 4),
            "suspect_cost_share": _share(sig["suspect_usd"], usd),
        })
    order = {b["stage"]: b["usd"] for b in breakdown}
    breakdown.sort(key=lambda r: r["usd"], reverse=True)
    rtk.sort(key=lambda r: order[r["stage"]], reverse=True)
    return breakdown, rtk


def fix_loop_counts(runs_dir):
    wanted = ("architect_review_complete", "architect_fix_complete", "dev_fix_complete",
              "review_complete", "qa_complete")
    out = {}
    for status_file in sorted(Path(runs_dir).glob("*/status.json")):
        try:
            history = json.loads(status_file.read_text()).get("history", [])
        except (OSError, ValueError, AttributeError):
            continue
        counts = {w: 0 for w in wanted}
        for entry in history if isinstance(history, list) else []:
            stage = entry.get("stage") if isinstance(entry, dict) else None
            if stage in counts and entry.get("status") == "done":
                counts[stage] += 1
        out[status_file.parent.name] = counts
    return out


def default_projects_dir():
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return base / "projects" / str(Path.cwd()).replace("/", "-")


def parse_rates(arg):
    rates = dict(DEFAULT_RATES)
    if arg:
        try:
            p = Path(arg)
            raw = p.read_text() if p.is_file() else arg
            override = json.loads(raw)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"[ERROR] invalid --rates: {exc}")
        if not isinstance(override, dict):
            raise SystemExit("[ERROR] --rates must be a JSON object")
        for key, value in override.items():
            if key in rates and isinstance(value, (int, float)):
                rates[key] = float(value)
    return rates


def build_report(projects_dir, session_prefix, rates, runs_dir):
    files = sorted(projects_dir.glob("*.jsonl")) if projects_dir.is_dir() else []
    if session_prefix:
        files = [f for f in files if f.stem.startswith(session_prefix)]
    sessions = [analyze_session(f, rates) for f in files]
    report = {"rates_usd_per_mtok": rates, "sessions": sessions, "stages": stage_table(sessions)}
    report["tool_breakdown"], report["rtk_signals"] = tool_tables(sessions)
    if runs_dir:
        report["fix_loops"] = fix_loop_counts(runs_dir)
    return report


def render_text(report):
    lines = ["Rates (USD/Mtok, fitted, not list prices): " + json.dumps(report["rates_usd_per_mtok"])]
    for sess in report["sessions"]:
        total = sess["total_cost_usd"]
        lines.append("")
        lines.append(
            f"Session {sess['session'][:8]}  total={'n/a' if total is None else f'${total:.2f}'}"
            f"  main~${sess['main']['est_usd']:.2f} ({sess['main']['calls']} calls)"
            f"  sub-agents~${sess['subagents']['est_usd']:.2f} ({sess['subagents']['count']})"
        )
        for a in sess["agents"]:
            lines.append(
                f"  {a['stage']:<26} calls={a['calls']:<3} tools/msg={a['tool_calls_per_message']:<4}"
                f" ~${a['est_usd']:<6.3f} first-call cache_read={a['first_call_cache_read']}"
                f" cache_write={a['first_call_cache_write']}"
            )
    if report["stages"]:
        lines += ["", "Per stage (all sessions)",
                  f"  {'stage':<26} {'n':>3} {'calls':>6} {'USD/agent':>10} {'share':>6}"
                  f" {'out':>8} {'cache_w':>9} {'cache_r':>10}"]
        for r in report["stages"]:
            lines.append(
                f"  {r['stage']:<26} {r['agents']:>3} {r['calls_per_agent']:>6} {r['usd_per_agent']:>10}"
                f" {r['share']:>6.1%} {r['output_per_agent']:>8} {r['cache_write_per_agent']:>9}"
                f" {r['cache_read_per_agent']:>10}"
            )
    if "fix_loops" in report:
        lines += ["", "Fix loops (done history entries per ticket)"]
        for ticket, counts in report["fix_loops"].items():
            lines.append("  " + ticket + ": " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    lines += render_tool_sections(report)
    return "\n".join(lines)


def _clip(stage, width=26):
    return stage if len(stage) <= width else stage[:width - 1] + "~"


def render_tool_sections(report):
    lines = []
    if report.get("tool_breakdown"):
        lines += ["", "Tool mix per stage (cost = turns that issued the calls, split equally; ~ estimate)",
                  f"  {'stage':<26} {'type':<12} {'calls':>6} {'call%':>6} {'~USD':>8} {'cost%':>6}"]
        for row in report["tool_breakdown"]:
            for t, e in row["types"].items():
                if e["calls"] or e["usd"]:
                    lines.append(f"  {_clip(row['stage']):<26} {t:<12} {e['calls']:>6} {e['call_share']:>6.1%}"
                                 f" {e['usd']:>8.3f} {e['cost_share']:>6.1%}")
                if t == "bash_other":
                    for b, e in row["other_buckets"].items():
                        if e["calls"] or e["usd"]:
                            lines.append(f"  {_clip(row['stage']):<26} {'.' + b:<12} {e['calls']:>6}"
                                         f" {e['call_share']:>6.1%} {e['usd']:>8.3f} {e['cost_share']:>6.1%}")
        lines += ["", "Explore vs edit vs test per stage (explore = read + search + bash_search + bash_read)",
                  f"  {'stage':<26} {'calls':>6} {'expl%':>6} {'edit%':>6} {'test%':>6}"
                  f" {'expl$%':>7} {'edit$%':>7} {'test$%':>7} {'expl/edit':>9}"]
        for r in report["tool_breakdown"]:
            ratio = "n/a" if r["explore_to_edit"] is None else f"{r['explore_to_edit']:.1f}"
            lines.append(
                f"  {_clip(r['stage']):<26} {r['calls']:>6} {r['explore_share']:>6.1%} {r['edit_share']:>6.1%}"
                f" {r['test_share']:>6.1%} {r['explore_cost_share']:>7.1%} {r['edit_cost_share']:>7.1%}"
                f" {r['test_cost_share']:>7.1%} {ratio:>9}")
        lines += ["", "Explore vs edit-like per stage (edit-like = edit + shell_write bucket of bash_other)",
                  f"  {'stage':<26} {'calls':>6} {'like':>5} {'like%':>6} {'like$%':>7} {'expl/like':>9}"]
        for r in report["tool_breakdown"]:
            ratio = "n/a" if r["explore_to_edit_like"] is None else f"{r['explore_to_edit_like']:.1f}"
            lines.append(
                f"  {_clip(r['stage']):<26} {r['calls']:>6} {r['edit_like_calls']:>5}"
                f" {r['edit_like_share']:>6.1%} {r['edit_like_cost_share']:>7.1%} {ratio:>9}")
        unknown = [r for r in report["tool_breakdown"] if r["unknown_commands"]]
        if unknown:
            lines += ["", "Largest unknown bash_other commands per stage (first word only)"]
            for r in unknown:
                lines.append(f"  {_clip(r['stage']):<26} "
                             + ", ".join(f"{u['cmd']} ({u['calls']})" for u in r["unknown_commands"]))
    if report.get("rtk_signals"):
        lines += ["", "rtk truncation / retry signals (heuristic, suspected only)",
                  f"  {'stage':<26} {'calls':>6} {'trunc':>6} {'retry':>6} {'proxy':>6} {'same':>5}"
                  f" {'narrow':>6} {'reread':>6} {'susp':>5} {'susp%':>6} {'~USD':>8} {'cost%':>6}"]
        for r in report["rtk_signals"]:
            lines.append(
                f"  {_clip(r['stage']):<26} {r['tool_calls']:>6} {r['truncated_results']:>6}"
                f" {r['retry_after_truncation']:>6} {r['rtk_proxy']:>6} {r['rerun_same']:>5}"
                f" {r['rerun_narrower']:>6} {r['repeat_reads']:>6} {r['suspect_calls']:>5}"
                f" {r['suspect_call_share']:>6.1%} {r['suspect_usd']:>8.3f} {r['suspect_cost_share']:>6.1%}")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only cost report over Claude Code transcripts.")
    parser.add_argument("--projects-dir", help="directory holding <session>.jsonl files (default: current project under the Claude config dir)")
    parser.add_argument("--session", help="only sessions whose id starts with this prefix")
    parser.add_argument("--rates", help="JSON object or file overriding input/output/cache_write/cache_read USD per Mtok")
    parser.add_argument("--runs-dir", help="ticket runs directory (e.g. .ai/runs) to add fix-loop counts")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args(argv)

    rates = parse_rates(args.rates)
    projects_dir = Path(args.projects_dir) if args.projects_dir else default_projects_dir()
    if not projects_dir.is_dir():
        print(f"No data: transcript directory not found: {projects_dir}")
        return 0
    report = build_report(projects_dir, args.session, rates, args.runs_dir)
    if not report["sessions"]:
        print("no matching session" if args.session else f"No data: no session transcripts in {projects_dir}")
        return 0
    print(json.dumps(report, indent=2) if args.json else render_text(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
