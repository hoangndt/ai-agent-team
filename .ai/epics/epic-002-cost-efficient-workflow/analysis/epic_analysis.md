# Epic Analysis: epic-002-cost-efficient-workflow

Cost-efficient agent workflow: lower the per-ticket USD cost of the ticket workflow without lowering quality, measured against the baselines in `docs/agent-flow-cost.md` with `.ai/bin/cost_report.py`.

## 1. Problem Statement

A ticket run through `/start-ticket` or `/autopilot-ticket` costs about 7 USD (measured; reported up to 15 USD on larger tickets). The cost is structural, not a matter of prompt size:

- Sub-agents are 75-90% of cost. Each stage gets a fresh `workflow-step` agent that pays a fixed baseline (first turn 41k-46k tokens; a 24k-26k block is usually paid as a cache write, about 0.075 USD, 8-10 times per ticket).
- About half of a ticket's cost is fixed overhead outside dev: architect (27%), architect-review (14%), review (12%), QA (5%), distill (5%), and the orchestrator session (10-25%). QA and distill already sit at the per-agent cost floor (0.18-0.19 USD), so their cost is mostly the baseline, not the work.
- Exploration (search and reads) is 46-80% of tool calls in dev and architect/review stages and 35-59% of their cost, against 5-13% edit calls.
- Fix loops cost about 0.5-0.8 USD per architect cycle. Supporting evidence only (not the baseline, see Operator decisions OQ-12): a quick count over this repo's local `.ai/runs/*/status.json` histories (31 tickets with an architect review, mixed workflow versions, uncommitted data) shows 31 architect-fix rounds in total (mean about 1.0 per ticket, 21 of 31 tickets had at least one, max 6) and 5 dev-fix rounds across 4 of about 30 tickets that reached code review. Architect-review loops, not dev-fix loops, look like the dominant loop.
- Several stages do mechanical work (running tests, deciding that distill has nothing to do, routing the next step) with an LLM, paying the baseline for no judgement.

### Evidence from mi-portal (read-only sample, operator-authorized)

Source: `~/Desktop/Projects/FSOFT/NRC/mi-portal/.ai/runs/*/status.json`, its archived `fix/previous_review_report.json`, final `review/review_report.json` and `qa/qa_report.json`, and its Claude transcripts (`~/.claude/projects/...-mi-portal` and `~/.claude-emma/projects/...-mi-portal`) run through this repo's `cost_report.py --projects-dir ... --json`. Nothing in mi-portal was modified.

Workflow version sampled: the template as installed in mi-portal between 2026-10-13 and 2026-11-26, driven by `/start-ticket` (no `/autopilot-ticket` session). It has the architect review + fix loop, distill, the mandatory `## Architecture Impact` section and the Claude wrapper with SendMessage resumption for fixes. It predates the `current_prompt.md` alias (A2) and the files-to-touch map, both merged 2026-12-11: no mi-portal run has a `current_prompt.md` or a `## Files To Touch` section, although mi-portal's installed runner now contains both. Minor template updates landed inside the window (for example `improve-agent-prompts` on 2026-10-25), so the sample is one major version with small drifts.

Run histories (36 completed tickets: `100631-CI-FEEDBACK-LOOPS-EPIC-100631-US-001` to `US-007`, `EPIC-100631-US-008, 009, 011-021, 023`, `sc-105315, 105320, 105321, 108042, 110412, 110413, 110414, 110415, 112933, 112935, 112948, 113870, 118958, 119193, 121659`; excluded as incomplete or with ambiguous histories: `EPIC-100631-US-010`, `US-022`, `sc-105306, 105310, 105311, 105313`, and runs without `status.json`):

- Architect-fix rounds: 29 in total, 0.81 per ticket, 19 of 36 tickets had at least one (max 4).
- Dev-fix rounds: 18 in total, 0.50 per ticket, 16 of 36 tickets had at least one (max 2). All 16 were triggered by a code review `request_changes` whose archived report had no `high` finding (1-6 `medium` each). QA never triggered a fix.
- QA: 36 of 36 `pass`, each listing 0-7 `missing_tests` and 4-10 `risks`. QA has never acted as a blocking gate in this sample.
- Final code reviews: 36 of 36 `approve`, mostly `low`-only findings (two approvals kept `medium` findings).

