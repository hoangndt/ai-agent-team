## Summary

Reduce architect-fix and dev-fix rounds by feeding a curated recurring-findings checklist to the architect, having every reviewer report the complete issue list in round one with a `[missed in round 1]` marker for late findings, and adding specification criteria to the epic planner and breakdown reviewer.

## Goal

Tickets enter architect review and code review with the known recurring defect categories already addressed, reviewers surface all findings in round one, and tickets carry testable acceptance criteria and explicit scope, so fewer fix rounds are needed per ticket. Round-one completeness becomes countable without loosening any review rubric.

## Scope

- Mining pass (one time, by the developer of this ticket): group findings from this repo's `.ai/runs/*/architect/architect_review*.json`, `fix/previous_*_report.json` and final review reports into recurring categories; commit the curated short list as `.ai/skills/workflow/recurring_findings/SKILL.md`; wire it into `skills.architect` in `.ai/project_config.json` (the architect reviewer receives it through the existing `architect_reviewer -> architect` alias); wire it into `skills.developer` only if the mining shows recurring dev-fix categories; optionally into `skills.epic_planner` and `skills.epic_breakdown_reviewer`. Categories only, kept short, plain guidance maintained by hand.
- Round-one completeness in `architect_reviewer.md`, `reviewer.md` and `qa.md`: report every finding in round one, low included; in follow-up rounds a new finding on code or design text unchanged since round one is still reported at its true severity with a `[missed in round 1]` prefix in its message. Nothing is suppressed; rubric semantics are unchanged.
- Upstream specification: `epic_planner.md` and `epic_breakdown_reviewer.md` add criteria drawn from the recurring categories (every acceptance criterion testable with a failure case, scope boundaries and non-goals explicit, no unresolved decision left to the architect, `## Verification` steps runnable).
- README documents the pattern so installed projects curate their own checklist.
- Wording must agree with US-006's resumed-reviewer text (resumed reviewers verify prior issues and still report new ones).
- Tests: skill file wired in config and injected verbatim into the architect and architect-reviewer prompts; role-file rule text present; prompt-minimality expectations still met; no existing review-rubric text removed.

## Out of Scope

- Prepare-time mining of past reviews or any automatic checklist refresh (operator decision OQ-9).
- Loosening review rubrics or forbidding new medium or low findings in follow-up rounds.
- Changing the `review_report.json` / `architect_review.json` shapes.
- Code changes to `cost_report.py` for fix-round counting.

## Acceptance Criteria

- `.ai/skills/workflow/recurring_findings/SKILL.md` exists, lists recurring categories each traced to at least one named past run finding, and is wired into `skills.architect` so a generated architect prompt and architect-review prompt contain its text verbatim.
- `architect_reviewer.md`, `reviewer.md` and `qa.md` contain the round-one completeness rule and the `[missed in round 1]` marker rule, and none of the existing severity or decision rules is removed (asserted by a test that compares against the prior rubric headings).
- `epic_planner.md` and `epic_breakdown_reviewer.md` contain the four specification criteria, each phrased as a checkable condition.
- A generated architect prompt stays within the prompt-minimality expectation in `test_agent_prompt_minimality.py` (updated, not bypassed).
- `python3 -m unittest discover -s tests` passes.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] Mining pass over local runs; curated `recurring_findings/SKILL.md`; config wiring.
- [ ] Role file edits: `architect_reviewer.md`, `reviewer.md`, `qa.md`, `epic_planner.md`, `epic_breakdown_reviewer.md`.
- [ ] README pattern note.
- [ ] Tests per Scope.

## Verification

1. Open `.ai/skills/workflow/recurring_findings/SKILL.md`. Expected: a short categorized checklist; each category cites a past run and finding.
2. Run `python .ai/bin/ai_run.py architect-prepare <TICKET>` on a scratch ticket and search the prompt for a checklist sentence. Expected: present verbatim; same for the architect-review prompt.
3. Run `python3 -m unittest discover -s tests`. Expected: all pass.
4. After merge, run a comparable ticket and count architect-fix and dev-fix rounds with the US-001 procedure; count findings prefixed `[missed in round 1]`. Expected: rounds per ticket recorded against the baseline (0.81 and 0.50); the rule cannot be judged on one ticket if the change is within the noise, so a second ticket is recorded.

## Dependencies

- US-006 (wording of resumed-reviewer follow-up vs the round-one rule must agree; ordering constraint, not a code dependency).
- US-001 (fix-round baseline and counting procedure).

## Suggested Order

8

## Notes

Quality Notes entry applies: this ticket bundles three mechanisms (checklist skill, round-one rule, upstream specification criteria) kept as one because they share one outcome (fewer fix rounds per ticket), one measurement and the same recurring-category source; none is independently verifiable on cost. The `[missed in round 1]` marker is for measurement only; the loop cut comes from the checklist and better specification (decision D8, D7).

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
