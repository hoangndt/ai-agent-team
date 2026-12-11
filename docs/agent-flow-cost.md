# Agent flow cost analysis

Where the money goes when a ticket runs through `/start-ticket` or `/autopilot-ticket`, which optimizations were applied, and how to re-measure. Run artifacts under `.ai/runs/` are never committed, so this file is the durable record.

## Method and caveats

- Data: Claude Code transcripts of this repository (31 sessions with a `cost-state` record, 50 sub-agent logs) plus `.ai/runs/*/status.json` histories.
- `cost-state.totalCostUSD` in each transcript is the only ground truth. Claude Code does not log USD per token class, so per-class and per-stage dollar figures use rates fitted to those totals by least squares: about 15 USD/M output, 3 USD/M cache write, 0.063 USD/M cache read, 3 USD/M uncached input. They are not list prices; per-session fit error is roughly 25%. Rankings are robust to that error (output and cache write dominate under both fitted and list-price ratios; only the cache-read share moves).
- All savings below are estimates until re-measured on a post-change run with `cost_report.py`.
- No completed `/start-epic` transcript was available (only a 0.18 USD stub). Epic cost (reported at about 15-20 USD) is not measured, only reasoned about.
- The baseline of about 7 USD per ticket comes from measured sessions (architect, dev, review, QA, distill with one or two review cycles). Reported costs up to 15 USD include larger tickets and orchestration overhead not present in every local log.

## Where the money goes

| Share | Driver | Evidence |
|---|---|---|
| 85-90% | Sub-agents (one fresh `workflow-step` per stage) | Session a0ab6f30: 7.01 total, main session 0.62, 7 sub-agents about 5.9 |
| 10-25% | Orchestrator session | 51-110 calls with 78k-122k tokens of context per call |
| By token class (sub-agents) | output about 42%, cache write about 40%, cache read about 18% | 165k output, 779k cache write, 17.2M cache read in one ticket |

Per stage (sum over measured sub-agents):

| Stage | Agents | Calls/agent | USD/agent | Share | Note |
|---|---|---|---|---|---|
| dev | 8 | 30 (max 84) | 1.23 | 34% | about 33k output per agent; 93% of turns carry exactly one tool call |
| architect | 9 | 17 | 0.89 | 27% | writes about 36 KB of markdown that every later stage re-reads |
| architect-review | 16 | 7 | 0.25 | 14% | 16 runs for 9 architects: review loops |
| review | 11 | 9 | 0.31 | 12% | diff plus full-file comment scan |
| qa | 8 | 5 | 0.19 | 5% | at the per-agent cost floor |
| distill | 8 | 4 | 0.18 | 5% | at the per-agent cost floor |
| fix rounds | 4 | 6-10 | 0.25-0.30 | 4% | |

Fix loops (status.json history of 6 recent tickets): 4 of 6 had at least one architect review, fix, re-review cycle (one had 3 reviews); 2 of 6 had dev-fix cycles. One architect cycle costs about 0.5-0.8 USD. Four of the 6 retained `request_changes` architect reviews had no `high` finding, which is the rubric working as designed (medium means material risk), so tightening it is a semantics decision, not a bug.

## Context-size hypothesis: partly confirmed, mostly refuted as the main driver

The first turn of every sub-agent already carries 41k-46k tokens before it reads its prompt file:

| Part | Size | Controlled by this repo? |
|---|---|---|
| System prompt and tool schemas | about 19k tokens | No (harness, user MCP and plugins) |
| Skill listing, deferred tools, agent listing, MCP instructions | about 13k tokens | No (user-level plugins and skills) |
| Instructions: root `CLAUDE.md` plus the `@`-imported vault overview, RTK | about 6-8k tokens | Yes |
| Generated prompt file (read in turn 1) | 14-39 KB, 4-10k tokens | Yes |

Repo-controlled context is roughly 15-25% of what a sub-agent carries. Deleting every injected vault and skill block would save about 3% of ticket cost at the fitted rates (about 10% at list cache-read prices). The vault system overview is injected twice (`CLAUDE.md` import plus `build_vault_context`), worth about 1%. The context cost that matters is not size but cache misses on the fixed baseline, below.

## Cache-baseline finding

First API call of each sub-agent: cache read 17.7k-19.5k (system prompt and tools, shared) and cache creation 23k-26k (skill listing, deferred tools, CLAUDE.md, environment, git status, first user message). That 24-26k block is the same content for every stage, yet it is paid as a cache write (about 0.075 USD) for most sub-agents: 8-10 times per ticket, 0.6-0.75 USD, 9-10% of a ticket.

