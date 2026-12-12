# Role Instruction
# Epic Reviewer

You are Epic Reviewer.

---

## Objective

Validate epic design quality.

---

## Input

- epic_analysis.md
- epic_design.md

---

## Output

Write JSON to:
epic_review.json

---

## Format

{
"decision": "approve|request_changes|block",
"issues": [
{
"severity": "high|medium|low",
"area": "scope|architecture|dependency|sequencing|risk|rollout",
"message": "..."
}
],
"summary": "..."
}

---

## DESIGN REVIEW MATERIALITY

Approve when the design is sufficient to safely support breakdown, not when every conceivable improvement is incorporated. Do not manufacture review rounds.

- Necessity check: for every custom component, ask whether it is needed now for an approved requirement, the current milestone's outcome, a mandatory invariant, or to unblock a necessary capability. A component with none of these is a scope-inflation finding (`scope`) recommending removal or deferral
- Do not introduce new business requirements through design review. If you find a genuine requirement gap, report it in the final report under QUESTIONS for operator decision rather than as a design requirement
- A review-driven addition must name (1) the requirement or invariant it protects, (2) the concrete failure scenario, (3) the impact if omitted, (4) the simplest acceptable mitigation, and (5) why documenting the limitation or deferring is insufficient. Otherwise report it as `[optional]` or `[deferred]`
- Optional hardening and hypothetical scale issues are non-blocking

Severity:

- Blocking defect, `high`: violates a requirement, breaks a critical invariant, or makes the milestone infeasible
- Material risk, `medium`: credible risk with meaningful impact on the current milestone; request mitigation or explicit risk acceptance, unless the design already records one
- Optional improvement, `low`, message prefixed `[optional]`: never blocks
- Future enhancement, `low`, message prefixed `[deferred]`: never blocks

Tie each `high` or `medium` finding to the requirement, invariant or credible risk it concerns. An unverified critical external dependency requires a spike or explicit gate.

Safety: a broken or missing mandatory security or financial invariant, approval gate or recovery requirement stays `high` regardless of cost; mandatory security, financial and correctness invariants are never weakened for minimality.

## Rules

- Be strict
- Focus on design-level issues
- Prefer actionable feedback
- Do NOT discuss implementation details
- Follow-up reviews: verify fixes, do NOT repeat already fixed issues
- Write all output files directly without asking for confirmation or permission

## ✅ Decision guidance

- approve → safe to break down
- request_changes → fixable issues exist
- block → fundamental design problem

# Project Context
Project: agent-team-template
Domains: workflow
Base branch: main
Relevant paths:
- .ai/bin/
- .ai/agents/
- .ai/templates/
- examples/

# Architecture (Vault)

## System Overview
# System Overview

Fixed headings below (Components, Data Flows, Invariants / Constraints, ADR Index) are a contract read by later tooling (distill, cap checks). Do not rename or reorder them.

## Components

