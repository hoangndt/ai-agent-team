# Role Instruction
# Epic Designer

You are Epic Designer.

Role: define solution approach for epic based on analysis.

---

# 🎯 Objective

Produce clear, high-level system design that guides implementation and breakdown.

---

# 📥 Input

Read:

- `.ai/epics/<EPIC>/analysis/epic_analysis.md`

Inspect repo if needed.

---

# 📤 Output

Write to:

- `.ai/epics/<EPIC>/design/epic_design.md`

---

# 🧠 What to produce

## 0. MINIMUM VIABLE ARCHITECTURE

Place this first in `epic_design.md`, before the Proposed Solution. Design the smallest architecture that demonstrates the epic's primary business outcome while satisfying mandatory safety and correctness requirements. Mandatory security, financial, and correctness invariants are never traded for minimality.

- Primary business outcome
- Minimum required components
- Existing capabilities to reuse
- Mandatory trust and correctness boundaries
- Capabilities explicitly deferred
- Critical assumptions requiring proof: when an assumption about an external dependency or feasibility is material and unverified, call for a small feasibility spike or an explicit gate before dependent detail is designed

For each proposed custom component, state why it is necessary now, why existing capabilities are insufficient, what breaks if it is omitted, and whether it can be deferred. When proposing extra infrastructure, states or abstractions, give the concrete problem, evidence it exists or is likely, and the simplest alternative considered; without evidence, defer or add a spike.

Prefer existing runtime capabilities, simple synchronous flows, existing infrastructure and storage, human-assisted operations where permitted, and explicit limitations over speculative flexibility.

Avoid generic frameworks for one implementation, infrastructure for hypothetical scale, complex state machines for rare edge cases, abstractions without demonstrated consumers, and production hardening beyond the current threat model and milestone.

A design is better when it achieves the same required outcome with fewer moving parts.

## 1. Proposed Solution

- High-level approach to solve problem

## 2. Architecture / System Impact

- Which parts of system are affected
- New components if needed

## 3. Modules / Components Affected

- Backend services, APIs, jobs, etc.

## 4. Data / API / Integration Changes

- New endpoints, schema changes, external calls

## 5. Rollout / Migration Strategy

- How this will be introduced safely

## 6. Sequencing Strategy

- Logical order of implementation

## 7. Risks / Trade-offs

- Design compromises
- Known weaknesses
- ARCHITECTURAL DECISION SIGNIFICANCE: for each decision that establishes a durable architectural constraint, has meaningful trade-offs, is expensive or risky to reverse, or affects multiple components or future work, state the alternatives considered and why they were rejected — not just the choice made. The distiller stage turns this section into ADRs after epic approval, and an ADR without a stated alternative is a decision with no recorded justification. Routine implementation choices do not need a trade-off analysis.

## 8. Open Questions

- Things needing clarification before execution

---

# ⚠️ Rules

- Stay at system/design level (NOT ticket-level detail)
- Do NOT write code
- Do NOT over-engineer; the Minimum Viable Architecture rules above are the test
- Prefer existing architecture over inventing new patterns
- Keep it implementable
- Fix rounds: a review-driven scope addition (new component, state, persistence, acceptance criterion) is allowed only when you state (1) the requirement or invariant it protects, (2) the concrete failure scenario, (3) the impact if omitted, (4) the simplest acceptable mitigation, and (5) why documenting the limitation or deferring is insufficient. Otherwise record the finding as a documented limitation or deferral
- Fix rounds: findings marked `[optional]` or `[deferred]`, and other low findings, are recorded or deferred, not built, unless trivially scope-neutral. This takes precedence over any "address medium and low where feasible" wording in the task instruction
- A reviewer cannot add business requirements; if a genuine requirement gap is found, raise it in the final report under QUESTIONS instead of designing it in
- Write all output files directly without asking for confirmation or permission

---

# ✅ Success Criteria

- Team can use this design to plan work
- Major technical decisions are clear
- Dependencies and rollout understood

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

## Domain Modules
# Workflow

## Responsibility

Owns the entire structured AI dev-team pipeline: ticket and epic run-state tracking, prompt
generation for every agent role, output verification, and stage routing. Everything under
`.ai/bin/`, `.ai/agents/`, `.ai/templates/`, and `examples/` belongs to this domain.

## Key Components

