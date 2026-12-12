## Summary

The runner runs the project's configured test command at the start of every `review_prepare` and writes the results to `review/test_results.md`, so the reviewer and QA judge real test output instead of rarely running tests themselves.

## Goal

A reviewer or QA agent opens one runner-produced artifact that states whether the configured tests passed, failed, timed out or were skipped, on which commit and tree state, with a bounded output tail. When no scripted result exists the QA prompt falls back to the agent running relevant tests and stating that in its summary.

## Scope

- Optional config: `domains.<d>.test_command` (shell string, run from the repo root) and `domains.<d>.test_timeout_seconds` (runner default 300), plus a total time budget per `review_prepare` that stays under the 10-minute foreground Bash limit (multi-domain tickets must not exceed it). Absent command means `skipped`.
- A test-run helper (new `ai_runner/test_run.py` at the stage-module layer, or inside `dev_qa_stages.py`) that runs each listed domain's command once, primary first, de-duplicated by command string, with a timeout.
- `review_prepare` invokes it on every call (first review and each follow-up), writes `review/test_results.md` (overwritten each run; per-command header with `status` of `passed|failed|timeout|skipped|error`, `command`, `exit_code`, `duration_s`, `head` commit SHA, `dirty` flag; bounded output tail) and the full `review/test_output.log`, both recorded via `set_artifact`.
- The test run is evidence only, never a runner gate: a failing or timed-out run does not fail `review_prepare` and does not change routing.
- `reviewer.md` and `qa.md` read `review/test_results.md` and state that failing tests on changed code is at least `request_changes`; `qa_prepare` references the artifact without re-running, warns when its `head` differs from the current HEAD, and for `skipped|timeout|error` tells QA to run relevant tests itself and say so in `summary`.
- Set `test_command` for this repository (`python3 -m unittest discover -s tests`) in `.ai/project_config.json`; document the optional keys and the shell-privilege trust note in `README.md`.
- Tests: no command (skipped), pass, fail, timeout, multi-domain de-duplication, total budget cap, artifact header fields, `review_prepare` never fails on a failing run.

## Out of Scope

- Making test results a gate in routing.
- Test-result caching across rounds, flaky-test detection, per-test parsing.
- Dropping or reshaping reviewer inputs (US-004) and the merged dispatch (US-007).
- New stage names, new `*-prepare` steps or `step_models.json` keys.

## Acceptance Criteria

- With `test_command` configured and passing, `review-prepare` produces `review/test_results.md` with `status: passed`, a command, exit code, duration, `head` and `dirty` fields, and `review/test_output.log`; the review prompt lists the results file.
- With a failing command the artifact says `status: failed`, `review-prepare` still exits successfully, and routing is unchanged.
- With no command configured the artifact says `status: skipped`, and the QA prompt tells the agent no scripted results exist and that it must run relevant tests and state that in `summary`.
- A command that exceeds its timeout is recorded as `timeout` with the partial tail, and the combined run across domains stops at the total budget.
- A follow-up `review-prepare` after a fix round re-runs the tests and overwrites the artifact; `qa_prepare` does not run tests and flags results whose `head` differs from HEAD.
- `python3 -m unittest discover -s tests` passes, including the new tests.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] Config keys read in the stage layer; test-run helper with timeout and total budget; artifact writer.
- [ ] `review_prepare` / `qa_prepare` prompt changes; `reviewer.md` / `qa.md` instructions.
- [ ] `.ai/project_config.json` test command for this repo; README documentation.
- [ ] Tests listed in Scope.

## Verification

1. Run `python .ai/bin/ai_run.py review-prepare <TICKET>` on a scratch ticket with the repo's `test_command` configured. Expected: `.ai/runs/<TICKET>/review/test_results.md` exists with `status: passed`, and `review/test_output.log` exists.
2. Temporarily set `test_command` to `false`. Re-run `review-prepare`. Expected: `status: failed`, exit code 0 for the prepare, and `ai_wrap.py next <TICKET> --json` still routes to `review-complete`.
3. Remove `test_command`, run `review-prepare` then `qa-prepare`. Expected: `status: skipped`; the QA prompt contains the fallback instruction.
4. Set `test_command` to `sleep 600` with a short timeout. Expected: `status: timeout` within the configured bound.
5. Run `python3 -m unittest discover -s tests`. Expected: all pass.

## Dependencies

- US-001 (baseline recorded first; measurement gate only).

## Suggested Order

3

## Notes

Adds verification rather than a direct saving; its cost effect materialises through the merged dispatch (US-007), which needs this artifact. It stays a separate ticket because it has its own verification and US-004 and US-007 both depend on it. Design decision D1 (tests inside `review_prepare`, evidence not a gate; see ADR-006). The total time budget answers the review note that N domain commands could exceed the Bash foreground limit.

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
