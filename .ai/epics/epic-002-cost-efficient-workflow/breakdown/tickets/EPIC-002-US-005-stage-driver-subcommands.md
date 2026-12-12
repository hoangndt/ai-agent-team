## Summary

Add `stage-start` and `stage-finish` runner subcommands that collapse the orchestrator's mechanical calls per stage into two, and rewrite the `/start-ticket` and `/autopilot-ticket` loops around them while keeping the Report gate, status.json ownership and `ai_wrap.py` read-only.

## Goal

The Claude orchestrator drives a ticket with three calls per stage (`stage-start`, the agent dispatch, `stage-finish`) instead of about six to eight mechanical calls, which lowers orchestrator turns and USD per ticket (orchestrator is 10-25% of cost), without any change to gate semantics.

## Scope

- New `ai_runner/driver.py` (after `routing` and `steps`, before `cli`; imports nothing from `wezterm` or `autoflow`), registered in `cli.py` and re-exported from `ai_run.py`. `route`, `fix_round` and `missing_outputs` move from `ai_wrap.py` into the driver as the shared route builder; `ai_wrap.py` imports them via `ai_run` and its output stays identical.
- `ai_run.py stage-start <TICKET> --json [--max-fix-round N]`: computes the route; for a prepare step runs it through `run_named_step` (alias published as today) unless `fix_round >= N`, in which case it runs nothing and returns `held: "fix_round_cap"`; returns `ran`, `dispatch_path` (alias when byte-identical to the stage prompt, else the stage path; the `cmp -s` check done in-process) and `reviewer_idle_s` as `null` for now (populated by US-006). For a complete step (resume entry) it runs nothing and returns the route plus `dispatch`. For `done` it returns the route. Prepare failure returns non-zero with JSON `error` and `ran: false`.
- `dispatch` is defined by the single merged-mode condition only: `false` exactly when the routed step is `qa-complete` after `review_complete` with review `approve` and `qa_report.json` present; otherwise `true`. This state is unreachable until the merged-dispatch ticket (US-007), and is covered by a fixture test including the resume-entry case so a genuinely pending QA stage is never skipped.
- `ai_run.py stage-finish <TICKET> <complete-step> --json`: refuses without mutation unless `<complete-step>` is the step `next_action` currently routes to; runs the complete; while the next routed step is a complete with `dispatch == false`, runs it too; confirms in-process from a fresh `status.json` read (`state != failed`, `current_stage` equals the last complete run, `last_history == {stage, done}`); returns `confirmed`, `completed`, the raw checked fields (`current_stage`, `last_history`), per gate step its `decision` and `issues` (QA also `missing_tests` and `risks`), `distill` (`retry|blocked|null`), `distill_skipped`, and `next`. Exit code mirrors `confirmed`; the wrapper acts on `confirmed`.
- Wrapper: rewrite the `start-ticket.md` loop and `autopilot-ticket.md` around the driver (print `[<step>] model= effort=`, Agent or SendMessage on `dispatch_path` or the stage path, Report gate still before every `stage-finish`, decision gate read from `stage-finish` JSON, the orchestrator calls `stage-start` with the maximum Bash timeout); keep `ai_wrap.py` as the status helper for `/ticket-status`, `/start-epic` and diagnosis; update `ticket-status.md` wording. Alias is never used for SendMessage.
- Tests: start and finish for prepare, complete (resume) and done; fix-round hold; refusal on wrong complete step; chained complete fixture; confirm fields; distill retry/blocked detection; `ai_wrap.py` output unchanged; facade re-export; updated `test_claude_gate_rules.py`, `test_autopilot_rules.py`, `test_ai_wrap.py`, `test_current_prompt_alias.py`.

## Out of Scope

- A headless driver replacing the Claude session (deferred, operator decision OQ-4 option b).
- A stage driver for `/start-epic` (epics untouched).
- Computing `reviewer_idle_s` and the resume rules (US-006).
- Building merged review+QA (US-007); this ticket only defines and tests the `dispatch` flag.
- Mutating anything from `ai_wrap.py`.

## Acceptance Criteria

- `ai_run.py stage-start <TICKET> --json` on a ticket routed to a prepare step runs that prepare and returns valid JSON containing the route fields of `ai_wrap.py next --json` plus `ran: true` and `dispatch_path`; on `fix_round >= N` it returns `held: "fix_round_cap"` and mutates nothing.
- `stage-finish <TICKET> <step> --json` for a step other than the currently routed complete exits non-zero, mutates nothing and reports the refusal; for the routed step it returns `confirmed: true` together with the raw `current_stage` and `last_history` it checked.
- A fixture in merged-mode state (review approve, `qa_report.json` present, current stage `review_complete`) makes `stage-start` return `dispatch: false` and `stage-finish` chain `qa-complete`; a fixture with `qa_report.json` absent returns `dispatch: true`.
- `ai_wrap.py next --json` output is byte-identical to before apart from the key `reviewer_idle_s` (null); `ai_wrap.py` performs no state mutation.
- The updated `start-ticket.md` and `autopilot-ticket.md` text still runs the Report gate before every `stage-finish`, acts on `confirmed` and not on the exit code, and never sends the alias path via SendMessage (asserted by the updated gate-rule tests).
- `python3 -m unittest discover -s tests` passes, including a facade re-export test for the new names.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] `ai_runner/driver.py` with shared route builder, `stage-start`, `stage-finish`; `cli.py` registration; `ai_run.py` re-exports.
- [ ] `ai_wrap.py` imports the shared builder; output pinned by `test_ai_wrap.py`.
- [ ] `start-ticket.md`, `autopilot-ticket.md`, `ticket-status.md` rewritten around the driver; Report gate text unchanged.
- [ ] Tests per Scope; `README.md` / `CLAUDE.md` update for the new subcommands.

## Verification

1. On a scratch ticket run `python .ai/bin/ai_run.py stage-start <TICKET> --json`. Expected: one JSON line with `step`, `kind`, `ran: true`, `dispatch_path` and the prompt file written (and the `current_prompt.md` alias for ticket prepares).
2. After writing the stage outputs, run `python .ai/bin/ai_run.py stage-finish <TICKET> <complete-step> --json`. Expected: `confirmed: true`, `completed` listing the step, `next` naming the next step.
3. Run `stage-finish` with a wrong step name. Expected: non-zero exit and no change to `status.json`.
4. Run `python .ai/bin/ai_run.py stage-start <TICKET> --json --max-fix-round 0` on a ticket in a fix loop. Expected: `held: "fix_round_cap"` and no prompt written.
5. Run `/start-ticket` on a small scratch ticket. Expected: the loop makes one `stage-start` and one `stage-finish` per stage and the Report gate line prints between them.
6. Run `python3 -m unittest discover -s tests`. Expected: all pass.
7. After merge, run `cost_report.py` on a comparable ticket. Expected: orchestrator Bash calls per stage and orchestrator USD recorded against the US-001 baseline (SC-5).

## Dependencies

- US-001 (measurement gate).

## Suggested Order

5

## Notes

Separate ticket because it rewrites the wrapper loop that US-006 and US-007 then target, and has its own Verification (decision D3, ADR-005). The invariant wording "confirmed from `status.json` by the orchestrator" moves into the runner; update the vault invariant through ADR distill, not silently. Echoing the raw checked fields lets the wrapper text and tests still assert them (review note). Independent of US-003 and US-004 at the code level (it touches `driver.py`, `cli.py`, `ai_wrap.py`, wrapper commands, not `dev_qa_stages.py`).

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