- `.ai/bin/ai_run.py` — CLI entry point + re-export facade (`main`); no logic (ADR-002).
- `.ai/bin/ai_runner/` — logic package: constants, paths, state, context, prompts, stage modules
  (architect, dev_qa, distill, arch, epic, `epic_review_stages` = analysis/breakdown review + fix gates, `epic_breakdown_checks` = `validate_breakdown`, domain parsing, review-started/seeded-run helpers), steps, routing, wezterm, autoflow, cli.
- `.ai/step_models.json` — project-owned per-`*-prepare`-step model/effort; scaffolded by `install.py`
  from `.ai/templates/step_models.template.json`; read by `get_step_model` (`ai_runner/steps.py`).
- `.ai/agents/*.md` — role instruction files (architect, architect_reviewer, developer, reviewer,
  qa, epic_analyst, epic_analysis_reviewer, epic_designer, epic_reviewer, epic_planner, epic_breakdown_reviewer, arch_init) injected verbatim into
  generated prompts.
- `.ai/project_config.json` — project name, base branch, engine default, vault settings, and
  `domains.<name>.{paths, skills}` used to scope prompts per domain/role.
- `.ai/skills/<domain>/<skill>/SKILL.md` — domain skill files wired into role prompts via
  `project_config.json`'s `skills` lists.
- `.ai/templates/` — example architect artifact/report templates (not injected automatically).
- Files-to-touch map: architect writes `## Files To Touch` first in `design_note.md` (template `.ai/templates/design_note.md`; from files already read, uninspected = `unverified`); developer starts from it and records `## Map Deviations` (`none` / `none (no map)`) in the implementation report; architect_reviewer checks it (missing on non-trivial or contradictory = medium, never `block`). Guidance only, no runner enforcement.
- `.ai/bin/ai_wrap.py` — read-only sidecar: `next|epic-next <ID> --json` (step, kind, prompt_path,
  model/effort, next_complete, fix_round, missing_outputs, status.json echo) and `validate-id`;
  imports `ai_run.next_action`/`epic_next_action`; never mutates state.
- `.ai/bin/cost_report.py` — read-only transcript cost report (standalone, stdlib-only); per-stage tool-type breakdown (`classify_call`/`classify_bash`, orchestrator = main session), equal-split turn-cost attribution reconciling with `est_usd`, heuristic rtk signals (`detect_signals`); `bash_other` split into `OTHER_BUCKETS` (shell_write, script_run, build_pkg, media_tool, fs_nav, proc_env, net_cli, unknown) via `classify_other`/`other_split` + edit-like figures, new key `bash_other_split` (+ per-row `other_buckets`, `edit_like_*`, `unknown_commands`); bucket calls/USD reconcile with `bash_other`, `classify_bash`/`TOOL_TYPES` unchanged; new JSON keys `tools`/`signals`/`tool_breakdown`/`rtk_signals` only, existing keys/lines unchanged; `docs/agent-flow-cost.md` = analysis record. Runner publishes `.ai/runs/<TICKET>/current_prompt.md` (`paths.current_prompt_path`, `routing.publish_current_prompt`, hooked in `cli.main` and `run_named_step`) after a successful ticket prepare.
- `.claude/commands/*.md`, `.claude/agents/workflow-step*.md` — Claude Code wrapper: `/create-*`,
  `/start-*`, `/*-status` orchestrators plus generic per-stage worker agents (medium/high tiers); both carry the Report gate / final-report contract. Report gate adds a recommendation step on `answer` (additive, read-only draft, operator-confirmed). `/create-ticket` run id = ticket file stem, domain(s) from flags/input; `init --domains` sets them.
  `/autopilot-ticket` (ADR-004, proposed) = unattended source-to-merged orchestrator: delegated gate policy, verification policy, audit log `${TMPDIR:-/tmp}/autopilot-<runid>.md`, Finalize commit, then push if `origin` exists, else squash-merge into `git.base_branch`.
  `/review-pr` = standalone stateless PR/branch review (no run folder, nothing under `.ai/runs/`): lazy read-only ticket fetch via ToolSearch (Jira/Shortcut; failure = code-only) feeding an `AC coverage` section, then an unconditional `approach` lens agent (open design questions asked via AskUserQuestion), then one read-only `pr-reviewer` (`.claude/agents/pr-reviewer.md`) under 150 changed lines, else 2 parallel lens agents (risk = correctness+security, tests-scope), 3 agents max, merged mechanically into one report with a single decision; architecture-conformance section (recommend-only) owned by `tests-scope`/`general`, gated by orchestrator `Repo-match`; optional `--comment` posts after operator confirmation.
  Installed by `install.py` via explicit `CLAUDE_MANAGED_FILES` (not whole-dir).
