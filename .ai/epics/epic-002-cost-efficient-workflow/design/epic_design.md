# Epic Design: epic-002-cost-efficient-workflow

Lower the per-ticket USD cost of the ticket workflow without lowering quality. Source requirements: `analysis/epic_analysis.md` (R1.x-R6.x, RX.x, operator decisions OQ-1 to OQ-13). Single domain: `workflow`.

## 0. Minimum Viable Architecture

### Primary business outcome

A comparable ticket run after the changes costs measurably less in `cost_report.py` than the recorded baselines (reported as a % change, OQ-1), with every gate kept (architect review, code review, QA, distill when there is architecture impact) and no regression in the quality proxy (OQ-2).

The cost drivers the design attacks, in order of size: fresh-agent baseline loads (each about 0.075 USD cache write plus re-exploration), orchestrator turns (10-25% of cost), fix rounds (architect-fix 0.81 and dev-fix 0.50 per ticket in mi-portal), and LLM agents doing mechanical work (distill on tickets with no architecture delta, QA at the per-agent cost floor).

### Minimum required components

| # | Component | Kind | Why necessary now | Why existing capability is insufficient | What breaks if omitted | Deferrable? |
|---|---|---|---|---|---|---|
| C1 | Baseline record in `docs/agent-flow-cost.md` (mi-portal sample, fix rounds, quality proxy, counting procedures) | doc | RX.1/RX.4/R4.4: every later change is measured against it | The doc has youtube baselines and A2/map figures only; no fix-round or quality-proxy baseline | No before/after comparison; "without lowering quality" is uncheckable | No (must land first) |
| C2 | Distill skip rule (decided in `qa_complete`, read by `next_action`) | runner change | R1.2: distill is about 3-5% of cost and pure baseline on no-impact tickets | `distill_prepare` has only a vault-disabled no-op; no impact-based skip | Distill agent dispatched on every ticket | Could be deferred, but it is the cheapest saving in the epic |
| C3 | Scripted test run inside `review_prepare` | runner change + optional config key | R1.1/R1.6: tests are run in 1% of QA calls today; reviewer and QA need real results | No runner code runs tests; agents rarely do | Reviewer/QA keep judging without test evidence; the merged dispatch (C6) has no test input | No |
| C4 | Implementation-report split + reviewer-input rule + context pack + enforcing test | role files, template, runner prompt change, test | R3.1-R3.6 (confirmed by OQ-7); constrains C6 and C7 | Reviewer prompt today lists the whole `implementation_report.md` (developer reasoning); no context pack beyond the files-to-touch map | Reviewer independence undefined; merged and resumed reviewers have no input rule | No |
| C5 | Stage driver subcommands `stage-start` / `stage-finish` in the runner | runner change (new module) + wrapper command edit | R1.3 (OQ-4 option a): about 6-8 mechanical orchestrator calls per stage today | `ai_wrap.py` must stay read-only, so it cannot run prepare/complete; nothing merges the calls | Orchestrator stays at about 19% of cost with no reduction path short of the deferred headless driver | No |
| C6 | Merged review+QA dispatch, opt-in project flag (default off) | runner change, one routing rule | R2.1: QA sits at the per-agent floor (mostly baseline); OQ-5/OQ-6 keep both contracts | `review_prepare` and `qa_prepare` always produce two dispatches | One baseline load per ticket is kept | Build is conditional on the U4 threshold recorded in C1 (section 4.6) |
| C7 | Resume policy for fix cycles + reviewer idle-time field | wrapper rule + additive JSON field | R5.1-R5.4 (OQ-8) | Resume is "recommended" for dev-fix/architect-fix only; reviewers are always fresh; elapsed time since a reviewer's last turn is not exposed | Fresh baseline loads on every fix round and follow-up review | No |
| C8 | Recurring-findings checklist (domain skill), round-one completeness rule, breakdown review criteria | skill file, config, role files | R4.1-R4.3 (OQ-9) | Architect prompts carry no knowledge of recurring review findings | Architect-fix loops stay the dominant loop | No |
| C9 | Code-graph proposal document | doc | R6.1-R6.3 (OQ-11) | n/a | SC-9 not met | No (but independent of all others) |

No new persistent store, service, background process or prompt-assembly mechanism is introduced. Every component reuses an existing mechanism: section-slicing of `implementation_report.md` (already used by distill), domain skills (already injected verbatim), `project_config.json` optional keys, `status.json` fields, the `ai_runner` module layering, and the existing SendMessage resume rule.

### Existing capabilities reused

- `next_action` routing and `run_named_step` mapping (no new stage names, no new `*-prepare` steps, so `KNOWN_PREPARE_STEPS` and every `step_models.json` key stay valid).
- `_extract_architecture_impact` (distill) and `ensure_section_present` (dev-complete) for report slicing and checks.
- `build_role_prompt` with domain skills (`get_effective_role_skills`), including the existing `architect_reviewer -> architect` skills alias.
- `archive_quality_reports_for_fix` (moves review/QA reports before a fix round), which makes the new routing rule in C6 unambiguous.
- `ai_wrap.py` route builder (`route`, `fix_round`, `missing_outputs`) for the driver's JSON.
- The SendMessage stage-path resume dispatch already used for dev-fix, architect-fix and operator-answer re-dispatches.
- `cost_report.py` as-is for all measurement (no changes in this epic; see deferrals).

### Mandatory trust and correctness boundaries

- The runner owns `status.json`; the orchestrator never writes under `.ai/runs/` and never commits; `ai_wrap.py` stays read-only; `ai_run.py` stays a logic-free facade; `ai_runner` import order stays acyclic (RX.2).
- Every `*-complete` verifies its outputs and is confirmed from `status.json`, never from an exit code. C5 moves the confirm read into the runner process but keeps it a fresh read of `status.json` after the complete (section 4.4).
- The Report gate stays in the orchestrator for every sub-agent return, including resumed and merged agents. Scripted steps (test run, distill skip, chained complete) have no sub-agent return and therefore no gate; they never swallow one.
- QA stays a gate (OQ-6). `review_report.json` and `qa_report.json` keep their contracts and files (OQ-5).
- Review-rubric semantics are not loosened (R4.5). The round-one rule adds a marker; it never suppresses a finding.
- The reviewer does not receive the developer's reasoning or the architect's rejected options (OQ-7), and a test enforces the prompt side of that rule.
- A configured test command runs with the operator's shell privileges; it is project-owned config, the same trust level as the repository's own scripts.

