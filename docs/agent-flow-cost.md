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

Type vocabulary (`TOOL_TYPES`): `read` (Read), `search` (Grep, Glob), `edit` (Edit, Write, MultiEdit, NotebookEdit), `agent` (Agent, Task, SendMessage, TaskStop, SubagentHandback), `mcp` (`mcp__*`), `other` (anything else, e.g. ToolSearch, Skill, WebFetch), and for Bash `bash_test`, `bash_git`, `bash_search`, `bash_read`, `bash_other`. A Bash command is split on `&&`, `||`, `;`, `|` and newlines (outside quotes, heredoc bodies skipped); `cd` segments, leading `VAR=x` assignments, an `rtk` / `rtk proxy` prefix and launchers (`uv run`, `poetry run`, `pipenv run`, `pnpm exec`, `npx`, `bunx`) are ignored, and a `head`/`tail`/`wc`/`sed -n` that only filters a pipe is ignored. The command takes the first matching class in priority test > git > search (`grep egrep rg ag find fd ls tree`) > read (`cat head tail sed -n read wc bat`) > other. A `cat`/`head`/`tail`/`sed -n`/`read`/`bat`/`wc` segment that redirects output to a file (`>`/`>>`, other than `/dev/null` or `2>&1`) or feeds a heredoc is a shell write and is classified `bash_other`, not `bash_read`; the `edit` type stays limited to the Edit/Write/MultiEdit/NotebookEdit tools, and shell-side edits are reported separately as the edit-like figure (see "How to read the bash_other buckets"), so `edit%` itself is unchanged. Test commands: pytest, unittest (also `python -m pytest|unittest` with extra python flags), jest, vitest, mocha, phpunit, tox, `npm|yarn|pnpm test`, `go|cargo|dotnet|make test`, optionally behind the launchers above. `bash_other` is split a second time into buckets (`OTHER_BUCKETS`, evaluated per segment of the command; a `shell_write` segment anywhere wins, otherwise the first bucket in this order that matches any segment): `shell_write` (output redirect to a real file, `tee`, `sed -i`, `perl -i`, `patch`; a heredoc alone is not a write), `script_run` (`python*`, `node`, `ruby`, `bash`/`sh`/`zsh`, `php`, `java`, `deno`, `bun`, `./x`, `go|cargo|dotnet run`), `build_pkg` (`npm|yarn|pnpm` non-test, `pip`, `make`, `gradle`, `mvn`, `tsc`, `docker`, `ruff`/`eslint`/`prettier`/`black`, `uv pip|sync|add`, `cargo build|check|clippy|fmt`, `dotnet build|restore`, `go build|vet|mod`), `media_tool` (`ffmpeg`, `ffprobe`, `yt-dlp`, `convert`, `magick`, `sox`), `fs_nav` (`mkdir`, `rm`, `cp`, `mv`, `touch`, `chmod`, `ln`, `pwd`, `stat`, `du`, `file`, `realpath`, `dirname`, `basename`, `mktemp`), `proc_env` (`ps`, `kill`, `pkill`, `lsof`, `env`, `printenv`, `export`, `which`, `type`, `date`, `uname`, `sleep`, `caffeinate`, `timeout`, `echo`/`printf` without redirect), `net_cli` (`gh`, `curl`, `wget`, `jq`) and `unknown` (everything else). The command lists are module-level constants in `cost_report.py`, so extending them is a data change. Known limits: file edits performed inside a script (`python -c "open(...).write(...)"`, `node script.js`) are invisible and stay in `script_run`; a shell write chained with a higher-priority class (`cat > f <<EOF ... && git add`, `... && pytest`) keeps the class of the existing priority and is not counted as edit-like. Not recognized (classified `bash_other`, so `test_share` can be under-counted): other wrappers or launcher flags with values (`uv run --with x pytest`), `rtk test`, `./gradlew test`, `bundle exec rspec`, project scripts.

### How to read the bash_other buckets

`bash_other` is the largest non-explore bucket in dev (see the baselines below), so it is split to show what it is made of. The split is additive: `TOOL_TYPES`, `classify_bash` and every older line and JSON key are unchanged, and the bucket calls and USD sum exactly to the `bash_other` row of the same stage.