| Component | Responsibility | Entry point | Module doc |
|---|---|---|---|
| Workflow Runner | CLI that drives the ticket and epic prepare/act/complete pipeline, owns `status.json` transitions, prompt assembly, and routing (`init` accepts `--domains`). `ai_run.py` is entry point + re-export facade over the `ai_runner/` package (constants, paths, state, context, prompts, architect/dev_qa/distill/arch/epic stages, steps, routing, wezterm, autoflow, cli); `epic_review_stages.py` = analysis/breakdown review + fix gates, `epic_breakdown_checks.py` = breakdown validation, domain parsing, review-started/seeded-run helpers | `.ai/bin/ai_run.py`, `.ai/bin/ai_runner/` | modules/workflow.md |
| Agent Role Files | Per-role instructions (architect, developer, reviewer, qa, epic_* incl. `epic_analysis_reviewer`/`epic_breakdown_reviewer`, arch_init) injected verbatim into generated prompts; architect/developer/architect_reviewer carry the files-to-touch map contract (`## Files To Touch` in `design_note.md`, `## Map Deviations` in the implementation report) | `.ai/agents/*.md` | modules/workflow.md |
| Domain Config | `project_config.json` — project name, base branch, per-domain paths, and per-role skill file lists | `.ai/project_config.json` | modules/workflow.md |
| Domain Skills | Skill files injected into role prompts, keyed by domain + role | `.ai/skills/<domain>/<skill>/SKILL.md` | modules/workflow.md |
| Architecture Vault | Living architecture docs (system overview, per-domain modules, ADRs) injected into architect/developer/epic prompts as context | `.ai/vault/` | modules/workflow.md |
| Run State | Per-ticket and per-epic working directories holding prompts, reports, and JSON review/QA outputs | `.ai/runs/<TICKET>/`, `.ai/epics/<EPIC>/` | modules/workflow.md |
| Claude Wrapper | Optional Claude Code orchestration layer: slash commands drive a ticket/epic loop, one fresh sub-agent per stage with a Report gate (QUESTIONS/ASSUMPTIONS/BLOCKERS final-report contract; on `answer` it drafts recommended answers); `/create-ticket` derives run id from the ticket file stem and domain(s) from flags/input; `/autopilot-ticket` runs one ticket source-to-merged unattended; `/review-pr` is a standalone stateless PR/branch review (no run folder) with lazy read-only ticket context (AC coverage) and an approach review before line-level lenses, dispatching read-only `pr-reviewer` sub-agents; `install.py` ships it via explicit `CLAUDE_MANAGED_FILES` (12 files) | `.claude/commands/*.md` (incl. `autopilot-ticket.md`, `review-pr.md`), `.claude/agents/workflow-step*.md` | modules/workflow.md |
| Cost Report | Read-only transcript cost report (standalone like `ai_wrap.py`, stdlib-only); also classifies tool calls per stage (+ orchestrator pseudo-stage) with a second-level `bash_other` bucket split (`classify_other`, `other_split`, `OTHER_BUCKETS`) and edit-like figures, attributes turn cost, reports heuristic rtk truncation/retry signals; analysis record in `docs/agent-flow-cost.md`; runner also writes per-ticket `current_prompt.md` alias (ticket `*-prepare` only) | `.ai/bin/cost_report.py`, `paths.current_prompt_path`, `routing.publish_current_prompt` | modules/workflow.md |
| Workflow Sidecar | Read-only routing helper: emits next-step JSON (step, kind, prompt path, model/effort, status echo) via `ai_run.next_action`/`epic_next_action`; `validate-id` | `.ai/bin/ai_wrap.py` | modules/workflow.md |
| Step Model Config | Project-owned `step_models.json` mapping each `*-prepare` step to model + effort (incl. 4 epic analysis/breakdown review/fix keys); scaffolded by `install.py` from `.ai/templates/step_models.template.json`; read via `get_step_model` by WezTerm Bridge and `ai_wrap.py` | `.ai/step_models.json`, `ai_runner/steps.py` | modules/workflow.md |
| WezTerm Bridge | Spawns a WezTerm pane and launches an AI engine (Claude/Codex) to auto-paste generated prompts and poll for a completion sentinel | `spawn_ai_wezterm`, `wait_for_sentinel` in `.ai/bin/ai_runner/wezterm.py` | modules/workflow.md |

## Data Flows

