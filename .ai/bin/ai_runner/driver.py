"""Shared route builder and the stage-start / stage-finish driver.

`route` is the read-only routing view used by `ai_wrap.py` and by `stage_start`.
`stage_start` / `stage_finish` bracket an agent dispatch: start runs the routed
prepare, finish runs the routed complete and confirms it from a fresh
`status.json` read. Each prints exactly one JSON line (see `cli`).
"""

import contextlib
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .paths import (
    acceptance_criteria_path, architect_review_report_path, assumptions_path,
    current_prompt_path, design_note_path, epic_analysis_path,
    epic_analysis_review_report_path, epic_breakdown_review_report_path,
    epic_design_path, epic_review_report_path, epic_story_map_path,
    epic_story_status_path, epic_tickets_dir, implementation_report_path,
    qa_report_path, review_report_path, task_spec_path,
)
from .state import load_epic_status, load_status, read
from .context import get_ticket_domain, vault_root
from .routing import (
    _EPIC_PREPARE_STEP_PROMPT, _EPIC_PREPARE_TO_COMPLETE, _PREPARE_STEP_PROMPT,
    _PREPARE_TO_COMPLETE, current_outcome, epic_next_action, next_action,
    run_named_step,
)
from .steps import get_step_model


DECISION_RE = re.compile(r"decision: (\w+)")

# Complete step -> required output paths (file presence / non-empty only).
_TICKET_OUTPUTS: Dict[str, Callable[[str], List[Path]]] = {
    "architect-complete": lambda t: [
        task_spec_path(t),
        design_note_path(t),
        acceptance_criteria_path(t),
        assumptions_path(t),
    ],
    "architect-fix-complete": lambda t: [
        task_spec_path(t),
        design_note_path(t),
        acceptance_criteria_path(t),
        assumptions_path(t),
    ],
    "architect-review-complete": lambda t: [architect_review_report_path(t)],
    "dev-complete": lambda t: [implementation_report_path(t)],
    "dev-fix-complete": lambda t: [implementation_report_path(t)],
    "review-complete": lambda t: [review_report_path(t)],
    "qa-complete": lambda t: [qa_report_path(t)],
}

_EPIC_OUTPUTS: Dict[str, Callable[[str], List[Path]]] = {
    "epic-analysis-complete": lambda e: [epic_analysis_path(e)],
    "epic-design-complete": lambda e: [epic_design_path(e)],
    "epic-design-fix-complete": lambda e: [epic_design_path(e)],
    "epic-review-complete": lambda e: [epic_review_report_path(e)],
    "epic-analysis-review-complete": lambda e: [epic_analysis_review_report_path(e)],
    "epic-analysis-fix-complete": lambda e: [epic_analysis_path(e)],
    "epic-breakdown-review-complete": lambda e: [epic_breakdown_review_report_path(e)],
}

# Gate steps whose report decision stage-finish echoes, with the report path.
_GATE_REPORTS: Dict[str, Callable[[str], Path]] = {
    "architect-review-complete": architect_review_report_path,
    "review-complete": review_report_path,
    "qa-complete": qa_report_path,
}

_COMPLETE_STEPS = frozenset(_PREPARE_TO_COMPLETE.values())

# Upper bound on completes run by one stage-finish (the requested one plus chained ones).
_MAX_CHAIN = 3

_ERROR_TAIL_CHARS = 600


def _empty(path: Path) -> bool:
    return not path.exists() or not read(path).strip()


def _distill_paths(ticket: str) -> List[Path]:
    root = vault_root()
    if root is None:
        return []
    domain = get_ticket_domain(ticket)
    return [
        root / "architecture" / "system-overview.md",
        root / "architecture" / "modules" / f"{domain}.md",
    ]


def _adr_paths(epic: str) -> List[Path]:
    root = vault_root()
    start = load_epic_status(epic).get("adr_distill_start_id")
    if root is None or not start:
        return []
    decisions = root / "architecture" / "decisions"
    if not decisions.is_dir():
        return []
    out = []
    for p in sorted(decisions.iterdir()):
        m = re.match(r"^ADR-(\d{3})", p.name)
        if p.is_file() and m and int(m.group(1)) >= int(start):
            out.append(p)
    return out