- **Sub-rows**: under each stage's `bash_other` line in "Tool mix per stage", one indented row per non-empty bucket, prefixed with `.` (for example `.shell_write`) so it cannot be mistaken for a tool type. Columns are the same (calls, share of the stage's calls, `~USD`, share of the stage's cost), so the denominator is the stage total, not `bash_other`. `unknown` is always shown when non-empty.
- **Explore vs edit-like per stage**: `like` = edit-like calls = `edit` type calls + `shell_write` bucket calls; `like%` and `like$%` are shares of the stage's calls and cost; `expl/like` = explore calls divided by edit-like calls (`n/a` and `null` in JSON when zero). Read it next to the unchanged `edit%` and `expl/edit` columns: the gap between the two is work done through the shell.
- **Largest unknown bash_other commands per stage**: first word (basename only, never arguments) of the commands left in `unknown`, with call counts, so the remainder is named and the rules can be extended from real data. The section is omitted when no stage has an unknown command.
- **JSON**: per tool_breakdown row `other_buckets` (every bucket with `calls`, `call_share`, `usd`, `cost_share`), `edit_like_calls`, `edit_like_share`, `edit_like_cost_share`, `explore_to_edit_like` and `unknown_commands`; per agent and per `main` entry `bash_other_split` (`buckets` plus `unknown_commands`).

Bucket cost shares inherit the equal split per turn, so they are indicative. In the local data `script_run` in the orchestrator is mostly `ai_run.py` / `ai_wrap.py` calls, which is the workflow itself rather than exploration or editing.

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

Refreshed 2026-12-11 by running `cost_report.py` on `~/.claude-emma/projects/-Users-hoangtuan-Desktop-Projects-FSOFT-NRC-mi-portal` and `...-personal-youtube-highlight-workflow`. Sample: mi-portal 20 sessions (18 with a `cost-state`) with 81 sub-agents (58 labelled ticket-workflow stages, including 8 dev and 8 architect agents; the rest are ad hoc agents), and youtube-highlight-workflow 3 sessions (2 with a `cost-state`, the third is an empty stub) with 18 sub-agents, all ticket-workflow stages (3 dev, 4 architect). 3,097 tool results scanned (2,635 mi-portal, 462 youtube). Small sample, one operator, one rtk version; the numbers will move with the local session set and are not reproducible in CI. Since the previous refresh the mi-portal figures are unchanged and the youtube set grew from 1 session and 8 sub-agents to 3 sessions and 18.

| Dataset and stage | Calls | Explore | Edit | Edit-like | Test | Explore/edit | Explore/edit-like |
|---|---|---|---|---|---|---|---|
| mi-portal dev | 394 | 46.4% | 4.8% | 10.4% | 4.1% | 9.6 | 4.5 |
| mi-portal architect | 392 | 59.7% | 9.4% | 10.2% | 0.0% | 6.3 | 5.9 |
| mi-portal orchestrator | 709 | 16.8% | 2.8% | 12.1% | 1.0% | 6.0 | 1.4 |
| youtube dev | 158 | 47.5% | 5.1% | 14.6% | 17.7% | 9.4 | 3.3 |
| youtube architect | 62 | 74.2% | 12.9% | 12.9% | 0.0% | 5.8 | 5.8 |

Explore is 46-74% of dev and architect calls and 35-59% of their estimated cost, against 5-13% edit (7-24% by cost). Within explore, `bash_search` is the largest bucket for mi-portal dev (27% of calls) and architect (41%); `read` (8-10%) and `bash_read` (9-11%) follow. Shell file writes (`cat > f <<EOF`, `cat a > b`, `sed -i`) are `bash_other`; counting them as edit-like roughly doubles the dev edit share (4.8% to 10.4% mi-portal, 5.1% to 14.6% youtube) and cuts dev explore-to-edit-like to 3.3-4.5.

`bash_other` in dev, by bucket (share of the dev stage's calls / cost):

| Dataset | `bash_other` total | shell_write | script_run | build_pkg | proc_env | net_cli | unknown |
|---|---|---|---|---|---|---|---|
| mi-portal dev | 16.8% / 25.1% | 5.6% / 12.6% | 9.9% / 11.7% | 0.3% / 0.1% | 0.3% / 0.1% | 0.5% / 0.2% | 0.3% / 0.3% |
| youtube dev | 18.4% / 28.8% | 9.5% / 17.7% | 8.2% / 10.6% | 0 | 0.6% / 0.4% | 0 | 0 |

The ticket's figures (dev `bash_other` about 18% of calls and about 29% of cost) are reproduced by the youtube dataset (18.4% / 28.8%); mi-portal is a bit lower (16.8% / 25.1%). About 60% of dev `bash_other` cost is `shell_write` in the youtube data (17.7 of 28.8 points) and about half in mi-portal (12.6 of 25.1): the bucket is largely edit work done through the shell, with `script_run` (the project's own scripts and `python` one-offs) the rest. `unknown` is two calls in the whole mi-portal set (a `for` loop in the orchestrator and a `(dotnet ...` subshell in dev) and none in youtube, so the rules cover the local data; other projects will need new entries in the command sets.