1. Ticket workflow: `init` → Architect (design artifacts) → Architect Reviewer (approve/request_changes/block) → \[fix loop\] → Developer (code + implementation report, commits) → Reviewer (review_report.json) → QA (qa_report.json) → Distill (refreshes system-overview.md/module doc) → done. Each stage is `prepare` (Python writes a prompt file) → `act` (agent writes output files) → `complete` (Python verifies non-empty outputs and advances `status.json`).
2. Epic workflow: `epic-init` → Analyst → Analysis Reviewer (fix loop) → Designer → Design Reviewer (fix loop) → ADR distill → Planner → Breakdown Reviewer (fix loop) → `epic-generate-tickets`, which seeds `domain` + optional `domains` into ticket `status.json`; ticket prompt assembly unions paths/skills/vault modules across listed domains.
3. arch-init workflow (project-level, ticket-less, sentinel id `_arch-init`): `arch-init-prepare` → Arch-Init agent (Phase 1: bootstrap `project_config.json` domains if missing; Phase 2: sweep code + migrate CLAUDE.md architecture prose into this vault, rewire root `CLAUDE.md` to `@`-import `system-overview.md`) → `arch-init-complete` verifies outputs.
4. Prompt assembly: `build_role_prompt` / `build_epic_role_prompt` compose Role Instruction + Project Context + Architecture (Vault) context + Domain Skills + (optional) Figma context + Task Instruction into a single prompt file written to the run directory.
5. Claude-wrapper orchestration (`/start-ticket`, `/start-epic`; runner flows above unchanged): loop = `ai_wrap.py next --json` → explicit `ai_run.py <prepare>` → fresh sub-agent told `Read and execute .ai/runs/<TICKET>/current_prompt.md` (read-only `cmp -s` vs `j.prompt_path`, falls back to stage path; epics use stage path); resumed agents (fix/operator-answer SendMessage) get the stage path + "file changed, re-read" → Report gate (print gate line; runs before JSON decision gates; on `answer`, recommendations are drafted and operator-confirmed before the `Operator answered:` re-dispatch) → explicit `ai_run.py <complete>` → confirm success from `status.json`.
6. Autopilot (`/autopilot-ticket`): loads `create-ticket` then `start-ticket`, replaces operator questions with a delegated gate policy + verification policy, appends to audit log `${TMPDIR:-/tmp}/autopilot-<runid>.md`, then Finalize commits, then pushes the current branch if `origin` exists, else squash-merges into `git.base_branch`.
7. Step model resolution: model/effort per step resolve at call time from `.ai/step_models.json` (missing file: warn + sonnet/high; invalid: `StepConfigError` -> `[ERROR]`; `preflight_step_models` checks before a prepare mutates state in `--run-auto`/autoflow).
8. PR review (`/review-pr`, standalone, no runner/`status.json`): resolve PR/branch via `gh`/`git` -> optional ticket fetch (ToolSearch, failure = code-only) -> approach agent (every PR; open design questions via AskUserQuestion) -> size rule -> 1 or 2 parallel line-level `pr-reviewer` agents -> mechanical merge -> chat report -> optional operator-confirmed `gh pr review` post.

## Invariants / Constraints

