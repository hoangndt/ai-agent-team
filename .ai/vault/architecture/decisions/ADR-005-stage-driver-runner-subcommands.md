---
id: ADR-005
status: accepted
epic: epic-002-cost-efficient-workflow
tickets: [EPIC-002-US-005-stage-driver-subcommands]
supersedes: ""
---

## Context

The Claude orchestrator spends about 6-8 mechanical Bash calls per stage (route, prepare, alias check, complete, confirm, decision read) and is 10-25% of ticket cost. `ai_wrap.py` must stay read-only, so it cannot absorb prepare/complete.

## Decision

Add two runner subcommands in `ai_runner/driver.py`, `stage-start` and `stage-finish`, each emitting one JSON line. `stage-start` routes, runs the prepare (publishing the alias, in-process `cmp` check) and returns the dispatch path. `stage-finish` runs the complete (plus chained `dispatch: false` completes), confirms from a fresh `status.json` read after the last complete, and returns decision, issues and next step. Dispatch and the Report gate stay in the orchestrator between the two calls. The route builder moves from `ai_wrap.py` into the driver; `ai_wrap.py` stays read-only and keeps its output (plus additive keys).

## Alternatives

- Mutation in `ai_wrap.py`: rejected, breaks the read-only invariant.
- Headless driver (`claude -p` per stage): deferred by the operator.
- Keep the multi-call loop: leaves orchestrator cost unchanged.
- One subcommand covering start, dispatch and finish: impossible, dispatch and the Report gate must sit between prepare and complete.

## Consequences

The confirm moves into the runner but stays a fresh `status.json` read; the orchestrator acts on `confirmed`, not the exit code. A driver bug could hide a failed complete (mitigated by tests and a refusal guard when the complete is not the routed step). Report gate stays before every `stage-finish`. `driver` sits after `routing`/`steps`, before `cli`.
