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

The runner copies each ticket stage prompt to `.ai/runs/<TICKET>/current_prompt.md` right after a successful `*-prepare` (both the CLI subcommands and `next --run`). `/start-ticket` (and therefore `/autopilot-ticket`) dispatches `Read and execute .ai/runs/<TICKET>/current_prompt.md. ...`, so the first message is identical across stages. A read-only `cmp -s` guard against the stage prompt falls back to the stage path when the alias is absent or different. The alias is only for new agents: a resumed agent (SendMessage for dev-fix, architect-fix or an operator-answer re-dispatch) is sent the stage prompt path plus an explicit "this prompt file changed, re-read it" sentence, because an unchanged alias path makes the agent assume the content is unchanged and skip the re-read. Epics are not covered: their tracked files change at every stage, so the git-status snapshot differs and a constant text cannot hit.

## How to re-measure

```bash
python .ai/bin/cost_report.py --projects-dir ~/.claude/projects/<cwd-with-slashes-as-dashes> --runs-dir .ai/runs
python .ai/bin/cost_report.py --session <session-id-prefix> --json
python .ai/bin/cost_report.py --rates '{"output": 15, "cache_write": 3.75, "cache_read": 0.3}'
```

Without `--projects-dir` the tool derives the directory from `$CLAUDE_CONFIG_DIR` (default `~/.claude`) and the current directory. It reads transcripts only and never writes. Per stage it reports agents, calls and USD per agent, share, and tokens by class (the tool-type and rtk-signal tables are described in their own section below); per agent it reports the first-call `cache_read` and `cache_creation` counters and tool calls per assistant message. Stage labels come from the prompt file named in the first message, else from the role header of the first file the agent read (so alias dispatches are still labelled), else from the sub-agent description.

### Verify A2

Run a full ticket after the change and compare the per-agent first-call `cache_creation` column. For stages whose predecessor left the tracked working tree unchanged and that use the same model, it should fall from about 24-26k tokens to a few thousand or less. Expected misses, not failures: the first stage of a ticket (cold cache); the first stage after a tracked-file change (first review after dev, anything after a dev-fix or commit); stages whose model differs from the cached predecessor; dispatches with appended resume or `Operator answered:` text; guard fallbacks. If clean-tree stages still show about 24-26k creation, record A2 as ineffective here and revert it.

## Tool-type breakdown and rtk retry signals

`cost_report.py` also classifies every tool call, attributes cost to the turns that issued them, and flags suspected rtk truncation and workaround patterns. Purpose: show where turns go (exploration versus editing versus testing) before deciding on a code graph, a files-to-touch map or other changes that would cut turn counts. All figures are estimates at the fitted rates and the signals are heuristics.

### How to read the new sections

Both sections are appended after the existing output (and in `--json` as the new top-level keys `tool_breakdown` and `rtk_signals`, plus per-agent and per-session `main` keys `tools` and `signals`). Existing keys and lines are unchanged. Main-session transcripts appear as the pseudo-stage `orchestrator` in these tables only; the `stages` table still excludes it.

- **Tool mix per stage**: per stage and tool type, calls, share of the stage's calls, estimated USD of the turns that issued them, and share of that cost. `no_tool` rows are turns without a tool call (cost only).
- **Explore vs edit vs test**: `expl` = read + search + bash_search + bash_read, `edit` = edit, `test` = bash_test, each as share of calls (`expl%`) and of cost (`expl$%`); `expl/edit` = explore calls divided by edit calls (`n/a` and `null` in JSON when a stage has no edit call).
- **rtk truncation / retry signals**: per stage, counts of the heuristic signals below, `susp` (suspect calls, union), `susp%` (share of the stage's calls) and `cost%` (share of the stage's attributed cost).