### Capabilities explicitly deferred

- Headless driver replacing the Claude orchestrator session (OQ-4 option b).
- `cost_report.py` extensions (fix-round counter, resume-point cache figures, merged-stage label). Manual procedures documented in C1 cover the measurement; build the extension only if the manual procedure proves error-prone across two measurements.
- Dropping the vault overview from reviewer/QA prompts (rest of B5, U3). Noted: Claude agents already receive `system-overview.md` through the root `CLAUDE.md` import, so the prompt copy is a duplicate for the Claude engine but the only copy for Codex. Separate decision, not needed for the reviewer-input rule.
- Stage driver for epics (`/start-epic`); epic cost optimization is out of scope.
- Test-result caching across review rounds, flaky-test detection, per-test parsing.
- Any automatic refresh of the recurring-findings checklist.

### Critical assumptions requiring proof

| Assumption | Why material | Gate |
|---|---|---|
| Resuming the developer/architect across a fix round costs less than a fresh agent | A resumed agent past the cache TTL re-writes its whole context, which can exceed the fresh 24k-26k baseline plus re-exploration (analysis risk table) | Measure the first fix round after C7 with the manual resume-point procedure from C1. If the resumed fix agent costs more than the fresh dev-fix baseline (US-011: 0.35 USD) on two tickets, flip the rule back to fresh-agent (one-line wrapper change) |
| Reviewer resumption fires at all under the default cache TTL | A dev-fix round usually takes longer than the 5-minute cache tier, so a TTL-gated resume may never trigger | C7 ships the configurable idle threshold; the measurement after C7 records how often reviewer resume fired. Zero hits with the 5-minute tier is an accepted, recorded outcome, not a failure |
| A merged review+QA agent keeps QA finding quality | Quality proxy relies on missing_tests/risks counts, not pass/fail | C6 ships default off; enabling it as the template recommendation requires one A/B re-run ticket (section 4.6) |
| The test command finishes inside the orchestrator's Bash tool limit | `stage-start` runs `review_prepare` synchronously; the Bash tool caps a foreground call at 10 minutes | Default test timeout below that limit (section 4.2); the orchestrator calls `stage-start` with the maximum Bash timeout |
| The orchestrator saving from C5 is real | Orchestrator cost is turn count times growing context; fewer turns should cut it, but the size is unmeasured | Measure orchestrator calls and USD on the first comparable ticket after C5 (SC-5) |

## 1. Proposed Solution

Attack the four cost drivers with the fewest new parts, all inside the existing prepare/act/complete pipeline:

1. **Measure first (C1).** Record the mi-portal baseline (labelled as the version before the `current_prompt.md` alias and the files-to-touch map), the fix-round counts, the quality proxy and the manual counting procedures in `docs/agent-flow-cost.md` before any behaviour change lands.
2. **Remove agents that do mechanical work.**
   - Distill is skipped by the runner when the developer's `## Architecture Impact` is `none` (C2).
   - Tests are run by the runner inside `review_prepare`; results are fed to the reviewer and QA as a neutral artifact (C3). This adds verification; its cost effect comes through C6.
   - QA can be merged into the review dispatch behind an opt-in flag; both reports and contracts stay, and the runner verifies both (C6).
3. **Cut orchestrator turns (C5).** Two new runner subcommands collapse route + prepare + alias check into `stage-start`, and complete + confirm + decision read into `stage-finish`. The wrapper loop becomes three calls per stage: `stage-start`, Agent, `stage-finish`. `ai_wrap.py` keeps its role as the read-only status helper.
4. **Cut baseline reloads in fix cycles (C7).** Resume the developer and the architect across fix rounds by rule (fresh fallback); resume reviewers only within a configured idle threshold, using a runner-computed idle time.
5. **Cut fix rounds (C8).** A curated recurring-findings checklist reaches the architect (and architect reviewer, through the existing skills alias) as a domain skill; reviewers report the complete list in round one and mark late findings `[missed in round 1]`; the epic breakdown review checks ticket specification against the same recurring categories.
6. **Keep the reviewer independent (C4).** The developer report gets a neutral part (`## Verification Evidence` plus `## Architecture Impact`) that the runner slices into review and QA prompts; the rest of the report and `design_note.md` (which now carries the developer context pack and rejected options) are never listed for the reviewer. A test enforces the prompt inputs.
7. **Research only for code graphs (C9).** A proposal with a measured exploration baseline and a go/no-go.

### Data flow: ticket workflow after the epic (wrapper path)

```
init -> architect (design_note: Files To Touch + Context Pack; checklist skill injected)
     -> architect-review (fresh; checklist via skills alias; round-one completeness)
        -> [architect-fix: RESUMED architect, fresh fallback]
        -> [architect-review follow-up: RESUMED reviewer if idle < threshold, else fresh]
     -> dev (reads Context Pack; writes report with neutral part)
     -> review-prepare: RUNNER runs tests -> review/test_results.md
     -> review (fresh; reads diff, task_spec, AC, assumptions, input.md, neutral report slice, test results)
        [merge flag on: same agent also writes qa_report.json on approve]
        -> [dev-fix: RESUMED developer, fresh fallback]
        -> [review follow-up: RESUMED reviewer if idle < threshold, else fresh; tests re-run]
     -> qa (flag off: fresh agent reading the same neutral inputs + test results)
        (flag on: runner chains qa-complete, no dispatch)
     -> qa-complete: impact none -> status.distill_skipped -> done
                     else -> distill -> done
```

