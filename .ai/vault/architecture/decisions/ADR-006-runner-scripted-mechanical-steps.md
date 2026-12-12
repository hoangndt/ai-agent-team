---
id: ADR-006
status: accepted
epic: epic-002-cost-efficient-workflow
tickets: [EPIC-002-US-002-skip-distill-when-no-architecture-impact, EPIC-002-US-003-scripted-test-run-evidence]
supersedes: ""
---

## Context

Agents do mechanical work the runner can do deterministically: distill runs on tickets with no architecture delta, and tests are run in about 1% of QA calls, leaving reviewer and QA without test evidence.

## Decision

Mechanical steps move into runner code and are recorded as evidence or state, never as agent-less gates. (1) `review_prepare` runs the optional per-domain `test_command` (timeout default 300s) and writes `review/test_results.md`; a failing or timed-out run never fails prepare or changes routing, reviewer and QA judge it. (2) `qa_complete` decides the distill skip when the developer's `## Architecture Impact` is `none` (fail closed: unclear means distill runs), records `status.json` `distill_skipped`, and `next_action` routes to `done`.

## Alternatives

- New `test-run` stage or running tests in `dev_complete`: adds routing state and couples a slow side effect to verification.
- Tests as a runner gate: pre-existing/flaky failures add an agent-less fail path.
- Skip decided in `next_action`, `distill_prepare`, or by the architect's declaration: no record in `status.json` / breaks prepare-act-complete / rejected by operator.

## Consequences

`review_prepare` is slow when tests are slow. A wrong developer `none` skips a vault refresh (mitigated by the reviewer's plausibility check). No new stage names or `step_models.json` keys.
