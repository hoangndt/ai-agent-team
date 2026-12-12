"""Scripted test run evidence for review/QA prompts. Evidence only: never gates a stage."""

import os
import re
import signal
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional

from .paths import test_output_log_path, test_results_path
from .state import load_project_config, read, set_artifact, write
from .context import get_ticket_domains

DEFAULT_TEST_TIMEOUT_S = 300
# Stays under the 10-minute foreground Bash limit of the agent orchestrator.
TOTAL_BUDGET_S = 540
TAIL_MAX_LINES = 60
TAIL_MAX_CHARS = 6000
NO_RESULT_STATUSES = ("skipped", "timeout", "error")
_AGGREGATE_ORDER = ("failed", "timeout", "error", "skipped", "passed")
_KEY_RE = re.compile(r"^(\w+): (.*)$")


def _git_output(args: List[str]) -> Optional[str]:
    try:
        r = subprocess.run(["git", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def current_head() -> str:
    out = _git_output(["rev-parse", "HEAD"])
    return out.strip() if out and out.strip() else "unknown"


def _is_dirty() -> str:
    out = _git_output(
        ["status", "--porcelain", "--", ".", ":(exclude).ai/runs", ":(exclude).ai/epics"]
    )
    if out is None:
        return "unknown"
    return "true" if out.strip() else "false"


def _timeout_for(cfg: Dict) -> float:
    value = cfg.get("test_timeout_seconds")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return DEFAULT_TEST_TIMEOUT_S
    return value


def _collect_entries(ticket: str) -> List[Dict]:
    """Ordered test commands for the ticket's domains, de-duplicated by command string."""
    domains_cfg = load_project_config().get("domains", {})
    entries: List[Dict] = []
    by_command: Dict[str, Dict] = {}
    for domain in get_ticket_domains(ticket):
        cfg = domains_cfg.get(domain, {})
        raw = cfg.get("test_command")
        if raw is None:
            continue
        if not isinstance(raw, str):
            entries.append({"domains": [domain], "invalid": True})
            continue
        command = raw.strip()
        if not command:
            continue
        if command in by_command:
            by_command[command]["domains"].append(domain)
            continue
        entry = {"command": command, "domains": [domain], "timeout": _timeout_for(cfg)}
        by_command[command] = entry
        entries.append(entry)
    return entries


def _tail(text: str) -> str:
    lines = text.splitlines()[-TAIL_MAX_LINES:]
    return "\n".join(lines)[-TAIL_MAX_CHARS:].replace("```", "'''")


def _kill_group(proc: "subprocess.Popen") -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, AttributeError):
        proc.kill()
    proc.wait()


def _execute(entry: Dict, effective: float, log_path: Path) -> Dict:
    command = entry["command"]
    result: Dict = {"timeout_s": entry["timeout"]}
    start_offset = log_path.stat().st_size if log_path.exists() else 0
    started = time.monotonic()
    try:
        with log_path.open("a", encoding="utf-8") as log:
            log.write(f"=== {command} ===\n")
            log.flush()
            start_offset = log.tell()
            proc = subprocess.Popen(
                command, shell=True, cwd=Path.cwd(), stdout=log,
                stderr=subprocess.STDOUT, start_new_session=True,
            )
            try:
                code = proc.wait(timeout=effective)
                result["status"] = "passed" if code == 0 else "failed"
                result["exit_code"] = str(code)
            except subprocess.TimeoutExpired:
                _kill_group(proc)
                result["status"] = "timeout"
                if effective < entry["timeout"]:
                    result["reason"] = "total budget"
    except Exception as exc:  # launch failures must not escape
        result["status"] = "error"
        result["reason"] = f"{type(exc).__name__}: {exc}"
    result["duration_s"] = f"{time.monotonic() - started:.1f}"
    try:
        with log_path.open("rb") as fh:
            fh.seek(start_offset)
            result["tail"] = _tail(fh.read().decode("utf-8", errors="replace"))
    except OSError:
        result["tail"] = ""
    return result


def _format_block(index: int, block: Dict) -> str:
    lines = [
        f"## Command {index}",
        f"status: {block['status']}",
        f"domains: {', '.join(block['domains'])}",
        f"command: {block.get('command', 'none')}",
        f"exit_code: {block.get('exit_code', 'none')}",
        f"duration_s: {block.get('duration_s', '0.0')}",
        f"timeout_s: {block.get('timeout_s', 'none')}",
        f"head: {block['head']}",
        f"dirty: {block['dirty']}",
    ]
    if block.get("reason"):
        lines.append(f"reason: {block['reason']}")
    lines += ["", "tail:", "```", block.get("tail", ""), "```", ""]
    return "\n".join(lines)


def _write_artifact(ticket: str, blocks: List[Dict]) -> None:
    head, dirty = current_head(), _is_dirty()
    for block in blocks:
        block["head"], block["dirty"] = head, dirty
    body = "# Test Results\n\n" + "\n".join(
        _format_block(i, b) for i, b in enumerate(blocks, 1)
    )
    write(test_results_path(ticket), body)
    set_artifact(ticket, "test_results", test_results_path(ticket))
    set_artifact(ticket, "test_output_log", test_output_log_path(ticket))


def parse_results(text: str) -> List[Dict[str, str]]:
    """Header fields of each `## Command N` block; tails are ignored."""
    blocks: List[Dict[str, str]] = []
    current: Optional[Dict[str, str]] = None
    in_tail = False
    for line in (text or "").splitlines():
        if line.startswith("## Command"):
            current, in_tail = {}, False
            blocks.append(current)
        elif current is not None and not in_tail:
            if line.startswith("tail:"):
                in_tail = True
                continue
            m = _KEY_RE.match(line)
            if m:
                current[m.group(1)] = m.group(2)
    return blocks


def aggregate_status(blocks: List[Dict[str, str]]) -> str:
    statuses = {b.get("status", "") for b in blocks}
    for status in _AGGREGATE_ORDER:
        if status in statuses:
            return status
    return "skipped"


def run_review_tests(ticket: str, total_budget: float = TOTAL_BUDGET_S) -> str:
    """Run the ticket's test commands and write the evidence artifacts; returns the aggregate status."""
    try:
        blocks = _run_entries(ticket, total_budget)
    except Exception as exc:
        blocks = [{
            "status": "error", "domains": ["unknown"], "command": "none",
            "reason": f"{type(exc).__name__}: {exc}", "tail": "",
        }]
    try:
        _write_artifact(ticket, blocks)
    except Exception as exc:
        print(f"[WARN] Could not write test results: {exc}")
    status = aggregate_status(blocks)
    print(f"[TESTS] {status} -> {test_results_path(ticket)}")
    return status


def _run_entries(ticket: str, total_budget: float) -> List[Dict]:
    entries = _collect_entries(ticket)
    log_path = test_output_log_path(ticket)
    write(log_path, "")
    if not entries:
        return [{
            "status": "skipped", "domains": get_ticket_domains(ticket), "command": "none",
            "reason": "no test_command configured", "tail": "",
        }]
    blocks: List[Dict] = []
    started = time.monotonic()
    for entry in entries:
        if entry.get("invalid"):
            blocks.append({
                "status": "error", "domains": entry["domains"], "command": "none",
                "reason": "invalid test_command", "tail": "",
            })
            continue
        remaining = total_budget - (time.monotonic() - started)
        if remaining < 1:
            blocks.append({
                "status": "skipped", "domains": entry["domains"], "command": entry["command"],
                "timeout_s": entry["timeout"], "reason": "total budget exhausted", "tail": "",
            })
            continue
        block = _execute(entry, min(entry["timeout"], remaining), log_path)
        block.update(domains=entry["domains"], command=entry["command"])
        blocks.append(block)
    return blocks


def review_evidence_block(ticket: str) -> str:
    status = aggregate_status(parse_results(read(test_results_path(ticket))))
    path = test_results_path(ticket).as_posix()
    if status in NO_RESULT_STATUSES:
        verdict = (
            f"- Aggregate status is `{status}`: there is no usable scripted evidence. "
            "Run the relevant tests yourself and state that in `summary`"
        )
    else:
        verdict = (
            f"- Aggregate status is `{status}`. Failing tests on changed code mean "
            "`request_changes` at minimum"
        )
    return f"""

Test evidence (produced by the runner, not by you):
- Read {path}; full output is in {test_output_log_path(ticket).as_posix()}
{verdict}
"""


def qa_evidence_block(ticket: str) -> str:
    path = test_results_path(ticket).as_posix()
    blocks = parse_results(read(test_results_path(ticket)))
    status = aggregate_status(blocks) if blocks else "skipped"
    if status in NO_RESULT_STATUSES:
        return f"""

Test evidence:
- No usable scripted test results exist ({path} is missing or its status is `{status}`). Run the relevant tests yourself and state that in `summary`
"""
    stale = ""
    result_head, head = blocks[0].get("head", "unknown"), current_head()
    if "unknown" not in (result_head, head) and result_head != head:
        stale = f"\n- Results may be stale (head {result_head} vs HEAD {head})"
    return f"""

Test evidence (produced by the runner at review time; do not re-run it):
- Read {path}; aggregate status is `{status}`. Failing tests on changed code mean `fail`{stale}
"""
