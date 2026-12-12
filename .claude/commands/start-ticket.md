---
description: Drive a ticket through the whole workflow in this session, one fresh sub-agent per stage
argument-hint: <TICKET> [--until <stage>]
---

You are the **orchestrator** for ticket workflow `$ARGUMENTS`. The runner (`.ai/bin/ai_run.py`) owns state; sub-agents do the stage work; you route, relay gates to the operator, and act on the runner's confirmation. Run everything from the repo root. Each stage is three calls: `stage-start`, the Agent/SendMessage dispatch, `stage-finish`.

## Parse arguments

- First token = `<TICKET>`. Optional `--until <stage>`. No other flags exist; reject anything else.
- No arguments → print usage `/start-ticket <TICKET> [--until <stage>]` and stop.
- Valid `--until` stages: `architect`, `architect-review`, `dev`, `review`, `qa`, `distill`. Other value → list valid stages and stop, executing nothing.
- `python .ai/bin/ai_wrap.py validate-id <TICKET>` must exit 0, else show its error and stop.
- If `.ai/runs/<TICKET>/status.json` does not exist → "Ticket not found. Create it with `/create-ticket`." Stop; create nothing.

## Hard rules

- You NEVER write or edit files under `.ai/runs/` or `.ai/epics/`. Only runner commands and sub-agents change run state.
- You NEVER stage, commit, or push with git.
- You NEVER use `next --run`, `--run-auto`, `--auto`, `--auto-flow`, or WezTerm. Runner steps run only through `python .ai/bin/ai_run.py stage-start <TICKET> --json [--max-fix-round N]` and `python .ai/bin/ai_run.py stage-finish <TICKET> <complete-step> --json`; never invoke a `*-prepare` or `*-complete` step by name.
- Your only routing source is `python .ai/bin/ai_run.py stage-start <TICKET> --json` (one JSON line on stdout). Run it with the maximum Bash timeout (600000 ms): `review-prepare` runs the project tests. If stdout is not valid JSON, retry once with `rtk proxy python .ai/bin/ai_run.py stage-start <TICKET> --json`; still invalid → run `python .ai/bin/ai_wrap.py next <TICKET> --json` (read-only, diagnosis only), show both raw outputs and stop. `ai_wrap.py` is never a routing source here.
- You never waive, downgrade or skip a QUESTIONS/ASSUMPTIONS/BLOCKERS item; only the operator can.
- Do not read whole prompt or report files. Gate decisions and issues come from the `stage-finish` JSON (`gates`), never from the decision files.

## JSON fields

`stage-start`: `ticket, step, kind (prepare|complete|done), ran, held, error, warnings, prompt_path, dispatch_path, dispatch, model, effort, next_complete, fix_round, missing_outputs, state, current_stage, last_history {stage,status}, reviewer_idle_s` (`reviewer_idle_s` is a whole number of seconds only on a follow-up `architect-review-prepare` / `review-prepare` (seconds since the previous review of that gate completed), else `null`; see Resume policy). `ran == true` means the prepare step already ran; `held == "fix_round_cap"` means nothing ran; `dispatch` (bool) is present only on `kind == complete`.

`stage-finish`: `ticket, step, confirmed, completed [steps run], refused, expected, error, state, current_stage, last_history {stage,status}, gates {<step>: {decision, issues, (qa) missing_tests, risks}}, distill (retry|blocked|null), distill_skipped, next`.

## Loop

Repeat until `kind == done`, an abort, or `--until` is satisfied:

