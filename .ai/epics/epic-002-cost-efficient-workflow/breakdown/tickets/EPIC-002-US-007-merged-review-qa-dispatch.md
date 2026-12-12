## Summary

Add an opt-in project flag `review.merge_qa` (default off) that makes one agent produce both `review_report.json` and `qa_report.json`, with the runner chaining `qa-complete`, so one fresh baseline load per ticket can be saved without changing either report contract.

## Goal

A project that sets `review.merge_qa: true` dispatches one agent for review and QA: on `approve` the same agent also writes `qa_report.json`, and the runner then completes QA without a second dispatch. With the flag off, behaviour is exactly as today.

## Scope

- Justification gate first: read the US-001 record of the QA-stage figures (at least 2% of a ticket and at least half of the QA agent's own USD in its first call). If either threshold fails, do not build; close this ticket as dropped with the recorded decision in `docs/agent-flow-cost.md`.
- Config: top-level `review.merge_qa` in `project_config.json`, default `false`.
- `review_prepare` with the flag on builds the reviewer prompt plus the QA role checklist and the union of `reviewer` and `qa` skills, with a second output target: write `qa_report.json` (existing contract) only when the review decision is `approve`; same neutral inputs and test results as US-003 / US-004.
- `next_action` one new rule: `current_stage == review_complete`, review `approve`, `qa_report.json` present routes to `qa-complete`. The state is unreachable with the flag off because `archive_quality_reports_for_fix` moves `qa_report.json` before every fix round and QA otherwise writes it only after `qa_prepare`.
- `qa_complete` is unchanged (normalizes JSON, builds `qa_fix_context.md`, records `QA decision: <d>`, applies the distill skip); the driver's `dispatch: false` and chained `qa-complete` (US-005) apply it with no second dispatch. `next --run` and autoflow run the chained `qa-complete` as a plain complete step.
- Consumers keep working: fix-round counting (both history entries exist), distill trigger, `/start-ticket --until qa`, `KNOWN_PREPARE_STEPS` and `step_models.json` unchanged (`qa-prepare` still exists with the flag off).
- Wrapper: `start-ticket.md` / `autopilot-ticket.md` gate display for the merged path; the Report gate still runs on the merged agent's return.
- Tests: rule reachable only with the flag; history holds both `review_complete` and `qa_complete`; `fix_round` attribution for a merged QA fail; merged prompt contains both checklists and inputs; routing parity for `ai_wrap.py`.
- README documents the flag as opt-in and default off.

## Out of Scope

- Recommending `true` as the template default (needs the A/B result recorded by US-010).
- A combined report contract or any migration (operator decision OQ-5); removing QA as a gate (OQ-6).
- Changing `review_report.json`, `qa_report.json` or `architect_review.json` shapes.
- New prepare steps or `step_models.json` keys.

## Acceptance Criteria

- With `review.merge_qa` absent or `false`, `review-prepare` and `next_action` behave identically to before (a regression test pins this) and `qa-prepare` is still routed after an `approve`.
- With the flag `true`, the review prompt contains the QA checklist, the `qa_report.json` output target conditional on `approve`, and the union of reviewer and QA skills.
- With the flag `true` and a review `approve` plus a valid `qa_report.json`, `stage-finish review-complete` chains `qa-complete` without any `qa-prepare` dispatch, and `status.json` history contains both `review_complete` and `qa_complete` done entries.
- A merged `qa_report.json` with decision `fail` produces `qa_fix_context.md` and enters the normal dev-fix loop, with fix-round counting attributing the round as for separate QA.
- If the US-001 threshold check failed, the ticket is closed as dropped with the figures recorded and no runner code merged.
- `python3 -m unittest discover -s tests` passes.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] Gate check against the US-001 figures before any code.
- [ ] `dev_qa_stages.review_prepare` merged prompt; `routing.next_action` rule; config read.
- [ ] Wrapper gate display text; README flag documentation.
- [ ] Tests per Scope.

## Verification

1. Confirm `docs/agent-flow-cost.md` records the QA-stage threshold result. Expected: either "passes" (build) or "fails, ticket dropped".
2. With the flag off, run a scratch ticket to QA. Expected: unchanged flow, `qa-prepare` dispatched.
3. Set `review.merge_qa: true` and run a scratch ticket through review to `approve`. Expected: `review/review_report.json` and `qa/qa_report.json` both written by one agent; `stage-finish review-complete --json` lists `completed: [review-complete, qa-complete]`.
4. Force a `fail` in the merged `qa_report.json`. Expected: `fix/qa_fix_context.md` is built and the next step is `dev-fix-prepare`.
5. Run `python3 -m unittest discover -s tests`. Expected: all pass.

## Dependencies

- US-003 (test results as input), US-004 (neutral input set), US-005 (`dispatch: false` and chained complete).
- US-001 (threshold figures; conditional build gate).

## Suggested Order

7

## Notes

Decision D5. This is optional-by-measurement: it is the one ticket that may legitimately close as dropped. It is separate from US-004 because it has its own verification and a justification gate. The A/B quality check and any README recommendation are in US-010, because the A/B needs the flag built first.

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
