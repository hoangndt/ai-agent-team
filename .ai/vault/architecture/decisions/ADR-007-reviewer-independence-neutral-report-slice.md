---
id: ADR-007
status: accepted
epic: epic-002-cost-efficient-workflow
tickets: [EPIC-002-US-004-reviewer-independence-and-context-pack]
supersedes: ""
---

## Context

The reviewer prompt lists the whole `implementation_report.md`, which carries developer reasoning, anchoring review on the developer's view. Merged and resumed reviewers need a defined input set.

## Decision

Keep one report file. A mandatory `## Verification Evidence` section (neutral facts only) is checked by `dev_complete`/`dev_fix_complete`; the runner slices it and `## Architecture Impact` into review and QA prompts. Reviewer/QA prompts list only `task_spec`, `acceptance_criteria`, `assumptions`, ticket `input.md`, test results, git diff and those slices, never the whole report, `design_note.md` or architect review files. A test enforces prompt inputs. Legacy reports without the section fall back to the whole report with a warning.

## Alternatives

- Two developer files: extra required output, `missing_outputs` and fix-round append changes.
- Diff only: loses verification evidence and the impact check.
- Keep the whole report: violates the independence requirement.

## Consequences

Enforced on prompt inputs only; an agent can still open excluded files (accepted, stated in role files). Reuses the distill section-slicing pattern.