1. `j = stage-start <TICKET> --json --max-fix-round 2`. The cap is a constant of 2 per gate; there is no accept-as-is option.
2. **`j.held == "fix_round_cap"`** (a `*-fix-prepare` step, nothing ran): ask via AskUserQuestion — "one extra round" / "abort". Extra round → re-call `stage-start` with `--max-fix-round` raised by one for that call only. Abort → stop and print the resume command `/start-ticket <TICKET>`.
3. **`j.ran == false` with `j.error`** (non-zero exit): the prepare failed, dispatch nothing. Show `j.error`, ask "retry prepare" / "abort". Retry = call `stage-start` again (it routes to the SAME prepare, only after the operator fixed the cause); never call `stage-finish` for it.
4. **kind == done**: confirm the last stage per "Confirm" below, report the ticket as finished (review approve, QA pass, distill done or skipped; nothing is merged or committed by you), stop.
5. **kind == prepare, `j.ran == true`**: dispatch on `j.dispatch_path` (below), pass the Report gate (mandatory, below), then run `stage-finish <TICKET> <j.next_complete> --json` and Confirm.
6. **kind == complete** (resume entry: the session died or a step failed; nothing ran). Decide from `j.last_history`, NOT from `missing_outputs`:
   - (a) `last_history == {stage: <paired prepare stage>, status: done}` → prepare ran but no complete since: ALWAYS dispatch with the resume addendum, even if `missing_outputs == []`.
   - (b) `last_history == {stage: <this complete's stage>, status: failed}` → if `missing_outputs` non-empty and `prompt_path` non-null: dispatch with resume addendum. If `missing_outputs == []`: content failure; show the runner error (status.json history note) and ask "retry complete" / "re-dispatch then complete" / "abort". No blind retry loop.
   - (c) anything else → dispatch if `prompt_path` non-null.
   - `prompt_path` null where dispatch is required → show error, ask, do not dispatch.
   - `j.dispatch == false` (unreachable until a merged review+QA stage exists): skip the dispatch and the Report gate, whose gate line already printed for the report of the agent that wrote the QA output, and run `stage-finish <TICKET> <j.step> --json` directly.
   - After the dispatch + Report gate (mandatory, below), run `stage-finish <TICKET> <j.step> --json` and Confirm. A stage whose `last_history` is `{<paired prepare>, done}` always re-dispatches (a), so a session aborted at the gate resumes at a dispatch, never at a bare complete.
7. After a stage completes (`stage-finish` confirmed), if `--until` names it, print the resume command and stop. Stage mapping: `architect` = `architect-complete`, `architect-review` = `architect-review-complete`, `dev` = `dev-complete`, `review` = `review-complete`, `qa` = `qa-complete`, `distill` = `distill-complete`. When `distill_skipped` is set, the ticket is already `done` with no distill stage: for `--until distill`, stop as done and state "distill skipped (<reason>)".
8. **Decision gates** for each step in `completed` that has a `gates` entry (`architect-review-complete`, `review-complete`, `qa-complete`; a chained `qa-complete` appears here too): read `gates.<step>.decision`. `approve`/`pass` → continue. `request_changes`/`block`/`fail` → show `issues` (severity, file, message) briefly and continue the loop: the router yields the `*-fix-prepare` step (cap check in 2). Any other value (including null) → show the raw gate entry and continue; the router decides the next step. Fix rounds and follow-up reviews follow the Resume policy below (dev-fix and architect-fix resume the agent that produced the stage; a follow-up reviewer resumes only inside the idle threshold; QA is always fresh).

A `stage-finish` run without a printed `[<step>] gate: clear` line is a protocol violation.

## Dispatch

Print `[<step>] model=<j.model> effort=<j.effort>` first. Then call the Agent tool, **foreground**, with:

- `subagent_type: workflow-step`
- `model: <j.model>`, `effort: <j.effort>`
- prompt: `Read and execute <j.dispatch_path>. Final message: the 4 labelled sections FILES WRITTEN, QUESTIONS, ASSUMPTIONS, BLOCKERS, with the literal word none when a section is empty.` Add the resume addendum when resuming: `Outputs may already be partly written; continue from current repo state, revise rather than redo.` Any `Operator answered:` text is appended after the primary prompt. `j.dispatch_path` is the per-ticket alias when the runner found it byte-identical to the stage prompt, else the stage path; the runner copies each prepared stage prompt to that alias, so the first message stays identical across stages and the cached prefix can be reused. The orchestrator never writes the alias or anything else under `.ai/runs/`; confirm completion from the `stage-finish` JSON, never from the alias.
- Resumed agents (SendMessage to a previous agent: dev-fix, architect-fix, operator-answer re-dispatch): NEVER use the alias. The alias path is unchanged from the agent's earlier read, so it would assume the content is unchanged and skip the re-read. Send `Read and execute <j.prompt_path>. This prompt file changed since you last read it; re-read it in full before acting. Final message: the 4 labelled sections FILES WRITTEN, QUESTIONS, ASSUMPTIONS, BLOCKERS, with the literal word none when a section is empty.` (the `Operator answered:` text, if any, is appended after it). The alias is for NEW agents (fresh Agent dispatches) only, including the fresh-Agent fallback of a re-dispatch.

