# Epic Review Fix Context

Use this file to fix epic design review findings.

Reviewer decision: approve

## Low Severity Issues
1. Area: architecture
   Issue: [optional] Stage driver (C5) moves the status.json confirm from the orchestrator into the runner, which changes the vault invariant wording ("every *-complete is confirmed from status.json by the orchestrator"). The design accepts this explicitly (D3) and keeps a fresh in-process status.json read. Suggest the breakdown ticket for C5 also has stage-finish echo the raw status fields it checked (current_stage, last_history) so the wrapper text can still assert them, and that the invariant text is updated through ADR distill rather than silently.
2. Area: risk
   Issue: [optional] Multi-domain test runs (section 4.2) apply a default 300s timeout per command, so N commands can exceed the 10-minute foreground Bash limit that the design cites as the bound. Suggest the C3 ticket caps total test time per review_prepare (or notes the limit in README). Timeout is already recorded and falls back to agent QA, so this is not blocking.
3. Area: scope
   Issue: [optional] Reviewer-input rule (section 4.3) adds assumptions.md and the ticket input.md to the reviewer inputs beyond the set named in OQ-7 (task_spec, AC, neutral pack, Verification Evidence). input.md is read today and assumptions.md is arguably architect reasoning. Have the C4 ticket state explicitly why each is neutral, or drop assumptions.md from the reviewer list, so the enforcing test pins a deliberate set.
4. Area: sequencing
   Issue: [optional] The stage-start "dispatch" flag (false when a complete's outputs exist and its paired prepare never ran this round) is a heuristic over routing state. The C5/C6 tickets should define it by the single merged-mode condition (review approve + qa_report.json present) and test the resume-entry case, to avoid a skipped dispatch on a genuinely pending QA stage.
5. Area: rollout
   Issue: [deferred] Reviewer resume is likely to rarely fire at the default 270s idle threshold; the design already records this as an accepted outcome with measurement. Revisit only after the post-C7 measurement.

## Reviewer Summary
The design is sufficient to support breakdown. Each component (C1-C9) maps to a confirmed requirement and operator decision, reuses existing mechanisms, introduces only two new runner modules (driver, test_run), and keeps the mandatory invariants: runner owns status.json, never commits, ai_wrap.py stays read-only, ai_run.py stays a facade, QA stays a gate with both report contracts unchanged, rubric semantics not loosened (round-one marker only), Report gate stays in the orchestrator before every stage-finish. Fail-closed distill skip, legacy fallback for in-flight tickets, opt-in default-off merge flag gated by the U4 threshold, and measured revert rules for resume cover the credible risks. Sequencing is coherent (baseline first, driver before resume/merge). Remaining findings are optional refinements for the planner and carry no new requirements. No operator questions.
