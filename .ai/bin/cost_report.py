#!/usr/bin/env python3
"""Read-only cost report over Claude Code transcripts for the ticket workflow.

Per session: total cost (the transcript's `cost-state`), main-session vs sub-agent
split, tokens by class. Per stage (one fresh sub-agent per stage): agent count,
calls and USD per agent, share, and the first-call cache read/write counters that
show whether the cached prefix was reused. Optionally counts fix loops from
`.ai/runs/*/status.json`.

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


def parse_transcript(path):
    """Return usage per message id (last wins), tool calls, first texts and cost-state."""
    messages = {}
    order = []
    tool_ids = set()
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
                        tool_ids.add(item.get("id") or f"_tool{len(tool_ids)}")
        elif kind == "user":
            content = msg.get("content")
            if first_user is None:
                first_user = _text_of(content)
            if isinstance(content, list) and len(tool_results) < 3:
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "tool_result":
                        tool_results.append(_text_of(item.get("content")))
    totals = dict.fromkeys(CLASSES, 0)
    for mid in order:
        for key in CLASSES:
            totals[key] += messages[mid][key]
    return {
        "calls": len(order),
        "tool_calls": len(tool_ids),
        "tokens": totals,
        "first_call": messages[order[0]] if order else None,
        "first_user": first_user or "",
        "tool_results": tool_results,
        "cost_state": cost_state,
    }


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
        })
    sub_total = {k: sum(a["tokens"][k] for a in agents) for k in CLASSES}
    sub_est = sum(a["est_usd"] for a in agents)
    total = cost.get("totalCostUSD") if isinstance(cost.get("totalCostUSD"), (int, float)) else None
    return {
        "session": session_file.stem,
        "total_cost_usd": total,
        "main": {"calls": main["calls"], "tokens": main["tokens"],
                 "est_usd": round(estimate_usd(main["tokens"], rates), 4)},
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
    return "\n".join(lines)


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