Every stage gets a NEW agent (independent Architect/Developer/Reviewer/QA) except the resumes listed in the Resume policy. If the Agent tool rejects the `effort` parameter: switch to `subagent_type: workflow-step-medium` or `workflow-step-high` matching `j.effort` (medium → medium, high → high, else high) and warn once, visibly: "effort param unavailable, using tier agents". If those also fail, drop to model-only and warn once.

A sub-agent that errors, stalls on a permission prompt, or returns no report is a failed step: do not run `stage-finish` blindly; ask "retry dispatch" / "abort".

## Resume policy

Read `resume.reviewer_idle_seconds` from `.ai/project_config.json` once at loop start; absent, non-numeric, boolean or negative = 270 (below the 5-minute prompt-cache lifetime; raise it only for a 1-hour-cache account). Keep an agent registry in session memory only: the agent id returned by each Agent dispatch, per role (architect, architect reviewer, developer = the latest dev or dev-fix agent, reviewer). Never write ids under `.ai/runs/`.

- **MUST resume on `architect-fix-prepare` and `dev-fix-prepare`.** SendMessage to the agent that produced the stage being fixed (the architect, not the architect reviewer; the latest developer agent) with the stage-path resume dispatch from Dispatch, never the alias. The Report gate runs on its return exactly as for a fresh agent.
- **Fresh-agent fallback** (Agent tool on `j.dispatch_path`, `j.model`/`j.effort`) when SendMessage is unavailable, the agent id is unknown (new session after a crash), or SendMessage errors. Announce the fallback in one line; it is not a failure.
- **Follow-up reviews** (`architect-review-prepare` / `review-prepare` with a numeric `j.reviewer_idle_s`): resume the previous reviewer of that gate only if its id is known and `j.reviewer_idle_s < resume.reviewer_idle_seconds`; otherwise (at or above the threshold, `null`, id unknown, SendMessage unavailable or erroring) spawn a fresh reviewer. A resumed code reviewer stays under the reviewer-input rule: send only the stage-path resume message, forward no implementation report, design note or fix narrative.
- **QA is always fresh**; the distiller and epics are unchanged. The alias is never used for SendMessage.
- A resumed agent keeps the model and effort it started with (SendMessage takes none); print the stage line as `[<step>] model=<j.model> effort=<j.effort> (resumed agent keeps its own)`.
- **Revert rule (measured):** if the resumed fix agent's first-turn `cache_creation` exceeds the fresh dev-fix baseline on two tickets (resume-point procedure in `docs/agent-flow-cost.md`), flip the MUST to fresh by editing this section only and record the decision in that document.

## Report gate (mandatory, before any `*-complete`)

Run this immediately after EVERY Agent/SendMessage return: first dispatch, resume dispatch, operator-answer re-dispatch, fix-round dispatch (new agent or SendMessage), distill re-dispatch, every role. The JSON decision gate runs only after this gate is clear.

