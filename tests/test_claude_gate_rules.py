import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMANDS = [ROOT / ".claude/commands/start-ticket.md", ROOT / ".claude/commands/start-epic.md"]
AGENTS = [
    ROOT / ".claude/agents/workflow-step.md",
    ROOT / ".claude/agents/workflow-step-medium.md",
    ROOT / ".claude/agents/workflow-step-high.md",
]
LABELS = ("QUESTIONS", "ASSUMPTIONS", "BLOCKERS")
DISPATCH_SHAPE = (
    "Final message: the 4 labelled sections FILES WRITTEN, QUESTIONS, ASSUMPTIONS, "
    "BLOCKERS, with the literal word none when a section is empty."
)


def normalize(span):
    s = span.strip()
    s = re.sub(r"^-\s+", "", s)
    s = re.sub(r"[*_`]", "", s).strip()
    s = s.rstrip(".").strip()
    return s.lower()


def classify(message):
    """Return 'malformed', 'clear' or 'paused' for a full sub-agent final message."""
    labels = ("FILES WRITTEN",) + LABELS
    positions = {}
    for label in labels:
        m = re.search(rf"^{label}:", message, re.M)
        if not m:
            return "malformed"
        positions[label] = m
    spans = {}
    for label in LABELS:
        start = positions[label].end()
        later = [m.start() for lab, m in positions.items() if m.start() > positions[label].start()]
        end = min(later) if later else len(message)
        spans[label] = message[start:end]
    if any(not v.strip() for v in spans.values()):
        return "malformed"
    if all(normalize(v) == "none" for v in spans.values()):
        return "clear"
    return "paused"


def report(q="none", a="none", b="none"):
    return f"FILES WRITTEN: x\nQUESTIONS: {q}\nASSUMPTIONS: {a}\nBLOCKERS: {b}"


def body(path):
    text = path.read_text()
    return text.split("---", 2)[2]


class ClassifierTable(unittest.TestCase):
    def test_clear(self):
        for v in ("none", "None.", "NONE", "- none", "**none**", "`none`"):
            self.assertEqual(classify(report(b=v)), "clear", v)

    def test_paused(self):
        cases = [
            report(b="none, but tests could not run"),
            report(b="\n- cannot run pytest"),
            report(b="- cannot run pytest (not installed)"),
            report(b="none\n- tests failed"),
            report(b="n/a"),
            report(q="- which branch?"),
            report(a="- treated X as Y"),
        ]
        for c in cases:
            self.assertEqual(classify(c), "paused", c)

    def test_malformed(self):
        self.assertEqual(classify("FILES WRITTEN: x\nQUESTIONS: none\nASSUMPTIONS: none\nBLOCKERS:"), "malformed")
        self.assertEqual(classify("FILES WRITTEN: x\nQUESTIONS: none\nBLOCKERS: none"), "malformed")
        self.assertEqual(classify("All done, nothing to report."), "malformed")


class CommandRules(unittest.TestCase):
    def test_report_gate_present(self):
        for p in COMMANDS:
            t = p.read_text()
            with self.subTest(p.name):
                self.assertIn("## Report gate (mandatory", t)
                for label in LABELS:
                    self.assertIn(label, t)
                for marker in (
                    "to the next label or the end of the message, including continuation lines",
                    "equals `none`",
                    "Fail closed",
                    "gate: MALFORMED",
                    "gate: PAUSED (Q=<n> A=<n> B=<n>)",
                    "gate: clear",
                    "protocol violation",
                    "\"answer\"",
                    "\"accept and continue\"",
                    "\"abort\"",
                    "never decide an item is non-blocking",
                    "You never waive, downgrade or skip a QUESTIONS/ASSUMPTIONS/BLOCKERS item",
                    "fix-round dispatch (new agent or SendMessage)",
                    "re-dispatch",
                    "Operator answered:",
                ):
                    self.assertIn(marker, t, marker)

    def test_recommended_answers(self):
        for p in COMMANDS:
            t = p.read_text()
            with self.subTest(p.name):
                for marker in (
                    "`Recommended: <concrete answer or decision>`",
                    "orchestrator recommendation, not yet an answer",
                    "\"use recommended\" / \"edit\"",
                    "\"write my own\"",
                    "Never send a recommendation without that explicit choice",
                    "never read whole prompt/report files and never write under `.ai/runs/` or `.ai/epics/`",
                    "never invent one",
                ):
                    self.assertIn(marker, t, marker)

    def test_recommendation_text_shared(self):
        def segment(p):
            t = p.read_text()
            i = t.index("Do not start from a blank prompt")
            return t[i:t.index("ALWAYS re-dispatch the same stage", i)]

        self.assertEqual(segment(COMMANDS[0]), segment(COMMANDS[1]))

    def test_removed_wording(self):
        for p in COMMANDS:
            t = p.read_text()
            self.assertNotIn("ASSUMPTIONS alone do not pause", t)
            self.assertNotIn("list them in your stage summary", t)
            self.assertNotIn("(or none)", t)

    def test_dispatch_shape_identical(self):
        for p in COMMANDS:
            self.assertIn(DISPATCH_SHAPE, p.read_text(), p.name)

    def test_loop_references_gate(self):
        for p in COMMANDS:
            t = p.read_text()
            self.assertGreaterEqual(t.count("Report gate (mandatory, below)"), 2, p.name)

    def test_resume_4a_unconditional(self):
        for p in COMMANDS:
            t = p.read_text()
            self.assertIn("ALWAYS dispatch with the resume addendum", t, p.name)
            self.assertIn("even if `missing_outputs == []`", t, p.name)

    def test_distill_retry_gated_in_ticket(self):
        t = COMMANDS[0].read_text()
        self.assertIn("pass the Report gate, then run", t)
        self.assertIn("distill re-dispatch", t)