| Signal (ticket-workflow stages only) | mi-portal (1,271 calls, ~47 USD) | youtube (319 calls, ~11 USD) |
|---|---|---|
| Truncated results | 12 | 5 |
| Retry after truncation | 3 | 1 |
| `rtk proxy` calls | 1 | 1 |
| `rerun_same` / `rerun_narrower` | 12 / 23 | 2 / 2 |
| `repeat_reads` | 48 | 6 |
| Suspect calls (share of calls) | 84 (6.6%) | 11 (3.4%) |
| Suspect cost (share of cost) | ~4.0 USD (8.5%) | ~0.21 USD (1.9%) |

Reading: the rtk hypothesis (truncation forces retries and workarounds) is weakly supported at best. Truncated results are under 1% of results, only 4 retry calls followed one within 3 calls, and `rtk proxy` is used once per dataset in ticket stages (11 more in mi-portal orchestrator sessions, 2 in youtube). Most suspect calls are repeated reads (48 of 84 and 6 of 11), which truncation does not explain and which may be legitimate re-checks. The clearer signal is exploration volume itself: a 6-10 explore-to-edit ratio in dev and architect agents, mostly search and reads (the youtube dev ratio is 9.4 across 3 agents; a single agent ranges from 6 to 27). That is circumstantial support for a files-to-touch map or code graph, but this data does not show how many of those calls such a map would remove. Caveats: heuristics on short windows, equal cost split per turn, fitted rates, a single operator's sessions, and the youtube sample is two tickets.

### Baselines before the files-to-touch map (recorded 2026-12-11)

Both youtube sessions are `/autopilot-ticket` runs (first message names the run id), so each session is one ticket: `1b237458` = `EPIC-001-US-010-shortlist-and-review-gate` (session total 4.96 USD), `71f3e126` = `EPIC-001-US-011-exact-clip-cutting` (6.69 USD). Neither ticket had a `## Files To Touch` map. Figures from `cost_report.py --session <prefix>` at the fitted rates; "calls" is assistant messages, "tool calls" counts all tool uses; explore share and ratios are over tool calls.

| Ticket, session, dev agent | Calls | Tool calls | ~USD (share of session) | Explore share | Explore/edit | Edit-like share | `bash_other` mix (calls) |
|---|---|---|---|---|---|---|---|
| US-010, `1b237458`, first dev agent | 48 | 56 | 2.26 (46%) | 48.2% | 27.0 | 17.9% | 13: shell_write 9, script_run 4 |
| US-011, `71f3e126`, first dev agent | 77 | 88 | 3.10 (46%) | 47.7% | 6.0 | 13.6% | 15: shell_write 5, script_run 9, proc_env 1 |
| US-011, `71f3e126`, dev-fix round agent | 14 | 14 | 0.35 (5%) | 42.9% | n/a | 7.1% | 1: shell_write 1 |

The second US-011 dev agent is the dev-fix round: it carries the `dev_prompt` label like the first, but the ticket's `status.json` history shows `dev_fix_prepare`/`dev_fix_complete` between two review rounds. Use the first dev agent as the baseline for a later comparison and treat the fix round separately. Dev is 46-52% of each ticket's cost, in line with the ticket's 47-52%. Across all three dev agents the dev stage averages 46.3 calls per agent. The US-011 first dev agent matches the ticket's quoted baseline (77 calls, 3.10 USD of 6.69 USD). The mi-portal sessions are a separate dataset, not baselines for these tickets.

### Measurement plan (not run in this ticket)

After this change is merged, run one comparable ticket (a similar-size multi-file ticket in the same project, with the architect and developer role files from this change) through `/autopilot-ticket` or `/start-ticket`, then compare against the baselines above using the commands in "How to re-measure":

