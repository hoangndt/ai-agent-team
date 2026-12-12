## Summary

Record the measured cost baseline for this epic in `docs/agent-flow-cost.md`: the mi-portal sample (labelled with its workflow version), fix-round counts, the quality proxy, the figures that decide whether a merged review+QA dispatch is justified, and the manual counting procedures every later ticket reuses.

## Goal

A reader can open `docs/agent-flow-cost.md` and find, for every success criterion that later tickets claim to move (total USD per ticket, fresh agent dispatches, fix rounds, dev explore share, orchestrator calls and USD, resumed-agent first-call cache, quality proxy), the baseline number, its source, the version of the workflow it came from, and the exact procedure to re-measure it on a comparable ticket. This makes every later "% change" claim checkable.

## Scope

- Add a baseline section to `docs/agent-flow-cost.md` with the mi-portal sample figures (mean 9.32 / median 9.38 USD over 28 sessions, per-stage shares, orchestrator share, fresh dispatches per ticket), explicitly labelled as the workflow version before the `current_prompt.md` alias and the files-to-touch map; youtube US-010/US-011 figures stay as supporting evidence.
- Record fix-round baselines (architect-fix 0.81 and dev-fix 0.50 rounds per ticket, 36 tickets) and the procedure to count them from `status.json` history (`architect_fix_complete` and `dev_fix_complete` done entries).
- Record the quality-proxy baseline (review and QA finding counts and severities, fix rounds, QA pass/fail) and the procedure to compute it on a re-run ticket.
- Record the QA-stage figures that decide the merged-dispatch gate: per-stage `cost_report.py` output for the QA agent showing (a) its share of a ticket in percent and (b) the share of its own USD spent in its first-call baseline (cache write plus cache read of the first call), with a stated pass/fail against the thresholds (at least 2% of a ticket and at least half of its own USD in the first call).
- Record the dev-stage exploration share and explore/edit ratio baseline that the code-graph proposal and later measurements reuse.
- Document the manual resume-point procedure (first assistant turn after a user message starting with `Read and execute`, beyond the first one in an agent transcript; record `cache_creation` / `cache_read` against the fresh baseline) and the rule for comparing resumed and fresh fix agents.
- Document the noise rule: dev calls vary 14-84 per agent, so any change smaller than that spread needs a second ticket before it counts.

## Out of Scope

- Any behaviour change in the runner, role files or wrapper.
- Any change to `.ai/bin/cost_report.py` (manual procedures only; extending the tool is deferred).
- Running new baseline tickets (operator decision OQ-13: the mi-portal sample is the baseline).
- Modifying anything in the mi-portal repository (read-only evidence source).

## Acceptance Criteria

- `docs/agent-flow-cost.md` contains a baseline section listing, for each of SC-1 to SC-7, the baseline figure, its source (repo, ticket or session set) and the labelled workflow version.
- The doc contains a numbered, copy-runnable procedure for each of: counting fix rounds per ticket, computing the quality proxy, locating the resume point in a transcript, and reading per-stage first-call baseline share with `cost_report.py`.
- The doc records the QA-stage 2% and first-call-share figures and states explicitly whether the merged-dispatch threshold passes; if either figure fails, it states that the merged-dispatch ticket is to be closed as dropped.
- Every figure quoted is traceable to a command or file named next to it; no figure is unlabelled or unsourced.
- No file other than `docs/agent-flow-cost.md` changes behaviour (the diff contains no change under `.ai/bin/`, `.ai/agents/` or `.claude/`).

## Domains

workflow

## Domain Checklist

### workflow

- [ ] Add the baseline section and version label to `docs/agent-flow-cost.md`.
- [ ] Add the fix-round, quality-proxy, resume-point and first-call-share procedures.
- [ ] Record the QA-stage threshold figures and the pass/fail statement.
- [ ] Record the dev exploration baseline.

## Verification

1. Open `docs/agent-flow-cost.md` and find the baseline section. Expected: a table with one row per SC-1 to SC-7, each with a figure, a source and the workflow-version label.
2. Pick one fix-round baseline and re-run its documented procedure on a local `status.json` history. Expected: the procedure runs as written and yields a count consistent in kind with the recorded figure.
3. Run the documented `cost_report.py` command for a recorded ticket. Expected: the QA-stage share and first-call share match the figures in the doc.
4. Run `git diff --stat main -- .ai/bin .ai/agents .claude`. Expected: no changes.

## Dependencies

- None. This ticket must merge before any behaviour-changing ticket in the epic (measurement gate, not an implementation dependency).

## Suggested Order

1

## Notes

This is a separate ticket because five later tickets and the epic-level measurement ticket read its figures, and it has its own Verification (docs only). M0 in the story map. The QA-stage figures are the justification gate for the merged review+QA ticket (US-007).

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