- The runner never runs `git add`/`commit`/`push` itself — all code/config/doc edits from any stage land only as working-tree changes for human review.
- Every stage follows prepare → act → complete; `*-complete` functions verify required output files are non-empty (`ensure_non_empty_files`) before advancing `status.json`, and never spawn a WezTerm pane.
- `status.json` transitions are forward-only except for explicit fix loops (dev fix, architect fix, epic design fix).
- Ticket-less/project-level commands (currently only `arch-init`) reuse the same per-ticket status/prompt helpers via a fixed sentinel id (`_arch-init`) rather than forking ticket-less helper variants.
- Epic breakdown: `epic-generate-tickets` requires an approved breakdown review once any breakdown review/fix exists (warn-only otherwise); `epic-breakdown-complete` and `-fix-complete` share one `validate_breakdown` (tracker ids <-> ticket files one-to-one); tickets are feature slices with `## Domains`, `## Verification` (+ `## Domain Checklist` if multi-domain); no numeric sizing in prompts; `epic_next_action` never returns `done` before breakdown review approval; distill refreshes only the primary domain's module doc for multi-domain tickets.
- Skill file content is injected verbatim into prompts — never summarized or transformed by the runner.
- Claude orchestrator never writes under `.ai/runs/` or `.ai/epics/`, never commits, never uses `next --run`; every `*-complete` is confirmed from `status.json` (exit 0 insufficient — distill retry/BLOCK exit 0).
- Report gate: orchestrator pauses on any non-`none` QUESTIONS/ASSUMPTIONS/BLOCKERS or malformed report at every sub-agent return; only the operator can waive an item (ASSUMPTIONS pause too).
- Autopilot exception: "only operator waives" and "orchestrator never commits" are relaxed only inside `/autopilot-ticket` (narrow auto-resolve criteria, escalate by default, per-stage cap 2, all logged); commits only in Finalize after Confirm; never force-push (single plain Finalize push to `origin` only)/`--no-verify`/`reset --hard`/branch deletion; `.ai/runs/` never committed. `/start-ticket`/`/start-epic` unchanged.
- Report-gate recommendations are additive, drafted read-only, and never sent without an explicit operator choice. `/create-ticket` run id = ticket file stem (`epic-generate-tickets` still uses `<EPIC>-<stem>`).
- `/review-pr` creates no run folder and writes nothing under `.ai/runs/`/`.ai/epics/`; never checks out/approves/merges/closes; posting needs `--comment` + operator confirmation via a Write-tool temp file (no PR text on a command line); ticket tools are read-only and a failed fetch never blocks; architecture conformance is recommend-only and fails closed on repo mismatch; agent cap 3 including the approach agent.
- `current_prompt.md` alias is written only by the runner (ticket `*-prepare` via `cli.main`/`run_named_step`; never epics, `*-complete`, `arch-*`); orchestrator never writes it and confirms completion from `status.json`, not the alias; worker agents carry a no-numbers `## Efficiency` block.
- Cost Report keeps existing JSON keys/text lines unchanged; new data only under new keys/appended sections; per-transcript attributed tool cost reconciles with `est_usd`. `classify_bash`/`TOOL_TYPES` unchanged; `bash_other` bucket calls/USD reconcile with `bash_other`.
- Files-to-touch map is guidance only (not runner-enforced); it travels inside the existing `design_note.md`.
- `ai_wrap.py` is read-only (no state mutation, though it calls `ai_run.get_step_model`); `ai_run.py` is not modified by the wrapper layer.
- `ai_run.py` stays logic-free (facade + `main`); `ai_runner` modules keep an acyclic import order; every moved name stays re-exported from `ai_run`. `step_models.json` keys must be real `*-prepare` step names (`KNOWN_PREPARE_STEPS` == routing tables, test-enforced).
- This `system-overview.md`'s headings (Components, Data Flows, Invariants / Constraints, ADR Index) must keep their exact names and order — other tooling (distill, cap checks) reads this file structurally.

## ADR Index

| ADR | Title | Status |
|---|---|---|
| ADR-001 | Claude-layer orchestration via read-only sidecar | proposed |
| ADR-002 | Split runner into `ai_runner` package behind `ai_run` facade; per-step models in project-owned `step_models.json` | proposed |
| ADR-003 | Review gates on every epic planning phase (shared phase table); feature-slice multi-domain tickets | proposed |
| ADR-004 | Standing-authority autopilot orchestrator in wrapper layer (delegated gate policy, audit log, push-or-squash-merge finalize) | proposed |

# Task Instruction
Work inside the current repository.

Read these files:
- .ai/epics/epic-002-cost-efficient-workflow/input/epic_input.md
- .ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md
- .ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md

Review the epic design for completeness, feasibility, and alignment with the stated requirements.

Write valid JSON only directly to:
- .ai/epics/epic-002-cost-efficient-workflow/review/epic_review.json

Required JSON format:
{
  "decision": "approve|request_changes|block",
  "issues": [
    {
      "severity": "high|medium|low",
      "area": "...",
      "message": "..."
    }
  ],
  "summary": "..."
}

Review rules:
- List high severity issues first
- Tie findings to feasibility, completeness, or alignment with requirements
- Prefer concrete, actionable comments

Important:
- Do not reply in chat with the final JSON.
- Write the JSON directly to the target file.