1. `cost_report.py --projects-dir <dir> --session <new session prefix>`; take the dev agent's calls, explore share and explore-to-edit (and explore-to-edit-like) from the "Explore vs edit" tables and the per-agent line.
2. Read `## Map Deviations` in the ticket's `implementation_report.md` (`none` = the map held; entries = corrections; `none (no map)` = the architect omitted it) to tell a map that failed from one that was not used.
3. Expected direction if the map works: fewer dev calls per agent, a lower dev explore share and a lower explore-to-edit ratio, with `edit%` and `edit-like%` roughly flat. A rise in architect cost from the added map is expected and should stay small against the dev saving.

One ticket is anecdotal (dev calls vary from 14 to 84 per agent across the local sessions); treat a change smaller than that spread as unproven and repeat on a second ticket before drawing a conclusion. This plan is documented only; no comparable ticket was run as part of this change.

Re-measure:

```bash
python .ai/bin/cost_report.py --projects-dir ~/.claude/projects/<cwd-with-slashes-as-dashes> | sed -n '/Tool mix/,$p'
python .ai/bin/cost_report.py --projects-dir <dir> --json | python -c 'import json,sys; d=json.load(sys.stdin); print(json.dumps(d["rtk_signals"], indent=1))'
```

## Epic-002 baseline (mi-portal sample, workflow version before the alias and the map)

Baseline for the cost-efficient-workflow epic, recorded 2026-12-12. Every later ticket of the epic states its change as a percentage against the figures below and re-measures with the procedures below. All figures are local, uncommitted data (Claude transcripts and `.ai/runs` of the mi-portal project, read only), not reproducible in CI, and will move if the local session set changes. Estimated USD uses the fitted rates described in "Method and caveats" (about 25% per-session error): shares and ratios are comparable between runs, absolute USD per agent is not; per-session USD is the `cost-state` ground truth.

**Workflow-version label (applies to every figure unless marked otherwise):** "before the `current_prompt.md` alias and the files-to-touch map", mi-portal tickets run 2026-10-13 to 2026-11-26. The youtube US-010/US-011 figures in "Baselines before the files-to-touch map" are supporting evidence from a later workflow version, not baseline.

### Step 1 (shared by every mi-portal procedure): the session set