class AgentRules(unittest.TestCase):
    def test_bodies_identical(self):
        bodies = {body(p) for p in AGENTS}
        self.assertEqual(len(bodies), 1)

    def test_contract_clauses(self):
        t = body(AGENTS[0])
        for marker in (
            "`QUESTIONS`:",
            "`ASSUMPTIONS`:",
            "`BLOCKERS`:",
            "single literal word `none`",
            "A bare label with nothing after it is malformed",
            "`- ` bullet items",
            "must not live only in prose or in a report file",
            "list only NEW items",
            "no text after them",
            "material choices",
        ):
            self.assertIn(marker, t, marker)


class DispatchAliasRules(unittest.TestCase):
    NEW_AGENT = "Read and execute <j.dispatch_path>. " + DISPATCH_SHAPE
    RESUME = ("Read and execute <j.prompt_path>. This prompt file changed since you last read it; "
              "re-read it in full before acting. " + DISPATCH_SHAPE)

    def start_ticket(self):
        return (ROOT / ".claude/commands/start-ticket.md").read_text()

    def test_start_ticket_dispatches_on_dispatch_path_without_cmp(self):
        t = self.start_ticket()
        self.assertIn(self.NEW_AGENT, t)
        self.assertEqual(t.count(self.NEW_AGENT), 1)
        self.assertNotIn("cmp -s", t)
        self.assertNotIn("Read and execute .ai/runs/<TICKET>/current_prompt.md", t)
        self.assertEqual(t.count("Read and execute <prompt_path>"), 0)
        self.assertEqual(t.count("Read and execute <j.prompt_path>"), 1)
        self.assertIn("never writes the alias or anything else under `.ai/runs/`", t)
        self.assertIn("confirm completion from the `stage-finish` JSON", t)

    def test_resumed_agents_use_stage_path_not_alias(self):
        t = self.start_ticket()
        self.assertIn(self.RESUME, t)
        self.assertIn("NEVER use the alias", t)
        self.assertIn("The alias is for NEW agents", t)
        self.assertIn("stage-path resume dispatch", t)

    def test_resume_policy_must_and_fallbacks(self):
        t = self.start_ticket()
        for marker in (
            "## Resume policy",
            "**MUST resume on `architect-fix-prepare` and `dev-fix-prepare`.**",
            "SendMessage to the agent that produced the stage being fixed",
            "with the stage-path resume dispatch from Dispatch, never the alias",
            "when SendMessage is unavailable, the agent id is unknown (new session after a crash), or SendMessage errors",
            "Never write ids under `.ai/runs/`",
            "The alias is never used for SendMessage.",
        ):
            self.assertIn(marker, t, marker)

    def test_resume_policy_reviewer_threshold_and_qa(self):
        t = self.start_ticket()
        for marker in (
            "`resume.reviewer_idle_seconds`",
            "absent, non-numeric, boolean or negative = 270",
            "only if its id is known and `j.reviewer_idle_s < resume.reviewer_idle_seconds`",
            "forward no implementation report, design note or fix narrative",
            "**QA is always fresh**",
            "Revert rule (measured)",
            "exceeds the fresh dev-fix baseline on two tickets",
        ):
            self.assertIn(marker, t, marker)

    def test_reviewer_idle_s_documented_and_absolute_new_agent_rule_gone(self):
        t = self.start_ticket()
        self.assertNotIn("reserved; ignore it", t)
        self.assertNotIn("reviewers and QA always get a fresh agent", t)
        self.assertNotIn("Every stage gets a NEW agent (independent Architect/Developer/Reviewer/QA). If", t)
        self.assertIn("whole number of seconds only on a follow-up", t)
        self.assertIn("Run this immediately after EVERY Agent/SendMessage return", t)

    def test_epic_command_has_no_resume_policy(self):
        t = (ROOT / ".claude/commands/start-epic.md").read_text()
        self.assertNotIn("Resume policy", t)
        self.assertNotIn("reviewer_idle_s", t)

    def test_start_ticket_runs_the_driver(self):
        t = self.start_ticket()
        for marker in (
            "python .ai/bin/ai_run.py stage-start <TICKET> --json",
            "maximum Bash timeout (600000 ms)",
            "stage-finish <TICKET> <j.next_complete> --json",
            "Act on `confirmed`, not on the exit code",
            "A `stage-finish` run without a printed `[<step>] gate: clear` line is a protocol violation.",
            "`j.held == \"fix_round_cap\"`",
            "`--max-fix-round` raised by one",
            "`gates.<step>.decision`",
            "`j.dispatch == false`",
            "`distill == \"retry\"`",
            "`distill == \"blocked\"`",
            "`refused == true`",
        ):
            self.assertIn(marker, t, marker)
        for step in ("`stage-start`", "`stage-finish`"):
            self.assertGreaterEqual(t.count(step), 3)

    def test_start_ticket_forbids_runner_bypass_and_wrap_routing(self):
        t = self.start_ticket()
        hard = t.split("## Hard rules")[1].split("\n## ")[0]
        self.assertIn("NEVER use `next --run`", hard)
        self.assertIn("never invoke a `*-prepare` or `*-complete` step by name", hard)
        self.assertIn("`ai_wrap.py` is never a routing source here", hard)
        self.assertNotIn("ai_wrap.py next <TICKET> --json` (read-only, one JSON line)", t)

    def test_report_gate_section_is_before_stage_finish_and_unchanged_in_shape(self):
        t = self.start_ticket()
        self.assertLess(t.index("## Report gate (mandatory"), t.index("## Confirm"))
        self.assertIn("Print `[<step>] gate: clear`, then run the complete.", t)

    def test_ticket_status_stays_read_only(self):
        t = (ROOT / ".claude/commands/ticket-status.md").read_text()
        self.assertIn("Read-only: modify nothing.", t)
        self.assertIn("never `ai_run.py stage-start`", t)
        self.assertIn("Continue with: /start-ticket <TICKET>", t)

    def test_other_commands_hold_no_ticket_dispatch_string(self):
        for name in ("autopilot-ticket", "create-ticket"):
            t = (ROOT / f".claude/commands/{name}.md").read_text()
            self.assertNotIn("Read and execute", t, name)
            self.assertNotIn("current_prompt", t, name)

    def test_start_epic_keeps_stage_path_dispatch(self):
        t = (ROOT / ".claude/commands/start-epic.md").read_text()
        self.assertIn("Read and execute <prompt_path>.", t)
        self.assertNotIn("current_prompt", t)


class EfficiencyBlockRules(unittest.TestCase):
    def test_block_present_in_every_worker_agent(self):
        for p in AGENTS:
            t = body(p)
            self.assertEqual(t.count("## Efficiency"), 1, p.name)
            for marker in (
                "Read the prompt file once",
                "independent reads, searches and commands in a single turn",
                "offset/limit",
                "narrowest relevant test first and the full suite once after your last edit",
            ):
                self.assertIn(marker, t, f"{p.name}: {marker}")
            block = t[t.index("## Efficiency"):t.index("## Final report rules")]
            for banned in ("at most", "no more than", "maximum number"):
                self.assertNotIn(banned, block)
            self.assertFalse(re.search(r"\d", block), p.name)


if __name__ == "__main__":
    unittest.main()
