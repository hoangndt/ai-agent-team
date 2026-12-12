# Code-graph / repo-map proposal

Recorded 2026-12-12. Research document only: no runner, wrapper, role-file or `cost_report.py` change, and no dependency on gitnexus is added by it. The experiment in section 6 is planned, not run; no saving from a code graph or a repo map has been measured, and every saving figure below is an estimate from stated assumptions.

## Summary and decision requested

Agents spend a large share of their tool calls on exploration (dev 44.7%, review 49.3% of tool calls; the dev stage uses no Grep/Glob tool, all searching is Bash `grep`/`find`/`ls`). A code graph (gitnexus) or a generated repo map could replace part of that. The decision requested: whether to spend four ticket runs on a paired graph/no-graph experiment (section 6), whose pass thresholds are fixed here before any run. The derived saving is small in cost terms (about 1.1% to 4.5% of an average mi-portal ticket, section 4), so the recommendation at the end is a no-go for now.

## 1. Measured baseline

**Source.** Local, uncommitted Claude transcripts of the mi-portal project, read only, via `.ai/bin/cost_report.py`. Not reproducible in CI; the figures move if the local session set changes.

**Workflow-version label:** "before the `current_prompt.md` alias and the files-to-touch map" (mi-portal tickets run 2026-10-13 to 2026-11-26). Dollar figures use the fitted rates in `docs/agent-flow-cost.md` "Method and caveats" (about 25% per-session error): shares and ratios are comparable, absolute USD per agent is not.

**Session selection rule** (identical to `docs/agent-flow-cost.md` "Step 1"): run `cost_report.py --json` on both mi-portal transcript directories (the project was driven from `~/.claude-emma` and `~/.claude`), keep sessions with a non-zero `total_cost_usd` and at least one agent whose `stage` is `qa_prompt`, de-duplicate by session id across the two directories.

**Set size actually selected on 2026-12-12:** 28 sessions, 30 `dev_prompt` agents, 46 `review_prompt` agents. `dev_prompt` includes dev-fix agents, as in the SC-4 baseline; `review_prompt` includes follow-up reviews.

Commands (run from the repository root):

```bash
MI=-Users-hoangtuan-Desktop-Projects-FSOFT-NRC-mi-portal
for c in .claude-emma .claude; do
  python3 .ai/bin/cost_report.py --projects-dir ~/$c/projects/$MI --json > "${TMPDIR:-/tmp}/mi-${c#.}.json"
done
python3 - "${TMPDIR:-/tmp}"/mi-claude-emma.json "${TMPDIR:-/tmp}"/mi-claude.json <<'PY'
import json, statistics as st, sys
seen = {}
for f in sys.argv[1:]:
    for s in json.load(open(f))["sessions"]:
        if not s["total_cost_usd"] or not any(a["stage"] == "qa_prompt" for a in s["agents"]):
            continue
        seen.setdefault(s["session"], s)
S = list(seen.values())
print("sessions", len(S))
costs = [s["total_cost_usd"] for s in S]
print("total_cost_usd sum %.2f mean %.2f" % (sum(costs), st.mean(costs)))
EXP = ("read", "search", "bash_search", "bash_read")
for stage in ("dev_prompt", "review_prompt"):
    ag = [a for s in S for a in s["agents"] if a["stage"] == stage]
    t = lambda k: sum(a["tools"][k]["calls"] for a in ag)
    u = lambda k: sum(a["tools"][k]["usd"] for a in ag)
    tc = sum(a["tool_calls"] for a in ag)
    usd = sum(a["est_usd"] for a in ag)
    ex = sum(t(k) for k in EXP)
    print(stage, "agents", len(ag), "tool_calls", tc,
          "explore %.1f%% edit %.1f%% explore/edit %.1f" % (100*ex/tc, 100*t("edit")/tc, ex/t("edit")),
          "est_usd %.2f" % usd)
    for k in EXP + ("edit", "mcp"):
        print("  %-12s calls %4d (%.1f%%) usd %.2f (%.1f%% of agent est_usd)"
              % (k, t(k), 100*t(k)/tc, u(k), 100*u(k)/usd))
    sh = [sum(a["tools"][k]["calls"] for k in EXP)/a["tool_calls"] for a in ag if a["tool_calls"]]
    print("  per-agent explore share min %.1f%% max %.1f%% median %.1f%%"
          % (100*min(sh), 100*max(sh), 100*st.median(sh)))
    print("  per-agent calls min %d max %d" % (min(a["calls"] for a in ag), max(a["calls"] for a in ag)))
    print("  agents with zero edit calls", sum(1 for a in ag if a["tools"]["edit"]["calls"] == 0))
# first review = first review_prompt agent in the session's agent order, the rest are follow-ups
fa, oa = [], []
for s in S:
    for i, a in enumerate(a for a in s["agents"] if a["stage"] == "review_prompt"):
        (fa if i == 0 else oa).append(a)
for name, ag in (("first review", fa), ("follow-up review", oa)):
    tc = sum(a["tool_calls"] for a in ag)
    ex = sum(a["tools"][k]["calls"] for a in ag for k in EXP)
    print(name, "agents", len(ag), "tool_calls", tc, "explore %.1f%%" % (100*ex/tc))
PY
```