The 28 ticket sessions are not listed anywhere; this rule selects them. Run `cost_report.py --json` on both mi-portal transcript directories (the project was driven from two Claude config directories), keep sessions with a non-zero `total_cost_usd` and at least one agent whose `stage` is `qa_prompt`, and de-duplicate by session id across the two directories.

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
costs = [s["total_cost_usd"] for s in S]
print("sessions", len(S), "mean %.2f median %.2f min %.2f max %.2f sum %.2f" % (st.mean(costs), st.median(costs), min(costs), max(costs), sum(costs)))
n_pp = [sum(a["stage"].endswith("_prompt") for a in s["agents"]) for s in S]
print("prompt agents per ticket mean %.1f min %d max %d total %d" % (st.mean(n_pp), min(n_pp), max(n_pp), sum(n_pp)))
main = sum(s["main"]["est_usd"] for s in S)
mc = [s["main"]["calls"] for s in S]
print("orchestrator %.2f USD = %.1f%% of session cost; calls per ticket mean %.0f median %.0f min %d max %d" % (main, 100 * main / sum(costs), st.mean(mc), st.median(mc), min(mc), max(mc)))
qa = [a for s in S for a in s["agents"] if a["stage"] == "qa_prompt"]
print("QA agents", len(qa), "QA share of ticket %.2f%%" % (100 * sum(a["est_usd"] for a in qa) / sum(costs)))
fc = [(a["first_call_cache_write"] * 3 + a["first_call_cache_read"] * 0.063) / 1e6 / a["est_usd"] for a in qa]
print("QA first-call share of own USD median %.1f%% mean %.1f%% agents at or above 50%%: %d" % (100 * st.median(fc), 100 * st.mean(fc), sum(x >= .5 for x in fc)))
dev = [a for s in S for a in s["agents"] if a["stage"] == "dev_prompt"]
t = lambda k: sum(a["tools"][k]["calls"] for a in dev)
tc = sum(a["tool_calls"] for a in dev)
ex = sum(t(k) for k in ("read", "search", "bash_search", "bash_read"))
print("dev agents", len(dev), "tool calls", tc, "explore %.1f%% edit %.1f%% explore/edit %.1f" % (100 * ex / tc, 100 * t("edit") / tc, ex / t("edit")))
print("dev calls per agent min %d max %d" % (min(a["calls"] for a in dev), max(a["calls"] for a in dev)))
ag = [a for s in S for a in s["agents"] if a["stage"].endswith("_prompt")]
print("fresh first call over %d prompt agents: cache_write median %.1fk cache_read median %.1fk" % (len(ag), st.median(a["first_call_cache_write"] for a in ag) / 1e3, st.median(a["first_call_cache_read"] for a in ag) / 1e3))
PY
```

Output on 2026-12-12 (the figures used in every table below):

```
sessions 28 mean 9.32 median 9.38 min 3.74 max 21.18 sum 260.92
prompt agents per ticket mean 7.7 min 6 max 12 total 216
orchestrator 50.43 USD = 19.3% of session cost; calls per ticket mean 93 median 90 min 50 max 170
QA agents 30 QA share of ticket 2.55%
QA first-call share of own USD median 26.4% mean 27.9% agents at or above 50%: 1
dev agents 30 tool calls 1641 explore 44.7% edit 3.5% explore/edit 12.9
dev calls per agent min 7 max 127
fresh first call over 216 prompt agents: cache_write median 18.3k cache_read median 18.9k
```

A run of the epic analysis ("Evidence from mi-portal", `.ai/epics/epic-002-cost-efficient-workflow/analysis/epic_analysis.md`) quotes the same figures; the one difference is called out under SC-3.

### Baseline table (SC-1 to SC-7)

Source column: repo, session set and the command or file that yields the figure. "Set" = the 28-session mi-portal set from Step 1.

| SC | Baseline (mi-portal, before the alias and the map) | Source | Version label |
|---|---|---|---|
| SC-1 Total USD per ticket | mean 9.32, median 9.38 USD per ticket session, 28 sessions, range 3.74-21.18 (sum 260.92). Supporting evidence, not baseline: youtube US-010 4.96, US-011 6.69 (existing table above) | mi-portal, Set; Step 1 script, `sessions[].total_cost_usd` | before alias and map, 2026-10-13 to 2026-11-26 |
| SC-2 Fresh agent dispatches per ticket | 7.7 `*_prompt` sub-agents per ticket, min 6, max 12 (216 agents over 28 tickets) | mi-portal, Set; Step 1 script, agents whose `stage` ends `_prompt` | same |
| SC-3 Fix rounds per ticket | architect-fix 0.75 (27 over 36 tickets; 19 of 36 with at least one, max 4), dev-fix 0.50 (18; 16 of 36, max 2). Analysis quoted architect-fix 0.81 (29); see "Fix rounds" | mi-portal `.ai/runs/*/status.json`, Procedure 1 | same |
| SC-4 Dev exploration | explore 44.7% of tool calls, edit 3.5%, explore/edit 12.9 (30 dev agents, 1,641 tool calls). Supporting evidence, not baseline: youtube first dev agents explore 48.2% / 47.7%, explore/edit 27.0 / 6.0 (existing table above, not repeated) | mi-portal, Set; Step 1 script, `agents[].tools` sums, explore = read + search + bash_search + bash_read | same |
| SC-5 Orchestrator | 19.3% of session cost (50.43 of 260.92 USD), 93 calls per ticket mean (median 90, range 50-170). The 51-110 calls in "Where the money goes" is this repository's own sessions, a different dataset | mi-portal, Set; Step 1 script, `sessions[].main` | same |
| SC-6 Resumed-agent first-call cache | no resumed baseline exists. Fresh-agent first call: `cache_creation` median 18.3k, `cache_read` median 18.9k over 216 mi-portal prompt agents; 24k-26k creation in this repository (see "Cache-baseline finding") | mi-portal, Set; Step 1 script; Procedure 4 | same |
| SC-7 Quality proxy | 36 of 36 final reviews `approve`, 36 of 36 QA `pass`, `missing_tests` 0-7, `risks` 4-10, 68 low and 3 medium findings in final reviews; see "Quality proxy" | mi-portal `.ai/runs/*/review/review_report.json`, `qa/qa_report.json`, Procedure 2 | same |

SC-8 and SC-9 are not baseline figures and are not listed.

### Fix rounds (SC-3)

Procedure 1, fix rounds per ticket. Ticket set: tickets whose `status.json` history has a `qa_complete` entry with `status == "done"` (36 of the 42 mi-portal runs; the six without one are `EPIC-100631-US-010`, `EPIC-100631-US-022`, `sc-105306`, `sc-105310`, `sc-105311`, `sc-105313`).

1. Point `RUNS` at the runs directory, for example `RUNS=~/Desktop/Projects/FSOFT/NRC/mi-portal/.ai/runs`.
2. Count, per `status.json`, `history` entries with `status == "done"` and `stage` equal to `architect_fix_complete` (architect-fix) and `dev_fix_complete` (dev-fix). Always count the `*_complete` stages: `dev_fix_prepare` done entries are more numerous (25 versus 18) because a prepared fix round is not always completed.
3. Run the loop, or read the same counts from `cost_report.py ... --runs-dir "$RUNS" --json` under the `fix_loops` key (`architect_fix_complete`, `dev_fix_complete` per ticket; that command also needs an existing `--projects-dir`).

```bash
python3 - "$RUNS" <<'PY'
import glob, json, os, sys
def n(h, stage): return sum(1 for e in h if e.get("stage") == stage and e.get("status") == "done")
rows = []
for f in sorted(glob.glob(sys.argv[1] + "/*/status.json")):
    h = json.load(open(f)).get("history", [])
    if n(h, "qa_complete"):
        rows.append((n(h, "architect_fix_complete"), n(h, "dev_fix_complete")))
