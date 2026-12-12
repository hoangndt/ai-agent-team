#!/usr/bin/env python3
"""
Read-only sidecar for the Claude slash-command wrapper.

Reuses the runner's own routing (`ai_run.next_action` / `ai_run.epic_next_action`)
through the shared route builder in `ai_runner/driver.py` (also used by
`ai_run.py stage-start`) and emits machine-readable routing info. It never mutates run state and has no
--run/--run-auto options. Run from the project root, like ai_run.py.

    python .ai/bin/ai_wrap.py next <TICKET> --json
    python .ai/bin/ai_wrap.py epic-next <EPIC> --json
    python .ai/bin/ai_wrap.py validate-id <ID>

`prompt_path` is null when kind=prepare and state=failed; re-query `next --json`
after a successful re-prepare to get the real path.

`missing_outputs` is a file-presence check only. It never predicts whether the
runner's `*-complete` step will pass. These completes also validate content:

    dev-complete, dev-fix-complete            "## Architecture Impact" and "## Verification Evidence" headings
    architect-review/review/qa/epic-review    strict JSON parse + decision value
    epic-analysis-review/epic-breakdown-review  strict JSON parse + decision in the allowed set
    epic-breakdown-complete, epic-breakdown-fix-complete
                                              ticket naming, "## Domains"/"## Verification"
                                              sections, per-domain checklist, tracker ids
    distill-complete                          vault line caps + retry state
    adr-distill-complete                      ADR frontmatter validity
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import List, Optional

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai_run  # noqa: E402
from ai_run import DECISION_RE, fix_round, missing_outputs, route  # noqa: E402,F401

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


def validate_id(ident: str) -> bool:
    return bool(ID_RE.match(ident)) and ".." not in ident


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only routing helper for the Claude wrapper.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_ in (("next", "Ticket routing as JSON."), ("epic-next", "Epic routing as JSON.")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("id")
        p.add_argument("--json", action="store_true", help="Emit JSON (always on; accepted for clarity).")
    p = sub.add_parser("validate-id", help="Exit 0 iff the id is a safe ticket/epic id.")
    p.add_argument("id")
    args = parser.parse_args(argv)

    if args.command == "validate-id":
        if validate_id(args.id):
            return 0
        print(
            f"[ERROR] Invalid id {args.id!r}: must match [A-Za-z0-9][A-Za-z0-9._-]{{0,79}} and not contain '..'.",
            file=sys.stderr,
        )
        return 2

    try:
        result = route(args.id, epic=args.command == "epic-next")
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - surface any routing failure on stderr only
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
