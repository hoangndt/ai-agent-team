"""Reviewer/QA input independence and the dev-complete Verification Evidence check.

Run: python3 -m unittest discover -s tests
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_test_run import Base, ROOT, TICKET, run_cli  # noqa: E402  (also puts .ai/bin on sys.path)
import ai_run  # noqa: E402
from ai_runner import context  # noqa: E402

EXCLUDED = (
    "implementation_report.md", "design_note.md", "architect_review.json", "architect_prompt.md",
    "dev_prompt.md", "dev_fix_prompt.md", "qa_fix_context.md", "changed_files.txt", "git_diff.patch",
)
LISTED = ("task_spec.md", "acceptance_criteria.md", "assumptions.md", "input/input.md", "test_results.md")
EVIDENCE = "### Commands\n- unittest: 3 passed\n- CHANGED-FILE-MARKER a.py\n"
IMPACT = "- **Components:** IMPACT-MARKER changed"


def report(evidence=EVIDENCE, extra=""):
    text = "# Report\n\n## Summary\nSECRET-REASONING why we did it\n\n"
    if evidence is not None:
        text += f"## Verification Evidence\n\n{evidence}\n"
    text += f"## Architecture Impact\n\n{IMPACT}\n\n## Map Deviations\n\nnone\n"
    return text + extra


class PromptBase(Base):
    def setUp(self):
        super().setUp()
        self.init()
        for rel in ("architect/design_note.md", "architect/architect_review.json"):
            self.write(rel, "x")
        self.write("dev/implementation_report.md", report())

    def review_prompt(self):
        code, out = run_cli("review-prepare", TICKET)
        self.assertEqual(code, 0, out)
        self.last_out = out
        return (self.run_dir / "review" / "review_prompt.md").read_text()

    def qa_prompt(self):
        code, out = run_cli("qa-prepare", TICKET)
        self.assertEqual(code, 0, out)
        self.last_out = out
        return (self.run_dir / "qa" / "qa_prompt.md").read_text()

    def assertNeutral(self, prompt):
        for name in LISTED:
            self.assertIn(name, prompt)
        for name in EXCLUDED:
            self.assertNotIn(name, prompt, name)
        self.assertIn("## Verification Evidence", prompt)
        self.assertIn("CHANGED-FILE-MARKER", prompt)
        self.assertIn("IMPACT-MARKER", prompt)
        self.assertNotIn("SECRET-REASONING", prompt)
        self.assertNotIn("independence rule could not be applied", prompt.lower())


class ReviewPromptTests(PromptBase):
    def test_normal(self):
        self.assertNeutral(self.review_prompt())

    def test_followup_lists_previous_review_and_fix_context(self):
        self.write("fix/previous_review_report.json", json.dumps({"decision": "request_changes"}))
        self.write("fix/review_fix_context.md", "ctx")
        self.write("fix/qa_fix_context.md", "qa ctx")
        prompt = self.review_prompt()
        self.assertNeutral(prompt)
        self.assertIn("previous_review_report.json", prompt)
        self.assertIn("review_fix_context.md", prompt)

    def test_legacy_report_lists_whole_report(self):
        self.write("dev/implementation_report.md", report(evidence=None))
        prompt = self.review_prompt()
        self.assertIn("[WARN]", self.last_out)
        self.assertIn("## Verification Evidence", self.last_out)
        self.assertIn("implementation_report.md", prompt)
        self.assertIn("independence rule could not be applied", prompt.lower())
        self.assertNotIn("Developer-reported neutral slices", prompt)

    def test_updated_evidence_replaces_old(self):
        self.review_prompt()
        self.write("dev/implementation_report.md", report(evidence="### Commands\n- NEW-EVIDENCE ok\n"))
        prompt = self.review_prompt()
        self.assertIn("NEW-EVIDENCE", prompt)
        self.assertNotIn("CHANGED-FILE-MARKER", prompt)

    def test_slice_ends_at_next_h2(self):
        self.write("dev/implementation_report.md", report(extra="\n## Fix Round 1\nLATER-ROUND-TEXT\n"))
        self.assertNotIn("LATER-ROUND-TEXT", self.review_prompt())

    def test_missing_report_still_fails(self):
        (self.run_dir / "dev" / "implementation_report.md").unlink()
        code, _ = run_cli("review-prepare", TICKET)
        self.assertNotEqual(code, 0)

    def test_missing_assumptions_still_fails(self):
        (self.run_dir / "architect" / "assumptions.md").unlink()
        code, _ = run_cli("review-prepare", TICKET)
        self.assertNotEqual(code, 0)


class QaPromptTests(PromptBase):
    def test_normal(self):
        prompt = self.qa_prompt()
        self.assertNeutral(prompt)
        self.assertIn("Test evidence", prompt)

    def test_legacy_report_lists_whole_report(self):
        self.write("dev/implementation_report.md", report(evidence=None))
        prompt = self.qa_prompt()
        self.assertIn("[WARN]", self.last_out)
        self.assertIn("implementation_report.md", prompt)
        self.assertIn("independence rule could not be applied", prompt.lower())


class CompleteTests(PromptBase):
    def complete(self, step):
        ai_run.update_stage(TICKET, step)
        return getattr(ai_run, step)

    def test_pass_with_both_sections(self):
        ai_run.dev_complete(TICKET)
        ai_run.dev_fix_complete(TICKET)

    def test_fails_without_or_with_empty_evidence(self):
        for body in (report(evidence=None), report(evidence="")):
            self.write("dev/implementation_report.md", body)
            for fn in (ai_run.dev_complete, ai_run.dev_fix_complete):
                with self.assertRaises(ValueError) as cm:
                    fn(TICKET)
                self.assertIn("## Verification Evidence", str(cm.exception))

    def test_architecture_impact_failure_unchanged(self):
        self.write("dev/implementation_report.md", "## Verification Evidence\n\nx\n")
        for fn in (ai_run.dev_complete, ai_run.dev_fix_complete):
            with self.assertRaises(ValueError) as cm:
                fn(TICKET)
            self.assertIn("## Architecture Impact", str(cm.exception))

    def test_subsection_counts_as_content(self):
        self.write("dev/implementation_report.md", report(evidence="### Only a subsection\ntext\n"))
        ai_run.dev_complete(TICKET)


class SectionBodyTests(unittest.TestCase):
    def test_slicing(self):
        text = "## A\nx\n### sub\ny\n## B\nz\n"
        self.assertEqual(context.section_body(text, "## A"), "x\n### sub\ny")
        self.assertIsNone(context.section_body(text, "## C"))
        self.assertEqual(context.section_body("## A\n\n## B\n", "## A"), "")


class RoleFileTests(unittest.TestCase):
    RULE = "INPUT INDEPENDENCE RULE"

    def role(self, name):
        return (ROOT / ".ai" / "agents" / f"{name}.md").read_text()

    def test_reviewer_and_qa_rules(self):
        for name in ("reviewer", "qa"):
            text = self.role(name)
            self.assertIn(self.RULE, text, name)
            self.assertIn("Judge the diff against the criteria, not the developer's reasoning", text, name)
            self.assertIn("Do not open the implementation report", text, name)
            self.assertIn("not enforced by the runner", text, name)
            self.assertIn("Architecture Impact plausibility check", text, name)
            for reason in ("the diff is the artifact itself", "task spec and acceptance criteria",
                           "the assumptions file holds requirement-level unknowns",
                           "the ticket input file is the original ticket text",
                           "test results are produced by the runner",
                           "Verification Evidence holds neutral facts", "Architecture Impact is a delta statement"):
                self.assertIn(reason, text, f"{name}: {reason}")
            for banned in EXCLUDED:
                self.assertNotIn(banned, text, f"{name}: {banned}")

    def test_context_pack_contract(self):
        template = (ROOT / ".ai" / "templates" / "design_note.md").read_text()
        order = [template.index(h) for h in ("## Files To Touch", "## Context Pack", "### Key Signatures",
                                             "### Patterns To Reuse", "### Rejected Options")]
        self.assertEqual(order, sorted(order))
        self.assertIn("CONTEXT PACK", self.role("architect"))
        self.assertIn("never `request_changes` on its own", self.role("architect_reviewer"))
        dev = self.role("developer")
        self.assertIn("Neutral facts only", dev)
        self.assertIn("update it in place", dev)
        self.assertIn("## Context Pack", dev)


if __name__ == "__main__":
    unittest.main()