def missing_outputs(step: str, ident: str, epic: bool) -> List[str]:
    """Repo-relative paths of required outputs of a complete step that are absent/empty."""
    missing: List[Path] = []
    if epic and step in ("epic-breakdown-complete", "epic-breakdown-fix-complete"):
        for p in (epic_story_map_path(ident), epic_story_status_path(ident)):
            if _empty(p):
                missing.append(p)
        tickets = epic_tickets_dir(ident)
        if not (tickets.is_dir() and list(tickets.glob("*.md"))):
            missing.append(tickets / "*.md")
    elif epic and step == "adr-distill-complete":
        missing = [p for p in _adr_paths(ident) if _empty(p)]
    elif not epic and step == "distill-complete":
        missing = [p for p in _distill_paths(ident) if _empty(p)]
    else:
        table = _EPIC_OUTPUTS if epic else _TICKET_OUTPUTS
        resolver = table.get(step)
        if resolver:
            missing = [p for p in resolver(ident) if _empty(p)]
    return [p.as_posix() for p in missing]


def _load_status(ident: str, epic: bool) -> Dict:
    return load_epic_status(ident) if epic else load_status(ident)


def _tables(epic: bool):
    if epic:
        return _EPIC_PREPARE_TO_COMPLETE, _EPIC_PREPARE_STEP_PROMPT
    return _PREPARE_TO_COMPLETE, _PREPARE_STEP_PROMPT


def _stage(step: str) -> str:
    return step.replace("-", "_")


def _step(stage: str) -> str:
    return stage.replace("_", "-")


def _decision(entry: Dict) -> Optional[str]:
    m = DECISION_RE.search(entry.get("note", "") or "")
    return m.group(1) if m else None


def fix_round(step: str, history: List[Dict], epic: bool) -> Optional[int]:
    """Fix rounds already completed for the gate this fix step belongs to (0-based)."""
    if not (step.endswith("-fix-prepare") or step.endswith("-fix-complete")):
        return None
    done = [h for h in history if h.get("status") == "done"]

    if epic:
        marker, gate = "epic_design_fix_complete", "epic_review_complete"
        if step.startswith("epic-analysis-fix"):
            marker, gate = "epic_analysis_fix_complete", "epic_analysis_review_complete"
        elif step.startswith("epic-breakdown-fix"):
            marker, gate = "epic_breakdown_fix_complete", "epic_breakdown_review_complete"
        return _simple_gate(done, marker, gate, "approve")
    if step.startswith("architect-fix"):
        return _simple_gate(done, "architect_fix_complete", "architect_review_complete", "approve")

    # Shared dev_fix_complete marker: attribute each to the most recent preceding
    # non-approve/non-pass gate decision among review_complete / qa_complete.
    counts = {"review": 0, "qa": 0}
    current: Optional[str] = None
    for h in done:
        stage = h.get("stage")
        if stage in ("review_complete", "qa_complete"):
            gate = "review" if stage == "review_complete" else "qa"
            ok = "approve" if gate == "review" else "pass"
            if _decision(h) == ok:
                counts[gate] = 0
            else:
                current = gate
        elif stage == "dev_fix_complete" and current:
            counts[current] += 1
    return counts[current] if current else 0


def _simple_gate(done: List[Dict], marker: str, gate: str, ok: str) -> int:
    count = 0
    for h in done:
        if h.get("stage") == gate and _decision(h) == ok:
            count = 0
        elif h.get("stage") == marker:
            count += 1
    return count


# Follow-up review prepare step -> the review-complete stage that precedes it.
_REVIEW_ANCHORS = {
    "architect-review-prepare": "architect_review_complete",
    "review-prepare": "review_complete",
}


def reviewer_idle_s(
    step: str, history: List[Dict], epic: bool, now: Optional[datetime] = None,
) -> Optional[int]:
    """Seconds since the last completed review of the gate, for a follow-up review prepare; else None."""
    anchor = _REVIEW_ANCHORS.get(step)
    if epic or anchor is None or not isinstance(history, list):
        return None
    for h in reversed(history):
        if isinstance(h, dict) and h.get("stage") == anchor and h.get("status") == "done":
            try:
                then = datetime.fromisoformat(h["time"])
            except (KeyError, TypeError, ValueError):
                return None
            try:
                return max(0, int(((now or datetime.now()) - then).total_seconds()))
            except TypeError:  # timezone-aware value against the naive local clock
                return None
    return None


def _last_prepare_done(history: List[Dict], prepare_stage: str) -> bool:
    for h in reversed(history):
        if h.get("stage") == prepare_stage:
            return h.get("status") == "done"
    return False


def _routed(ident: str, epic: bool) -> Tuple[str, str, bool, Dict]:
    """(kind, step, forced_prepare, status) without any model lookup."""
    status = _load_status(ident, epic)
    state = status.get("state")
    current = status.get("current_stage")
    prepare_to_complete, _ = _tables(epic)
    complete_to_prepare = {v: k for k, v in prepare_to_complete.items()}

    # A failed prepare/complete mutates current_stage; next_action would route
    # past it, so report the failed step itself.
    kind = None
    step = None
    if state == "failed" and current:
        cand = _step(current)
        if cand in complete_to_prepare:
            kind, step = "complete", cand
        elif cand in prepare_to_complete:
            kind, step = "prepare", cand
    forced_prepare = kind == "prepare"
    if kind is None:
        step = epic_next_action(ident) if epic else next_action(ident)
        if step == "done":
            kind = "done"
        elif step in prepare_to_complete:
            kind = "prepare"
        elif step in complete_to_prepare:
            kind = "complete"
        else:
            raise ValueError(f"Unroutable step from runner: {step!r}")
    return kind, step, forced_prepare, status