for i, name in enumerate(("architect-fix", "dev-fix")):
    c = [r[i] for r in rows]
    print("%s total %d per ticket %.2f tickets with >=1: %d of %d max %d" % (name, sum(c), sum(c) / len(c), sum(x > 0 for x in c), len(c), max(c)))
PY
```

Output on 2026-12-12:

```
architect-fix total 27 per ticket 0.75 tickets with >=1: 19 of 36 max 4
dev-fix total 18 per ticket 0.50 tickets with >=1: 16 of 36 max 2
```

Differing earlier figure: the epic analysis (`epic_analysis.md`, Evidence from mi-portal) quotes architect-fix 29 rounds, 0.81 per ticket. The procedure returns 27 (0.75) on the same 36 tickets; the count of tickets with at least one (19) and the maximum (4) agree, and `architect_fix_prepare` done entries are also 27. The cause of the difference is unexplained. The baseline recorded here is the reproduced 0.75 (27 rounds over 36 tickets), with the analysis figure 0.81 (29) cited beside it. The dev-fix figure (0.50) matches the analysis.

### Quality proxy (SC-7)

Procedure 2, quality proxy for a ticket (the baseline ticket set or a re-run ticket). Run it from the repository that holds the ticket:

1. Pass one or more run directories to the script (`"$RUNS"/*/` for the whole baseline set; `.ai/runs/<TICKET>/` for one re-run). Directories without a `status.json` and tickets without a `qa_complete` entry are skipped.
2. For each ticket it reads the final `review/review_report.json` (decision, issue counts by severity), `qa/qa_report.json` (decision, `len(missing_tests)`, `len(risks)`) and the fix and architect-review counts from `status.json` (Procedure 1 counts plus `architect_review_complete`).
3. Compare with the baseline below. A regression is more `medium` or `high` findings, fewer `missing_tests` plus `risks` on a comparable ticket, a non-`approve`/non-`pass` final decision, or more fix rounds.

```bash
python3 - "$RUNS"/*/ <<'PY'
import collections, json, os, sys
def n(h, stage): return sum(1 for e in h if e.get("stage") == stage and e.get("status") == "done")
dec, qad, sev, mt, rk = collections.Counter(), collections.Counter(), collections.Counter(), [], []
for d in sys.argv[1:]:
    if not os.path.exists(os.path.join(d, "status.json")):
        continue
    h = json.load(open(os.path.join(d, "status.json"))).get("history", [])
    if not n(h, "qa_complete"):
        continue
    r = json.load(open(os.path.join(d, "review/review_report.json")))
    q = json.load(open(os.path.join(d, "qa/qa_report.json")))
    s = collections.Counter(i.get("severity") for i in r["issues"])
    dec[r["decision"]] += 1; qad[q["decision"]] += 1; sev.update(s)
    mt.append(len(q["missing_tests"])); rk.append(len(q["risks"]))
    print(os.path.basename(os.path.normpath(d)), r["decision"], dict(s), q["decision"], "missing_tests", len(q["missing_tests"]), "risks", len(q["risks"]),
          "arch_fix", n(h, "architect_fix_complete"), "dev_fix", n(h, "dev_fix_complete"), "arch_reviews", n(h, "architect_review_complete"))