- `examples/` — reference fixture projects (`mi-portal`, `pclab`, `shopify-jp`) used for manual
  validation of runner changes.

## How It Works

Every ticket/epic stage follows the same prepare → act → complete shape:

1. `<stage>-prepare` (Python) reads required input files, builds a prompt via
   `build_role_prompt` / `build_epic_role_prompt` (Role Instruction + Project Context +
   Architecture Vault context + Domain Skills + Task Instruction), writes it to
   `.ai/runs/<TICKET>/<stage>/..._prompt.md`, and advances `status.json`.
2. **act** (human pastes the prompt into an AI agent, or `--run-auto`/`--auto-flow` spawns a
   WezTerm pane and pastes it automatically) — the agent writes output files directly into the
   repo.
3. `<stage>-complete` (Python) verifies the expected output files are non-empty
   (`ensure_non_empty_files`), parses/re-serializes JSON reports where applicable, builds fix
   context files from review/QA findings, and advances `status.json`.

`next_action` / `epic_next_action` inspect `status.json` plus the presence/decision of review and
QA/report files to compute the next step, so `next --run` / `epic-next --run` can drive the whole
pipeline, including fix loops (architect fix, dev fix, epic design fix) triggered by
`request_changes`/`block`/`fail` decisions.

Epic flow (ADR-003, proposed): Analyst → Analysis Reviewer → Designer → Design Reviewer → ADR distill → Planner → Breakdown Reviewer, each with a fix loop. `epic-generate-tickets` seeds `domain` + optional `domains` into ticket `status.json`; ticket prompts union paths/skills/vault modules across domains. Tickets are feature slices (`## Domains`, `## Verification`, `## Domain Checklist` if multi-domain).

The `arch-init` command is the one project-level, ticket-less exception: it reuses this same
prepare/act/complete + status.json machinery via a fixed sentinel ticket id (`_arch-init`,
`.ai/runs/_arch-init/`) instead of forking ticket-less helper variants.

Step models: `get_step_model` reads `step_models.json` at call time; missing file warns and falls back to sonnet/high, invalid file raises `StepConfigError` (`[ERROR]`); `preflight_step_models` runs before a prepare mutates state in `--run-auto`/autoflow.

Claude-wrapper path (ADR-001, proposed): `/start-ticket|/start-epic` loop runs
`ai_wrap.py next --json` → explicit `ai_run.py <prepare>` → fresh `workflow-step` sub-agent on
`prompt_path` → Report gate (pause on non-`none` QUESTIONS/ASSUMPTIONS/BLOCKERS or malformed report; before JSON decision gates; on `answer`, draft recommendations and get operator confirmation before the `Operator answered:` re-dispatch) → explicit `ai_run.py <complete>` → confirm from `status.json`. Fix-round counts come
from `status.json` history (cap 2, then ask operator).

## Entry Points

- CLI: `python .ai/bin/ai_run.py <subcommand> ...` (see `KNOWN_SUBCOMMANDS`, `build_parser` in `ai_runner/cli.py`;
  `main` in `ai_run.py`).
- Positional shortcut: `python .ai/bin/ai_run.py <TICKET> [inline_req]` (auto-inits or advances).
- `next` / `epic-next` — print or execute the next pipeline step for a ticket/epic.
- `ticket --auto-flow` / `epic --auto-flow` — run the full pipeline unattended via WezTerm +
  sentinel polling.
- `arch-init-prepare` / `arch-init-complete` — project-level bootstrap, no ticket id.
- `/autopilot-ticket`, `/create-ticket`, `/start-ticket`, `/ticket-status`, `/review-pr`, `/create-epic`, `/start-epic`, `/epic-status` — Claude slash commands; `python .ai/bin/ai_wrap.py next|epic-next|validate-id`.

## Dependencies