Transcripts (28 ticket sessions with a cost record, one per ticket; session `3d8dcc55` = US-013 excluded for lacking a cost record; `68211c0b` = US-020 present in both config dirs, counted once). Session to ticket mapping by `.ai/runs/<id>/` path frequency and `/start-ticket` arguments; `087d6896` (US-003) and `41fda6fb` (US-002) also reference `sc-85152` heavily, but their stage counts match the CI-FEEDBACK runs.

| Measure | mi-portal figure |
|---|---|
| USD per ticket session | mean 9.32, median 9.38, range 3.74-21.18 (sum 260.92) |
| Orchestrator (main session) | 19.3% of session cost |
| Workflow sub-agents per ticket | mean 7.7 (6-12); fresh `dev_fix`/`architect_fix` agents appear in only 5 sessions, so most fix rounds were likely resumed via SendMessage (inferred from agent counts, not verified per round) |
| Stage share of session cost | dev 28.9%, architect 14.1%, architect-review 6.5%, review 6.2%, distill 2.8%, QA 2.5%, fix agents 0.7%; the remaining about 19% is ad hoc agents in the same sessions (PR-comment triage, Sonar fixes) plus fit error |
| Explore share of calls | dev 44.7%, architect 58.9%, architect-review 79.4%, review 49.3%, distill 69.7%, QA 35.3% |
| Test-command share of calls | dev 1.0%, review 0.5%, QA 1.1% (2 of 190 QA calls) |
| First-call cache write per fresh agent | median about 18k tokens (architect about 37k as first agent) |

Readings: QA today almost never runs tests and never fails, so a scripted test run adds verification rather than only replacing agent work; distill and QA are each under 3% of cost; architect-review loops are the most frequent loop, and dev-fix loops are driven entirely by `medium` review findings; the orchestrator is about a fifth of cost.

Who is affected: operators who run tickets through the wrapper or the runner (they pay the cost and wait for the extra stages), and every project that installs this template via `install.py` (they inherit the stage set, contracts and `step_models.json` keys).

## 2. Business Goal

Primary business outcome: a comparable ticket run after the changes costs measurably less per ticket in `cost_report.py` than the recorded baselines (reported as a % change; no numeric target), with every quality gate kept, including QA, and with no regression in the agreed quality proxy.

Success looks like: fewer baseline loads per ticket (scripted mechanical steps, resumed agents, possibly a merged review+QA dispatch), fewer fix rounds per ticket, a lower exploration share in dev, fewer mechanical orchestrator turns, and a written go/no-go on a code graph backed by numbers.

## 3. Success Criteria

All measured with `cost_report.py` against baselines recorded in `docs/agent-flow-cost.md`, as a before/after delta on comparable tickets reported as a % change. One ticket is anecdotal (dev calls vary 14-84 per agent), so a change smaller than that spread needs a second ticket before it counts.

| # | Indicator | Baseline source | Direction |
|---|---|---|---|
| SC-1 | Total USD per comparable ticket, reported as % change | US-010 4.96 USD, US-011 6.69 USD; about 7 USD typical; mi-portal mean 9.32 / median 9.38 USD (28 sessions) | down (no numeric target) |
| SC-2 | Fresh sub-agent dispatches (baseline loads) per ticket on the no-fix-loop path | about 7-10 per ticket; mi-portal mean 7.7 | down (scripted test run, distill skip, resumed agents, merged dispatch if justified) |
| SC-3 | Fix rounds per ticket (architect-fix and dev-fix separately) | mi-portal: architect-fix 0.81, dev-fix 0.50 per ticket (36 tickets; baseline per OQ-13) | down |
| SC-4 | Dev explore share and explore/edit ratio | US-010/US-011 first dev agents: 47.7-48.2% explore, explore/edit 6.0-27.0; mi-portal dev 44.7% explore | down; the code-graph proposal states its own expected figure |
| SC-5 | Orchestrator calls and USD per ticket | 51-110 calls, 10-25% of cost; mi-portal 19.3% | down via one runner command per stage |
| SC-6 | First-call `cache_creation` on resumed agents | 24k-26k for fresh agents here, about 18k in mi-portal | resumed agents avoid a new baseline load |
| SC-7 | Quality proxy holds: review/QA finding counts and severities on a re-run ticket, fix-round counts, QA pass/fail | mi-portal: final review 36/36 approve (mostly low-only), QA 36/36 pass with 0-7 missing_tests and 4-10 risks listed, dev-fix triggered by medium-only findings | no regression |
| SC-8 | All existing tests pass; new checks (reviewer-input rule, stage changes) are test-enforced | `tests/` | green |
| SC-9 | Code-graph proposal delivered with go/no-go and pass/fail experiment criteria | n/a | delivered |

