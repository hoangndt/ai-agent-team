## Summary

Write a research proposal, `docs/code-graph-proposal.md`, evaluating gitnexus or a repo-map approach for cutting agent exploration calls, with a measured exploration baseline, an index freshness strategy, risks, a small experiment plan with pass/fail criteria and a go/no-go recommendation. No code is shipped.

## Goal

The operator can decide, from one document backed by measured numbers, whether to invest in a code-graph or repo-map approach to reduce exploration calls (46-80% of calls in dev and review stages), and can run a small experiment with pre-agreed pass/fail criteria.

## Scope

- Measured baseline of exploration share and explore/edit ratio per stage from `cost_report.py` on recorded tickets (reuses the US-001 figures; cites commands and tickets).
- At least one candidate approach (gitnexus from the operator's local install, and/or a generated repo map) with how it would be consumed by agents.
- Index freshness strategy (when the index is rebuilt, how staleness is detected) and the stale-index risk with a mitigation.
- Expected saving stated as a figure range with its derivation (for example the share of exploration calls it could replace), and other risks (cost of index build, tool-call overhead, wrong answers from a stale graph).
- Experiment plan: a small number of tickets, the exact `cost_report.py` metrics, pass/fail thresholds set before the run, and a stop condition.
- Go/no-go recommendation with the rationale.

## Out of Scope

- Implementing or shipping any code-graph, repo-map or gitnexus dependency in runner, wrapper or role files (operator decision OQ-11).
- Running the experiment itself.
- Changes to `cost_report.py`.

## Acceptance Criteria

- `docs/code-graph-proposal.md` exists and contains the six parts: measured baseline, candidate approach, index freshness strategy, expected saving with derivation, risks including stale index, and experiment plan with explicit pass/fail criteria.
- The measured baseline cites at least one `cost_report.py` command and the tickets or sessions it was run on, with exploration share and explore/edit ratio stated for the dev stage and the review stage.
- The document ends with a go/no-go recommendation and a one-paragraph rationale that references the saving estimate and the stale-index risk.
- The diff contains only the new document (and an optional pointer from `docs/agent-flow-cost.md`); no file under `.ai/bin/`, `.ai/agents/` or `.claude/` changes and no dependency on gitnexus is introduced.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] Gather exploration baseline with `cost_report.py`.
- [ ] Draft candidate, freshness strategy, saving, risks, experiment plan, recommendation.
- [ ] Optional pointer from `docs/agent-flow-cost.md`.

## Verification

1. Open `docs/code-graph-proposal.md`. Expected: all six parts present and a final go/no-go line.
2. Run the baseline command quoted in the document against the cited ticket transcripts. Expected: the exploration share and explore/edit figures match those in the document.
3. Run `git diff --stat main`. Expected: only documentation files changed; nothing under `.ai/bin/`, `.ai/agents/` or `.claude/`.

## Dependencies

- US-001 (the exploration baseline it reuses).

## Suggested Order

9

## Notes

Fully independent of the runner tickets and can run in parallel with any of them after US-001. M0 feasibility vocabulary: it informs a possible follow-up epic, not this epic's cost target. Operator decision OQ-11 limits gitnexus to the experiment.

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