Orchestrator per stage: `stage-start --json` (route, prepare, alias check, idle time) -> Agent or SendMessage -> Report gate -> `stage-finish <complete> --json` (complete, chained completes, confirm from `status.json`, decision + issues, next step).

Runner-only paths (`next --run`, `--run-auto`, `--auto-flow`, Codex) see the same routing: the test run happens in `review_prepare`, the chained `qa-complete` is a plain complete step that `next --run` and autoflow already execute without a pane, and the distill skip is a routing outcome.

## 2. Architecture / System Impact

| System component (vault) | Impact |
|---|---|
| Workflow Runner | New module `ai_runner/driver.py` (stage driver); new helper for the scripted test run (in `dev_qa_stages.py` or a small `ai_runner/test_run.py` at the stage-module layer); `review_prepare`/`qa_prepare` prompt inputs change (and `review_prepare` builds the merged prompt when the flag is on); `qa_complete` records the distill skip; `next_action` gains two rules; `dev_complete`/`dev_fix_complete` check one more section; new subcommands in `cli.py`, re-exported from `ai_run.py` |
| Workflow Sidecar (`ai_wrap.py`) | Route builder shared with the driver (moved into `ai_runner`, `ai_wrap.py` keeps its CLI); one additive key `reviewer_idle_s`; stays read-only |
| Claude Wrapper | `start-ticket.md` loop rewritten around the driver; resume rules (dev/architect by rule, reviewers TTL-gated); decision gates read `stage-finish` output; `autopilot-ticket.md` and `ticket-status.md` follow; `workflow-step*.md` unchanged |
| Agent Role Files | `developer.md` (neutral part, context pack use), `reviewer.md`/`qa.md` (input rule, test results, round-one rule, Architecture Impact plausibility), `architect.md` (context pack, checklist), `architect_reviewer.md` (round-one rule, context pack low finding), `epic_planner.md`/`epic_breakdown_reviewer.md` (specification criteria) |
| Domain Config | Optional keys: `domains.<d>.test_command`, `domains.<d>.test_timeout_seconds`, top-level `review.merge_qa`, top-level `resume.reviewer_idle_seconds`; checklist skill wired into `skills.architect` (and `epic_planner`/`epic_breakdown_reviewer`, optionally `developer`) |
| Domain Skills | New `.ai/skills/workflow/recurring_findings/SKILL.md` (this repo); pattern documented for installed projects |
| Templates | `.ai/templates/design_note.md` gains `## Context Pack`; `project_config.template.json` may show the optional keys commented in docs only (JSON has no comments; README documents them) |
| Run State | New artifacts `review/test_results.md`, `review/test_output.log`; new `status.json` field `distill_skipped` |
| Step Model Config | No change (no new prepare steps) |
| Cost Report | No code change; measurement procedures added to `docs/agent-flow-cost.md` |
| WezTerm Bridge | No change |

New components: only the stage driver module and the test-run helper. Everything else is a change to an existing component.

## 3. Modules / Components Affected

| Path | Change | Area |
|---|---|---|
| `docs/agent-flow-cost.md` | Baseline section (mi-portal, labelled version), fix-round and quality-proxy procedures, U4 threshold figures, resume-point manual procedure, later results | C1, all |
| `.ai/bin/ai_runner/dev_qa_stages.py` | `review_prepare` (test run, neutral report slice, merged-mode instructions), `qa_prepare` (neutral slice, test results), `review_complete` unchanged (merged-mode QA is verified by the chained `qa_complete`, see 4.6), `qa_complete` (distill-skip field), `dev_complete`/`dev_fix_complete` (`## Verification Evidence` check) | C2, C3, C4, C6 |
| `.ai/bin/ai_runner/test_run.py` (new, optional placement) | Run configured test commands with timeout, write results artifact | C3 |
| `.ai/bin/ai_runner/distill_stages.py` | Expose the impact-is-`none` predicate next to `_extract_architecture_impact` | C2 |
| `.ai/bin/ai_runner/routing.py` | `next_action`: distill-skip rule; merged-mode `qa-complete` rule | C2, C6 |
| `.ai/bin/ai_runner/driver.py` (new) | `stage-start`, `stage-finish`, shared route builder | C5, C7 |
| `.ai/bin/ai_runner/cli.py`, `.ai/bin/ai_run.py` | Register subcommands; re-export new names | C5 |
| `.ai/bin/ai_wrap.py` | Use shared route builder; additive `reviewer_idle_s` | C5, C7 |
| `.claude/commands/start-ticket.md`, `autopilot-ticket.md`, `ticket-status.md` | Driver loop, resume rules, merged gate display, distill-skipped wording | C5, C6, C7, C2 |
| `.ai/agents/developer.md`, `reviewer.md`, `qa.md`, `architect.md`, `architect_reviewer.md`, `epic_planner.md`, `epic_breakdown_reviewer.md` | See section 2 | C4, C7, C8 |
| `.ai/templates/design_note.md` | `## Context Pack` | C4 |
| `.ai/skills/workflow/recurring_findings/SKILL.md` (new), `.ai/project_config.json` | Checklist skill and wiring; optional test command for this repo | C8, C3 |
| `README.md`, `CLAUDE.md` | Optional config keys, stage driver, merged mode, distill skip | all |
| `tests/` | New tests per section 4.8; updates to `test_claude_gate_rules.py`, `test_autopilot_rules.py`, `test_ai_wrap.py`, `test_current_prompt_alias.py`, `test_agent_prompt_minimality.py` | all |
| `docs/code-graph-proposal.md` (new) | Proposal | C9 |

`install.py`: no new `.claude/` files, so `CLAUDE_MANAGED_FILES` stays at 12; the changed command files are already managed. No new `.ai/templates/step_models.template.json` keys.

## 4. Data / API / Integration Changes

### 4.1 Distill skip (C2)