## 4. Scope

Tags: `ESSENTIAL` / `GUARDRAIL` / `DEFERRABLE`; `confirmed` = stated in `epic_input.md` or decided by the operator (see Operator decisions), `inferred` = analyst recommendation. Each of the six areas is a feature slice per the input.

### Area 1: Script mechanical stages

| ID | Requirement | Tag |
|---|---|---|
| R1.1 | A deterministic script runs the project's tests (the QA test run) and produces a results artifact that the reviewer (and QA) read | ESSENTIAL, confirmed |
| R1.2 | Distill is skipped by script only when the developer's `## Architecture Impact` in `implementation_report.md` is `none`; an architect declaration is optional and advisory, never the trigger | ESSENTIAL, confirmed (operator OQ-3) |
| R1.3 | Orchestrator thinning: one runner command per stage that merges the mechanical orchestrator calls (prepare/complete/route and similar); `ai_wrap.py` stays read-only | ESSENTIAL, confirmed (operator OQ-4) |
| R1.4 | Gates, `status.json` ownership by the runner, and the Report-gate contract stay intact for every scripted step | GUARDRAIL, confirmed |
| R1.5 | A scripted step still follows prepare/act/complete semantics: outputs verified non-empty, completion recorded in `status.json`, the runner never commits | GUARDRAIL, inferred (from system-overview invariants) |
| R1.6 | The test command is an optional per-domain setting in `project_config.json`; when it is absent or the run times out, the scripted run is skipped, QA falls back to the agent, and the skip is recorded in the report | GUARDRAIL, confirmed (operator OQ-10) |

### Area 2: Merge QA into code review

| ID | Requirement | Tag |
|---|---|---|
| R2.1 | QA stays a gate. A merged review+QA dispatch (one agent covering code review and QA: missing tests, risks, acceptance-criteria and ticket `## Domain Checklist`/`## Verification` coverage, reading the script-produced test results) is adopted only if per-stage `cost_report.py` data justifies it | ESSENTIAL, confirmed (operator OQ-6; conditional on measurement) |
| R2.2 | `review_report.json` and `qa_report.json` keep their separate contracts and files; a merged agent may write both. No contract migration | GUARDRAIL, confirmed (operator OQ-5) |
| R2.3 | In-flight tickets in installed projects stay compatible; existing `step_models.json` keys stay valid | GUARDRAIL, confirmed (operator OQ-5) |
| R2.4 | Every consumer of the review and QA stages keeps working with a merged dispatch: `next_action` routing, distill trigger on QA pass, dev-fix context (`review_fix_context.md`, `qa_fix_context.md`, archived previous reports), `ai_wrap.py` output map, `/start-ticket`, `/autopilot-ticket`, `/ticket-status` decision gates and `--until` stage names, `cost_report.py` stage labels, `KNOWN_PREPARE_STEPS` test, README/CLAUDE.md, WezTerm/`--auto-flow` and Codex paths | GUARDRAIL, inferred |

### Area 3: Architect-to-dev context pack and reviewer independence

| ID | Requirement | Tag |
|---|---|---|
| R3.1 | Extend the files-to-touch map into a compact developer context pack: key signatures, patterns to reuse, rejected options | ESSENTIAL, confirmed |
| R3.2 | Reviewer-input rule: the reviewer receives the diff, `acceptance_criteria.md`, `task_spec.md`, a minimal neutral pack (for example file list and entry points) and the neutral Verification Evidence part of the implementation report; not the developer's reasoning and not the architect's rejected-options notes | ESSENTIAL, confirmed (operator OQ-7) |
| R3.3 | Split `implementation_report.md` into a neutral Verification Evidence part and a reasoning part; the reviewer reads only the neutral part. This covers deferred item B5 | ESSENTIAL, confirmed (operator OQ-7) |
| R3.4 | Document the rule and add a check that enforces it | GUARDRAIL, confirmed |
| R3.5 | The context pack stays guidance only, inside existing architect artifacts, consistent with the files-to-touch invariant ("guidance only, not runner-enforced; travels inside `design_note.md`") unless a design decision changes that invariant explicitly | GUARDRAIL, inferred |
| R3.6 | Runner checks that read `implementation_report.md` (mandatory `## Architecture Impact` and `## Map Deviations`, distill extraction) keep working after the split | GUARDRAIL, inferred |

