# Workflow

## Responsibility

Owns the entire structured AI dev-team pipeline: ticket and epic run-state tracking, prompt
generation for every agent role, output verification, and stage routing. Everything under
`.ai/bin/`, `.ai/agents/`, `.ai/templates/`, and `examples/` belongs to this domain.

## Key Components

- `.ai/bin/ai_run.py` — CLI entry point + re-export facade (`main`); no logic (ADR-002).
- `.ai/bin/ai_runner/` — logic package: constants, paths, state, context, prompts, stage modules
  (architect, dev_qa, distill, arch, epic, `epic_review_stages` = analysis/breakdown review + fix gates, `test_run` = scripted review test run, `epic_breakdown_checks` = `validate_breakdown`, domain parsing, review-started/seeded-run helpers, `driver` = shared route builder + `stage-start`/`stage-finish` + `reviewer_idle_s`), steps, routing, wezterm, autoflow, cli.
- `.ai/step_models.json` — project-owned per-`*-prepare`-step model/effort; scaffolded by `install.py`
  from `.ai/templates/step_models.template.json`; read by `get_step_model` (`ai_runner/steps.py`).
- `.ai/agents/*.md` — role instruction files (architect, architect_reviewer, developer, reviewer,
  qa, epic_analyst, epic_analysis_reviewer, epic_designer, epic_reviewer, epic_planner, epic_breakdown_reviewer, arch_init) injected verbatim into
  generated prompts.
- `.ai/project_config.json` — project name, base branch, engine default, vault settings, and
  `domains.<name>.{paths, skills}` used to scope prompts per domain/role.
- `.ai/skills/<domain>/<skill>/SKILL.md` — domain skill files wired into role prompts via
  `project_config.json`'s `skills` lists.
- `.ai/skills/workflow/recurring_findings/SKILL.md` — recurring-findings checklist (design + code checks), listed in `skills.architect` and `skills.developer`; reaches architect-review, distiller and arch_init prompts via the architect alias. Hand-maintained, not runner-refreshed.
- `.ai/templates/` — example architect artifact/report templates (not injected automatically).
- Files-to-touch map: architect writes `## Files To Touch` first in `design_note.md` (template `.ai/templates/design_note.md`; from files already read, uninspected = `unverified`); developer starts from it and records `## Map Deviations` (`none` / `none (no map)`) in the implementation report; architect_reviewer checks it (missing on non-trivial or contradictory = medium, never `block`). Guidance only, no runner enforcement.
- `.ai/bin/ai_wrap.py` — read-only sidecar (imports `route`/`fix_round`/`missing_outputs` from the driver via `ai_run`; adds key `reviewer_idle_s`, last in the route, `int | null`): `next|epic-next <ID> --json` (step, kind, prompt_path,
  model/effort, next_complete, fix_round, missing_outputs, status.json echo) and `validate-id`;
  imports `ai_run.next_action`/`epic_next_action`; never mutates state.
- `.ai/bin/cost_report.py` — read-only transcript cost report (standalone, stdlib-only); per-stage tool-type breakdown (`classify_call`/`classify_bash`, orchestrator = main session), equal-split turn-cost attribution reconciling with `est_usd`, heuristic rtk signals (`detect_signals`); `bash_other` split into `OTHER_BUCKETS` (shell_write, script_run, build_pkg, media_tool, fs_nav, proc_env, net_cli, unknown) via `classify_other`/`other_split` + edit-like figures, new key `bash_other_split` (+ per-row `other_buckets`, `edit_like_*`, `unknown_commands`); bucket calls/USD reconcile with `bash_other`, `classify_bash`/`TOOL_TYPES` unchanged; new JSON keys `tools`/`signals`/`tool_breakdown`/`rtk_signals` only, existing keys/lines unchanged; `docs/agent-flow-cost.md` = analysis record. Runner publishes `.ai/runs/<TICKET>/current_prompt.md` (`paths.current_prompt_path`, `routing.publish_current_prompt`, hooked in `cli.main` and `run_named_step`) after a successful ticket prepare.
- `.claude/commands/*.md`, `.claude/agents/workflow-step*.md` — Claude Code wrapper: `/create-*`,
  `/start-*`, `/*-status` orchestrators plus generic per-stage worker agents (medium/high tiers); both carry the Report gate / final-report contract. Report gate adds a recommendation step on `answer` (additive, read-only draft, operator-confirmed). `/create-ticket` run id = ticket file stem, domain(s) from flags/input; `init --domains` sets them.
  `/autopilot-ticket` (ADR-004, proposed) = unattended source-to-merged orchestrator: delegated gate policy, verification policy, audit log `${TMPDIR:-/tmp}/autopilot-<runid>.md`, Finalize commit, then push if `origin` exists, else squash-merge into `git.base_branch`.
  `/review-pr` = standalone stateless PR/branch review (no run folder, nothing under `.ai/runs/`): lazy read-only ticket fetch via ToolSearch (Jira/Shortcut; failure = code-only) feeding an `AC coverage` section, then an unconditional `approach` lens agent (open design questions listed in the report, never asked), then one read-only `pr-reviewer` (`.claude/agents/pr-reviewer.md`) under 150 changed lines, else 2 parallel lens agents (risk = correctness+security, tests-scope), 3 lens slots max (a fresh fallback shares its slot), merged mechanically into one report with a single decision; re-review of the same target in the same session resumes the previous agents via SendMessage (session-memory registry of agent ids, no file; per-lens fresh fallback; `allowed-tools` has `SendMessage`) and the report adds `Resolved since last review:`; `pr-reviewer` may use `gh api` only as a read-only GET; architecture-conformance section (recommend-only) owned by `tests-scope`/`general`, gated by orchestrator `Repo-match`; no `--comment` and no operator questions; posts a human-worded comment only when the operator asks in the session (Write-tool temp file, no `#<digit>`/`GH-<n>` in posted text, grep-checked).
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

