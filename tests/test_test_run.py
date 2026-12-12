"""Scripted test run evidence. Run: python3 -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / ".ai" / "bin"
sys.path.insert(0, str(BIN))
sys.dont_write_bytecode = True

import ai_run  # noqa: E402
import ai_wrap  # noqa: E402
from ai_runner import cli, test_run  # noqa: E402

TICKET = "T-1"


def config(domains):
    return {
        "project_name": "Demo",
        "default_domain": "backend",
        "vault": {"enabled": False},
        "git": {"base_branch": "main"},
        "domains": {name: {"paths": ["x/"], "skills": {}, **extra} for name, extra in domains.items()},
    }


def run_cli(*argv):
    out = io.StringIO()
    with mock.patch.object(sys, "argv", ["ai_run.py", *argv]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = cli.main()
    return code, out.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prev = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addCleanup(os.chdir, self.prev)
        shutil.copytree(ROOT / ".ai" / "agents", self.tmp / ".ai" / "agents")
        shutil.copy(ROOT / ".ai" / "step_models.json", self.tmp / ".ai" / "step_models.json")
        self.configure({"backend": {}})
        self.run_dir = self.tmp / ".ai" / "runs" / TICKET

    def configure(self, domains):
        (self.tmp / ".ai" / "project_config.json").write_text(json.dumps(config(domains)))

    def init(self, *extra):
        run_cli("init", TICKET, "Do the thing", *extra)
        for rel in ("architect/task_spec.md", "architect/acceptance_criteria.md",
                    "architect/assumptions.md", "dev/implementation_report.md"):
            self.write(rel, "x")

    def write(self, rel, body):
        p = self.run_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)

    def results(self):
        return (self.run_dir / "review" / "test_results.md").read_text()

    def blocks(self):
        return test_run.parse_results(self.results())


class RunTests(Base):
    def setUp(self):
        super().setUp()
        self.init()

    def run_tests(self, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            return test_run.run_review_tests(TICKET, **kw)

    def test_no_command_is_skipped(self):
        self.assertEqual(self.run_tests(), "skipped")
        [b] = self.blocks()
        self.assertEqual((b["status"], b["command"]), ("skipped", "none"))

    def test_blank_command_is_absent(self):
        self.configure({"backend": {"test_command": "   "}})
        self.assertEqual(self.run_tests(), "skipped")

    def test_pass_writes_header_fields_and_artifacts(self):
        self.configure({"backend": {"test_command": "echo hello"}})
        self.assertEqual(self.run_tests(), "passed")
        [b] = self.blocks()
        for key in ("status", "command", "exit_code", "duration_s", "head", "dirty", "domains"):
            self.assertIn(key, b)
        self.assertEqual((b["status"], b["exit_code"], b["command"]), ("passed", "0", "echo hello"))
        self.assertIn("hello", self.results())
        self.assertIn("hello", (self.run_dir / "review" / "test_output.log").read_text())
        arts = ai_run.load_status(TICKET)["artifacts"]
        self.assertIn("test_results", arts)
        self.assertIn("test_output_log", arts)

    def test_fail_records_exit_code(self):
        self.configure({"backend": {"test_command": "echo boom; exit 3"}})
        self.assertEqual(self.run_tests(), "failed")
        [b] = self.blocks()
        self.assertEqual((b["status"], b["exit_code"]), ("failed", "3"))
        self.assertIn("boom", self.results())

    def test_timeout_keeps_partial_tail_and_kills_group(self):
        self.configure({"backend": {"test_command": "echo partial; sleep 600", "test_timeout_seconds": 1}})
        started = time.monotonic()
        self.assertEqual(self.run_tests(), "timeout")
        self.assertLess(time.monotonic() - started, 15)
        [b] = self.blocks()
        self.assertEqual((b["status"], b["exit_code"]), ("timeout", "none"))
        self.assertIn("partial", self.results())
        ps = subprocess.run(["pgrep", "-f", "sleep 600"], capture_output=True, text=True)
        self.assertEqual(ps.stdout.strip(), "")

    def test_invalid_timeout_falls_back_to_default(self):
        for bad in (0, -5, True, "10", None):
            self.assertEqual(test_run._timeout_for({"test_timeout_seconds": bad}), 300)
        self.assertEqual(test_run._timeout_for({"test_timeout_seconds": 7}), 7)

    def test_multi_domain_dedup_primary_first(self):
        self.configure({
            "backend": {"test_command": "echo one"},
            "frontend": {"test_command": "echo one"},
            "infra": {"test_command": "echo two"},
        })
        run_cli("init", "T-2", "x", "--domains", "backend,frontend,infra")
        with mock.patch.object(test_run, "get_ticket_domains", return_value=["backend", "frontend", "infra"]):
            self.run_tests()
        bs = self.blocks()
        self.assertEqual([b["command"] for b in bs], ["echo one", "echo two"])
        self.assertEqual(bs[0]["domains"], "backend, frontend")

    def test_total_budget_cuts_and_skips(self):
        self.configure({
            "backend": {"test_command": "sleep 600", "test_timeout_seconds": 100},
            "other": {"test_command": "echo later"},
        })
        started = time.monotonic()
        with mock.patch.object(test_run, "get_ticket_domains", return_value=["backend", "other"]):
            self.assertEqual(self.run_tests(total_budget=2), "timeout")
        self.assertLess(time.monotonic() - started, 15)
        first, second = self.blocks()
        self.assertEqual((first["status"], first["reason"]), ("timeout", "total budget"))
        self.assertEqual((second["status"], second["reason"]), ("skipped", "total budget exhausted"))
        self.assertLess(test_run.TOTAL_BUDGET_S, 600)

    def test_tail_is_bounded(self):
        self.configure({"backend": {"test_command": "yes 0123456789 | head -n 5000"}})
        self.run_tests()
        tail = self.results().split("```\n", 1)[1].rsplit("```", 1)[0]
        self.assertLessEqual(len(tail.splitlines()), 60)
        self.assertLessEqual(len(tail), 6001)
        log = (self.run_dir / "review" / "test_output.log").read_text()
        self.assertGreaterEqual(len(log.splitlines()), 5000)

    def test_launch_error_is_error_status(self):
        self.configure({"backend": {"test_command": "echo hi"}})
        with mock.patch.object(test_run.subprocess, "Popen", side_effect=OSError("nope")):
            self.assertEqual(self.run_tests(), "error")
        [b] = self.blocks()
        self.assertEqual(b["status"], "error")
        self.assertIn("nope", b["reason"])

    def test_invalid_command_type_is_error(self):
        self.configure({"backend": {"test_command": ["a"]}})
        self.assertEqual(self.run_tests(), "error")

    def test_helper_failure_still_writes_error_block(self):
        with mock.patch.object(test_run, "_collect_entries", side_effect=RuntimeError("x")):
            self.assertEqual(self.run_tests(), "error")
        self.assertEqual(self.blocks()[0]["status"], "error")


class StageTests(Base):
    def setUp(self):
        super().setUp()
        self.init()
        self.write("architect/design_note.md", "x")
        self.write("architect/architect_review.json", json.dumps({"decision": "approve"}))

    def review_prepare(self):
        code, out = run_cli("review-prepare", TICKET)
        return code, out

    def test_failing_run_does_not_fail_or_reroute(self):
        self.configure({"backend": {"test_command": "false"}})
        code, _ = self.review_prepare()
        self.assertEqual(code, 0)
        self.assertEqual(self.blocks()[0]["status"], "failed")
        s = ai_run.load_status(TICKET)
        self.assertEqual((s["current_stage"], s["state"]), ("review_prepare", "ready"))
        self.assertEqual(ai_run.next_action(TICKET), "review-prepare")
        self.write("review/review_report.json", json.dumps({"decision": "approve"}))
        self.assertEqual(ai_run.next_action(TICKET), "review-complete")
        self.assertEqual(ai_wrap.route(TICKET, False)["step"], "review-complete")
        prompt = (self.run_dir / "review" / "review_prompt.md").read_text()
        self.assertIn("review/test_results.md", prompt)
        self.assertIn("request_changes", prompt)

    def test_failing_matches_passing_routing(self):
        self.configure({"backend": {"test_command": "true"}})
        self.write("review/review_report.json", json.dumps({"decision": "approve"}))
        self.review_prepare()
        passing = ai_run.next_action(TICKET)
        self.configure({"backend": {"test_command": "false"}})
        self.review_prepare()
        self.assertEqual(ai_run.next_action(TICKET), passing)

    def test_helper_exception_never_fails_prepare(self):
        with mock.patch.object(test_run, "_collect_entries", side_effect=RuntimeError("x")):
            code, _ = self.review_prepare()
        self.assertEqual(code, 0)
        self.write("review/review_report.json", json.dumps({"decision": "approve"}))
        self.assertEqual(ai_run.next_action(TICKET), "review-complete")

    def test_skipped_prompt_tells_reviewer_to_run_tests(self):
        self.review_prepare()
        prompt = (self.run_dir / "review" / "review_prompt.md").read_text()
        self.assertIn("no usable scripted evidence", prompt)

    def test_followup_rerun_overwrites(self):
        self.configure({"backend": {"test_command": "echo first"}})
        self.review_prepare()
        self.write("fix/previous_review_report.json", json.dumps({"decision": "request_changes"}))
        self.configure({"backend": {"test_command": "echo second"}})
        self.review_prepare()
        self.assertIn("second", self.results())
        self.assertNotIn("first", self.results())
        self.assertEqual(len(self.blocks()), 1)
        self.assertNotIn("first", (self.run_dir / "review" / "test_output.log").read_text())

    def qa_prompt(self):
        code, _ = run_cli("qa-prepare", TICKET)
        self.assertEqual(code, 0)
        return (self.run_dir / "qa" / "qa_prompt.md").read_text()

    def test_qa_does_not_run_and_references_artifact(self):
        self.configure({"backend": {"test_command": "echo ran"}})
        self.review_prepare()
        before = (self.run_dir / "review" / "test_output.log").read_text()
        self.configure({"backend": {"test_command": "echo second-run; touch ran-in-qa"}})
        prompt = self.qa_prompt()
        self.assertIn("review/test_results.md", prompt)
        self.assertEqual((self.run_dir / "review" / "test_output.log").read_text(), before)
        self.assertFalse((self.tmp / "ran-in-qa").exists())

    def test_qa_fallback_when_skipped_or_missing(self):
        self.assertIn("Run the relevant tests yourself", self.qa_prompt())
        self.review_prepare()
        self.assertIn("Run the relevant tests yourself", self.qa_prompt())

    def test_qa_unparseable_artifact_does_not_raise(self):
        self.write("review/test_results.md", "garbage\n")
        self.assertIn("Run the relevant tests yourself", self.qa_prompt())

    def test_qa_stale_head_warning(self):
        self.configure({"backend": {"test_command": "true"}})
        self.review_prepare()
        self.write("review/test_results.md", self.results().replace(
            f"head: {self.blocks()[0]['head']}", "head: aaaa1111"))
        with mock.patch.object(test_run, "current_head", return_value="bbbb2222"):
            prompt = self.qa_prompt()
        self.assertIn("aaaa1111", prompt)
        self.assertIn("bbbb2222", prompt)
        self.assertIn("stale", prompt)
        with mock.patch.object(test_run, "current_head", return_value="aaaa1111"):
            self.assertNotIn("stale", self.qa_prompt())
        with mock.patch.object(test_run, "current_head", return_value="unknown"):
            self.assertNotIn("stale", self.qa_prompt())


if __name__ == "__main__":
    unittest.main()