### Area 4: Cut fix loops

| ID | Requirement | Tag |
|---|---|---|
| R4.1 | A curated recurring-findings checklist, committed to the repo and seeded once from a mining pass over local runs, is fed into the architect prompt; no prepare-time mining | ESSENTIAL, confirmed (operator OQ-9) |
| R4.2 | Reviewers return the complete issue list in round one | ESSENTIAL, confirmed |
| R4.3 | Improve ticket specification upstream (epic breakdown review) | ESSENTIAL, confirmed |
| R4.4 | Measure rounds per ticket before and after; the before figure is the mi-portal sample (labelled as the version before the `current_prompt.md` alias and the files-to-touch map), recorded in `docs/agent-flow-cost.md` before any change lands; no fresh baseline tickets are required first | ESSENTIAL, confirmed (operator OQ-12, OQ-13) |
| R4.5 | The architect-review rubric semantics (medium = material risk can cause `request_changes`) are not silently loosened; any change is an explicit decision | GUARDRAIL, inferred (the doc calls this a semantics decision, not a bug) |

### Area 5: Keep one agent through a fix cycle

| ID | Requirement | Tag |
|---|---|---|
| R5.1 | Resume the developer and the architect across fix rounds (review feedback included) instead of dispatching fresh agents | ESSENTIAL, confirmed (operator OQ-8) |
| R5.2 | Resume reviewers (architect reviewer, code reviewer) for a follow-up round only within the cache TTL; the resume prompt tells them to verify prior issues. Outside the TTL a fresh reviewer is dispatched | ESSENTIAL, confirmed (operator OQ-8) |
| R5.3 | Keep the stage-path dispatch rule: a resumed agent is sent the stage prompt path plus the "this prompt file changed, re-read it" sentence, never the `current_prompt.md` alias | GUARDRAIL, confirmed |
| R5.4 | A fresh-agent fallback remains when resumption is unavailable (SendMessage missing, agent gone, non-Claude engine) | GUARDRAIL, inferred |

### Area 6: Code-graph proposal (research only)

| ID | Requirement | Tag |
|---|---|---|
| R6.1 | A written proposal evaluating gitnexus or a repo-map approach for cutting exploration calls; the operator's local gitnexus install may be used for the experiment only | ESSENTIAL, confirmed (operator OQ-11) |
| R6.2 | Proposal contains: measured baseline of exploration share, candidate approach, index freshness strategy, expected saving, risks (stale index), a small experiment plan with pass/fail criteria, and a go/no-go recommendation | ESSENTIAL, confirmed |
| R6.3 | No implementation in this epic; no shipped code depends on gitnexus | GUARDRAIL, confirmed |

### Cross-cutting

| ID | Requirement | Tag |
|---|---|---|
| RX.1 | Every change is measured with `cost_report.py` on a comparable ticket after merge, against baselines recorded in `docs/agent-flow-cost.md`, reported as a % change | ESSENTIAL, confirmed |
| RX.2 | Runner invariants stay in force: runner never commits, every complete is confirmed from `status.json`, complete steps verify outputs, `ai_run.py` stays a logic-free facade, `ai_runner` import order stays acyclic, `ai_wrap.py` stays read-only | GUARDRAIL, confirmed |
| RX.3 | `cost_report.py` keeps existing JSON keys and text lines; new stage labels or data only under new keys/sections | GUARDRAIL, inferred (existing invariant) |
| RX.4 | The quality proxy (finding counts and severities on a re-run ticket, fix-round counts, QA pass/fail) is recorded before changes so "without lowering quality" is checkable | GUARDRAIL, confirmed (operator OQ-2) |
| RX.5 | The ticket-level Report gate (QUESTIONS/ASSUMPTIONS/BLOCKERS) and autopilot's delegated gate policy keep their semantics | GUARDRAIL, confirmed (Report gate), inferred (autopilot) |

