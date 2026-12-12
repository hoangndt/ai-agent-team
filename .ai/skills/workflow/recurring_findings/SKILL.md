# Skill: Recurring Findings Checklist

## Use this skill for

- Writing architect artifacts (design checks) and implementing code (code checks), and reviewing both
- Settling these known defect categories before review instead of in a fix round

## Goals

- Each artifact or change already answers the categories below when it reaches review
- Reviewers apply the same list: it adds no new requirement and lowers no rubric

## Design checks

- Artifacts agree: task_spec, design_note, acceptance criteria and assumptions use the same names, formats and decisions; no criterion contradicts another or the design (US-005-add-support-to-install-on-multiple-projects: spec said YAML, design chose JSON; refactor-ai-run-config-split: size target vs facade rule)
- Every criterion has one observable pass condition: no "or" outcomes, no "configurable" without a mechanism, fail conditions mirror pass conditions (US-007-support-codex-cli: exits non-zero OR skips; US-002-auto-generate-tickets-from-epic: exit code "may still be" 0)
- Failure and edge paths are specified: an error branch in the main flow, absent or empty input, both fix triggers such as review and QA (US-006-system-autoflow: QA fail path missing; US-005-add-support-to-install-on-multiple-projects: absent `projects` key)
- Routing and state order is traced: which check runs first, what stale state remains after a fix step, the terminal and disabled branches (US-TICKET-ARCH-001: stale review file re-routed to fix; EPIC-001-US-005-distill-stage-write-path: no vault-disabled branch)
- Claims about existing code or external tools are verified by reading them (US-006-system-autoflow: partial writes claim; optimize-agent-flow-cost: wrong hook point; pr-review-agent: `gh` resolves against the working directory)
- Existing tests, docs and injected prompt text the change contradicts are named and updated (EPIC-001-US-005-distill-stage-write-path: overview flow left stale; review-pr-ticket-context: marker test contradicted)

## Code checks

- Every failure path is guarded and reported, never swallowed by a broad `except` or left outside the `try` (US-SYSTEM-CLI-001: broad `except Exception`; US-006-system-autoflow: prepare call unwrapped; US-005-add-support-to-install-on-multiple-projects: `resolve()` outside `try`)
- Empty, `None` and declined inputs do not silently succeed or crash: check the return value that callers act on (US-EPIC-001: empty domain; US-TICKET-ARCH-001: `None` return skips the file; US-008-create-custom-agent: declined confirm returns 0)
- Each behavior a criterion states is enforced by the real control flow, not assumed (EPIC-001-US-006-adr-lifecycle-epic-distill: spawn path unreachable; US-EPIC-001: domain check absent from `complete`; US-004-auto-submit-claude-prompt: `\n` does not submit)
- The deliverable is committed and the implementation report is complete, not truncated (EPIC-FLOW: work left uncommitted; reduce-dev-exploration-cost: report cut mid-sentence)

## Avoid

- Treating a category as a quota: report it only when the artifact or diff actually has the defect
- Adding scope to satisfy a check; out-of-scope items stay `[out-of-scope]` or `[deferred]`