print("tickets", len(mt), "review", dict(dec), "qa", dict(qad), "severities", dict(sev), "missing_tests %d-%d" % (min(mt), max(mt)), "risks %d-%d" % (min(rk), max(rk)))
PY
```

Baseline over the 36 tickets (last line of the output, 2026-12-12): `tickets 36 review {'approve': 36} qa {'pass': 36} severities {'low': 68, 'medium': 3} missing_tests 0-7 risks 4-10`. Two of the 36 approvals kept a `medium` finding (3 in total). Architect-review rounds per ticket: 1-5, mean 1.75 (`architect_review_complete` done entries). All 16 tickets with a dev-fix round were triggered by a review `request_changes` with no `high` finding and 1-6 `medium` findings (the archived `fix/previous_review_report.json` of each such ticket).

### QA-stage merged-dispatch gate

Gate for the merged review+QA dispatch ticket (US-007): both (a) and (b) must hold. Definitions and figures over the 28-session set and its 30 QA agents (Step 1 output):

| Figure | Definition | Value | Threshold | Result |
|---|---|---|---|---|
| (a) QA share of a ticket | sum of `est_usd` of `qa_prompt` agents divided by sum of `total_cost_usd` of the 28 sessions | 2.55% | at least 2% | PASS |
| (b) QA first-call share of its own USD | (`first_call_cache_write` x 3 + `first_call_cache_read` x 0.063) / 1e6 divided by the agent's `est_usd`; 3 and 0.063 are the fitted USD/Mtok in `rates_usd_per_mtok` | median 26.4%, mean 27.9%; 1 of 30 agents at or above 50% | at least 50% (half of the agent's own USD) | FAIL |

The `share` column of the `stages` table in the `cost_report.py` text output divides by sub-agent cost, not ticket cost (3.4% and 3.7% for `qa_prompt` in the two directories), so it is not figure (a). A typical QA agent in the set has a median of 6 calls and 0.22 USD; its first call (median 18.3k cache write plus 18.9k cache read) costs about 0.056 USD, and later calls re-read the growing context and add cache writes.

Verdict: (a) passes and (b) fails, so the gate fails and the merged review+QA dispatch ticket (US-007) is to be closed as dropped. This is the measured result and contradicts the epic design's expectation that both hold; the thresholds and the definition of (b) are not changed here. The operator and epic flow act on the verdict; this section only records it.

Decision (US-007): dropped. Figure (b) failed (median 26.4% against at least 50%), so `review.merge_qa`, the merged `review_prepare` prompt, the `next_action` rule and the wrapper and README changes were not built, and no runner code for this ticket is merged. The A/B quality check in US-010 has no merged-dispatch flag to compare. Reopen only if a later measurement shows figure (b) at or above 50%.

### Dev exploration baseline (SC-4)

Formula: explore share = (read + search + bash_search + bash_read tool calls) / all tool calls of the dev agents; edit share = `edit`-type calls / tool calls; explore/edit = explore calls / `edit` calls; sums taken over `agents[].tools[<type>].calls` of agents with `stage == "dev_prompt"` in the Set (Step 1 script). Result: explore 44.7%, edit 3.5%, explore/edit 12.9 over 30 dev agents and 1,641 tool calls. This is above the older 20-session mi-portal table in "Measured on local transcripts" (explore 46.4%, edit 4.8%, explore/edit 9.6 for 8 dev agents) in ratio and slightly below in explore share because the sets differ; use this set as the baseline. For single-agent comparison the youtube first dev agents (explore 47.7-48.2%) are kept in "Baselines before the files-to-touch map" and not repeated here.

### Resume point and first-call cache (SC-6)

Procedure 3, locate the resume point of an agent transcript and read its first-call cache counters:

1. Agent transcripts are `<projects-dir>/<session>/subagents/agent-*.jsonl`. Pass the projects directory and a rule to the script: `dispatch` treats a user text message starting with `Read and execute` as a dispatch (the first is the fresh dispatch, the second and later are resumed dispatches); `any` is the fallback and treats any later non-meta user text message as a resume. Record which rule was used.
2. For each resumed dispatch the script prints the next assistant message's `cache_creation_input_tokens` and `cache_read_input_tokens` next to the same agent's first assistant message (the fresh baseline for that agent). Meta messages (`isMeta`) and tool results are not user text and are skipped.

```bash
python3 - ~/.claude/projects/<cwd-with-slashes-as-dashes> dispatch <<'PY'
import json, pathlib, sys
projects_dir, rule = pathlib.Path(sys.argv[1]), sys.argv[2]
n = hits = 0
for f in sorted(projects_dir.glob("*/subagents/agent-*.jsonl")):
    n += 1
    msgs = []
    for line in f.open():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        m = e.get("message") or {}
        if e.get("type") == "user" and not e.get("isMeta"):
            c = m.get("content")
            t = c if isinstance(c, str) else "".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
            if t.strip():
                msgs.append(("user", t))
        elif e.get("type") == "assistant" and m.get("usage"):
            msgs.append(("assistant", m["usage"]))
    users = [i for i, x in enumerate(msgs) if x[0] == "user" and (rule == "any" or x[1].startswith("Read and execute"))]
    if len(users) < 2:
        continue
    hits += 1
    first = next(x[1] for x in msgs if x[0] == "assistant")
    for i in users[1:]:
        u = next((x[1] for x in msgs[i:] if x[0] == "assistant"), None)
        if u is not None:
            print(f.name, "fresh", first["cache_creation_input_tokens"], first["cache_read_input_tokens"],
                  "resumed", u["cache_creation_input_tokens"], u["cache_read_input_tokens"])