- **Predicate.** The `## Architecture Impact` body of `implementation_report.md` is "none" when, after the same normalization the Report gate uses (trim, strip list markers/emphasis/trailing period, lowercase), either the whole body equals `none`, or it holds exactly the four bullets (Components, Data flows, Invariants/constraints, ADRs) and each value is `none`. Anything else, including a missing or unparseable section, is "has impact". Fail closed: unclear means distill runs.
- **Where decided.** `qa_complete`, only when the QA decision is `pass` and the vault is enabled. It writes `status.json` field `distill_skipped: {"reason": "architecture impact none"}` and adds the fact to its own history note (`QA decision: pass; distill skipped: architecture impact none`). On any other outcome it removes the field. The field is written before `complete_stage`, so `last_history` stays `qa_complete` and the existing Confirm rule holds.
- **Routing.** `next_action` QA-pass branch: after rule 0 (vault disabled -> done), new rule: `distill_skipped` present and distill not yet started in this pass -> `done`.
- **Why `qa_complete` and not routing or `distill_prepare`:** see D2 in section 7.
- The architect's own impact declaration stays advisory only (OQ-3). The reviewer checks the developer's `none` for plausibility against the diff (section 4.3), the one cheap guard against a wrong skip.

### 4.2 Scripted test run (C3)

- **Config (optional, per domain, OQ-10):** `domains.<d>.test_command` (shell string, run from the repo root) and `domains.<d>.test_timeout_seconds` (runner default 300, below the 10-minute foreground Bash limit of the orchestrator). Absent command = skipped.
- **When:** at the start of every `review_prepare` (first review and each follow-up review), so results always describe the code under review. Placement rationale: D1.
- **Multi-domain tickets:** run each listed domain's command once, primary first, de-duplicated by command string.
- **Artifact:** `.ai/runs/<T>/review/test_results.md`, overwritten each run, with a fixed key: value header per command: `status` (`passed|failed|timeout|skipped|error`), `command`, `exit_code`, `duration_s`, `head` (commit SHA) and `dirty` (working tree clean or not), followed by a bounded tail of the output. Full output in `review/test_output.log`. Recorded via `set_artifact`.
- **Never a runner gate:** a failing or timed-out run does not fail `review_prepare` and does not change routing. Reviewer and QA judge it (failing tests on changed code = at least `request_changes`, stated in `reviewer.md`). This keeps all decision semantics in the existing agent gates.
- **Fallback (R1.6):** `skipped`/`timeout`/`error` status is written to the artifact; the QA prompt (or merged prompt) then tells the agent no scripted results exist, so QA runs relevant tests itself as today and states the fallback in its `summary`.
- **QA consumption:** `qa_prepare` does not re-run tests; it references the artifact from the last `review_prepare`. If the `head` in the artifact differs from the current HEAD the QA prompt says the results may be stale. In the normal flow nothing changes between review approval and QA.

### 4.3 Report split, reviewer-input rule, context pack (C4)

- **Developer report shape** (`developer.md`): `implementation_report.md` keeps one file. A mandatory `## Verification Evidence` section (today it is conditional on a ticket `## Verification`) holds only neutral facts: changed files, commands and tests run with outcomes, evidence per ticket verification step, steps not run. Reasoning (key decisions, assumptions followed, `## Map Deviations`, fix-round narratives) stays in the rest of the file. Fix rounds update `## Verification Evidence` in place with the round's evidence. `## Architecture Impact` stays as is.
- **Runner check:** `dev_complete`/`dev_fix_complete` additionally require `## Verification Evidence` (same `ensure_section_present` mechanism as Architecture Impact). The existing `## Architecture Impact` check and distill slicing read the same file unchanged (R3.6).
- **Reviewer-input rule (R3.2):** the review prompt (and the QA prompt, for consistency and because a merged agent uses the review prompt) lists: `task_spec.md`, `acceptance_criteria.md`, `assumptions.md`, the ticket `input.md` (checklist/verification coverage, already read today), `review/test_results.md`, the git diff against the base branch, and, inlined by the runner, the `## Verification Evidence` and `## Architecture Impact` slices of the report. It never lists `implementation_report.md` as a whole, `design_note.md`, `architect_review.json`, the dev or architect prompts, or fix-context files other than the reviewer's own previous report and `review_fix_context.md` (which is built from the reviewer's own findings). The "minimal neutral pack" is `task_spec.md` scope plus the changed-file list from git; no new artifact. `reviewer.md` and `qa.md` state the rule and tell the agent not to open the excluded files; their stale `changed_files.txt`/`git_diff.patch` read lists are replaced.
- **Legacy fallback (R2.3):** a ticket whose dev stage completed before the upgrade has no `## Verification Evidence`; `review_prepare` then lists the whole report with a printed warning and a prompt line saying the independence rule could not be applied. No failure.
- **Context pack (R3.1, R3.5):** `design_note.md` template gains `## Context Pack` right after `## Files To Touch`, with `### Key Signatures` (exact signatures the developer calls or changes), `### Patterns To Reuse` (path:symbol and one line each) and `### Rejected Options` (one line each with reason). Guidance only, in the existing file; no runner enforcement. `architect_reviewer.md`: a missing pack on a non-trivial ticket is a `low` finding that never causes `request_changes` on its own, so the pack cannot add architect-fix loops. `developer.md`: start from the pack, record corrections in `## Map Deviations` as today.
- **Enforcing check (R3.4):** a test builds review and QA prompts for a fixture ticket (normal, follow-up, merged and legacy modes) and asserts the excluded paths are absent and the neutral slice and test results are present; it also asserts `reviewer.md`/`qa.md` carry the rule text. The check covers prompt inputs, not what an agent may open on its own (limitation, section 7).

### 4.4 Stage driver (C5)

Two runner subcommands, implemented in `ai_runner/driver.py`, registered in `cli.py`, re-exported by `ai_run.py`. Both emit one JSON line.