Claude-wrapper path (ADR-001, proposed; ADR-005 accepted): `/start-ticket` loop runs `stage-start` → fresh `workflow-step` sub-agent on `dispatch_path` → Report gate (pause on non-`none` QUESTIONS/ASSUMPTIONS/BLOCKERS or malformed report; on `answer`, draft recommendations and get operator confirmation before the `Operator answered:` re-dispatch) → `stage-finish` (complete + confirm + gate decisions). `/start-epic` keeps `ai_wrap.py epic-next --json` → explicit prepare → sub-agent on `prompt_path` → Report gate → explicit complete → confirm from `status.json`. Fix-round counts come from `status.json` history (cap 2, then ask operator).

Resume policy (`/start-ticket`, restated in `/autopilot-ticket`; D6 of epic-002, no ADR; revert rule in `docs/agent-flow-cost.md`): on a fix-round prepare the orchestrator resumes the producing agent via SendMessage using the stage path + "file changed, re-read" (fresh agent as fallback); a follow-up reviewer resumes only when `reviewer_idle_s` is below `resume.reviewer_idle_seconds` (default 270, from `project_config.json`); QA is always fresh. Agent ids are kept only in orchestrator session memory. `reviewer_idle_s` is computed by `driver.reviewer_idle_s` on a follow-up review prepare, else null; `route`/`ai_wrap.py` stay read-only. `/start-epic` has no resume.

## Entry Points

- CLI: `python .ai/bin/ai_run.py <subcommand> ...` (see `KNOWN_SUBCOMMANDS`, `build_parser` in `ai_runner/cli.py`;
  `main` in `ai_run.py`).
- Positional shortcut: `python .ai/bin/ai_run.py <TICKET> [inline_req]` (auto-inits or advances).
- `stage-start <TICKET>` / `stage-finish <TICKET>` — one JSON line each: start = route + prepare + alias check + `dispatch_path`; finish = complete (+ chained `dispatch: false` completes) + `confirmed` + decision/issues + next step.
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

- `status: current` (ADR-007, reviewer independence): `dev_complete`/`dev_fix_complete` require `## Verification Evidence` in the implementation report. `dev_qa_stages._neutral_inputs` + `context.section_body` give review/QA prompts a neutral input set and inline only the Verification Evidence and Architecture Impact slices (legacy report without the section is listed whole). Reviewer/qa role files carry an input-independence rule; architect/architect_reviewer/developer carry the Context Pack contract (`## Context Pack` in `.ai/templates/design_note.md`). Prompt-level only, not runner-enforced; Context Pack has no runner check.

- `status: current` (EPIC-002-US-008, round-one completeness): `architect_reviewer`/`reviewer`/`qa` role files carry a `ROUND-ONE COMPLETENESS` block; findings a first pass should have caught are tagged `[missed in round 1]` (measurement-only: never suppresses or lowers severity, placed first when stacked) and this overrides the runner's narrower follow-up-review wording. `epic_planner`/`epic_breakdown_reviewer` carry four ticket specification criteria (`TICKET SPECIFICATION CRITERIA`/`CHECK`). Prompt-level only, no runner check.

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
- `status: current` (ADR-006, distill skip): `qa_complete` uses `distill_stages.architecture_impact_is_none` on the implementation report's `## Architecture Impact`; strictly `none` writes `status.json` `distill_skipped` `{"reason": ...}` and `routing.next_action` Rule 0b returns `done` (after vault-disabled Rule 0); otherwise it clears the field. Absent/mixed/malformed/missing impact runs distill. Wrapper commands treat a skipped distill as done.
- `status: current` (ADR-006, scripted test run): `review_prepare` calls `test_run.run_review_tests` (optional `domains.<d>.test_command` / `test_timeout_seconds`, fixed total budget, commands de-duplicated across the ticket's domains) and writes `review/test_results.md` + `review/test_output.log`; evidence only, never fails the stage or changes routing. `qa_prepare` references the artifact without re-running and warns on a stale `head`.
- `status: current` (ADR-005, stage driver): `ai_runner/driver.py` sits after `routing`/`steps`, before `cli`, imports nothing from `autoflow`/`cli`. `stage-finish` confirms from a fresh `status.json` read after the last complete and refuses when the complete is not the routed step; orchestrator acts on `confirmed`, not exit code, and the Report gate runs before every `stage-finish`. `/start-ticket` and `/autopilot-ticket` use it; `/start-epic` unchanged. `ai_wrap.py` stays read-only.