Type vocabulary (`TOOL_TYPES`): `read` (Read), `search` (Grep, Glob), `edit` (Edit, Write, MultiEdit, NotebookEdit), `agent` (Agent, Task, SendMessage, TaskStop, SubagentHandback), `mcp` (`mcp__*`), `other` (anything else, e.g. ToolSearch, Skill, WebFetch), and for Bash `bash_test`, `bash_git`, `bash_search`, `bash_read`, `bash_other`. A Bash command is split on `&&`, `||`, `;`, `|` and newlines (outside quotes, heredoc bodies skipped); `cd` segments, leading `VAR=x` assignments, an `rtk` / `rtk proxy` prefix and launchers (`uv run`, `poetry run`, `pipenv run`, `pnpm exec`, `npx`, `bunx`) are ignored, and a `head`/`tail`/`wc`/`sed -n` that only filters a pipe is ignored. The command takes the first matching class in priority test > git > search (`grep egrep rg ag find fd ls tree`) > read (`cat head tail sed -n read wc bat`) > other. A `cat`/`head`/`tail`/`sed -n`/`read`/`bat`/`wc` segment that redirects output to a file (`>`/`>>`, other than `/dev/null` or `2>&1`) or feeds a heredoc is a shell write and is classified `bash_other`, not `bash_read`; shell writes are therefore not counted as edits (the `edit` type is only the Edit/Write/MultiEdit/NotebookEdit tools), so edit work done through `cat > file <<EOF` or `sed -i` is under-counted in the edit share. Test commands: pytest, unittest (also `python -m pytest|unittest` with extra python flags), jest, vitest, mocha, phpunit, tox, `npm|yarn|pnpm test`, `go|cargo|dotnet|make test`, optionally behind the launchers above. Not recognized (classified `bash_other`, so `test_share` can be under-counted): other wrappers or launcher flags with values (`uv run --with x pytest`), `rtk test`, `./gradlew test`, `bundle exec rspec`, project scripts.

### Cost attribution

Each assistant turn (deduplicated by message id, last usage wins) is priced with the fitted rates and split equally over the distinct tool calls it issued. This is an approximation: the tool chosen does not drive the cost of the turn, which is mostly the re-read context. Per transcript the attributed total equals the existing `est_usd`, so shares reconcile with the other tables.

### Heuristics (all "suspected", never proven)

Each flag marks the extra call, the one that costs the additional turn. Windows are the constant `RETRY_WINDOW` = 3 calls. Pattern comparison is textual; the tool does not parse shell beyond the splitting above.

| Signal | Definition | Known limits |
|---|---|---|
| `truncated_results` | Calls whose result matches `TRUNCATION_RE` (anchored markers below) | Result text is only scanned, not retained; markers from other tools (pytest, Claude Code) count too |
| `rtk_proxy` | Bash command with any segment starting `rtk proxy` | Counts intentional uses as well as workarounds |
| `rerun_same` | Search call (Bash search, Grep, or Glob; same family) identical to one of the previous 3 calls after normalizing `rtk` prefixes | Without an extractable pattern only exact duplicates count |
| `rerun_narrower` | Same family and same extracted pattern as one of the previous 3 calls, but different path, flags, limit or added filter | "Narrower" also includes widened or merely changed variants |
| `repeat_reads` | Second and later read of a file (Read tool or `cat`/`head`/`tail`/`sed -n`/`rtk read`/`bat` on one path) in the same transcript, any range; a read after an Edit/Write of that path does not count | Paths are compared as strings (relative versus absolute differ); redirects and heredocs are only recognized in simple forms, so an unusual shell write can still look like a read; can include legitimate re-checks after a context change; dominates the suspect count in the sample |
| `retry_after_truncation` | Flagged retry call (rerun, repeat read or rtk proxy) with a truncation-marked call within the previous 3 calls | The marked call need not be the one retried |
| `suspect_calls` / `suspect_usd` | Union of `rtk_proxy`, `rerun_*` and `repeat_reads` calls (each call once) and their attributed USD | Upper-bound style indicator, not a waste measurement |

Truncation markers (`TRUNCATION_RE`, case-insensitive, anchored on purpose): `[full output:`, `[+N more]`, `... +N more|lines`, `(output|results|lines) [was|were|is|are] truncated`, `[full diff:`, `[N lines omitted]` and `output omitted`. Observed in the local transcripts: rtk `[+N more]` (13 results), rtk `[full diff: rtk git diff ...]` (6, always together with an `(N lines truncated)` or `(more changes truncated)` line), rtk `[full output: ~/Library/Application Support/rtk/tee/...]` (1), pytest `Full output truncated (N lines hidden)` (2, not rtk, kept because it also hides output), Claude Code `[... earlier output omitted; full output: /private/tmp/...]` (1). Seen in results but deliberately excluded: bare "truncated"/"omitted" in source text (`_TRUNCATION_TAIL`, `OMITTED_LEVEL`, "the design omitted a field") and `truncated to N chars` (all three hits were source or spec text). Bare-word matching would have given 30 hits against 23 anchored ones. If rtk changes its marker format, edit the constant at the top of the script.