1. **Extract.** A section's value is the whole span from its label (`QUESTIONS:`, `ASSUMPTIONS:`, `BLOCKERS:`) to the next label or the end of the message, including continuation lines.
2. **Normalize** the span: trim whitespace, strip a leading `- `, strip `*`, `_`, backticks and a trailing `.`, lowercase.
3. **Fail closed.** A section is clear ONLY if the whole normalized span equals `none` (`none`, `None.`, `- none`, `**none**` are clear). Empty span, `n/a`, `none, but X`, `none` followed by any item line, or any other text is NOT clear.
4. **Malformed.** A missing label, a bare label with an empty span, or an unrecognizable report is malformed, not `none`. Print `[<step>] gate: MALFORMED`, ask "re-dispatch for a proper report" / "abort", and do not run the complete.
5. **Paused.** If any section is not clear, print `[<step>] gate: PAUSED (Q=<n> A=<n> B=<n>)` and stop: no `*-complete`, no `*-fix-prepare`, no next prepare. Show the items verbatim grouped by section, with no paraphrase and no severity judgement. Ask via AskUserQuestion:
   - "answer": the operator answers QUESTIONS and gives decisions or corrections for BLOCKERS/ASSUMPTIONS. Do not start from a blank prompt: first draft a recommendation for every paused item (QUESTIONS, BLOCKERS and ASSUMPTIONS), numbered to match the verbatim item list, each as `Recommended: <concrete answer or decision>` plus a one-line reason. A QUESTION gets a best-guess answer; an ASSUMPTION gets confirm-as-is or a suggested correction; a BLOCKER gets a concrete resolution. Draft only from the report text, the ticket/epic input and targeted read-only lookups of files an item names; never read whole prompt/report files and never write under `.ai/runs/` or `.ai/epics/`. If no safe recommendation exists, say so and name the decision the operator must make; never invent one. Print the recommendations labelled "orchestrator recommendation, not yet an answer" (additive to the verbatim items, never triage), then ask via AskUserQuestion: "use recommended" / "edit" (the operator states changes per item) / "write my own" (blank free text). Never send a recommendation without that explicit choice; only the operator-confirmed text (recommended as chosen, edited, or the operator's own) goes into the message. ALWAYS re-dispatch the same stage (SendMessage to the same agent if available, using the stage-path resume dispatch from Dispatch; else a fresh Agent on the same `prompt_path`) with: `Operator answered: <section/item → operator text>. Revise your outputs accordingly and record them under "## Operator decisions" in your own output file. JSON-output roles: rewrite the ENTIRE strict-JSON report from scratch with the answers applied (decision may change) and mention the operator decision in summary. Then give the final report again.` Re-run this gate on the new report. Never call a `*-fix-prepare` step for operator answers.
   - "accept and continue": offered ONLY when QUESTIONS and BLOCKERS are both clear (ASSUMPTIONS-only pause). The operator accepts the listed assumptions unchanged: NO re-dispatch, proceed to the complete. "answer" = change something and re-dispatch; "accept" = change nothing and proceed.
   - "abort": print `Resume with: /start-ticket <TICKET>`.
   QUESTIONS and BLOCKERS can be resolved only by "answer" or "abort".
6. **Clear.** Print `[<step>] gate: clear`, then run the complete. A complete run without a printed gate line is a protocol violation.
7. **No triage.** You never decide an item is non-blocking, minor or ignorable; you never trim, reorder or summarize items away; only the operator can waive one. You never write files to record decisions (the agent records them under `## Operator decisions`). `status.json` stays untouched until `*-complete` succeeds. Operator-accepted assumptions may appear in the one-line stage summary.

## Confirm (after EVERY `stage-finish`; exit code alone is not enough)

Act on `confirmed`, not on the exit code. `confirmed == true` means the runner re-read `status.json` after the complete and found `state != "failed"`, `current_stage` equal to the last complete run (with `-` as `_`) and `last_history == {stage: <that stage>, status: done}`; the raw `state`, `current_stage` and `last_history` it checked are echoed in the JSON. Print the stage line from them. For `kind == done` (a done route never skips the check) require `j.state != "failed"`, `j.last_history.status == "done"` and a `*_complete` `j.current_stage` from `stage-start`. Mismatch → failed-step handling, with these exceptions:

- **Refused** (`refused == true`): the step was not the routed complete and nothing ran. Show `error`/`expected`, call `stage-start` once to re-route, never retry the refused step.
- **Distill retry** (`distill == "retry"`): the runner re-prepared a compress prompt (exit non-zero, `confirmed == false`). That is NOT done. Call `stage-start` (it routes `distill-complete`), dispatch the distiller once on `j.dispatch_path` with the resume addendum, pass the Report gate, then run `stage-finish <TICKET> distill-complete` again. At most ONE distiller re-dispatch per `/start-ticket` invocation; any further `distill == "retry"` goes to the operator.
- **Distill terminal BLOCK** (`distill == "blocked"`): failed step. Show the `error`/`[BLOCK]` text and the cap-exceeded file (`.ai/runs/<TICKET>/fix/vault_cap_exceeded.md`). Ask "operator trims `system-overview.md` by hand, then retry `stage-finish <TICKET> distill-complete`" / "abort". Never report done, never loop.

**Failed-step handling** (`confirmed == false`, not covered above): show `error` and the echoed `current_stage`/`last_history`, ask "retry complete" / "re-dispatch sub-agent then complete" / "abort". "Retry complete" = run the same `stage-finish <TICKET> <step>` again. The runner has recorded `failed` in `status.json` (recoverable); a later successful complete records `done`. Never retry via `next --run`.

## Output style

One short line per stage: `[<stage>] done (<decision if any>)`. Keep your own context small: no file dumps. On abort or `--until`, print `Resume with: /start-ticket <TICKET>`.