## 5. Out of Scope

- Model and effort tuning (input; covers deferred items B1, B3, B8 in `docs/agent-flow-cost.md`).
- The Batch API (input).
- Changes to rtk (input).
- A headless driver that replaces the Claude orchestrator session (for example `claude -p` per stage): deferred to a follow-up epic (operator OQ-4).
- Removing QA as a gate (operator OQ-6).
- A combined review/QA report contract or any contract migration (operator OQ-5).
- Prepare-time mining of review findings (operator OQ-9).
- Implementing a code graph or repo map, or any shipped dependency on gitnexus (Area 6 is a proposal only).
- Deferred items B4 (`tools:` allow-list), B6 (skip full re-review after a fix), B7 (length discipline for architect artifacts). B5 is no longer deferred: it is covered by Area 3 (R3.3).
- Epic workflow cost optimization (no `/start-epic` transcript to measure; epics are touched only where Area 4 improves the breakdown review).
- Harness-controlled context (system prompt, tool schemas, user-level skills/plugins).

## 6. Stakeholders / Affected Areas

- Operators: run tickets through `/start-ticket`, `/autopilot-ticket`, `next --run`, `--run-auto`, `--auto-flow`; see stage names, gate prompts and status output change.
- Installed projects (`install.py`, `examples/` fixtures): inherit stage set, role files, `step_models.json` keys and wrapper commands; may have in-flight tickets mid-stage at upgrade time; may add an optional per-domain test command.
- Workflow Runner (`ai_runner/` routing, dev_qa_stages, distill_stages, steps, cli, paths; `ai_run.py` facade re-exports).
- Workflow Sidecar (`ai_wrap.py` output map and next-step JSON; stays read-only).
- Claude Wrapper (`.claude/commands/start-ticket.md`, `autopilot-ticket.md`, `ticket-status.md`, `workflow-step*.md`; resumed-agent and alias rules; `CLAUDE_MANAGED_FILES` in `install.py`).
- Agent Role Files (`architect.md`, `architect_reviewer.md`, `developer.md`, `reviewer.md`, `qa.md`, `distiller.md`, `epic_breakdown_reviewer.md`, `epic_planner.md`) and templates (`.ai/templates/design_note.md`).
- Domain Skills for reviewer/qa (`workflow_reviewer`, `workflow_qa`).
- Domain Config (`project_config.json`: optional per-domain test command).
- Step Model Config (`step_models.json`, template, `KNOWN_PREPARE_STEPS` test).
- Cost Report (`cost_report.py` stage labelling) and `docs/agent-flow-cost.md` (baselines, quality proxy, results).
- Docs: `CLAUDE.md`, `README.md`, vault `system-overview.md` / `modules/workflow.md` (refreshed via distill).
- Tests under `tests/` (gate rules, autopilot rules, prompt minimality, facade, ai_wrap, alias).

## 7. Cross-Domain Dependencies

Only one domain is configured: `workflow`. Every area touches only `workflow`. Several affected paths (`.claude/`, `docs/`, `install.py`, `tests/`) are outside the domain's configured `paths` list but are documented as part of the workflow module; ticket breakdown should list them explicitly.

Internal hand-offs between areas (same domain, but ordering matters):

- Baselines first: the before figures for cost, fix rounds (recent current-workflow tickets) and the quality proxy must be recorded before Areas 1-5 land, or the comparison is lost.
- Area 1 (scripted test run) produces the artifact the reviewer and QA (Area 2) consume.
- Area 2's merged dispatch is conditional on per-stage cost data, so it follows Area 1 and its measurement.
- Area 3 (reviewer-input rule and report split) constrains what the reviewer in Area 2 and a resumed reviewer in Area 5 may read; the report split also touches the developer report that Area 1's distill skip reads.
- Area 4's round-one completeness rule and Area 5's reviewer resumption both change follow-up review behaviour and must agree.
- Area 6 reuses `cost_report.py` exploration figures and is independent of the other areas.

## 8. External Dependencies