- **`ai_run.py stage-start <TICKET> --json [--max-fix-round N]`**
  - Computes the route with the shared route builder (same fields as `ai_wrap.py next --json`).
  - `kind == prepare`: if `fix_round >= N`, runs nothing and returns `held: "fix_round_cap"` (the cap value stays wrapper policy; the orchestrator asks the operator, then re-calls with a higher `N`). Otherwise runs the prepare through `run_named_step` (so the alias is published as today) and returns the route plus `ran: true`, `dispatch_path` (the alias when byte-identical to the stage prompt, else the stage path: the `cmp -s` check done in-process) and `reviewer_idle_s` (section 4.5). Prepare failure: non-zero exit, JSON `error`, `ran: false`.
  - `kind == complete` (resume entry): runs nothing; returns the route plus `dispatch` (`false` when the complete's outputs are present and its paired prepare never ran in this round, which is the merged-mode `qa-complete`; else `true`). The orchestrator applies the existing resume rules 4(a)-(c).
  - `kind == done`: returns the route.
- **`ai_run.py stage-finish <TICKET> <complete-step> --json`**
  - Refuses without mutation unless `<complete-step>` is the step `next_action` currently routes to (guards against a stale orchestrator view).
  - Runs the complete. Then, while the next routed step is a complete with `dispatch == false` (merged-mode `qa-complete`), runs it too ("chained complete").
  - Confirm, in-process, from a fresh `status.json` read after the last complete: `state != failed`, `current_stage` equals the last complete run, `last_history == {that stage, done}`. Returns `confirmed`, `completed: [steps]`, per gate step its `decision` and `issues` (severity, file/area, message; for QA, `missing_tests`/`risks` counts and items), `distill: "retry" | "blocked" | null` (the two existing distill exceptions, detected the same way the orchestrator does today), `distill_skipped`, and `next` (the next routed step, `done` included). Exit code mirrors `confirmed`, but the orchestrator acts on `confirmed`, never the exit code (keeps the invariant in substance).
- **Wrapper loop:** `stage-start` -> print `[<step>] model= effort=` -> Agent or SendMessage on `dispatch_path`/stage path -> Report gate (unchanged, still in the orchestrator) -> `stage-finish` -> decision gate from its JSON. No separate `ai_wrap next`, `cmp -s`, decision-file read or confirm call. `ai_wrap.py` remains the routing source for `/ticket-status` and for diagnosis when `stage-start` output is invalid. The orchestrator calls `stage-start` with the maximum Bash timeout because `review_prepare` may run tests.
- **Shared route builder:** `route`, `fix_round` and `missing_outputs` move from `ai_wrap.py` into the driver module; `ai_wrap.py` imports them through `ai_run` and its output stays identical apart from the additive key (pinned by `test_ai_wrap.py`).
- **Import order:** `driver` sits after `routing` and `steps`, before `cli`; it imports nothing from `wezterm`/`autoflow`.

### 4.5 Resume policy and reviewer idle time (C7)

- **Developer and architect (R5.1):** on `dev-fix-prepare` and `architect-fix-prepare`, the orchestrator MUST resume the agent that produced the stage being fixed via SendMessage, using the existing stage-path resume message ("This prompt file changed since you last read it; re-read it in full"). Fresh-agent fallback (R5.4): SendMessage unavailable, agent id unknown (new session after a crash), or the SendMessage errors. Runner-only paths (WezTerm, Codex) always spawn fresh panes; unchanged.
- **Reviewers (R5.2):** for a follow-up `architect-review-prepare` or `review-prepare` (`fix_round` follow-up), the driver returns `reviewer_idle_s` = seconds between the last `architect_review_complete` / `review_complete` history entry and now (the complete runs right after the reviewer's final turn, so this approximates idle time without the orchestrator calling `date`). The orchestrator resumes the previous reviewer only if `reviewer_idle_s < resume.reviewer_idle_seconds` (project config; default 270, below the 5-minute cache tier; operators whose config directory writes 1-hour entries may raise it). Else a fresh reviewer, as today. QA (flag off) is always fresh.
- **Resume message for reviewers:** stage-path resume message; the follow-up prompt already carries "verify whether previous issues were fixed"; resumed reviewers stay under the reviewer-input rule (their only prior context is their own review).
- **Additive field:** `reviewer_idle_s` is added to the shared route builder, so `ai_wrap.py next --json` also returns it (null when not applicable).
- **Measurement (manual, documented in C1):** the resume turn is the first assistant turn after a user message that starts with `Read and execute` beyond the first one in an agent transcript; record its `cache_creation`/`cache_read` against the fresh baseline. Decision rule in "Critical assumptions" above.

### 4.6 Merged review+QA dispatch (C6, opt-in)

- **U4 threshold (justification gate):** build only if C1 records, per stage from `cost_report.py`, that the QA agent (a) costs at least 2% of a ticket and (b) has at least half of its own USD in its first-call baseline (cache write plus cache read of the first call). The mi-portal and youtube figures quoted in the analysis (QA 2.5-5% of ticket, at the 0.18-0.19 USD per-agent floor) indicate both hold; C1 records the exact figures. If either fails, C6 is dropped and the decision recorded.
- **Flag:** top-level `review.merge_qa` in `project_config.json`, default `false`. Installed projects and in-flight tickets are unaffected unless they opt in (R2.3).
- **Prompt:** with the flag on, `review_prepare` builds the reviewer prompt plus the QA role checklist and QA skills (union of `reviewer` and `qa` skill lists) and a second output target: write `qa_report.json` (existing contract) only when the review decision is `approve`. Same neutral inputs and test results (4.3).
- **Routing:** one new `next_action` rule: `current_stage == review_complete`, review `approve`, `qa_report.json` present -> `qa-complete`. This state is unreachable with the flag off, because `archive_quality_reports_for_fix` moves `qa_report.json` away before every fix round and QA writes it only after `qa_prepare`. `qa-complete` is unchanged: it normalizes the JSON, builds `qa_fix_context.md`, records `QA decision: <d>`, and applies the distill skip.
- **Consumers (R2.4):** fix-round counting in `fix_round` keeps working because both `review_complete` and `qa_complete` entries exist in history; distill trigger on QA pass unchanged; dev-fix context unchanged (both reports archived as today); `/start-ticket --until qa` still matches `qa-complete`; `cost_report.py` labels the merged agent as review (its prompt file), which is the intended measurement; `KNOWN_PREPARE_STEPS` and `step_models.json` unchanged (`qa-prepare` still exists for flag off); `next --run` and autoflow run the chained `qa-complete` as a plain complete step; `/start-ticket` gets `dispatch: false` from the driver and runs `stage-finish` without a dispatch.
- **Template recommendation:** the epic ships the flag default off. Recommending `true` in README requires one A/B re-run ticket showing QA `missing_tests` + `risks` counts and severities no lower than the separate-QA baseline (quality proxy, OQ-2), recorded in `docs/agent-flow-cost.md`.

### 4.7 Fix-loop reduction (C8)

- **Recurring-findings checklist (R4.1, OQ-9):** a one-time mining pass over this repo's `.ai/runs/*/architect/architect_review*.json`, `fix/previous_*_report.json` and final review reports groups findings into recurring categories; the curated result is committed as `.ai/skills/workflow/recurring_findings/SKILL.md` and wired into `skills.architect` in `project_config.json`. The architect reviewer receives it through the existing `architect_reviewer -> architect` skills alias; `skills.developer` gets it only if the mining shows recurring code-review (dev-fix) categories. The skill is plain guidance, maintained by hand; no prepare-time mining. Installed projects curate their own; README documents the pattern.
- **Round-one completeness (R4.2):** `architect_reviewer.md`, `reviewer.md`, `qa.md`: report every finding in round one, low included. In follow-up rounds, a new finding on code or design text unchanged since round one is still reported, at its true severity, with a `[missed in round 1]` prefix in its message. Nothing is suppressed, so R4.5 holds; the prefix makes round-one completeness countable.
- **Upstream specification (R4.3):** `epic_planner.md` and `epic_breakdown_reviewer.md` add criteria taken from the recurring categories: every acceptance criterion testable with a failure case, scope boundaries and non-goals explicit, no unresolved decision left to the architect, `## Verification` steps runnable. Optionally wire the checklist skill into `skills.epic_planner`/`skills.epic_breakdown_reviewer` (`get_epic_role_skills` already supports any role key).
- **Measurement (R4.4):** architect-fix and dev-fix rounds per ticket counted from `status.json` history (`architect_fix_complete` and `dev_fix_complete` done entries) with the procedure recorded in C1, before (mi-portal) and after.

### 4.8 Tests (SC-8)

- Distill skip: predicate cases (whole-body `none`, four `none` bullets, mixed, missing, malformed); `qa_complete` field set/cleared; `next_action` returns `done`; vault-disabled precedence.
- Test run: no command (skipped), pass, fail, timeout, multi-domain de-duplication, artifact header fields; `review_prepare` never fails on a failing run.
- Reviewer-input rule: section 4.3 check; `dev_complete` requires `## Verification Evidence`; legacy fallback.
- Driver: start/finish for prepare, complete (resume), done; fix-round hold; refusal on wrong complete step; chained `qa-complete`; confirm fields; distill retry/blocked detection; `ai_wrap.py` output unchanged apart from the additive key; facade re-export test.
- Merged mode: routing rule reachable only with the flag; history contains both entries; `fix_round` attribution for a merged QA fail.
- Wrapper text rules (`test_claude_gate_rules.py`, `test_autopilot_rules.py`): Report gate still runs before every `stage-finish`; orchestrator acts on `confirmed`; resume rules; alias never used for SendMessage.

### 4.9 Integration points

- **Claude Code harness:** SendMessage (resume), Agent tool, Bash foreground limit (test timeout default), prompt cache TTL tiers (reviewer idle threshold).
- **Project test tooling:** whatever `test_command` invokes; nothing is assumed about the test framework.
- **git:** HEAD SHA and dirty flag for the test artifact; diff for reviewers (unchanged).
- **Codex CLI / WezTerm:** no interface change; they consume the same prompts and routing.
- **gitnexus:** used by C9's experiment only, from the operator's local install; no shipped code depends on it (R6.3).

## 5. Rollout / Migration Strategy

- **Additive and opt-in by default.** New config keys are optional; absent keys reproduce today's behaviour except where a rule is a strict improvement with a fallback (distill skip, neutral report slice with legacy fallback). `review.merge_qa` defaults to off.
- **No contract or stage-name migration.** No new prepare steps, no `step_models.json` keys, no change to `review_report.json`/`qa_report.json`/`architect_review.json` shapes. `status.json` gains one optional field.
- **In-flight tickets (R2.3):** a ticket mid-stage at upgrade continues through the same routing. A dev report without `## Verification Evidence` triggers the legacy fallback at review; a ticket past `qa_complete` before the upgrade has no `distill_skipped` field and runs distill as before. The driver handles every existing resume state through the same route builder.
- **Installed projects:** re-running `install.py` updates the managed wrapper files and runner; `.ai/project_config.json` and `.ai/step_models.json` are project-owned and untouched. Projects opt into the test command and the merged flag by editing config.
- **Wrapper cut-over:** `/start-ticket` and `/autopilot-ticket` switch to the driver in one ticket (C5). `ai_wrap.py` keeps working for `/ticket-status`, `/start-epic` and any older command copy, so a project that updates the runner but not the commands keeps working.
- **Reversibility:** every behaviour change is behind a config key (test run, merge, reviewer idle threshold) or is a single routing rule / role-file rule that can be reverted alone. The resume rule for dev/architect is a wrapper text rule, reversible by measurement outcome.
- **Measurement:** each ticket's Verification includes a comparable-ticket run after merge, measured with `cost_report.py` against C1 and reported as a % change (RX.1). Because each change touches distinct stages (distill, review/QA, orchestrator, fix agents, architect), per-stage figures attribute savings even when measured runs overlap.

## 6. Sequencing Strategy

Logical order; the planner decides ticket boundaries (each area is a feature slice; Area 1 may split into its three parts).

1. **C1 Baseline record** (docs only). Must merge before any behaviour change. Includes the U4 threshold figures for C6 and the manual procedures for fix rounds, quality proxy and resume points.
2. **C2 Distill skip.** Smallest runner change; independent of the rest; early, measurable saving.
3. **C3 Scripted test run.** Touches `review_prepare`/`qa_prepare` and config.
4. **C4 Report split, reviewer-input rule, context pack.** Touches the same prompts as C3, so after it; defines the input set that C6 and C7 rely on. C4's Architecture Impact slice also supports C2's plausibility check.
5. **C5 Stage driver.** Rewrites the wrapper loop; before C6/C7 so their wrapper changes target the new loop (`dispatch: false`, `reviewer_idle_s`).
6. **C7 Resume policy.** Needs the driver's `reviewer_idle_s`; and C4's input rule for resumed reviewers.
7. **C6 Merged review+QA (opt-in).** Needs C3 (test results), C4 (inputs) and C5 (`dispatch: false`, chained complete); conditional on the U4 figures from C1.
8. **C8 Fix-loop reduction.** Role files and a skill; independent of the runner changes. The checklist mining can start any time after C1; the round-one rule must agree with C7's resumed-reviewer wording, so land it after C7 or in coordination.
9. **C9 Code-graph proposal.** Independent; can run in parallel with anything after C1 (it uses C1's exploration baseline).

Parallelizable: C2, C8 (mining part) and C9 alongside C3-C5.

## 7. Risks / Trade-offs

### Architectural decisions (inputs for ADR distill)

**D1. Scripted test run inside `review_prepare`, as evidence, not a gate.**
- Alternatives: (a) a new runner stage `test-run` between dev and review; (b) run tests in `dev_complete`/`dev_fix_complete`; (c) leave tests to the QA agent.
- Rejected: (a) adds a stage name, routing state, `ai_wrap` tables and wrapper gate handling for work that needs no agent; (b) couples a slow, flaky side effect into a verification step and runs it even when no review follows (resume/retry of dev-complete); (c) is today's behaviour, measured at 1% of QA calls. Choosing `review_prepare` reruns tests on every review round automatically, with no new state. Making it a gate was rejected because pre-existing failures and flaky tests would add a new fail path with no judgement; reviewers already own that judgement.
- Trade-off: `review_prepare` becomes slow when tests are slow; bounded by the timeout default under the Bash limit.

**D2. Distill skip decided in `qa_complete`, recorded in `status.json`, read by `next_action`.**
- Alternatives: (a) `next_action` parses the report on every call; (b) `distill_prepare` no-ops or self-completes when impact is `none`; (c) the architect's declaration triggers the skip.
- Rejected: (a) records nothing in `status.json` (analysis requires the skip to be recorded) and puts file parsing on the hot routing path used by the read-only sidecar; (b) breaks the wrapper, which dispatches an agent on the prompt path after every prepare, and a self-completing prepare violates prepare/act/complete; (c) rejected by the operator (OQ-3). `qa_complete` is the last runner step before distill, already the point where the QA pass is known.
- Trade-off: a wrong `none` from the developer skips a vault refresh; mitigated by the reviewer's plausibility check on the inlined Architecture Impact.

**D3. Stage driver as runner subcommands with in-process confirm.**
- Alternatives: (a) mutation in `ai_wrap.py`; (b) headless driver (`claude -p` per stage); (c) keep the current multi-call loop; (d) a single subcommand that does start, dispatch-wait and finish.
- Rejected: (a) breaks the `ai_wrap.py` read-only invariant (OQ-4); (b) deferred by the operator; (c) leaves the orchestrator at 10-25% of cost; (d) impossible, because dispatch and the Report gate must stay in the orchestrator, between prepare and complete. Two subcommands is the minimum that brackets the agent call.
- Trade-off and invariant change: the confirm read moves from the orchestrator into the runner. It remains a fresh `status.json` read after the complete, and the orchestrator acts on the `confirmed` field rather than the exit code, so "confirmed from `status.json`, never from exit code" keeps its meaning. The orchestrator no longer re-derives the confirm independently; a driver bug would hide a failed complete. Mitigated by tests and the `stage-finish` refusal guard.

**D4. Reviewer independence via a runner-sliced neutral part of one report file.**
- Alternatives: (a) two developer files (`verification_evidence.md` + `implementation_report.md`); (b) give the reviewer the diff only; (c) keep the whole report.
- Rejected: (a) adds a required output, a new `ensure_non_empty` target, `ai_wrap` `missing_outputs` changes and fix-round append rules for two files; (b) loses verification evidence and the Architecture Impact needed for the distill-skip plausibility check; (c) violates OQ-7. Slicing reuses the distill slicing pattern and keeps `## Architecture Impact`/`## Map Deviations` checks untouched.
- Trade-off: the rule is enforced on prompt inputs only; an agent can still open the full report. Accepted limitation, stated in role files and covered by review of transcripts if quality drops.

**D5. Merged review+QA as an opt-in flag with a chained `qa-complete`, contracts unchanged.**
- Alternatives: (a) combined report contract with a migration; (b) `review_complete` verifies and records QA itself in one history entry; (c) remove QA; (d) always-on merge.
- Rejected: (a) rejected by the operator (OQ-5); (b) loses the `qa_complete` history entry, so `fix_round` attribution, `--until qa` and the distill trigger would need special cases, and the cap could be evaded on a merged QA fail; (c) rejected (OQ-6); (d) changes behaviour for installed projects and in-flight tickets before the quality A/B. The chained complete needs one routing rule, reachable only in merged mode because fix rounds archive `qa_report.json`.
- Trade-off: one agent carries both lenses and a larger prompt; QA findings may shrink. Default off until the quality A/B.

**D6. Resume policy: developer/architect by rule, reviewers gated on runner-computed idle time.**
- Alternatives: (a) always fresh (today for reviewers); (b) always resume including reviewers; (c) orchestrator measures time itself (`date` calls, memory of timestamps); (d) detect the cache tier from transcripts.
- Rejected: (a) keeps a baseline load per follow-up; (b) past the TTL a resumed reviewer re-writes its full context, likely costing more than a fresh one (operator chose TTL gating, OQ-8); (c) adds orchestrator calls, against C5's goal; (d) the tier is not exposed to the orchestrator and inference from counters is unreliable. History timestamps already exist and the route builder can compute idle time read-only.
- Trade-off: with the default 5-minute threshold reviewer resumes will be rare; developer/architect resumes are not TTL-gated and may cost more than fresh agents on long fix rounds. Both are measured and reversible.

**D7. Recurring-findings checklist as a domain skill.**
- Alternatives: (a) add the items to `architect.md`; (b) prepare-time mining of past reviews; (c) a new prompt section assembled by the runner.
- Rejected: (a) the findings are project-specific and `architect.md` ships to every installed project; (b) rejected by the operator (OQ-9); (c) a new mechanism for something domain skills already do verbatim. The skills alias delivers it to the architect reviewer for free.
- Trade-off: the checklist goes stale and grows by hand; prompt-minimality expectations apply, so it must stay a short list of categories.

**D8. Round-one completeness with a `[missed in round 1]` marker instead of follow-up restrictions.**
- Alternatives: (a) forbid new medium/low findings in follow-up rounds on unchanged code; (b) instruction only, no marker.
- Rejected: (a) loosens the rubric (R4.5) and hides real issues; (b) leaves round-one completeness unmeasurable. The marker keeps gate semantics and makes the effect countable.
- Trade-off: no direct loop reduction from the marker itself; the loop cut comes from the checklist and better upstream specification.

### Known risks and weaknesses

| Risk | Impact | Mitigation |
|---|---|---|
| Measurement noise (dev calls 14-84 per agent; about 25% fitted-rate error) | Savings below noise cannot be proven | Per-stage attribution; a second ticket for any change smaller than the spread (SC-1 note) |
| Baseline from an older workflow version (OQ-13) | Deltas include A2 alias and map effects | Labelled in C1; read deltas per stage |
| Quality proxy is weak (QA passed 36/36 in mi-portal) | Regression invisible in pass/fail | Proxy uses finding counts and severities plus fix rounds; merged mode needs its own A/B |
| Developer/architect resume costs more than fresh past the TTL | Negative saving on fix rounds | Measured decision rule; one-line revert |
| Reviewer idle threshold rarely satisfied | No saving from reviewer resume | Accepted; configurable for 1-hour-tier operators; recorded outcome |
| Driver confirms its own work | A driver bug hides a failed complete | Fresh `status.json` read, refusal guard, tests mirroring the current Confirm rules |
| Slow or flaky tests in `review_prepare` | Long prepare, Bash timeout, misleading failures | Timeout default 300s with `timeout` status; evidence only, never a gate; orchestrator uses the max Bash timeout |
| Test command executes arbitrary shell from config | Unexpected side effects | Project-owned config, same trust as repo scripts; documented; off unless configured |
| Neutral slice contains reasoning anyway | Reviewer anchoring | `developer.md` defines neutral content; reviewer told to judge from diff; limitation recorded |
| Wrong `## Architecture Impact: none` | Vault drifts | Reviewer plausibility check; distill still runs on any non-`none` content |
| Wrapper rewrite (C5) breaks Report-gate guarantees | Unattended decisions | Gate text unchanged and still before every `stage-finish`; `test_claude_gate_rules.py`/`test_autopilot_rules.py` updated, not loosened |
| Checklist growth | Architect prompt growth | Categories only; minimality test expectations |
| Merged prompt larger and dual-purpose | Weaker review or weaker QA | Default off; A/B before recommending |

### Expected effect (qualitative, to be measured)

- Distill skip: saves the distill agent (2.8-5% of ticket) on no-impact tickets.
- Merged review+QA: saves one baseline load (QA 2.5-5% of ticket) minus added review work, when enabled.
- Stage driver: removes about half of the orchestrator's Bash turns per stage (from about 6-8 calls to 3); orchestrator is 10-25% of cost.
- Resume policy: saves fresh baselines and re-exploration on fix rounds, if the TTL risk does not dominate.
- Fix-loop reduction: each avoided architect-fix cycle saves about 0.5-0.8 USD; mi-portal averages 0.81 such rounds per ticket.
- Scripted test run: adds verification; no direct saving.

## 8. Open Questions

None requiring an operator decision before breakdown. Items resolved by measurement during execution, by rule already stated:

- Whether C6 is built: decided by the U4 figures recorded in C1 (section 4.6).
- Whether the merged flag is recommended in README: decided by the quality A/B (section 4.6).
- Whether developer/architect resume stays the rule: decided by the resume measurement (section 0, critical assumptions).
- Whether `skills.developer` receives the checklist: decided by the mining result (section 4.7).

## 9. Out of Scope

- Model and effort tuning (B1, B3, B8), the Batch API, rtk changes (epic input).
- Headless driver replacing the orchestrator session (OQ-4 option b).
- Removing QA as a gate (OQ-6); a combined review/QA contract or any contract migration (OQ-5).
- Prepare-time mining of review findings (OQ-9); automatic checklist refresh.
- Implementing a code graph or repo map; any shipped dependency on gitnexus (C9 is a document).
- Deferred items B4 (`tools:` allow-list), B6 (skip full re-review after a fix), B7 (architect length discipline); the vault-overview part of B5 (U3) and slimming `CLAUDE.md`.
- Epic workflow cost optimization, including a stage driver for `/start-epic`; epics are touched only by C8's breakdown criteria.
- `cost_report.py` code changes (manual procedures instead; see deferrals in section 0).
- Harness-controlled context (system prompt, tool schemas, user-level skills/plugins).
- Test-result caching, flaky-test handling, per-test result parsing.