### Measured on local transcripts

Sample: mi-portal 20 sessions with 81 sub-agents (58 labelled ticket-workflow stages, including 8 dev and 8 architect agents; the rest are ad hoc agents), and youtube-highlight-workflow 1 session with 8 sub-agents (1 dev, 2 architect; no `cost-state`). 2,482 tool results scanned. Small sample, one operator, one rtk version; the numbers will move with the local session set and are not reproducible in CI.

| Dataset and stage | Calls | Explore | Edit | Test | Explore/edit |
|---|---|---|---|---|---|
| mi-portal dev | 394 | 46.4% | 4.8% | 4.1% | 9.6 |
| mi-portal architect | 392 | 59.7% | 9.4% | 0.0% | 6.3 |
| mi-portal orchestrator | 709 | 16.8% | 2.8% | 1.0% | 6.0 |
| youtube dev | 56 | 48.2% | 1.8% | 16.1% | 27.0 |
| youtube architect | 36 | 77.8% | 11.1% | 0.0% | 7.0 |

Explore is 46-78% of dev and architect calls and 34-58% of their estimated cost, against 2-11% edit (5-30% by cost). Within explore, `bash_search` is the largest bucket for mi-portal dev (27% of calls) and architect (41%); `read` (8-10%) and `bash_read` (9-11%) follow. Shell file writes (`cat > f <<EOF`, `cat a > b`) are `bash_other`, which is 17% of mi-portal dev calls, so edit work done through the shell is not in the edit share. An earlier version counted those writes as reads and overstated mi-portal dev explore (51%), `repeat_reads` (64) and the suspect share (7.9%).

| Signal (ticket-workflow stages only) | mi-portal (1,271 calls, ~47 USD) | youtube (137 calls, ~4.8 USD) |
|---|---|---|
| Truncated results | 12 | 4 |
| Retry after truncation | 3 | 1 |
| `rtk proxy` calls | 1 | 1 |
| `rerun_same` / `rerun_narrower` | 12 / 23 | 1 / 0 |
| `repeat_reads` | 48 | 3 |
| Suspect calls (share of calls) | 84 (6.6%) | 5 (3.6%) |
| Suspect cost (share of cost) | ~4.0 USD (8.5%) | ~0.06 USD (1.3%) |

Reading: the rtk hypothesis (truncation forces retries and workarounds) is weakly supported at best. Truncated results are under 1% of results, only 4 retry calls followed one within 3 calls, and `rtk proxy` is used once per dataset in ticket stages (11 more in mi-portal orchestrator sessions). Most suspect calls are repeated reads (48 of 84 and 3 of 5), which truncation does not explain and which may be legitimate re-checks. The clearer signal is exploration volume itself: a 6-27 explore-to-edit ratio in dev and architect agents (6-10 in mi-portal), mostly search and reads. That is circumstantial support for a files-to-touch map or code graph, but this data does not show how many of those calls such a map would remove. Caveats: heuristics on short windows, equal cost split per turn, fitted rates, a single operator's sessions, and the youtube sample is a single ticket.

Re-measure:

```bash
python .ai/bin/cost_report.py --projects-dir ~/.claude/projects/<cwd-with-slashes-as-dashes> | sed -n '/Tool mix/,$p'
python .ai/bin/cost_report.py --projects-dir <dir> --json | python -c 'import json,sys; d=json.load(sys.stdin); print(json.dumps(d["rtk_signals"], indent=1))'
```

## Data gaps

- No `/start-epic` transcript: measure the next epic run with `cost_report.py` before optimizing epics (notably the Opus steps for analysis and design).
- The cache mechanism above is inferred. Cache-write TTL tiers differ between config directories (5-minute versus 1-hour entries in the local data); idle gaps over 5 minutes would force a full re-write for the orchestrator and are not addressed here.
- Whether effort `medium` preserves review quality, and whether Haiku pricing and quality make QA and distill cheaper, are unmeasured.