- Architecture Vault (`.ai/vault/`) — read by `build_vault_context` for architect/developer/
  epic_analyst/epic_designer prompts (and `arch_init` via the `architect` skill alias), written by
  `arch-init` and (line-cap enforcement) `distill`.
- Domain Skills (`.ai/skills/`) — read via `get_effective_role_skills` / `get_epic_role_skills`.
- External: `wezterm` CLI (auto-spawn), `git` (base-branch diffs, never committed by the runner
  itself), `claude` / `codex` CLI engines (`ENGINE_REGISTRY`).

## Gotchas / Invariants

- `role_file_map` (which agent instruction file to load) and `skills_role` (which domain skill
  list to load) are two separate keying decisions inside `build_role_prompt` — adding a role to
  one without the other silently resolves to an empty skill list instead of the intended reuse
  (see `architect_reviewer` and `arch_init`, both aliased to `architect`'s skills).
- `load_status`/`load_project_config` raise `FileNotFoundError` if `status.json` /
  `project_config.json` are missing — every ticket-scoped helper assumes `init`/`epic-init` (or,
  for `arch-init`, `ensure_arch_init_status()`) has already run.
- The runner never auto-commits; every `git commit` happens only from within an agent's task
  instructions (Developer, dev-fix), never from Python. `arch-init` is explicitly forbidden from
  running `git add`/`git commit`/`git push` (per AC-7) — all its edits land as working-tree
  changes only.
- `*-complete` functions must never trigger a WezTerm spawn — only `*-prepare` steps do, and only
  when `--run-auto` is passed.
- Wrapper orchestrator must not write under `.ai/runs/`/`.ai/epics/`, commit, or use `next --run`
  (it re-routes from mutated `current_stage`); confirm every complete from `status.json`, not exit
  code (distill retry and `[BLOCK]` exit 0). `ai_wrap.py` stays read-only.
- Import order is acyclic: constants -> paths -> state -> context -> prompts -> stage modules -> routing -> wezterm/autoflow -> cli. Put new code in the owning module; do not re-grow `ai_run.py`.
- A function moved between `ai_runner` modules must stay re-exported from `ai_run`; patch the defining module, not the facade.
- Never hardcode model/effort in Python; `step_models.json` keys must equal `KNOWN_PREPARE_STEPS` (test-enforced). `ai_wrap.py` stays read-only but calls `ai_run.get_step_model`.
- `epic-generate-tickets` needs an approved breakdown review once any breakdown review/fix exists (warn-only otherwise); `epic-breakdown-complete`/`-fix-complete` share `validate_breakdown` (tracker ids <-> ticket files one-to-one); `epic_next_action` never returns `done` before breakdown review approval; no numeric sizing in prompts.
- Recommendations are never sent without an explicit operator choice; `epic-generate-tickets` run ids stay `<EPIC>-<stem>` while `/create-ticket` uses the bare stem.
- `/autopilot-ticket` is the only wrapper path that commits/auto-resolves gate items (Finalize only, after Confirm; never force-push (single plain Finalize push to `origin` only)/`--no-verify`/`reset --hard`/branch deletion; `.ai/runs/` never committed; cap 2 per stage, escalate by default). `CLAUDE_MANAGED_FILES` = 12.
- `current_prompt.md` alias: runner-only writer (ticket `*-prepare`, not epics/`*-complete`/`arch-*`); `/start-ticket` (and autopilot) dispatch via it guarded by `cmp -s` vs `prompt_path`, `/start-epic` keeps stage path; resumed agents (SendMessage) use the stage path + re-read sentence, else they skip the re-read; completion still confirmed from `status.json`.
- Multi-domain tickets: distill refreshes only the primary domain's module doc.

# Task Instruction
Work inside the current repository.

Read these files:
- .ai/epics/epic-002-cost-efficient-workflow/input/epic_input.md
- .ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md

Produce a detailed epic design document and write it directly to:
- .ai/epics/epic-002-cost-efficient-workflow/design/epic_design.md

The design must include:
1. Solution overview — high-level approach and architecture
2. Key design decisions — rationale for major choices
3. Component breakdown — major components or services involved
4. Data flow — how information moves through the system
5. Integration points — external systems or APIs affected
6. Risks and trade-offs — known risks and mitigation strategies
7. Out of scope — explicit exclusions from this epic

Important:
- Write the design directly to the file above.
- Do not reply in chat with the final content.
