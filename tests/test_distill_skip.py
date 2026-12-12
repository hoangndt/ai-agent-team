"""Distill skip when Architecture Impact is none. Run: python3 -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / ".ai" / "bin"
sys.path.insert(0, str(BIN))
sys.dont_write_bytecode = True

import ai_run  # noqa: E402
import ai_wrap  # noqa: E402
from ai_runner import cli, distill_stages  # noqa: E402

TICKET = "T-1"
SKIP_NOTE = "QA decision: pass; distill skipped: architecture impact none"
FOUR_NONE = (
    "- **Components:** none\n- **Data flows:** none\n"
    "- **Invariants/constraints:** none\n- **ADRs:** none\n"
)


def config(vault_enabled):
    return {
        "project_name": "Demo",
        "default_domain": "backend",
        "vault": {"enabled": vault_enabled},
        "git": {"base_branch": "main"},
        "domains": {"backend": {"paths": ["api/"], "skills": {}}},
    }


def run_cli(*argv):
    out = io.StringIO()
    with mock.patch.object(sys, "argv", ["ai_run.py", *argv]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = cli.main()
    return code, out.getvalue()


class PredicateTests(unittest.TestCase):
    def is_none(self, body):
        return distill_stages._impact_body_is_none(body)

    def test_single_none_variants(self):
        for body in ("none", "None.", "- none", "**none**", "`none`", "\n\nnone\n\n"):
            self.assertTrue(self.is_none(body), body)

    def test_four_none_bullets_any_order_and_markers(self):
        self.assertTrue(self.is_none(FOUR_NONE))
        self.assertTrue(self.is_none(
            "ADRs: none.\nComponents: none\nInvariants/constraints: None\nData flows: none"
        ))
        self.assertTrue(self.is_none(FOUR_NONE.replace("- ", "")))

    def test_mixed_or_incomplete_is_false(self):
        for body in (
            FOUR_NONE.replace("**ADRs:** none", "**ADRs:** ADR-007"),
            "\n".join(FOUR_NONE.splitlines()[:3]),
            FOUR_NONE + "- **Components:** none\n",
            FOUR_NONE.replace("**ADRs:** none", "**Components:** none"),
            "none\nsomething else",
            "n/a",
            "none, but X",
            FOUR_NONE.replace("**ADRs:** none", "**ADRs:** none (ok)"),
        ):
            self.assertFalse(self.is_none(body), body)

    def test_missing_or_empty_is_false(self):
        self.assertFalse(self.is_none(None))
        self.assertFalse(self.is_none(""))

    def test_body_slicer(self):
        self.assertIsNone(distill_stages._architecture_impact_body("# R\n## Other\nx"))
        self.assertEqual(
            distill_stages._architecture_impact_body("## Architecture Impact\n\nnone\n\n## Next\nx"),
            "none",
        )
        self.assertEqual(distill_stages._architecture_impact_body("## Architecture Impact\n"), "")


class FlowTests(unittest.TestCase):
    vault = True

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prev = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addCleanup(os.chdir, self.prev)
        shutil.copytree(ROOT / ".ai" / "agents", self.tmp / ".ai" / "agents")
        (self.tmp / ".ai" / "vault").mkdir()
        (self.tmp / ".ai" / "project_config.json").write_text(json.dumps(config(self.vault)))
        shutil.copy(ROOT / ".ai" / "step_models.json", self.tmp / ".ai" / "step_models.json")
        run_cli("init", TICKET, "Do the thing")
        self.run_dir = self.tmp / ".ai" / "runs" / TICKET
        for rel, body in (
            ("architect/task_spec.md", "x"),
            ("architect/design_note.md", "x"),
            ("architect/architect_review.json", json.dumps({"decision": "approve"})),
            ("review/review_report.json", json.dumps({"decision": "approve"})),
        ):
            self.write(rel, body)

    def write(self, rel, body):
        p = self.run_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)

    def report(self, impact):
        text = "# Report\n\n## Summary\nx\n"
        if impact is not None:
            text += f"\n## Architecture Impact\n\n{impact}\n"
        text += "\n## Map Deviations\n\nnone\n"
        self.write("dev/implementation_report.md", text)

    def qa(self, decision="pass"):
        self.write("qa/qa_report.json", json.dumps({
            "decision": decision, "missing_tests": [], "risks": [], "summary": "s",
        }))
        ai_run.qa_complete(TICKET)

    def status(self):
        return ai_run.load_status(TICKET)


class QaCompleteTests(FlowTests):
    def test_none_impact_skips(self):
        self.report("none")
        self.qa()
        s = self.status()
        self.assertEqual(s["distill_skipped"], {"reason": "architecture impact none"})
        self.assertEqual(s["history"][-1]["note"], SKIP_NOTE)
        self.assertEqual(
            {k: s["history"][-1][k] for k in ("stage", "status")},
            {"stage": "qa_complete", "status": "done"},
        )
        self.assertEqual((s["current_stage"], s["state"]), ("qa_complete", "ready"))
        self.assertEqual(ai_run.next_action(TICKET), "done")

    def test_four_none_bullets_skip(self):
        self.report(FOUR_NONE)
        self.qa()
        self.assertIn("distill_skipped", self.status())

    def test_real_impact_does_not_skip(self):
        for impact in ("- **Components:** new X\n- **Data flows:** none", FOUR_NONE.replace(
                "**ADRs:** none", "**ADRs:** ADR-007"), None):
            with self.subTest(impact=impact):
                self.report(impact)
                self.qa()
                s = self.status()
                self.assertNotIn("distill_skipped", s)
                self.assertEqual(s["history"][-1]["note"], "QA decision: pass")
                self.assertEqual(ai_run.next_action(TICKET), "distill-prepare")

    def test_qa_fail_and_rerun_clear_stale_field(self):
        self.report("none")
        self.qa()
        self.assertIn("distill_skipped", self.status())
        self.qa("fail")
        self.assertNotIn("distill_skipped", self.status())
        self.report("- **Components:** new X")
        self.qa()
        self.assertNotIn("distill_skipped", self.status())

    def test_missing_report_fails_closed(self):
        self.qa()
        self.assertNotIn("distill_skipped", self.status())
        self.assertFalse(ai_run.architecture_impact_is_none(TICKET))

    def test_manual_distill_not_stranded(self):
        self.report("none")
        self.qa()
        s = self.status()
        s["current_stage"] = "distill_prepare"
        ai_run.save_status(TICKET, s)
        self.assertEqual(ai_run.next_action(TICKET), "distill-complete")

    def test_ai_wrap_agrees(self):
        self.report("none")
        self.qa()
        j = ai_wrap.route(TICKET, False)
        self.assertEqual((j["kind"], j["step"]), ("done", "done"))
        self.assertEqual(j["last_history"], {"stage": "qa_complete", "status": "done"})
        hist = self.status()["history"]
        self.assertEqual(ai_wrap.fix_round("dev-fix-prepare", hist, False), 0)

        self.report("- **Components:** new X")
        self.qa()
        j = ai_wrap.route(TICKET, False)
        self.assertEqual((j["kind"], j["step"]), ("prepare", "distill-prepare"))


class VaultDisabledTests(FlowTests):
    vault = False

    def test_disabled_vault_no_field_and_done(self):
        self.report("none")
        self.qa()
        self.assertNotIn("distill_skipped", self.status())
        self.assertEqual(ai_run.next_action(TICKET), "done")

    def test_disabled_vault_ignores_field(self):
        self.report("- **Components:** new X")
        self.qa()
        s = self.status()
        s["distill_skipped"] = {"reason": "x"}
        ai_run.save_status(TICKET, s)
        self.assertEqual(ai_run.next_action(TICKET), "done")


if __name__ == "__main__":
    unittest.main()