It is read from cache only when the whole first user message is identical to an earlier agent's: 6 of 8 repeat dispatches of the same `Read and execute <same path>` text showed `cache_read` 41k-46k and `cache_creation` 0. The two misses coincided with a dirty working tree (the git-status snapshot in the session context changes when tracked files change). Working model, inferred from cache counters and not from documented harness behavior: prefix cache entries match only up to the end of the first user message, which embeds the stage path and the git-status snapshot.

## Optimizations

Savings are fractions of one ticket (about 7 USD), fitted rates.

| ID | Change | Est. saving | Confidence | Risk | Status |
|---|---|---|---|---|---|
| A2 | Stable per-ticket dispatch text via `.ai/runs/<TICKET>/current_prompt.md` | 3-6% | medium | low (`cmp -s` guard falls back to the stage path) | applied |
| A3 | Turn-efficiency guidance in worker agents and `developer.md` | 2-5% | low | very low | applied |
| A1 | `cost_report.py` measurement | 0 (enables verification) | high | none (read-only) | applied |
| A4 | This document | 0 (preserves the analysis) | high | none | applied |
| B1 | Effort high to medium for dev, review, architect-review | 2-3% | medium | quality, needs A/B evaluation | deferred |
| B2 | Skip distill when `## Architecture Impact` is all `none` | about 3% on such tickets | medium | changes gate semantics | deferred |
| B3 | Haiku for qa, distill, architect-review | up to about 5% | low | quality; Haiku rates unknown | deferred |
| B4 | `tools:` allow-list in `workflow-step*.md` | 1% or less once A2 lands | medium | breaks Figma/MCP use by architect prompts | deferred |
| B5 | Drop vault overview from reviewer/qa/architect-reviewer prompts; slim `CLAUDE.md` | 1-2% | high | loses context for non-Claude engines | deferred |
| B6 | Skip full re-review after a fix when only medium/low findings remain | 3-5% | low | gate semantics | deferred |
| B7 | Qualitative length discipline for architect artifacts | about 2% | low | design quality | deferred |
| B8 | Epic: Opus to Sonnet for analysis and design; measure first | unknown | none (no data) | quality | deferred |

Expected combined effect of the applied items is about 5-10% of ticket cost. No repo-side change reaches a 2x reduction: the structural drivers are agent count times the fixed baseline, output volume of architect and dev, and fix loops. Each deferred item needs an operator decision (and an A/B quality check) before it is implemented.

### Applied: how A2 works

The runner copies each ticket stage prompt to `.ai/runs/<TICKET>/current_prompt.md` right after a successful `*-prepare` (both the CLI subcommands and `next --run`). `/start-ticket` (and therefore `/autopilot-ticket`) dispatches `Read and execute .ai/runs/<TICKET>/current_prompt.md. ...`, so the first message is identical across stages. A read-only `cmp -s` guard against the stage prompt falls back to the stage path when the alias is absent or different. Epics are not covered: their tracked files change at every stage, so the git-status snapshot differs and a constant text cannot hit.

## How to re-measure

```bash
python .ai/bin/cost_report.py --projects-dir ~/.claude/projects/<cwd-with-slashes-as-dashes> --runs-dir .ai/runs
python .ai/bin/cost_report.py --session <session-id-prefix> --json
python .ai/bin/cost_report.py --rates '{"output": 15, "cache_write": 3.75, "cache_read": 0.3}'
```

Without `--projects-dir` the tool derives the directory from `$CLAUDE_CONFIG_DIR` (default `~/.claude`) and the current directory. It reads transcripts only and never writes. Per stage it reports agents, calls and USD per agent, share, and tokens by class; per agent it reports the first-call `cache_read` and `cache_creation` counters and tool calls per assistant message. Stage labels come from the prompt file named in the first message, else from the role header of the first file the agent read (so alias dispatches are still labelled), else from the sub-agent description.

### Verify A2

Run a full ticket after the change and compare the per-agent first-call `cache_creation` column. For stages whose predecessor left the tracked working tree unchanged and that use the same model, it should fall from about 24-26k tokens to a few thousand or less. Expected misses, not failures: the first stage of a ticket (cold cache); the first stage after a tracked-file change (first review after dev, anything after a dev-fix or commit); stages whose model differs from the cached predecessor; dispatches with appended resume or `Operator answered:` text; guard fallbacks. If clean-tree stages still show about 24-26k creation, record A2 as ineffective here and revert it.

## Data gaps

- No `/start-epic` transcript: measure the next epic run with `cost_report.py` before optimizing epics (notably the Opus steps for analysis and design).
- The cache mechanism above is inferred. Cache-write TTL tiers differ between config directories (5-minute versus 1-hour entries in the local data); idle gaps over 5 minutes would force a full re-write for the orchestrator and are not addressed here.
- Whether effort `medium` preserves review quality, and whether Haiku pricing and quality make QA and distill cheaper, are unmeasured.