def route(ident: str, epic: bool) -> Dict:
    kind, step, forced_prepare, status = _routed(ident, epic)
    history = status.get("history") or []
    last = history[-1] if history else None
    prepare_to_complete, prompt_paths = _tables(epic)
    complete_to_prepare = {v: k for k, v in prepare_to_complete.items()}

    out: Dict = {
        ("epic" if epic else "ticket"): ident,
        "step": step,
        "kind": kind,
        "prompt_path": None,
        "model": None,
        "effort": None,
        "next_complete": None,
        "fix_round": None,
        "missing_outputs": None,
        "state": status.get("state"),
        "current_stage": status.get("current_stage"),
        "last_history": (
            {"stage": last.get("stage"), "status": last.get("status")} if last else None
        ),
        "reviewer_idle_s": None,
    }
    if kind == "done":
        return out

    prepare_step = step if kind == "prepare" else complete_to_prepare[step]
    model, effort = get_step_model(prepare_step)
    out["model"], out["effort"] = model, effort
    out["fix_round"] = fix_round(step, history, epic)
    prompt = prompt_paths[prepare_step](ident)  # type: ignore[operator]

    if kind == "prepare":
        out["next_complete"] = prepare_to_complete[step]
        out["reviewer_idle_s"] = reviewer_idle_s(step, history, epic)
        out["prompt_path"] = None if forced_prepare else prompt.as_posix()
    else:
        out["missing_outputs"] = missing_outputs(step, ident, epic)
        if prompt.exists() and _last_prepare_done(history, _stage(prepare_step)):
            out["prompt_path"] = prompt.as_posix()
    return out


def dispatch_required(ticket: str, step: str) -> bool:
    """False only for the merged-mode state: QA output already written after an approved review."""
    if step != "qa-complete":
        return True
    if load_status(ticket).get("current_stage") != "review_complete":
        return True
    if current_outcome(ticket)["review"] != "approve":
        return True
    return _empty(qa_report_path(ticket))


def _error_text(exc: Exception, captured: str) -> str:
    text = f"{type(exc).__name__}: {exc}"
    tail = captured.strip()[-_ERROR_TAIL_CHARS:]
    return f"{text}\n{tail}" if tail else text


def _run_captured(ticket: str, step: str) -> Tuple[Optional[str], str]:
    """Run a named step with its output captured; returns (error text or None, captured output)."""
    buf = io.StringIO()
    error: Optional[str] = None
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            run_named_step(ticket, step)
        except Exception as exc:  # noqa: BLE001 - reported to the caller as JSON
            error = _error_text(exc, buf.getvalue())
    return error, buf.getvalue()


def _warnings(captured: str) -> List[str]:
    return [ln.strip() for ln in captured.splitlines() if ln.startswith("[WARN]")]


def _dispatch_path(ticket: str, prompt_path: str) -> str:
    """The alias when it is byte-identical to the stage prompt, else the stage prompt path."""
    alias = current_prompt_path(ticket)
    try:
        if alias.read_bytes() == Path(prompt_path).read_bytes():
            return alias.as_posix()
    except OSError:
        pass
    return prompt_path


def stage_start(ticket: str, max_fix_round: Optional[int] = None) -> Tuple[Dict, int]:
    """Route, run the routed prepare, and return the dispatch info plus an exit code."""
    try:
        r = route(ticket, False)
    except Exception as exc:  # noqa: BLE001 - reported to the caller as JSON
        return {"ticket": ticket, "error": f"{type(exc).__name__}: {exc}", "ran": False}, 1
    r["ran"] = False
    kind = r["kind"]
    if kind == "done":
        return r, 0

    if kind == "prepare":
        rounds = r["fix_round"]
        if max_fix_round is not None and rounds is not None and rounds >= max_fix_round:
            r["held"] = "fix_round_cap"
            return r, 0
        error, captured = _run_captured(ticket, r["step"])
        if error:
            r["error"] = error
            return r, 1
        r["ran"] = True
        r["prompt_path"] = _PREPARE_STEP_PROMPT[r["step"]](ticket).as_posix()  # type: ignore[operator]
        status = load_status(ticket)
        history = status.get("history") or []
        last = history[-1] if history else None
        # Recomputed after the prepare: review-prepare runs the scripted tests first.
        r["reviewer_idle_s"] = reviewer_idle_s(r["step"], history, False)
        r["state"] = status.get("state")
        r["current_stage"] = status.get("current_stage")
        r["last_history"] = (
            {"stage": last.get("stage"), "status": last.get("status")} if last else None
        )
        warnings = _warnings(captured)
        if warnings:
            r["warnings"] = warnings
    else:
        r["dispatch"] = dispatch_required(ticket, r["step"])

    r["dispatch_path"] = _dispatch_path(ticket, r["prompt_path"]) if r["prompt_path"] else None
    return r, 0


