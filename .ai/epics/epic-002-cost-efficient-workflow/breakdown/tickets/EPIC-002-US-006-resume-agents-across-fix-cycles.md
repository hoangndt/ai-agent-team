## Summary

Make the orchestrator resume the developer and the architect across fix rounds by rule, and resume reviewers only when the runner-computed idle time is inside a configured cache-TTL threshold, so fix cycles avoid fresh baseline loads where it pays off.

## Goal

On a fix round, the same developer or architect agent that produced the stage is re-dispatched via SendMessage with the stage-path resume message instead of a fresh agent; a follow-up review reuses the previous reviewer when it is recent enough; and the runner exposes the idle time so no extra orchestrator calls are needed. Each rule has a documented fresh-agent fallback and a measured revert rule.

## Scope

- Wrapper rule in `start-ticket.md` and `autopilot-ticket.md`: on `dev-fix-prepare` and `architect-fix-prepare` the orchestrator MUST resume the agent that produced the stage being fixed, using the existing stage-path message ("This prompt file changed since you last read it; re-read it in full"). Fresh-agent fallback when SendMessage is unavailable, the agent id is unknown (new session after a crash) or SendMessage errors. Runner-only paths (WezTerm, Codex) are unchanged.
- Driver: populate `reviewer_idle_s` in the shared route builder (and therefore in `stage-start` and `ai_wrap.py next --json`) as seconds between the last `architect_review_complete` / `review_complete` history entry and now for a follow-up `architect-review-prepare` or `review-prepare`; `null` otherwise.
- New optional config `resume.reviewer_idle_seconds` (default 270, below the 5-minute cache tier; documented as raisable for 1-hour-tier operators).
- Wrapper rule: resume the previous reviewer on a follow-up only if `reviewer_idle_s < resume.reviewer_idle_seconds`, else a fresh reviewer; resumed reviewers stay under the reviewer-input rule from US-004 and receive the stage-path resume message; QA is always fresh. The alias is never used for SendMessage.
- Tests: `reviewer_idle_s` computed and null cases; `ai_wrap.py` returns the additive key; wrapper-text rule tests in `test_claude_gate_rules.py` / `test_autopilot_rules.py` (resume rules, fallbacks, Report gate still runs on resumed agents' returns).
- README / CLAUDE.md note describing the resume policy and the config key.

## Out of Scope

- Detecting the cache tier from transcripts.
- Resuming QA or resuming across tickets.
- Changing the Report gate (it runs on every resumed agent's return exactly as for fresh agents).
- Code changes to `cost_report.py` (manual resume-point procedure from US-001 is used).

## Acceptance Criteria

- `ai_run.py stage-start <TICKET> --json` and `ai_wrap.py next <TICKET> --json` on a follow-up review state return `reviewer_idle_s` as a number computed from the last review-complete history timestamp; for non-follow-up steps it is `null`.
- With `resume.reviewer_idle_seconds` set to 1, a follow-up review routed after a delay yields `reviewer_idle_s` above the threshold, and the wrapper text rule selects a fresh reviewer; with a large threshold it selects resume.
- The wrapper commands state resume as a MUST for dev-fix and architect-fix with the three fallback conditions, and test assertions pin those strings and the "alias never used for SendMessage" rule.
- A fix round driven through `/start-ticket` on a scratch ticket resumes the developer (SendMessage to the original agent id) and the dev-fix prompt is re-read from the stage path.
- `python3 -m unittest discover -s tests` passes.

## Domains

workflow

## Domain Checklist

### workflow

- [ ] `ai_runner/driver.py` (idle-time computation in the route builder) and `ai_wrap.py` additive key behaviour check.
- [ ] `start-ticket.md` and `autopilot-ticket.md` resume rules and fallbacks.
- [ ] Config key `resume.reviewer_idle_seconds` read with default; README documentation.
- [ ] Tests per Scope.

## Verification

1. On a scratch ticket in a review follow-up state, run `python .ai/bin/ai_run.py stage-start <TICKET> --json`. Expected: `reviewer_idle_s` is a number in seconds.
2. Run `python .ai/bin/ai_wrap.py next <TICKET> --json` on the same ticket. Expected: the same `reviewer_idle_s` key.
3. Drive a scratch ticket through a dev-fix round with `/start-ticket`. Expected: the session log shows a SendMessage to the original developer agent with the stage-path message, not a new Agent spawn.
4. Run `python3 -m unittest discover -s tests`. Expected: all pass.
5. After merge, run `cost_report.py` on a ticket with a fix round and apply the US-001 resume-point procedure. Expected: the resumed fix agent's first-turn `cache_creation` is recorded against the fresh dev-fix baseline (0.35 USD in US-011); the number of reviewer resumes that fired is recorded (zero is an accepted outcome).

## Dependencies

- US-005 (`reviewer_idle_s` lives in the shared route builder and the wrapper loop rewritten there).
- US-004 (resumed reviewers must stay under the reviewer-input rule; ordering constraint on the role-file wording).
- US-001 (measurement procedure).

## Suggested Order

6

## Notes

Decision D6. Critical assumption: resuming past the cache TTL may cost more than a fresh agent. If the resumed fix agent costs more than the fresh dev-fix baseline on two tickets, the rule is flipped back to fresh with a one-line wrapper change; that decision is recorded in US-010. The developer/architect and reviewer rules are one ticket because they share one wrapper section, one driver field and one measurement.

## References

- [Epic Analysis](.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md)
- [Epic Design](.ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md)
- [Epic Story Status](.ai/epics/epic-002-cost-efficient-workflow/breakdown/epic_story_status.md)