- Claude Code harness: SendMessage availability for resumed agents, prompt-cache behaviour and TTL (5-minute vs 1-hour entries observed), sub-agent dispatch. Cache mechanics are inferred from counters, not documented; R5.2 depends on knowing the TTL at dispatch time.
- Each installed project's test command and test runtime (optional per-domain setting; none configured anywhere today).
- `git` (diffs, changed-file lists).
- gitnexus (present in the operator's environment as a plugin/MCP and hook) or a repo-map tool, for the Area 6 experiment only.
- Codex CLI and WezTerm paths (`ENGINE_REGISTRY`, autoflow), which must keep working with any stage change.
- Local transcripts under the Claude config directory (measurement input; single operator, not reproducible in CI).

## 9. Key Risks

| Risk | Impact | Notes |
|---|---|---|
| Measurement noise | Savings cannot be proven | Dev calls vary 14-84 per agent; one comparable ticket per change is anecdotal; fitted rates have about 25% per-session error |
| Small current-workflow baseline | Fix-round and quality comparisons are thin | Baseline is limited to recent tickets on the current workflow; mixed-version history is supporting evidence only |
| Merged review+QA weakens QA findings | Missed test gaps/regressions | Mitigated: QA stays a gate, contracts stay separate, merge only if cost data justifies it; the quality proxy must still be checked |
| QA pass/fail is a weak quality signal | Proxy cannot detect regression | In mi-portal QA passed 36/36 while listing missing tests and risks, so pass/fail alone will not move; finding counts and severities carry the signal |
| Baseline drawn from an older workflow version | Before/after mixes in earlier savings (A2 alias, files-to-touch map) | Accepted by the operator (OQ-13): the mi-portal baseline is labelled as the version before both changes, so post-change deltas must be read as including their effect |
| Resumed agents cost more, not less | Negative saving | A resumed agent carries its whole prior context; past the cache TTL, resuming re-writes a larger context than a fresh 24k-26k baseline. Reviewers are TTL-gated; developer and architect resumption is not, so their saving must be measured |
| TTL not observable at dispatch | Wrong resume/fresh choice for reviewers | TTL tiers differ between config directories; the orchestrator needs a way to judge elapsed time since the reviewer's last turn |
| Resumed reviewer anchoring | Weaker follow-up review | Mitigated by the verify-prior-issues instruction; freshness is still lost |
| Implementation report split breaks runner checks | `dev-complete` failures, distill extraction gaps | `## Architecture Impact` and `## Map Deviations` checks and distill slicing read this file |
| Reviewer-input check too weak | Rule erodes silently | The check must cover the reviewer prompt inputs, not only documentation |
| Scripted test run with flaky/slow tests | False fail, long stages | Timeout falls back to agent QA and is recorded; flakiness is not addressed by the fallback |
| Per-stage runner command erodes the Report gate | Unattended decisions without operator | The Report gate stays in the orchestrator; the runner command must not swallow a sub-agent return; mutation cannot live in `ai_wrap.py` |
| Curated checklist goes stale or grows | Architect prompt growth, noisy checks | Seeded once, maintained by hand; no automatic refresh |
| "Complete list in round one" raises round-one cost or noise | More low findings, more fix work | Must not turn low findings into blocking ones |
| Code-graph index staleness (Area 6) | Wrong context, more exploration | Proposal must address it; no implementation risk in this epic |

## 10. Assumptions / Unknowns

Assumptions (confirmed by the operator as written):

- A1. "Per-ticket cost" means total session USD from `cost_report.py` (`cost-state.totalCostUSD`), orchestrator included.
- A2. "Comparable ticket" follows the existing measurement plan in `docs/agent-flow-cost.md` (similar size, same project, `/autopilot-ticket` or `/start-ticket`).
- A3. All six areas ship in this epic as separate feature-slice tickets; Area 6 ends with a document only.
- A4. The Claude wrapper is where savings are measured; runner-only paths (`next --run`, WezTerm, Codex) must keep working.
- A5. "Reviewers" in Area 4 means both the architect reviewer and the code reviewer (and the merged review+QA agent if adopted).

Remaining unknowns for design (no operator decision needed; design choices):

- U1. Placement of the scripted test run in the stage order and the format of its results artifact.
- U2. How the orchestrator determines whether a reviewer is still within the cache TTL (R5.2).
- U3. Which "B5" elements the reviewer-input rule absorbs beyond the report split, for example dropping the vault overview from reviewer prompts; slimming `CLAUDE.md` is treated as not included unless design shows it is needed for the rule.
- U4. Threshold in per-stage cost data that justifies the merged review+QA dispatch (R2.1).

## High-Level Solution Areas

Functional areas the design must address (no solution chosen here):

1. Baseline recording: cost, fix rounds on recent current-workflow tickets, and the quality proxy, written to `docs/agent-flow-cost.md` before changes.
2. Test-run step: optional per-domain test command in `project_config.json`, results artifact, skip/timeout fallback to agent QA recorded in the report.
3. Distill skip rule driven by the developer's `## Architecture Impact: none`, recorded in `status.json`.
4. Per-stage runner command that merges mechanical orchestrator calls, keeping the Report gate in the orchestrator and `ai_wrap.py` read-only.
5. Merged review+QA dispatch writing both existing reports, adopted only on measured justification; routing and consumers unchanged.
6. Context pack, implementation-report split, reviewer-input rule and its enforcing check.
7. Fix-loop reduction: curated recurring-findings checklist (one-time mining seed), round-one completeness rule, breakdown review criteria, before/after round metric.
8. Resumed agents: developer and architect across fix rounds; TTL-gated reviewer resumption with verify-prior-issues instruction; fresh-agent fallback.
9. Code-graph proposal document with go/no-go.

## Open Questions

None open. OQ-1 to OQ-13 were answered by the operator; see Operator decisions. Remaining unknowns U1-U4 are design choices.

## Operator decisions

Operator chose "use recommended" at the analysis Report gate:

- OQ-1: No numeric target. Use the `cost_report.py` before/after delta on comparable tickets and report the % change.
- OQ-2: Quality proxy = finding counts and severities on a re-run ticket, plus fix-round counts and QA pass/fail.
- OQ-3: Skip distill only when the developer's `## Architecture Impact: none` says so. Architect declaration is optional and advisory.
- OQ-4: Option (a): one runner command per stage merging the mechanical orchestrator calls. Option (b), a headless driver, is deferred to a follow-up epic. `ai_wrap.py` stays read-only.
- OQ-5: Keep separate `review_report.json` and `qa_report.json` contracts and files; a merged agent may write both. No migration; in-flight tickets stay compatible.
- OQ-6: Do not remove QA as a gate. Save cost via the scripted test run and, if per-stage `cost_report.py` data justifies it, a merged review+QA dispatch.
- OQ-7: Reviewer may read `task_spec.md`. Split `implementation_report.md` into a neutral Verification Evidence part and a reasoning part; the reviewer reads only the neutral part. This covers deferred item B5.
- OQ-8: Resume the developer and the architect across fix rounds. Resume reviewers only within the cache TTL, with the prompt telling them to verify prior issues.
- OQ-9: Curated checklist committed to the repo, seeded once from a mining pass over local runs. No prepare-time mining.
- OQ-10: Optional per-domain test command in `project_config.json`. If absent or the run times out, skip the scripted run, fall back to agent QA, and record that in the report.
- OQ-11: gitnexus is acceptable for the Area 6 experiment only; the output is a document and no shipped code depends on gitnexus.
- OQ-12: Baseline = recent tickets on the current workflow only; the local mixed-version history is supporting evidence only.
- Evidence source: the operator authorized read-only use of `~/Desktop/Projects/FSOFT/NRC/mi-portal` (its `.ai/runs` history and its Claude session transcripts) to verify past runs for the baseline (OQ-12), the quality proxy (OQ-2), fix-round counts and per-stage cost. Applied in section 1 ("Evidence from mi-portal"), which lists the tickets and sessions sampled and their workflow version; nothing in mi-portal was modified. The sample predates the current workflow, which raised OQ-13.
- OQ-13: Baseline option (a). The mi-portal sample is the baseline, labelled as the version before the `current_prompt.md` alias and the files-to-touch map. Youtube US-010/US-011 stay as supporting evidence. No fresh baseline tickets are required before the first change.
- B5 interpretation: confirmed as written. The R3.3 report split covers B5; dropping the vault overview from reviewer prompts is design choice U3; slimming `CLAUDE.md` is not included unless design shows the reviewer-input rule needs it.
- Assumptions A1-A5, the former R1.3 deferral-candidate note (now resolved by OQ-4: option (a) in scope, (b) deferred), and B4-B7 out of scope: confirmed as written. B5 is then covered by Area 3 per OQ-7.
