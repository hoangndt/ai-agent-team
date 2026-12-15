# AI Agent Team Template

A file-driven AI dev workflow. Specialised agents (Architect, Architect Reviewer, Developer, Reviewer, QA, Distiller, and Epic Analyst / Designer / Reviewer / Planner) each read a generated prompt and write their output files straight into your repo. A small Python runner (`.ai/bin/ai_run.py`) builds the prompts, verifies the outputs and tracks state in `status.json`.

**The easiest way to run the team is from Claude Code with the slash commands** (`/create-ticket`, `/start-ticket`, `/create-epic`, `/start-epic`, ...). One Claude session orchestrates; every stage runs in a fresh sub-agent. The runner CLI and WezTerm automation (see [Advanced](#7-advanced-runner-cli-and-wezterm)) remain available.

This repo is the **source template**. You clone it once, then **install** it into each project you want to work on.

```
this repo (template) --install.py--> your-project/.ai/      engine, agents, vault skeleton, step_models.json
                                     ~/.claude/commands,agents   slash commands (global, optional)
```

---

## 1. Prerequisites

| Tool | Why | Check |
|---|---|---|
| Python 3.9+ | runs `install.py` and the runner (stdlib only, nothing to pip install) | `python3 --version` |
| Git | clone the template, review results | `git --version` |
| [Claude Code](https://docs.claude.com/en/docs/claude-code) | runs the slash commands and is the default engine; log in once by running `claude` | `claude --version` |
| [WezTerm](https://wezterm.org/install/macos.html) (optional) | only for the advanced `--auto` / `--auto-flow` modes; `wezterm` must be on `$PATH` | `wezterm --version` |
| Codex CLI (optional) | alternative engine for the advanced modes (`--engine codex`) | `codex --version` |

---

## 2. Quick start

### Step 1. Clone the template

```bash
git clone <this-repo-url> ~/agent-team-template
cd ~/agent-team-template
```

Keep this clone somewhere permanent. To upgrade later: `git pull`, then re-run the install commands from step 2.

### Step 2. Install into your project and into global Claude

Run from the **template repo root** (the installer refuses to run elsewhere).

```bash
# 1. preview, writes nothing
python3 install.py --target /path/to/my-project --global-claude --dry-run

# 2. real install: .ai/ into the project + slash commands/agents into ~/.claude
python3 install.py --target /path/to/my-project --global-claude
```

What this does:

- `--target` installs the engine into the project: `.ai/bin/`, `.ai/agents/`, `.ai/templates/` (managed, overwritten on every install) plus project-owned starter files (`.ai/project_config.json`, `.ai/step_models.json`, `.ai/CLAUDE.md`, vault skeleton) that are created only if missing.
- `--global-claude` writes the 12 slash-command / sub-agent files to `~/.claude/commands` and `~/.claude/agents` once, instead of into every project's `.claude/`. It asks for confirmation separately because it writes outside the project (add `--yes` to skip all prompts).
- The commands call `.ai/bin/ai_wrap.py` and `ai_run.py` by relative path, so **every project still needs its own `.ai/`**; the global install only shares the commands.

Prefer per-project commands? Drop `--global-claude`: the same 12 files go into `my-project/.claude/` instead. Project-level copies override global ones with the same name.

Installer options:

| Flag | Effect |
|---|---|
| `--target <path>` | project directory to install into (required unless `--sync-all`) |
| `--global-claude` | install the slash commands/agents into `~/.claude` instead of the project's `.claude/` |
| `--claude-home <path>` | with `--global-claude`: use this directory instead of `$CLAUDE_CONFIG_DIR` / `~/.claude` |
| `--dry-run` | print planned actions, write nothing |
| `--yes` | skip confirmation prompts |
| `--backup` | copy files about to be overwritten to `.ai_backup_<timestamp>/` (global files: inside the Claude dir) |
| `--with-skills <profile>` | also copy `examples/<profile>/skills/` into `.ai/skills/` (profiles: `mi-portal`, `pclab`, `shopify-jp`) |
| `--force-project-files` | also overwrite the project-owned files listed below |
| `--sync-all [--config <file>]` | install into every project in `projects.json` (see [Upgrading](#8-upgrading-and-syncing-many-projects)) |

What lands in your project:

| Path | Type | On re-install |
|---|---|---|
| `.ai/bin/` (includes the `ai_runner/` package), `.ai/agents/`, `.ai/templates/` | managed engine | overwritten |
| `.ai/project_config.json` | project-owned | kept if it exists |
| `.ai/step_models.json` | project-owned (model/effort per step, see [section 6](#6-choose-the-claude-model-per-step)) | kept if it exists |
| `.ai/CLAUDE.md` | project-owned operating guide | kept if it exists |
| `.ai/vault/architecture/{system-overview.md, modules/_domain.template.md, decisions/ADR-NNN-template.md}` | project-owned skeleton | kept if it exists |
| `.ai/skills/...` | only with `--with-skills` | existing files kept |
| `.claude/commands/{create,start}-{ticket,epic}.md`, `{ticket,epic}-status.md`, `autopilot-ticket.md`, `review-pr.md`, `.claude/agents/workflow-step*.md`, `.claude/agents/pr-reviewer.md` | managed (12 files); in `~/.claude` with `--global-claude` | overwritten; other files in `.claude/` are never touched |

Your project's root `CLAUDE.md` is handled later by `arch-init`.

### Step 3. Configure the project and initialise the vault (once per project)

All commands run from the **project root** (the runner uses relative `.ai/` paths).

```bash
cd /path/to/my-project
```

**3a. Review `.ai/project_config.json`.** The installer writes a minimal default; set `git.base_branch` and, if you know them, your domains. You can also let `arch-init` infer domains for you (next step).

| Field | Meaning |
|---|---|
| `project_name` | used in prompts |
| `default_domain` | domain used when a ticket is created without `--domain` |
| `git.base_branch` | branch diffed against in review (`develop`, etc.) |
| `engine.default` | `claude` (default) or `codex` (advanced modes only) |
| `autoflow.poll_interval_seconds` / `timeout_seconds` | how `--auto-flow` waits for an agent (defaults 15s / 1800s) |
| `vault.enabled` / `vault.path` | architecture vault on/off (default on, `.ai/vault`) |
| `domains.<name>.paths` | code paths of a domain, shown in prompt context |
| `domains.<name>.skills.<role>` | skill files injected into that role's prompt; roles: `architect`, `developer`, `reviewer`, `qa` |
| `domains.<name>.test_command` (optional) | shell command `review-prepare` runs from the repo root; result goes to `review/test_results.md` (+ `review/test_output.log`) for the reviewer and QA. Absent = `skipped` |
| `domains.<name>.test_timeout_seconds` (optional) | per-command timeout, default 300 |

Test evidence is advisory: a failing, timed-out or skipped run never blocks `review-prepare` or changes routing. One `review-prepare` runs each listed domain's distinct command once under a fixed total budget of 540 seconds (not configurable); commands cut by the budget are recorded `timeout`, later ones `skipped`. `test_command` runs through the shell with your user's privileges, so treat `project_config.json` like any repo script and do not put untrusted commands in it.

Optional skills (coding conventions, test rules) are markdown files injected verbatim into role prompts: install a starter set with `--with-skills <profile>`, or write `.ai/skills/<domain>/<skill>/SKILL.md` and list it under `domains.<domain>.skills.<role>`. See `examples/*/project_config.json` for full examples.

**Recurring findings checklist (optional, hand-curated).** A short skill that lists the defect categories your reviewers keep raising, so the architect and developer settle them before review and fewer fix rounds are needed. Write it at `.ai/skills/<domain>/recurring_findings/SKILL.md` and list it under `domains.<domain>.skills.architect` (the architect reviewer receives it through the architect list) and optionally `skills.developer`. Build it by hand from your own past reviews (`.ai/runs/*/architect/architect_review*.json`, `.ai/runs/*/fix/previous_*_report.json`, final `review/review_report.json`): keep categories only, cite at least one past run and finding per category, keep the file short. The runner never mines or refreshes it, and this repo's own checklist is not installed into your project. Reviewers and QA prefix a finding on text unchanged since round one with `[missed in round 1]` (nothing is suppressed, severity is unchanged); count them with `grep -rl "missed in round 1" .ai/runs/*/review .ai/runs/*/architect`.

**3b. Seed the architecture vault with `arch-init` (do this when the project has existing code and the vault is still the empty skeleton).** The vault (`.ai/vault/architecture/`) is living architecture documentation injected into architect, developer and epic prompts so agents know your system. Skip this for a brand-new empty project; the distill stage fills the vault as tickets land. Don't set `vault.enabled: false` if you want it.

```bash
python3 .ai/bin/ai_run.py arch-init-prepare      # writes the prompt, prints its path
```

Then, in Claude Code opened in the project root, ask it to run the prompt:

```
Read and execute .ai/runs/_arch-init/arch_init/arch_init_prompt.md
```

When Claude finishes:

```bash
python3 .ai/bin/ai_run.py arch-init-complete     # verifies the outputs
```

The agent works in two phases: (1) if `project_config.json` has no `domains`, it infers domains and paths and wires existing skill files; (2) it sweeps the code, fills `system-overview.md` and `modules/<domain>.md`, migrates architecture prose out of `CLAUDE.md`, and adds `@.ai/vault/architecture/system-overview.md` to your root `CLAUDE.md`. Review with `git diff`, fix anything wrong, and commit it yourself. The `system-overview.md` headings (Components, Data Flows, Invariants / Constraints, ADR Index) must keep their names and order; tooling reads them.

Later, when code changes outside the workflow, check for drift: `arch-refresh-prepare` (agent writes a drift report, never edits the overview), run it the same way, then `arch-refresh-complete`.

### Step 4. Run the team with Claude slash commands

Open Claude Code in the project root.

```
/create-ticket "fix-login-bug: users cannot log in with SSO"   # creates the run, asks for the ID
/start-ticket fix-login-bug                                    # runs the whole pipeline
```

That is the whole loop for a ticket. Full command list in [section 3](#3-slash-command-reference); epics in [section 4](#4-epics).

---

## 3. Slash command reference

Slash commands orchestrate from **one** Claude Code session. Each stage (Architect, Architect Review, Developer, Reviewer, QA, Distill) runs in a **fresh sub-agent** that reads the generated prompt file, so roles stay independent. Handoff between stages is files under `.ai/runs/<TICKET>/`; `ai_run.py` owns all state.

| Command | What it does |
|---|---|
| `/create-ticket <source> [--domain d] [--domains a,b]` | `source` = local epic ticket name (`.ai/epics/*/breakdown/tickets/`), Shortcut id/URL, Jira key/URL, or inline text. Runs `ai_run.py init`; never overwrites an existing run. For an epic ticket the run id is the ticket file name (no epic prefix). Domain(s) come from the flags, else from an explicit `## Domains` / `Domain:` declaration in the input, else `default_domain` |
| `/start-ticket <TICKET> [--until <stage>]` | drives the whole pipeline, resumable. `--until`: `architect`, `architect-review`, `dev`, `review`, `qa`, `distill` |
| `/autopilot-ticket <source> [--domain d] [--domains a,b]` | unattended create + drive + verify + commit + push (or squash-merge when no `origin`) of one ticket; see [Autopilot](#autopilot-unattended-ticket) |
| `/ticket-status <TICKET>` | read-only state and next step |
| `/review-pr <PR link \| PR number \| branch>` | standalone, stateless review (no run folder): detects a Jira/Shortcut ticket (title, branch, body) and fetches it read-only via MCP when available (else code-only), runs a high-level approach review on every PR (open design questions are listed in the report, never asked), then one `pr-reviewer` under 150 changed lines, else 2 read-only specialists in parallel (risk, tests/scope), 3 agents max; merged report with one decision, an `AC coverage` section when a ticket was fetched and, when the repo has `.ai/`, an architecture conformance section (recommend-only). the command only prints the review and never asks anything; ask in the session (for example "post it") to post it as one human-worded PR comment. asking in the same session to re-review the same PR or branch resumes the earlier agents (SendMessage, ids kept in session memory only) with a fresh-agent fallback, and adds a `Resolved since last review` block |
| `/create-epic <source> [--domains a,b]` | inline text / Shortcut / Jira, then `epic-init` |
| `/start-epic <EPIC> [--until <stage>]` | analysis, design, review (with fix loop), ADR distill, breakdown; then asks before `epic-generate-tickets` and lists `/start-ticket` commands (starts none) |
| `/epic-status <EPIC>` | read-only |

```
/create-ticket EPIC-001-US-001-add-schema        # local epic ticket
/create-ticket sc-12345                          # Shortcut story (needs a Shortcut MCP server)
/create-ticket PROJ-42 --domain backend          # Jira issue (needs an Atlassian MCP server)
/create-ticket EPIC-001-US-002-sync --domains backend,frontend   # multi-domain (first = primary)
/create-ticket "fix-login-bug: users cannot log in with SSO"   # inline text
/start-ticket EPIC-001-US-001-add-schema
```

Shortcut/Jira MCP tools are discovered at runtime; if missing or failing, the command stops with an explicit error and creates nothing.

**When the orchestrator pauses.** On any non-empty QUESTIONS, ASSUMPTIONS or BLOCKERS from a sub-agent (relayed to you verbatim; if you choose to answer, the orchestrator first offers a recommended answer for each item, which you can use, edit or replace with your own, and only your confirmed text is sent when the same stage is re-dispatched; for assumptions only you may accept and continue), on a malformed or missing report, before a third fix round on a gate (extra round or abort), and on runner errors. Each dispatch uses the step's `model` and `effort` from `.ai/step_models.json` and echoes `[step] model=... effort=...`.

**Resuming agents across fix cycles.** `/start-ticket` and `/autopilot-ticket` resume (SendMessage, stage-path message, never the `current_prompt.md` alias) the developer agent on `dev-fix-prepare` and the architect agent on `architect-fix-prepare`; if SendMessage is unavailable, errors, or the agent id is unknown (new session after a crash) a fresh agent runs instead. A follow-up `architect-review-prepare` / `review-prepare` resumes the previous reviewer only when `reviewer_idle_s` (reported by `stage-start` / `ai_wrap.py next --json`, seconds since that gate's last review completed, `null` otherwise) is below `resume.reviewer_idle_seconds`; a resumed code reviewer still gets no implementation report or design note. QA is always fresh. Optional `.ai/project_config.json` key `resume.reviewer_idle_seconds` (default 270, below the 5-minute prompt-cache lifetime; absent, non-numeric, boolean or negative means 270; raise it only if your account uses the 1-hour cache):

```json
{ "resume": { "reviewer_idle_seconds": 270 } }
```

Revert rule: if the resumed fix agent's first-turn `cache_creation` exceeds the fresh dev-fix baseline on two tickets, switch the rule back to fresh agents by editing the Resume policy section of `.claude/commands/start-ticket.md` and record the decision in `docs/agent-flow-cost.md`.

**What each ticket stage produces** (under `.ai/runs/<TICKET>/`, git-ignored):

| Stage | Output |
|---|---|
| Architect | `architect/task_spec.md`, `design_note.md`, `acceptance_criteria.md`, `assumptions.md` |
| Architect Review | `architect/architect_review.json` (`approve` / `request_changes` / `block`; rejection loops through architect fix) |
| Developer | code in the repo + `dev/implementation_report.md` (must contain `## Verification Evidence` with neutral facts only and `## Architecture Impact`; `dev-complete` fails without them) |
| Reviewer | `review/review_report.json` (`approve` / `request_changes` / `block`); sees a neutral input set only (see below) |
| QA | `qa/qa_report.json` (`pass` / `fail`) |
| Distill | refreshes the vault `system-overview.md` + `modules/<domain>.md`; skipped when the Developer's `## Architecture Impact` is `none` |

The ticket is done when review is `approve`, QA is `pass`, and distill completes or is skipped (`qa-complete` records `distill_skipped` in `status.json` when `## Architecture Impact` is `none`). If review requests changes or QA fails, the pipeline enters a fix loop: the Developer fixes, **appends** a `## Fix Round N` section to `implementation_report.md` and updates `## Verification Evidence` in place, then review and QA run again (cap of two rounds per gate before it asks you).

**Reviewer independence.** Review and QA prompts list the same neutral inputs: the architect's task spec, acceptance criteria and assumptions, the ticket `input.md`, `review/test_results.md`, and the git diff against the base branch. The runner inlines only the `## Verification Evidence` and `## Architecture Impact` slices of the implementation report and does not list the report, the design note, the architect review or the dev/architect prompts, so the reviewer judges the diff against the criteria and not the developer's reasoning. A report without `## Verification Evidence` (written before this rule) falls back to listing the whole report with a warning. The rule is prompt-level; the runner does not stop an agent from opening other files.

**Commits.** The runner and the interactive orchestrators never run `git add/commit/push` (only `/autopilot-ticket` Finalize does). The Developer prompt itself tells the Developer agent to commit code (never `.ai/` files) to a ticket branch; review everything with `git diff` / `git log` before merging.

**Permissions.** Sub-agents inherit the session's permission mode and the wrapper never escalates to bypass. Until you have confirmed how permission prompts inside a sub-agent behave in your setup, add an allow-list, e.g. in `.claude/settings.local.json`:

```json
{ "permissions": { "allow": [
  "Bash(python .ai/bin/ai_run.py *)", "Bash(python3 .ai/bin/ai_run.py *)",
  "Bash(python .ai/bin/ai_wrap.py *)", "Bash(python3 .ai/bin/ai_wrap.py *)",
  "Bash(git status *)", "Bash(git diff *)", "Bash(git log *)", "Edit", "Write"
] } }
```

Add `git add`/`git commit` rules only if you accept the Developer's commits. A sub-agent stalled on a permission prompt shows up as a failed step.

Known unknowns (verify once in your environment): whether per-call `effort` is honored (if the tool rejects it, the commands fall back to the `workflow-step-medium` / `workflow-step-high` agents), whether permission prompts inside a sub-agent surface to you or are auto-denied, and whether `SendMessage` can continue a finished sub-agent (otherwise a fresh agent runs on the same prompt file, still correct). With the `rtk` hook installed, `ai_wrap.py ... --json` output is retried via `rtk proxy` if it comes back non-JSON.

### Autopilot (unattended ticket)

`/autopilot-ticket <source> [--domain d] [--domains a,b]` takes one ticket from nothing to merged without you in the loop. It loads `/create-ticket` and `/start-ticket` and follows them, overriding only their operator questions.

- **Caffeinate.** It starts `caffeinate -dimsu -t 28800` as a background task (8 h cap, macOS only; elsewhere it warns and continues) and releases it when the run ends.
- **Delegated authority.** At a Report gate pause it auto-resolves an item only if it has a concrete recommendation derived from the ticket/report/repo, is reversible and local, does not drop an acceptance criterion or decide product/business questions, and is not a verification request. Everything else is escalated to you with a recommendation. Each delegated decision is printed and appended to an audit file at `${TMPDIR:-/tmp}/autopilot-<runid>.md`, which feeds the commit body and the final summary. This waiver of "only the operator can waive an item" applies to `/autopilot-ticket` only; `/start-ticket` and `/start-epic` are unchanged.
- **Pings.** It asks you only for: an invalid id, an unresolved source or missing Shortcut/Jira MCP, commands that cannot be loaded, escalated gate items, a step that failed again after one retry, a distill `[BLOCK]`, a fix-round cap hit again after one extra round, a repeated blocker for a deferred verification, and Finalize git problems.
- **Verification.** When a sub-agent asks you to verify something, it tries Playwright/browser MCP, `curl` and test commands against `localhost` or hosts the ticket/docs name as dev/stage. If it cannot, the item is deferred: the sub-agent is told it is UNVERIFIED, and the summary and commit body list it with manual steps and a suggestion of how to automate it.
- **Finalize.** After review approve, QA pass and distill done or skipped: `git add -A` (minus `.ai/runs/`), a staged-path guard (`.env`, keys, credentials and similar block the commit and ping you), a `feat(<TICKET>): ...` commit, then, if the repo has an `origin` remote, a plain `git push origin <branch>` (adds `-u` when no upstream; a rejected push pings you). With no `origin`, on a feature branch it `git merge --squash`es into `git.base_branch` and ends on the base branch; the feature branch is kept. It never force-pushes, skips hooks, hard-resets or deletes branches. A failure after checkout of the base branch is restored with `git reset --merge` and `git checkout <branch>`, then you are pinged. Re-running the command after a ping resumes safely.
- **Permissions.** A command cannot escalate permissions and the wrapper never ships a permission-bypass mode. The command's `allowed-tools` frontmatter only pre-approves tools for that turn and does not restrict others. For a truly unattended run, start Claude Code in a permission mode you choose that does not prompt for the tools the run needs (see the allow-list above); a sub-agent stalled on a prompt counts as a failed step, retried once and then pinged.


---

## 4. Epics

An **epic** is a larger feature. The epic pipeline is **planning only** (no code): it analyses, designs and reviews the feature, then breaks it into feature-slice ticket files that seed the ticket workflow. Analysis, design and breakdown each pass a review gate with its own fix loop.

```
epic-init -> Analyst -> Analysis Reviewer (fix loop) -> Designer -> Design Reviewer (fix loop)
          -> ADR distill -> Planner -> Breakdown Reviewer (fix loop) -> epic-generate-tickets
```

```
/create-epic "Multi-tenant billing support" --domains backend,frontend
/start-epic EPIC-001
```

`/start-epic` stops after the approved breakdown review and asks before generating tickets (`epic-generate-tickets` refuses while a breakdown review exists and is not approved). Then work each story like any ticket, in story-map order (later stories may depend on earlier ones):

```
/start-ticket EPIC-001-US-001-<slug>
```

Epic outputs under `.ai/epics/<EPIC>/`:

| Stage | Output |
|---|---|
| Analysis | `analysis/epic_analysis.md` |
| Analysis review | `review/epic_analysis_review.json` (`approve` / `request_changes` / `block`) |
| Analysis fix (on rejection) | corrected `epic_analysis.md`; previous review archived in `fix/` |
| Design | `design/epic_design.md` |
| Design review | `review/epic_review.json` |
| Design fix (on rejection) | corrected `epic_design.md`; previous review archived in `fix/` |
| ADR distill (after approve) | architecture decisions in `.ai/vault/architecture/decisions/` |
| Breakdown | `breakdown/epic_story_map.md`, `breakdown/epic_story_status.md` + `breakdown/tickets/EPIC-NNN-US-NNN-<slug>.md` |
| Breakdown review | `review/epic_breakdown_review.json` |
| Breakdown fix (on rejection) | corrected story map, tracker and tickets; previous review archived in `fix/` |

`--domains` is a comma-separated list; it defaults to all domains in the config.

**Tickets are feature slices.** A ticket is one independently verifiable feature/outcome, delivered across every domain it needs (never split by domain, layer or file). Each ticket lists its `## Domains` (primary first), a `## Domain Checklist` with a `### <domain>` subsection per domain (required when there is more than one), and a `## Verification` section a manager can run on dev/stage. Sizing is qualitative; there are no day estimates or ticket-count targets. `epic-breakdown-complete` checks the ticket shape and that every ticket file has exactly one row in `epic_story_status.md` (and vice versa).

`epic-generate-tickets` seeds each run with `domain` = the primary domain and, for multi-domain tickets, `domains` = the full list, so ticket prompts carry the paths, skills and vault modules of every listed domain. Developer, Reviewer and QA check the checklist and verification items (the Developer records evidence under `## Verification Evidence`). Distill still refreshes only the primary domain's module doc for a multi-domain ticket. Ticket runs that were already seeded are never overwritten; a changed ticket file is reported as `[STALE]`.

---

## 5. Slash commands vs WezTerm automation

| | slash commands | `--auto-flow` (advanced) |
|---|---|---|
| Sessions | one Claude Code session, fresh sub-agent per stage | one WezTerm pane + `claude` per step |
| Questions / blockers | asked in your session | you watch each pane |
| Ticket source | local epic ticket / Shortcut / Jira / text | `input.md` by hand |
| Unattended | no (gates need you) | yes |
| Needs WezTerm | no | yes |

Both use the same runner, state files and `.ai/step_models.json`; you can switch between them at any time.

---

## 6. Choose the Claude model per step

Each `*-prepare` step has its own model and effort, defined in **`.ai/step_models.json`** (project-owned; created by `install.py` from `.ai/templates/step_models.template.json`). The values are used by:

- the slash commands (passed to each sub-agent dispatch), and
- the WezTerm auto modes, which launch `claude --dangerously-skip-permissions --model <model> --effort <effort>`.

Defaults (Opus is used for epic analysis and design; Sonnet elsewhere, effort tuned per step):

```json
{
  "default": { "model": "sonnet", "effort": "high" },
  "steps": {
    "architect-prepare":        { "model": "sonnet", "effort": "high" },
    "architect-fix-prepare":    { "model": "sonnet", "effort": "medium" },
    "epic-analysis-prepare":    { "model": "opus",   "effort": "high" },
    "epic-design-prepare":      { "model": "opus",   "effort": "high" },
    "epic-design-fix-prepare":  { "model": "sonnet", "effort": "high" },
    "architect-review-prepare": { "model": "sonnet", "effort": "high" },
    "dev-prepare":              { "model": "sonnet", "effort": "high" },
    "review-prepare":           { "model": "sonnet", "effort": "high" },
    "dev-fix-prepare":          { "model": "sonnet", "effort": "medium" },
    "qa-prepare":               { "model": "sonnet", "effort": "medium" },
    "distill-prepare":          { "model": "sonnet", "effort": "medium" },
    "epic-review-prepare":      { "model": "sonnet", "effort": "medium" },
    "epic-breakdown-prepare":   { "model": "sonnet", "effort": "high" },
    "adr-distill-prepare":      { "model": "sonnet", "effort": "medium" },
    "epic-analysis-review-prepare":  { "model": "sonnet", "effort": "medium" },
    "epic-analysis-fix-prepare":     { "model": "sonnet", "effort": "high" },
    "epic-breakdown-review-prepare": { "model": "sonnet", "effort": "medium" },
    "epic-breakdown-fix-prepare":    { "model": "sonnet", "effort": "high" }
  }
}
```

`default` applies to any step not listed under `steps`.

### To change it

1. Edit `.ai/step_models.json` in the project, e.g. run the developer on Opus:
   ```json
   "dev-prepare": { "model": "opus", "effort": "high" }
   ```
2. Save. The file is read every time a step starts; nothing to rebuild or restart.
3. The next run echoes the choice, e.g. `[AUTO] Step 'dev-prepare' -> model=opus, effort=high` (WezTerm modes) or `[dev-prepare] model=opus effort=high` (slash commands).

`model` accepts aliases (`sonnet`, `opus`, `haiku`) or full model IDs; `effort` accepts the levels your Claude Code version supports (`low`, `medium`, `high`, ...; check `claude --help`). The runner only checks that both are non-empty strings; a bad value fails when Claude launches. The slash commands hand `model` to the Agent tool, which accepts aliases; use aliases there rather than full model IDs.

### Gotchas

- **Re-install keeps your edits.** `install.py` creates the file only when it is missing; `--force-project-files` resets it to the shipped template (use `--backup` to keep a copy). To change the shipped defaults for all projects, edit `.ai/templates/step_models.template.json` and `.ai/step_models.json` in this template repo (keep them identical) and re-run install on new projects.
- **Validation is strict.** A malformed file, a missing `default`, an empty `model`/`effort`, or a `steps` key that is not a real `*-prepare` step name stops the run with `[ERROR] .ai/step_models.json: ...` (checked before a step starts, so run state is not half-advanced).
- **Missing file** is not fatal: the runner prints one `[WARN]` and uses `sonnet` / `high` for every step. Re-run `install.py` to restore the file.
- **Manual flow** (pasting a prompt into your own Claude session) uses whatever model that session runs; switch with `/model`.
- **Claude engine only.** `--engine codex` passes no model/effort flags and never reads the file.
- Only `*-prepare` steps spawn an agent, so only those keys matter.

---

## 7. Advanced: runner CLI and WezTerm

Everything the slash commands do goes through `python3 .ai/bin/ai_run.py`, which you can also use directly, run from the project root. Every stage is **prepare, act, complete**: `*-prepare` writes a prompt file, an agent writes the outputs, `*-complete` verifies they are non-empty and advances `status.json`.

The auto modes launch the engine with permission checks disabled (`claude --dangerously-skip-permissions`, `codex --dangerously-bypass-approvals-and-sandbox`) and need WezTerm. Only use them in repos you trust, ideally on a branch.

### Tickets

```bash
# create the ticket and run the first step
python3 .ai/bin/ai_run.py ticket TICKET-1 "Add CSV export to the orders page" --domain backend

python3 .ai/bin/ai_run.py ticket TICKET-1 --next        # advance one step
python3 .ai/bin/ai_run.py ticket TICKET-1 --auto        # each step opens a WezTerm tab with the prompt pre-loaded (you press Enter)
python3 .ai/bin/ai_run.py ticket TICKET-1 --auto-flow   # hands-off: spawn Claude, wait, advance until done
```

Extra flags: `--engine codex`, `--no-prompt` (skip confirmations), `--domain <name>`. Shortest form: `python3 .ai/bin/ai_run.py TICKET-1 "requirement"`.

Step by step:

```bash
python3 .ai/bin/ai_run.py init TICKET-1 "requirement text" --domain backend
python3 .ai/bin/ai_run.py next TICKET-1             # show the next step
python3 .ai/bin/ai_run.py next TICKET-1 --run       # run the next prepare/complete step
python3 .ai/bin/ai_run.py next TICKET-1 --run-auto  # same, and open a WezTerm pane
python3 .ai/bin/ai_run.py status TICKET-1           # status.json
```

A `prepare` step run without an auto mode prints a prompt file path. Open Claude in the project root, ask it to read and execute that file, then run `next` again (it runs the matching `*-complete`). Individual stages: `architect-prepare|complete`, `architect-review-prepare|complete`, `architect-fix-prepare|complete`, `dev-prepare|complete`, `dev-fix-prepare|complete`, `review-prepare|complete`, `qa-prepare|complete`, `distill-prepare|complete`.

### Epics

```bash
python3 .ai/bin/ai_run.py epic EPIC-001 "Multi-tenant billing support" --domains backend,frontend
python3 .ai/bin/ai_run.py epic EPIC-001 --next          # one step
python3 .ai/bin/ai_run.py epic EPIC-001 --auto          # WezTerm pane per step
python3 .ai/bin/ai_run.py epic EPIC-001 --auto-flow     # whole epic hands-off

python3 .ai/bin/ai_run.py epic-generate-tickets EPIC-001             # seed input.md per story
python3 .ai/bin/ai_run.py epic-generate-tickets EPIC-001 --init-dirs # also create full run dirs
python3 .ai/bin/ai_run.py ticket EPIC-001-US-001-<slug> --auto-flow
```

Manual equivalents: `epic-init`, `epic-next <EPIC> [--run|--run-auto]`, `epic-status <EPIC>`, and per-stage `epic-analysis-*`, `epic-analysis-review-*`, `epic-analysis-fix-*`, `epic-design-*`, `epic-review-*` (design review), `epic-design-fix-*`, `adr-distill-*`, `epic-breakdown-*`, `epic-breakdown-review-*`, `epic-breakdown-fix-*` (each `-prepare` / `-complete`).

### Read-only helper

`python3 .ai/bin/ai_wrap.py next <TICKET> --json`, `epic-next <EPIC> --json` and `validate-id <ID>` print routing data (step, prompt path, model, effort, fix round) without changing any state. The slash commands are built on it.

### Stage driver (`stage-start` / `stage-finish`)

`python3 .ai/bin/ai_run.py stage-start <TICKET> --json [--max-fix-round N]` computes the route (the same fields as `ai_wrap.py next --json`), runs the routed `*-prepare` step and prints one JSON line with `ran`, `prompt_path`, `dispatch_path` (the per-ticket `current_prompt.md` alias when it is byte-identical to the stage prompt, else the stage path) and `dispatch`. With `--max-fix-round N` a fix step already at round `N` is not run and returns `held: "fix_round_cap"`. A complete or done route runs nothing. `python3 .ai/bin/ai_run.py stage-finish <TICKET> <complete-step> --json` refuses (non-zero, no change) unless the step is the one currently routed, runs it, confirms it from a fresh `status.json` read and prints `confirmed`, `completed`, the checked `current_stage` / `last_history`, the review/QA `gates`, `distill`, `distill_skipped` and `next`; exit code mirrors `confirmed`. `/start-ticket` and `/autopilot-ticket` make these two calls around each agent dispatch; the existing per-step commands and `next --run` are unchanged.

---

## 8. Upgrading and syncing many projects

After `git pull` in the template repo, re-run install to refresh the managed engine, the Claude commands and `ai_runner/`. Project-owned files (config, `step_models.json`, vault content) are preserved.

```bash
python3 install.py --target /path/to/my-project --global-claude
```

To push updates to many projects, copy `example.projects.json` to `projects.json` (git-ignored) and list absolute paths (or paths relative to the template repo):

```json
{ "projects": ["/path/to/project-a", "../project-b"] }
```

```bash
python3 install.py --sync-all --global-claude   # uses ./projects.json; asks once for the global write
python3 install.py --sync-all --config other.json --backup
```

`--sync-all` skips the per-project confirmations (the `--global-claude` write still asks unless `--yes`).

---

## 9. Troubleshooting

| Symptom | Fix |
|---|---|
| `Source files not found. Run this script from the ai-agent-team repo root.` | run `install.py` from the template repo root |
| `Skills profile '<x>' not found` | pick a name under `examples/` |
| `/start-ticket` etc. not found in Claude Code | install with `--global-claude` or into the project; restart Claude Code; check the 9 files exist |
| `Ticket not found. Create it with /create-ticket.` | run `/create-ticket` first (or `ai_run.py init`) |
| `Vault missing or disabled` on `arch-init-prepare` | re-run install; make sure `.ai/vault/` exists and `vault.enabled` is not `false` |
| `[ERROR] .ai/step_models.json: ...` | fix the named key, or restore with `install.py --force-project-files --backup` |
| `[WARN] .ai/step_models.json not found` | re-run `install.py` for the project |
| `[WARN] wezterm spawn failed` | WezTerm is not on `$PATH` or not running; use the slash commands or the manual flow |
| `[ERROR] Unknown engine` | `engine.default` / `--engine` must be `claude` or `codex` |
| `*-complete` fails with an empty file | the agent did not write the required file; re-run the stage, then `*-complete` |
| Auto-flow times out | raise `autoflow.timeout_seconds` in `project_config.json` |
| Stuck or wrong stage | `/ticket-status <TICKET>` or `python3 .ai/bin/ai_run.py status <TICKET>`; state lives in `.ai/runs/<TICKET>/status.json` |
| Command cannot find `.ai/` | run from the project root, not a subfolder |

---

## 10. Quick command reference

```text
# install (template repo root)
python3 install.py --target <path> [--global-claude] [--with-skills P] [--dry-run] [--backup] [--yes] [--force-project-files]
python3 install.py --sync-all [--global-claude] [--config projects.json]

# project setup (project root)
python3 .ai/bin/ai_run.py arch-init-prepare | arch-init-complete
python3 .ai/bin/ai_run.py arch-refresh-prepare | arch-refresh-complete

# Claude slash commands (inside Claude Code)
/create-ticket <source> [--domain d] [--domains a,b]    /start-ticket <TICKET> [--until stage]    /ticket-status <TICKET>
/autopilot-ticket <source> [--domain d] [--domains a,b]   /review-pr <PR link|number|branch>
/create-epic <source> [--domains a,b]   /start-epic <EPIC> [--until stage]        /epic-status <EPIC>

# runner CLI (advanced)
python3 .ai/bin/ai_run.py ticket <ID> "<req>" [--domain D] [--next|--auto|--auto-flow] [--engine E]
python3 .ai/bin/ai_run.py next <ID> [--run|--run-auto]       status <ID>
python3 .ai/bin/ai_run.py epic <ID> "<req>" [--domains a,b] [--next|--auto|--auto-flow] [--engine E]
python3 .ai/bin/ai_run.py epic-next <ID> [--run|--run-auto]  epic-status <ID>
python3 .ai/bin/ai_run.py epic-generate-tickets <ID> [--init-dirs]
```

See `.ai/CLAUDE.md` (installed into your project) for the operating guide the agents follow, and `.ai/agents/*.md` for each role's instructions.