Formulas: explore calls = `read` + `search` + `bash_search` + `bash_read` tool calls; explore share = explore calls / all tool calls of the stage's agents; edit share = `edit` calls / tool calls; explore/edit = explore calls / `edit` calls, using summed counts over the stage (an agent with zero `edit` calls has no per-agent ratio, shown `n/a`; 11 of 30 dev and 2 of 46 review agents have zero edit calls, and the aggregate ratio uses the summed counts, so there is no division by zero).

Output on 2026-12-12 (the figures used in every later section). The script's session line is `sessions 28` followed by `total_cost_usd sum 260.92 mean 9.32`, the figures section 4 uses per ticket.

| Stage | Agents | Tool calls | Explore share | Edit share | Explore/edit | `est_usd` |
|---|---|---|---|---|---|---|
| dev (`dev_prompt`) | 30 | 1,641 | 44.7% | 3.5% | 12.9 | 75.52 |
| review (`review_prompt`) | 46 | 558 | 49.3% | 8.6% | 5.7 | 16.24 |

Per-type breakdown (calls, share of the stage's tool calls, USD, share of the stage's `est_usd`):

| Type | dev calls | dev USD | review calls | review USD |
|---|---|---|---|---|
| `bash_search` | 436 (26.6%) | 19.85 (26.3%) | 124 (22.2%) | 3.86 (23.8%) |
| `read` | 133 (8.1%) | 4.62 (6.1%) | 86 (15.4%) | 3.27 (20.2%) |
| `bash_read` | 165 (10.1%) | 4.22 (5.6%) | 65 (11.6%) | 1.33 (8.2%) |
| `search` (Grep/Glob tool) | 0 | 0.00 | 0 | 0.00 |
| `edit` | 57 (3.5%) | 2.14 (2.8%) | 48 (8.6%) | 1.47 (9.1%) |
| `mcp` | 28 (1.7%) | 0.43 (0.6%) | 0 | 0.00 |
| explore total | 734 (44.7%) | 28.69 (38.0%) | 275 (49.3%) | 8.47 (52.1%) |

Per-agent spread: dev explore share 25.0% to 60.9% (median 45.7%), 7 to 127 calls per agent; review explore share 25.0% to 80.0% (median 45.5%), 4 to 23 calls per agent. The ticket's "46-80%" figure is not reproduced as a range for either stage; the review per-agent maximum (80.0%) is the only match. Review split by agent order within a session: 28 first reviews (355 tool calls, explore 50.7%) and 18 follow-up reviews (203 tool calls, explore 46.8%); this assumes `agents[]` in `cost_report.py` output is in transcript order (not verified).

Agreement with `docs/agent-flow-cost.md` "Dev exploration baseline (SC-4)": dev explore 44.7%, edit 3.5%, explore/edit 12.9, 30 agents, 1,641 tool calls, identical, so selection did not drift. Review figures are new here (SC-4 recorded dev only). The dev `mcp` calls (28) are tool calls to some MCP server in those sessions; they are not attributed to a specific server here, so they are not a gitnexus measurement. Supporting evidence, not baseline: youtube first dev agents explore 47.7% to 48.2%, explore/edit 27.0 and 6.0 (`docs/agent-flow-cost.md`).

Reading the table: dev `search` is zero, so every search goes through Bash (`grep`/`find`/`ls`) and shows up as `bash_search`, the class a graph query would replace most directly. `read` and `bash_read` return file bodies; a graph returns locations and relations, so they are only partly replaceable.

## 2. Candidate approach

