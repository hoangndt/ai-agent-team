## Summary

After the behaviour-changing tickets are merged, run comparable tickets, measure them with `cost_report.py` against the recorded baseline, and record the percent changes, the quality proxy and the three measurement-gated decisions (resume rule, reviewer resume hit count, merged-flag recommendation) in `docs/agent-flow-cost.md`.

## Goal

The epic's primary outcome becomes checkable: the doc states, per success criterion, the baseline, the after figure and the % change, shows the quality proxy did not regress, and records the decisions the design left to measurement.

## Scope

- Run at least one comparable ticket on the final workflow (a second ticket for any change smaller than the noise spread) and record per-stage and total USD, fresh agent dispatches, fix rounds, dev explore share and explore/edit ratio, orchestrator calls and USD, resumed-agent first-call `cache_creation`, as % change against the US-001 baseline (SC-1 to SC-6).
- Compute the quality proxy on a re-run ticket: review and QA finding counts and severities, fix rounds, QA pass/fail (SC-7).
- Record the resume decision: compare the resumed fix agent's cost with the fresh dev-fix baseline on two tickets; if the resumed agent costs more on both, flip the wrapper rule to fresh (one-line change) and record it. Record how often reviewer resume fired.
- If US-007 was built: run one A/B re-run ticket with `review.merge_qa` on and record whether QA `missing_tests` + `risks` counts and severities are no lower than the separate-QA baseline; only then add a README recommendation of `true`, otherwise leave default off and record why.
- Record that the full test suite passes (SC-8) and list the manual procedures that proved error-prone, if any (the trigger for a later `cost_report.py` extension).

## Out of Scope

- Building `cost_report.py` extensions (deferred unless the manual procedure proves error-prone across two measurements).
- New optimizations discovered during measurement (recorded as follow-ups only).
- Model and effort tuning.

## Acceptance Criteria

- `docs/agent-flow-cost.md` has a results section with one row per SC-1 to SC-7 showing baseline, after figure, % change and the ticket ids measured; any change within the noise spread is marked as unproven unless a second ticket is recorded.
- The quality proxy section shows the finding counts, severities, fix rounds and QA outcome for the re-run ticket next to the baseline and states "no regression" or lists the regression.
- The resume decision is recorded with the two-ticket comparison and the resulting rule (kept or flipped); the reviewer-resume hit count is recorded.
- If US-007 was built, the merged-flag A/B result is recorded and the README recommendation matches it; if it was dropped, the section says so.
- `python3 -m unittest discover -s tests` passes on the measured commit and the commit SHA is recorded.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] Run comparable ticket(s) and `cost_report.py`; fill the results table.
- [ ] Quality-proxy computation and resume decision (and wrapper flip if required).
- [ ] Merged-flag A/B and README recommendation if applicable.

## Verification

1. Open the results section in `docs/agent-flow-cost.md`. Expected: a table covering SC-1 to SC-7 with baseline, after, % change and ticket ids.
2. Re-run the quoted `cost_report.py` command on one of the cited tickets. Expected: the figure matches the table.
3. Run `python3 -m unittest discover -s tests`. Expected: all pass; the commit SHA in the doc matches `git rev-parse HEAD` of the measured state.
4. Check the resume decision text against the wrapper command text. Expected: the documented rule (resume or fresh) is what `start-ticket.md` states.

## Dependencies

- US-002, US-003, US-004, US-005, US-006, US-008 (the changes being measured), US-001 (baseline).
- US-007 only if it was built (otherwise its A/B part is skipped).

## Suggested Order

10

## Notes

This is the epic-level measurement and decision gate required by the epic constraint ("measured with `cost_report.py` on a comparable ticket after merge"); per-ticket Verification steps record per-stage checks, this ticket aggregates and decides. M3 in the story map.

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
