## Summary

When the developer declares no architecture impact, the runner skips the distill agent and records the skip in `status.json`, so tickets without an architecture delta no longer pay for a distill agent.

## Goal

After QA passes on a ticket whose `implementation_report.md` has `## Architecture Impact` equal to `none`, the workflow reaches `done` without dispatching a distill agent, and the skip and its reason are visible in `status.json` and the history note. Tickets with any real impact, or an unparseable section, still run distill exactly as today.

## Scope

- Add an impact-is-`none` predicate next to `_extract_architecture_impact` in `ai_runner/distill_stages.py`: after the Report-gate normalization (trim, strip list markers, emphasis and trailing period, lowercase), the body is `none`, or it holds exactly the four bullets (Components, Data flows, Invariants/constraints, ADRs) and each value is `none`. Anything else, including a missing or unparseable section, is "has impact" (fail closed).
- In `qa_complete`, only when the QA decision is `pass` and the vault is enabled: write `status.json` field `distill_skipped: {"reason": "architecture impact none"}` before `complete_stage`, and append `distill skipped: architecture impact none` to the history note (`QA decision: pass; distill skipped: ...`). On any other outcome remove the field.
- In `next_action` (QA-pass branch, after the vault-disabled rule): `distill_skipped` present and distill not started in this pass returns `done`.
- Update `/start-ticket`, `/autopilot-ticket` and `/ticket-status` wording so a skipped distill is reported as skipped, not as missing.
- Tests: predicate cases (whole-body `none`, four `none` bullets, mixed, missing, malformed), field set and cleared, `next_action` returns `done`, vault-disabled precedence, `ai_wrap.py` routing agrees.

## Out of Scope

- Using the architect's own impact declaration to skip (advisory only, operator decision OQ-3).
- The reviewer plausibility check on the developer's `none` (delivered with the reviewer input rule in US-004).
- Changing distill retry/BLOCK behaviour or the vault line caps.
- Any change to `step_models.json` keys.

## Acceptance Criteria

- A QA-passed ticket whose report has `## Architecture Impact` body `none` ends at `done` with `status.json` containing `distill_skipped` and a history note stating the skip; no `distill_prepare` is routed.
- A QA-passed ticket whose Architecture Impact has any non-`none` value, a mixed set of bullets, a missing section or a malformed section still routes to `distill-prepare` and has no `distill_skipped` field.
- A QA `fail` outcome or a re-run after a fix round clears any stale `distill_skipped` field.
- With the vault disabled the routing outcome is unchanged (done, no skip field required).
- `last_history` after `qa_complete` is still `{qa_complete, done}`, so the orchestrator Confirm rule holds without change; `ai_wrap.py next --json` returns `done` for a skipped ticket.
- `python3 -m unittest discover -s tests` passes, including the new predicate and routing tests.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] Predicate in `ai_runner/distill_stages.py`; field handling in `dev_qa_stages.qa_complete`; rule in `routing.next_action`; facade re-exports if a name is new.
- [ ] Wrapper command wording (`start-ticket.md`, `autopilot-ticket.md`, `ticket-status.md`).
- [ ] New unit tests; update affected existing tests.
- [ ] Short note in `README.md` / `CLAUDE.md` where distill is described.

## Verification

1. On a scratch ticket, complete dev with `## Architecture Impact` set to `none`, run review and QA to a `pass`, then run `python .ai/bin/ai_run.py qa-complete <TICKET>` and `python .ai/bin/ai_wrap.py next <TICKET> --json`. Expected: `step` is `done`; `.ai/runs/<TICKET>/status.json` has `distill_skipped.reason` set; the last history note names the skip.
2. Repeat with a report whose Architecture Impact lists a changed component. Expected: next step is `distill-prepare`; no `distill_skipped` key.
3. Repeat with the section deleted. Expected: next step is `distill-prepare` (fail closed).
4. Run `python3 -m unittest discover -s tests`. Expected: all tests pass.
5. After merge, run one comparable no-impact ticket and run `cost_report.py` on it. Expected: no distill stage appears, and the stage-level USD change against the US-001 baseline is recorded.

## Dependencies

- US-001 (baseline must be recorded before a behaviour change so the saving can be measured; measurement gate only).

## Suggested Order

2

## Notes

The decision lives in `qa_complete` (the last runner step before distill) rather than in routing or `distill_prepare`, so the skip is recorded in `status.json` and the read-only sidecar needs no file parsing (design D2; see ADR-006). A wrong `none` from the developer skips a vault refresh; the mitigation is the plausibility check in US-004.

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