**Primary: gitnexus** (the operator's local install; operator decision OQ-11 allows it for the experiment only, not as a runner dependency).

Observed here (verified): MCP tools named `query`, `context`, `impact`, `trace`, `explain`, `list_repos`, `detect_changes`, `cypher`, `rename` and others are exposed in the operator's environment; a Bash-augmenting hook reports version 1.6.12; `.gitnexus` is already in this repository's `.gitignore`; no `gitnexus` CLI is on `$PATH` in this shell (`which gitnexus` empty). Everything else about gitnexus below is **unverified** (not inspected): what each tool returns exactly, its per-query token cost, how it indexes.

How agents would consume it: the architect, developer and reviewer call the graph tools (symbol lookup, callers/callees, impact of a change) instead of chains of `grep`/`find`/`cat`. Consumption would be a prompt-level instruction in the role files, which is a possible later epic, not part of this ticket. For the experiment the graph arm only needs the tools available plus one sentence in the prompt telling the agent to prefer them (to be recorded with the run).

Can answer (unverified, expected from the tool names): where a symbol is defined, who calls it, what a change may affect, and project-wide symbol search without reading files. Cannot answer: behaviour that is not in the static structure (dynamic dispatch, string-built names, config-driven wiring), text that is not code (markdown prompts, JSON config, templates), and the content of a function body (the agent still reads it).

**Secondary: a generated repo map** (a symbol outline per file) injected into the prompt at assembly time like the files-to-touch map. No MCP dependency and no schema overhead per turn, but it answers only "what is in this file or module", not callers or impact, and it grows with the repository. Kept as the fallback if the graph experiment fails on schema overhead. The files-to-touch map already shipped gives the per-ticket version of this; the experiment does not compare against a repo map.

## 3. Index freshness strategy

All commands and staleness behaviour of gitnexus are **unverified**; the strategy below is what the experiment would require, not a description of how gitnexus works.

- **When rebuilt:** before the architect stage of a ticket, and again after each developer commit (the dev and fix stages change the code the reviewer then queries). On demand if an agent's query reports a stale index.
- **How staleness is detected:** compare the commit the index was built at (if gitnexus records one: unverified) with `git rev-parse HEAD`, and list dirty files with `git status --porcelain`. The orchestrator makes this check before dispatching a stage, or the agent's first query does; a stage whose index commit differs from `HEAD`, or whose queried files are dirty, treats the index as stale.
- **Fallback when stale or missing:** the agent uses ordinary search (`grep`/`find`/`Read`) and states in its report that the graph was not used and why. No stage fails because of the index.
- **Stale answers inside a stage:** results for files modified in the working tree during the stage are not trusted; the agent re-reads those files directly.

## 4. Expected saving

This is an estimate from assumptions; the experiment, not this section, settles the real figure. Both stages use the same method on stage-aggregate figures (section 1 table), not per agent.

**Formula.** For a stage with tool calls `T`, `bash_search` calls `B`, `read` + `bash_read` calls `R`:

- replaced calls = `B` x `r_bs` + `R` x `r_rd`
- added graph queries = replaced calls x `q`
- net calls saved = replaced calls - added queries
- cost saved (USD) = (`bash_search` USD x `r_bs` + (`read` + `bash_read`) USD x `r_rd`) x (1 - `q`), i.e. a graph query is assumed to cost what the call it replaces cost, so MCP schema overhead per turn is NOT in the figure (it is a risk, section 5, and is measured in the experiment).
- explore share after = (explore calls - replaced) / (`T` - replaced + added queries)

**Assumptions (explicit, unmeasured):**

| Assumption | Low case | High case |
|---|---|---|
| `r_bs`: share of `bash_search` calls a graph query replaces | 25% | 60% |
| `r_rd`: share of `read` + `bash_read` calls replaced (graph returns locations, body still read) | 0% | 10% |
| `q`: graph queries added per replaced call | 0.5 | 0.25 |

**Result (dev, 30 agents, 1,641 calls, 75.52 USD):**

| Case | Replaced | Added queries | Net calls saved | Explore share | Cost saved |
|---|---|---|---|---|---|
| low | 109 | 54.5 | 54.5 (3.3% of dev calls) | 44.7% to 39.4% (-5.3 pts) | 2.48 USD (3.3% of dev USD) |
| high | 291 | 72.8 | 218.5 (13.3%) | 44.7% to 31.1% (-13.6 pts) | 9.60 USD (12.7%) |

Range: dev net calls saved 3% to 13%, cost saved 3% to 13% of dev USD, `bash_search` calls down 25% to 60%, explore share down 5 to 14 points.

**Result (review, 46 agents, 558 calls, 16.24 USD):**

| Case | Replaced | Added queries | Net calls saved | Explore share | Cost saved |
|---|---|---|---|---|---|
| low | 31 | 15.5 | 15.5 (2.8% of review calls) | 49.3% to 45.0% (-4.3 pts) | 0.48 USD (3.0% of review USD) |
| high | 89.5 | 22.4 | 67.1 (12.0%) | 49.3% to 37.8% (-11.5 pts) | 2.08 USD (12.8%) |

Range: review net calls saved 3% to 12%, cost saved 3% to 13% of review USD, `bash_search` calls down 25% to 60%, explore share down 4 to 12 points.

**Review caveat.** The review aggregate mixes 28 first reviews and 18 follow-up reviews. Resumed follow-up reviewers may already explore less than fresh ones (measured split by agent order: first reviews 50.7% explore, follow-ups 46.8%; the resume policy came after this set, so this split does not isolate resumed agents), so the review range is an upper-bound-style figure for the aggregate, not a per-agent guarantee.

**Per ticket.** Over the 28 tickets (260.92 USD, mean 9.32 USD): dev saving 0.95% to 3.68% of ticket cost (0.09 to 0.34 USD per mean ticket), review 0.18% to 0.80% (0.02 to 0.07 USD), together about 1.1% to 4.5% (0.11 to 0.42 USD per mean ticket). This is below the per-session USD estimate error (about 25%), so an effect this size can only be seen in the call counts and shares, not in total USD per ticket.

**Noise rule.** `docs/agent-flow-cost.md` "Noise rule": a change smaller than the per-agent spread (dev 7 to 127 calls per agent in this set) is unproven after one ticket. The experiment (section 6) therefore compares each graph run against its own pair's control and repeats on a second pair.

## 5. Risks

- **Stale index (mitigation: section 3).** The graph returns a path, caller or symbol that no longer matches the working tree after a dev commit or an uncommitted edit. Mitigation: rebuild at stage boundaries, compare the index commit and `git status --porcelain` before dispatch, fall back to ordinary search when stale, re-read any file edited in the stage.
- **Wrong answers from a stale or incomplete graph.** A stale or partial graph can give a confident wrong callers/impact list, and a reviewer that trusts it can miss a regression or approve a wrong change. This is why the quality rule (no extra fix round, same review/QA decisions) and the "wrong answer recorded" stop condition exist, and why a graph answer is a lead to verify by reading, not a replacement for it. Dynamic or untyped code makes partial graphs more likely.
- **Index build cost.** Building and rebuilding the index at each boundary costs wall time and, if run inside an agent transcript, tokens and USD. Unmeasured; the experiment measures it (section 6 stop condition).
- **Tool-call overhead.** Each graph query is itself a tool call, and the MCP tool schemas add context to every turn, which may be re-read from cache on each call. The section 4 estimate excludes the per-turn schema cost; the experiment measures it through the first-call cache counters and the `mcp` type calls and USD. If it offsets the saving, the repo map (no schema) is the fallback.
- **Dependency and scope boundary.** gitnexus is a local, operator-installed tool; OQ-11 allows it for the experiment only. A runner, wrapper or role-file dependency on it is out of scope for this epic.
- **Sample caveats.** One operator, one project (mi-portal), fitted rates (about 25% per-session USD error), local uncommitted data, workflow version before the alias and the map.
- **Small target risk.** This repository (about 6.5k lines of Python in the runner, mostly markdown prompts) is too small for a graph to matter, so it cannot be the experiment target.

## 6. Experiment plan

Not run. Fixed before any run, so a result cannot move the goalposts.

**Target.** mi-portal (code-heavy), on the current workflow version (the `current_prompt.md` alias, files-to-touch map and resume policy in place). The 28-session baseline predates all three, so it is NOT the control: it is used only for the derivation in section 4 and for the spread figure.

**Design.** Two comparable tickets, A and B (similar-size, multi-file). Each is run twice from the same starting commit: one no-graph control run and one graph run, 4 runs in total. Run order alternates between pairs (pair A: control first, pair B: graph first) so order effects do not line up with the arm. Within a pair the graph is the only difference; any effect of the alias, the map or resumed agents is present in both arms. Cost: 4 runs is roughly 37 USD at the mean 9.32 USD per ticket, of which 2 runs (about 19 USD) are extra if the tickets were going to be built anyway.

**Compared quantity.** Per pair, the graph arm's stage-aggregate `bash_search` calls and explore share versus the same pair's control, over all `dev_prompt` agents of the run (dev-fix agents included, as in section 1) and over all `review_prompt` agents of the run (follow-up reviews included), dev and review separately, so both stages use the same stage-aggregate method as the section 4 thresholds. A graph arm with an extra fix round therefore adds that round's dev agent to the dev aggregate. The drop is expressed relative to that pair's control (percent of control calls; share points), so the cross-ticket spread (7 to 127 calls per dev agent in the 28-session set, quoted from the noise rule) cancels and no threshold is compared against that spread directly. The second pair is what answers the noise rule: a result counts only if it appears with the same sign and meets the threshold in both pairs.

**Commands and metrics.** Per run, on that run's transcript session:

```bash
python3 .ai/bin/cost_report.py --projects-dir ~/<config-dir>/projects/<mi-portal-dir> --session <session-id-prefix> --json
```

Read from `sessions[].agents[]` per stage (all `dev_prompt` agents of the run, summed; all `review_prompt` agents of the run, summed): `tool_calls`, explore share and explore/edit (formulas in section 1), `tools.bash_search.calls`, `est_usd`, `first_call_cache_write` and `first_call_cache_read` (they make the MCP schema overhead measurable), and `tools.mcp.calls` / `tools.mcp.usd` (graph-query overhead). Quality proxies: review decision and QA decision from the run's `review_report.json` / `qa_report.json`, and the number of fix rounds from `status.json` history.

**Thresholds (numeric, fixed now, each not above the upper bound of the section 4 range):**

| | Dev (all `dev_prompt` agents of the run) | Review (all `review_prompt` agents of the run) |
|---|---|---|
| (i) `bash_search` calls, minimum drop vs own control | 25% of control calls and at least 4 calls | 25% of control calls and at least 2 calls |
| (i) explore share, minimum drop vs own control | 5 points | 4 points |

The absolute floors (4 and 2 calls) equal 25% of a control count of 16 and 8, which sit near the baseline mean per ticket (dev 15.6, review 4.4 `bash_search` calls per ticket in the 28-session set), so rule (i) cannot pass or fail on one call. A pair whose control has fewer than 16 (dev) or 8 (review) `bash_search` calls for that stage is not a valid pair for that stage: that pair is discarded and re-run on another comparable ticket before the graph result is read.

(ii) Cost: per run, `dev + review` `est_usd` of the graph arm at most control x (1 + tol), `tol` = 0.05 (5%). The index build cost is counted in the graph arm when it runs inside a transcript.

(iii) Quality: the graph arm has no more fix rounds than its control, and the same final review decision and QA decision.

(iv) Pass: every one of (i) to (iii) holds in both pairs, with the same sign of effect in both. A miss in either pair is a fail.

**Stop condition.** Stop after the first pair, without running the second, if any of these holds: (a) a dev or review drop in (i) misses its threshold by more than half (that is, `bash_search` drop below 12.5% of control or below 2 calls for dev and 1 call for review, or explore share drop below 2.5 points for dev or 2 points for review); (b) a wrong answer from a stale or incorrect graph is recorded in a transcript (an agent acted on a graph answer that reading the code showed wrong); (c) the measured index build cost exceeds the pair's measured saving, where cost is the estimated USD of the build when it runs inside a transcript (unit: USD, compared to control minus graph `dev + review` `est_usd` for that pair), and when the build runs outside any transcript its cost is recorded as wall minutes and the pair stops if one build takes more than 10 minutes. Otherwise run the second pair.

**Reporting.** The result is written next to this document with the raw `--json` outputs referenced by session id, stating the date and the workflow version, and gives pass or fail per rule (i) to (iv) per pair.

## Recommendation

Recommendation: no-go

Do not spend the four experiment runs now. At the stated assumptions a graph or repo map would save about 3% to 13% of dev and review tool calls, but only about 1.1% to 4.5% of an average mi-portal ticket's cost (0.11 to 0.42 USD of 9.32 USD), which is below the roughly 25% per-session USD estimation error, while the experiment itself costs about 19 USD extra at minimum (four runs, about 37 USD), so it would take on the order of 45 to 175 tickets to pay back even if the estimate held. Against that stands the stale-index risk: a stale or partial graph can return confident wrong paths or callers, so each index rebuild and each stale-check adds cost and a failure mode, and the MCP schema overhead per turn is unmeasured and could erase the small saving. The exploration share itself (44.7% dev, 49.3% review of tool calls) is high enough that the question can be reopened if the cost goal changes to call count or latency, or if a cheaper way to run the pairs appears (for example on tickets the operator is building anyway); the plan in section 6 is ready to run unchanged then. Any runner, wrapper or role-file change to consume a graph would be a possible later epic, not part of this one.
