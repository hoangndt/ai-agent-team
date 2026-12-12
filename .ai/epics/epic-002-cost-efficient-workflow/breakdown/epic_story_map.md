# Epic Story Map: epic-002-cost-efficient-workflow (EPIC-002)

Lower the per-ticket USD cost of the ticket workflow without lowering quality. Single domain: `workflow`. Ten feature-slice tickets, one per independently verifiable outcome.

## First observable business outcome

A comparable ticket run costs measurably less in `cost_report.py` than the recorded baseline. The shortest safe path: record the baseline (US-001), then the two cheapest, largest savings (US-002 distill skip, US-005 stage driver), with US-003 and US-004 adding the verification evidence and reviewer-independence rule the approved requirements demand. US-010 closes the loop by measuring the result.

## Milestones (planning vocabulary only)

- M0 feasibility and measurement: US-001 baseline, US-009 code-graph proposal (research).
- M1 first working outcome: US-002 distill skip, US-003 scripted test run, US-004 reviewer independence and context pack, US-005 stage driver.
- M2 operational readiness and loop cuts: US-006 resume policy, US-008 fix-loop reduction, US-007 merged review+QA (opt-in, conditional).
- M3 evidence-driven decisions: US-010 measure the epic result and settle the measurement-gated decisions.

## Workstreams

### 1. Measurement

- US-001 Record the cost baseline and measurement procedures (M0).
- US-010 Measure the epic result against the baseline (M3).

### 2. Scripted mechanical stages

- US-002 Skip distill when the developer declares no architecture impact (M1).
- US-003 Run the configured test command in the runner and feed the results to review and QA (M1).
- US-005 Stage driver subcommands for the orchestrator loop (M1).
- US-007 Opt-in merged review+QA dispatch (M2, conditional on the US-001 threshold).

### 3. Reviewer independence and developer context

- US-004 Reviewer independence via a neutral report slice, plus the developer context pack (M1).

### 4. Fix-cycle cost

- US-006 Resume agents across fix cycles (M2).
- US-008 Cut fix loops with a recurring-findings checklist and round-one completeness (M2).

### 5. Research

- US-009 Code-graph proposal (M0, document only).

## Dependencies

Implementation dependencies (a ticket cannot be built or verified without the prerequisite):

- US-004 needs US-003 (the enforced input set includes `review/test_results.md`).
- US-006 needs US-005 (`reviewer_idle_s` lives in the shared route builder and the rewritten wrapper loop).
- US-007 needs US-003 (test results), US-004 (neutral input set) and US-005 (`dispatch: false`, chained complete).
- US-010 needs the changes it measures: US-002, US-003, US-004, US-005, US-006, US-008 (and US-007 only if built).

Ordering constraints and gates (not implementation dependencies):

- Measurement gate: US-001 merges before any behaviour-changing ticket so each saving is measurable against a recorded baseline. US-002, US-003, US-004, US-005, US-006, US-008 and US-009 list US-001 for this reason only.
- Justification gate: US-007 is built only if the US-001 record shows the QA agent is at least 2% of a ticket and at least half of its own USD is first-call baseline; otherwise it closes as dropped.
- Wording ordering: US-006 before US-008 so the round-one rule agrees with the resumed-reviewer text; US-004 before US-006 so resumed reviewers sit under the input rule.

Independent (can proceed in parallel once US-001 merges): US-002, US-005, US-008 (mining part), US-009.

## Suggested order

1. US-001
2. US-002
3. US-003
4. US-004
5. US-005
6. US-006
7. US-007
8. US-008
9. US-009 (parallel with any ticket after US-001)
10. US-010

## Release and operational-readiness gates

- Reviewer independence (US-004) and the legacy fallback must be in place before merged review+QA (US-007) is enabled by any project.
- Merged review+QA ships default off; recommending it in the README requires the US-010 A/B result.
- The resume rule (US-006) stays only if US-010's two-ticket comparison does not show the resumed fix agent costing more than the fresh dev-fix baseline.

## Deferred

| Item | Source | Reason | Earliest milestone |
|---|---|---|---|
| Headless driver replacing the Claude orchestrator session | Epic design section 0 and 9; operator decision OQ-4 option b | Explicitly deferred by the operator to a follow-up epic | follow-up epic |
| `cost_report.py` extensions (fix-round counter, resume-point cache figures, merged-stage label) | Epic design section 0 and 9 | Manual procedures from US-001 cover measurement; build only if they prove error-prone across two measurements (checked in US-010) | M3 (follow-up) |
| Dropping the vault overview from reviewer and QA prompts | Epic design section 0 (rest of B5, U3) | Separate decision, not needed for the reviewer-input rule | follow-up |
| Stage driver for `/start-epic` | Epic design section 0 and 9 | Epic cost optimization is out of scope | follow-up |
| Test-result caching, flaky-test detection, per-test parsing | Epic design section 0 and 9 | Not needed for the evidence artifact | follow-up |
| Automatic refresh of the recurring-findings checklist, prepare-time mining | Epic design section 0; operator decision OQ-9 | Rejected for this epic; checklist is curated by hand | follow-up |
| `tools:` allow-list (B4), skip full re-review after a fix (B6), architect length discipline (B7), slimming `CLAUDE.md` | Epic analysis operator decisions | Confirmed out of scope | follow-up |

## Quality Notes

- US-008 | bundles three mechanisms (checklist skill, round-one completeness rule, upstream specification criteria) | low — kept as one ticket because they share one outcome (fewer fix rounds), one measurement and one recurring-category source; none is independently verifiable on cost.
- US-007 | optional by measurement | medium — may close as dropped if the US-001 threshold fails; US-010 treats it as conditional.
- US-004 | bundles report split, input rule, context pack and enforcing test | low — one verifiable outcome (reviewer independence) editing the same prompts; the context pack is the developer-side half of the same input contract.
- US-003 | no direct saving | low — adds verification; kept separate because US-004 and US-007 depend on its artifact and it has its own Verification.