print(n, "agent transcripts,", hits, "with a resume message")
PY
```

Limit measured 2026-12-12: over all 1,107 sub-agent transcripts in `~/.claude` and `~/.claude-emma` (every project), rule `dispatch` finds no agent with a second `Read and execute` message (mi-portal: 274 transcripts, none); resumed fix agents in the local data were fresh dispatches. Rule `any` matches 22 transcripts, none inspected as a workflow resume (the one read is a worker fork, not a SendMessage resume), so it is not used as a baseline. There is therefore no resumed-agent baseline; SC-6's baseline is the fresh-agent first call in the table above. The real resume message text is not known yet, which is why the fallback rule exists; once a resumed fix agent exists, check which rule found it and record it with the result.

Procedure 4, per-stage first-call baseline with `cost_report.py`:

1. Whole set: run the Step 1 script; it prints figure (a), figure (b) and the fresh first-call medians.
2. One ticket: `python3 .ai/bin/cost_report.py --projects-dir ~/<config-dir>/projects/$MI --session <session-id-prefix>`. The per-agent line shows `calls`, `~USD` and `first-call cache_read=... cache_write=...` for each stage (for example the `qa_prompt` line); apply figure (b) to those numbers by hand, and divide the `qa_prompt` `~USD` by the `total=` of the session header for figure (a). For the machine-readable form add `--json` and read `sessions[].agents[]` (`stage`, `est_usd`, `calls`, `first_call_cache_read`, `first_call_cache_write`).

Procedure 5, resumed versus fresh rule: after a ticket where a fix agent was resumed (SendMessage) instead of freshly dispatched, compare the resumed agent's first-call `cache_creation` (Procedure 3) with the fresh first-call figures above, and the whole fix round's `est_usd` with the fresh fix baseline (youtube US-011 dev-fix round agent: 0.35 USD, 14 calls, existing table; mi-portal fresh dev-fix agents can be read per ticket with Procedure 4). If a resumed fix round costs more than the fresh baseline on two tickets, flip back to fresh dispatch. No savings are claimed for resumed agents until that data exists.

### Noise rule

Dev calls vary from 14 to 84 per agent across the local sessions (the "Measurement plan" range, quoted as written and used as the rule below); the mi-portal 28-session set is wider, 7 to 127 calls over 30 dev agents (Step 1 script). A change smaller than the observed per-agent spread is unproven after one ticket: repeat it on a second comparable ticket before it counts as a result.

## Data gaps

- Whether a code graph or repo map cuts exploration calls is unmeasured; the baseline, estimate and a pre-agreed experiment are in `docs/code-graph-proposal.md` (recommendation: no-go for now).
- No `/start-epic` transcript: measure the next epic run with `cost_report.py` before optimizing epics (notably the Opus steps for analysis and design).
- The cache mechanism above is inferred. Cache-write TTL tiers differ between config directories (5-minute versus 1-hour entries in the local data); idle gaps over 5 minutes would force a full re-write for the orchestrator and are not addressed here.
- Whether effort `medium` preserves review quality, and whether Haiku pricing and quality make QA and distill cheaper, are unmeasured.