def _gate_report(step: str, ticket: str) -> Dict:
    gate: Dict = {"decision": None, "issues": []}
    if step == "qa-complete":
        gate.update(missing_tests=[], risks=[])
    try:
        data = json.loads(read(_GATE_REPORTS[step](ticket)))
    except Exception:  # noqa: BLE001 - an unreadable report is reported as decision null
        return gate
    if not isinstance(data, dict):
        return gate
    gate["decision"] = data.get("decision")
    gate["issues"] = data.get("issues") or []
    if step == "qa-complete":
        gate["missing_tests"] = data.get("missing_tests") or []
        gate["risks"] = data.get("risks") or []
    return gate


def _confirmed(ticket: str, step: str) -> bool:
    """Whether the last status.json write is `step`'s own successful completion."""
    status = load_status(ticket)
    history = status.get("history") or []
    last = history[-1] if history else {}
    stage = _stage(step)
    return (
        status.get("state") != "failed"
        and status.get("current_stage") == stage
        and last.get("stage") == stage
        and last.get("status") == "done"
    )


def _finish_route(ticket: str) -> Tuple[str, str]:
    """Routed (kind, step), also naming a complete that started but never finished.

    A complete that raised after marking itself running (for example on invalid
    report JSON) leaves no `failed` entry and the router routes past it; it is
    still the step to retry.
    """
    kind, step, _, status = _routed(ticket, False)
    pending = _step(status.get("current_stage") or "")
    if status.get("state") == "running" and pending in _COMPLETE_STEPS:
        return "complete", pending
    return kind, step


def stage_finish(ticket: str, step: str) -> Tuple[Dict, int]:
    """Run the routed complete (plus chained skip-dispatch completes) and confirm it."""
    out: Dict = {"ticket": ticket, "step": step, "confirmed": False, "completed": []}
    try:
        kind, routed = _finish_route(ticket)
    except Exception as exc:  # noqa: BLE001 - reported to the caller as JSON
        out.update(refused=True, error=f"{type(exc).__name__}: {exc}")
        return out, 1
    if kind != "complete" or routed != step:
        out.update(
            refused=True,
            expected=routed,
            error=f"{step} is not the routed complete step (routed: {kind} {routed}); nothing was run.",
        )
        return out, 1

    completed: List[str] = []
    captured_all: List[str] = []
    error: Optional[str] = None
    last_step = step
    last_ok = False
    for _ in range(_MAX_CHAIN):
        error, captured = _run_captured(ticket, last_step)
        captured_all.append(captured)
        last_ok = error is None and _confirmed(ticket, last_step)
        if last_ok:
            completed.append(last_step)
        if error or load_status(ticket).get("state") == "failed":
            break
        try:
            kind, nxt = _finish_route(ticket)
        except Exception:  # noqa: BLE001 - chain stops; `next` reports None below
            break
        if kind == "complete" and not dispatch_required(ticket, nxt):
            last_step = nxt
            continue
        break

    status = load_status(ticket)
    history = status.get("history") or []
    last = history[-1] if history else None
    text = "\n".join(captured_all)
    distill = None
    if last_step == "distill-complete" and error is None:
        if status.get("current_stage") == "distill_prepare" and status.get("state") != "failed":
            distill = "retry"
        elif status.get("state") == "failed" or "[BLOCK]" in text:
            distill = "blocked"
    try:
        upcoming: Optional[str] = _finish_route(ticket)[1]
    except Exception:  # noqa: BLE001 - the confirmation above stays authoritative
        upcoming = None

    out.update(
        confirmed=last_ok,
        completed=completed,
        state=status.get("state"),
        current_stage=status.get("current_stage"),
        last_history=(
            {"stage": last.get("stage"), "status": last.get("status")} if last else None
        ),
        gates={s: _gate_report(s, ticket) for s in completed if s in _GATE_REPORTS},
        distill=distill,
        distill_skipped=status.get("distill_skipped"),
        next=upcoming,
    )
    if error:
        out["error"] = error
    warnings = _warnings(text)
    if warnings:
        out["warnings"] = warnings
    return out, 0 if last_ok else 1
