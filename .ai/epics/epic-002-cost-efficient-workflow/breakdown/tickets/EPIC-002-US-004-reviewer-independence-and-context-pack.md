## Summary

Give the developer a compact architect context pack, and make the reviewer and QA independent of the developer's reasoning: the runner inlines only a neutral slice of the implementation report, the excluded inputs are never listed in review or QA prompts, and a test enforces it.

## Goal

The developer starts from key signatures, patterns to reuse and rejected options in `design_note.md`, so it needs less exploration. Reviewers and QA receive a documented, minimal, neutral input set (diff, task spec, acceptance criteria, test results, Verification Evidence and Architecture Impact), never the developer's reasoning or the architect's rejected options, and the rule is pinned by a test.

## Scope

- `developer.md`: `implementation_report.md` keeps one file, with a mandatory `## Verification Evidence` section holding only neutral facts (changed files, commands and tests run with outcomes, evidence per ticket verification step, steps not run); reasoning (decisions, assumptions followed, `## Map Deviations`, fix-round narratives) stays elsewhere in the file; fix rounds update `## Verification Evidence` in place. Developer starts from the context pack and records corrections in `## Map Deviations`.
- `dev_complete` and `dev_fix_complete` additionally require `## Verification Evidence` (same `ensure_section_present` mechanism as Architecture Impact); existing Architecture Impact check and distill slicing are unchanged.
- `review_prepare` and `qa_prepare` list only: `task_spec.md`, `acceptance_criteria.md`, `assumptions.md`, the ticket `input.md`, `review/test_results.md` (when present), the git diff against the base branch, and the runner-inlined `## Verification Evidence` and `## Architecture Impact` slices. They never list `implementation_report.md` as a whole, `design_note.md`, `architect_review.json`, dev or architect prompts, or fix-context files other than the reviewer's own previous report and `review_fix_context.md`. The stale `changed_files.txt` / `git_diff.patch` read lists in `reviewer.md` / `qa.md` are replaced.
- Legacy fallback: a ticket whose report lacks `## Verification Evidence` gets the whole report listed with a printed warning and a prompt line saying the independence rule could not be applied; no failure.
- `design_note.md` template gains `## Context Pack` after `## Files To Touch` with `### Key Signatures`, `### Patterns To Reuse`, `### Rejected Options`; `architect.md` instructs filling it; `architect_reviewer.md` treats a missing pack on a non-trivial ticket as a `low` finding that never causes `request_changes` on its own.
- `reviewer.md` and `qa.md`: state the input rule, instruct the agent not to open excluded files, state why each listed input is neutral, and add the Architecture Impact plausibility check against the diff (the guard for the distill skip in US-002).
- Enforcing test: builds review and QA prompts for a fixture ticket (normal, follow-up and legacy modes) and asserts excluded paths are absent and the neutral slice and test results are present; asserts `reviewer.md` / `qa.md` carry the rule text. Update `test_agent_prompt_minimality.py` and related tests as needed.

## Out of Scope

- Enforcing what an agent may open on its own (accepted limitation, recorded in the role files).
- Dropping the vault overview from reviewer or QA prompts (deferred).
- Merged-mode prompt construction (US-007) and resumed-reviewer behaviour (US-006), which build on this input set.
- Runner enforcement of the context pack (guidance only).

## Acceptance Criteria

- A fixture review prompt contains the inlined `## Verification Evidence` and `## Architecture Impact` text and does not contain the paths `implementation_report.md`, `design_note.md`, `architect_review.json` or the dev/architect prompt paths; the same holds for the QA prompt and for a follow-up review prompt.
- `dev-complete` and `dev-fix-complete` fail with a clear message when `## Verification Evidence` is missing, and pass when present alongside `## Architecture Impact`.
- A fixture ticket with a legacy report (no `## Verification Evidence`) still produces a review prompt, lists the whole report and prints the warning, without failing.
- `.ai/templates/design_note.md` contains `## Context Pack` with the three subsections; `architect_reviewer.md` states that a missing pack is `low` only.
- The test asserts that `reviewer.md` and `qa.md` contain the input rule and the reason each input is neutral; removing the rule text or adding an excluded path to a prompt makes the test fail.
- `python3 -m unittest discover -s tests` passes.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] `ai_runner/dev_qa_stages.py`: neutral slice inlining, input lists, legacy fallback, `dev_complete` / `dev_fix_complete` check.
- [ ] Role files `developer.md`, `reviewer.md`, `qa.md`, `architect.md`, `architect_reviewer.md`; template `design_note.md`.
- [ ] New enforcing test; updates to prompt-minimality and related tests.
- [ ] README / CLAUDE.md note on the reviewer-input rule.

## Verification

1. On a scratch ticket, run `python .ai/bin/ai_run.py review-prepare <TICKET>` and open the generated review prompt. Expected: inlined Verification Evidence and Architecture Impact sections; no reference to `implementation_report.md`, `design_note.md` or `architect_review.json`.
2. Run `qa-prepare` and inspect its prompt. Expected: same input set.
3. Delete `## Verification Evidence` from a scratch report and run `dev-complete`. Expected: it fails naming the missing section. Run `review-prepare` on a legacy ticket fixture. Expected: warning printed; whole report listed.
4. Open `.ai/templates/design_note.md`. Expected: `## Context Pack` after `## Files To Touch`.
5. Run `python3 -m unittest discover -s tests`. Expected: all pass, including the new independence test.
6. After merge, run one comparable ticket and compare dev-stage calls, explore share and explore/edit ratio with the US-001 baseline. Expected: recorded change; a change smaller than the noise spread is repeated on a second ticket.

## Dependencies

- US-003 (the input set includes `review/test_results.md`; the enforcing test asserts it).
- US-001 (measurement gate).

## Suggested Order

4

## Notes

Kept as one ticket because the report split, input rule, context pack and enforcing test are one verifiable outcome (reviewer independence with a smaller developer exploration) and edit the same prompts. Decision D4 and ADR-007. Review note to resolve in this ticket: state explicitly why `assumptions.md` and `input.md` are neutral, or drop `assumptions.md` from the reviewer list, so the test pins a deliberate set. The context pack also supports the dev-stage exploration reduction measured in US-010.

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
