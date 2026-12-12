"""stage-start / stage-finish driver. Run: python3 -m unittest discover -s tests"""
import ast
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / ".ai" / "bin"
sys.path.insert(0, str(BIN))
sys.dont_write_bytecode = True

import ai_run  # noqa: E402
import ai_wrap  # noqa: E402
from ai_runner import cli, driver  # noqa: E402

TICKET = "T-1"
REPORT = "# Report\n\n## Summary\nx\n\n## Architecture Impact\n\nnone\n\n## Verification Evidence\nx\n"


def config(vault=False, overview_cap=200):
    return {
        "project_name": "Demo",
        "default_domain": "backend",
        "vault": {"enabled": vault, "overview_cap_lines": overview_cap},
        "git": {"base_branch": "main"},
        "domains": {"backend": {"paths": ["api/"], "skills": {}}},
    }


def run_cli(*argv):
    """In-process cli.main; returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "argv", ["ai_run.py", *argv]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main()
    return code, out.getvalue(), err.getvalue()


class DriverCase(unittest.TestCase):
    vault = False
    overview_cap = 200

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prev = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addCleanup(os.chdir, self.prev)
        shutil.copytree(ROOT / ".ai" / "agents", self.tmp / ".ai" / "agents")
        if self.vault:
            (self.tmp / ".ai" / "vault").mkdir()
        (self.tmp / ".ai" / "project_config.json").write_text(
            json.dumps(config(self.vault, self.overview_cap)))
        shutil.copy(ROOT / ".ai" / "step_models.json", self.tmp / ".ai" / "step_models.json")
        run_cli("init", TICKET, "Do the thing")
        self.run_dir = self.tmp / ".ai" / "runs" / TICKET

    def write(self, rel, body):
        p = self.run_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body if isinstance(body, str) else json.dumps(body))

    def architect_outputs(self):
        for name in ("task_spec", "design_note", "acceptance_criteria", "assumptions"):
            self.write(f"architect/{name}.md", f"{name} body")

    def approved_architect(self):
        self.architect_outputs()
        self.write("architect/architect_review.json", {"decision": "approve", "issues": []})
        ai_run.complete_stage(TICKET, "architect_review_complete", "Architect reviewer decision: approve")

    def set_stage(self, stage, state="ready"):
        ai_run.update_stage(TICKET, stage, state)

    def status_bytes(self):
        return (self.run_dir / "status.json").read_bytes()

    def start(self, *extra):
        code, out, _ = run_cli("stage-start", TICKET, "--json", *extra)
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        return code, json.loads(out)

    def finish(self, step):
        code, out, _ = run_cli("stage-finish", TICKET, step, "--json")
        self.assertEqual(len(out.strip().splitlines()), 1, out)
        return code, json.loads(out)

    def merged_state(self, qa_report=True):
        """Approved architect, review report written (review-complete routed), QA output optionally present."""
        self.approved_architect()
        self.write("dev/implementation_report.md", REPORT)
        self.write("review/review_report.json", {"decision": "approve", "issues": [{"severity": "low"}]})
        if qa_report:
            self.write("qa/qa_report.json", {"summary": "s", "missing_tests": ["m"], "risks": ["r"]})
        self.set_stage("review_prepare")


class StageStartTests(DriverCase):
    def test_prepare_runs_and_returns_route_plus_extras(self):
        code, j = self.start()
        self.assertEqual(code, 0)
        wrap = ai_wrap.route(TICKET, False)
        for key in wrap:
            self.assertIn(key, j)
        self.assertTrue(j["ran"])
        self.assertIsNone(j["reviewer_idle_s"])
        self.assertEqual((j["kind"], j["step"]), ("prepare", "architect-prepare"))
        self.assertEqual(j["prompt_path"], f".ai/runs/{TICKET}/architect/architect_prompt.md")
        self.assertTrue((self.tmp / j["prompt_path"]).is_file())
        self.assertEqual(j["dispatch_path"], f".ai/runs/{TICKET}/current_prompt.md")
        self.assertEqual((self.run_dir / "current_prompt.md").read_bytes(),
                         (self.tmp / j["prompt_path"]).read_bytes())
        self.assertEqual(j["current_stage"], "architect_prepare")
        self.assertEqual(j["last_history"], {"stage": "architect_prepare", "status": "done"})

    def test_dispatch_path_falls_back_when_alias_differs(self):
        self.start()
        (self.run_dir / "current_prompt.md").write_text("different")
        self.assertEqual(driver._dispatch_path(TICKET, f".ai/runs/{TICKET}/architect/architect_prompt.md"),
                         f".ai/runs/{TICKET}/architect/architect_prompt.md")
        (self.run_dir / "current_prompt.md").unlink()
        self.assertEqual(driver._dispatch_path(TICKET, f".ai/runs/{TICKET}/architect/architect_prompt.md"),
                         f".ai/runs/{TICKET}/architect/architect_prompt.md")

    def test_prepare_publishes_alias_for_dev_prepare(self):
        self.approved_architect()
        code, j = self.start()
        self.assertEqual((code, j["step"], j["ran"]), (0, "dev-prepare", True))
        self.assertEqual((self.run_dir / "current_prompt.md").read_bytes(),
                         ai_run.dev_prompt_path(TICKET).read_bytes())

    def test_prompt_path_refreshed_after_failed_prepare_retry(self):
        # failed dev-fix-prepare (no review/QA report) routes with prompt_path null
        self.architect_outputs()
        self.assertEqual(run_cli("dev-fix-prepare", TICKET)[0], 1)
        self.assertIsNone(ai_wrap.route(TICKET, False)["prompt_path"])
        self.write("review/review_report.json", {"decision": "request_changes", "issues": []})
        code, j = self.start()
        self.assertEqual((code, j["step"], j["ran"]), (0, "dev-fix-prepare", True))
        self.assertEqual(j["prompt_path"], f".ai/runs/{TICKET}/fix/dev_fix_prompt.md")
        self.assertEqual(j["last_history"], {"stage": "dev_fix_prepare", "status": "done"})

    def test_complete_route_runs_nothing(self):
        self.start()
        self.write("architect/task_spec.md", "x")
        before = self.status_bytes()
        code, j = self.start()
        self.assertEqual(code, 0)
        self.assertEqual((j["kind"], j["step"], j["ran"]), ("complete", "architect-complete", False))
        self.assertIs(j["dispatch"], True)
        self.assertEqual(j["dispatch_path"], f".ai/runs/{TICKET}/current_prompt.md")
        self.assertEqual(self.status_bytes(), before)

    def test_done_route(self):
        self.merged_state(qa_report=False)
        self.write("qa/qa_report.json", {"decision": "pass", "missing_tests": [], "risks": []})
        self.set_stage("qa_complete")
        before = self.status_bytes()
        code, j = self.start()
        self.assertEqual((code, j["kind"], j["step"], j["ran"]), (0, "done", "done", False))
        self.assertEqual(self.status_bytes(), before)

    def test_fix_round_cap_holds_without_mutation(self):
        self.approved_architect()
        self.write("dev/implementation_report.md", REPORT)
        self.write("review/review_report.json", {"decision": "request_changes", "issues": []})
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: request_changes")
        before = self.status_bytes()
        code, j = self.start("--max-fix-round", "0")
        self.assertEqual(code, 0)
        self.assertEqual((j["step"], j["held"], j["ran"]), ("dev-fix-prepare", "fix_round_cap", False))
        self.assertFalse(ai_run.dev_fix_prompt_path(TICKET).exists())
        self.assertEqual(self.status_bytes(), before)

    def test_fix_round_below_cap_or_non_fix_runs(self):
        self.approved_architect()
        self.write("dev/implementation_report.md", REPORT)
        self.write("review/review_report.json", {"decision": "request_changes", "issues": []})
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: request_changes")
        code, j = self.start("--max-fix-round", "1")
        self.assertEqual((code, j["step"], j["ran"]), (0, "dev-fix-prepare", True))
        self.assertNotIn("held", j)

    def test_non_fix_step_ignores_cap(self):
        code, j = self.start("--max-fix-round", "0")
        self.assertEqual((code, j["step"], j["ran"]), (0, "architect-prepare", True))

    def test_prepare_failure_reports_error_and_retry_routes_same_step(self):
        with mock.patch.object(driver, "run_named_step", side_effect=RuntimeError("boom")):
            code, j = self.start()
        self.assertEqual(code, 1)
        self.assertFalse(j["ran"])
        self.assertIn("boom", j["error"])
        self.assertEqual(j["step"], "architect-prepare")
        code, j = self.start()
        self.assertEqual((code, j["step"], j["ran"]), (0, "architect-prepare", True))

    def test_inner_prepare_failure_reports_error_and_retry_routes_same_step(self):
        self.architect_outputs()
        self.assertEqual(run_cli("dev-fix-prepare", TICKET)[0], 1)  # no review/QA report
        before = self.status_bytes()
        code, j = self.start()
        self.assertEqual(code, 1)
        self.assertEqual((j["step"], j["ran"]), ("dev-fix-prepare", False))
        self.assertTrue(j["error"].strip())
        self.assertEqual(json.loads(self.status_bytes())["current_stage"], json.loads(before)["current_stage"])
        self.assertEqual(self.start()[1]["step"], "dev-fix-prepare")

    def test_unknown_ticket(self):
        code, out, _ = run_cli("stage-start", "nope", "--json")
        j = json.loads(out)
        self.assertEqual(code, 1)
        self.assertFalse(j["ran"])
        self.assertTrue(j["error"])

    def test_subcommands_are_not_positional_tickets(self):
        self.assertIn("stage-start", ai_run.KNOWN_SUBCOMMANDS)
        self.assertIn("stage-finish", ai_run.KNOWN_SUBCOMMANDS)
        run_cli("stage-start", "ghost", "--json")
        self.assertFalse((self.tmp / ".ai" / "runs" / "stage-start").exists())
        self.assertFalse((self.tmp / ".ai" / "runs" / "ghost").exists())

    def test_one_json_line_despite_inner_output(self):
        code, out, err = run_cli("stage-start", TICKET, "--json")
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertNotIn("[OK]", out + err)


class ReviewerIdleTests(DriverCase):
    def stamp(self, stage, seconds_ago, status="done", time_value=None):
        """Rewrite the time of the last history entry for `stage`."""
        path = self.run_dir / "status.json"
        data = json.loads(path.read_text())
        for h in reversed(data["history"]):
            if h["stage"] == stage and h["status"] == status:
                if time_value is None:
                    h["time"] = (datetime.now() - timedelta(seconds=seconds_ago)).isoformat(timespec="seconds")
                elif time_value is False:
                    h.pop("time", None)
                else:
                    h["time"] = time_value
                break
        else:
            self.fail(f"no {stage} entry")
        path.write_text(json.dumps(data))

    def follow_up_review_state(self):
        """Approved architect, then a request_changes review so review-prepare is routed again."""
        self.approved_architect()
        self.write("dev/implementation_report.md", REPORT)
        self.write("review/review_report.json", {"decision": "request_changes", "issues": []})
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: request_changes")
        ai_run.complete_stage(TICKET, "dev_fix_complete")
        (self.run_dir / "review" / "review_report.json").unlink()  # archived by the real fix prepare

    def test_follow_up_review_prepare_is_numeric(self):
        self.follow_up_review_state()
        self.stamp("review_complete", 10)
        j = driver.route(TICKET, False)
        self.assertEqual((j["kind"], j["step"]), ("prepare", "review-prepare"))
        self.assertIsInstance(j["reviewer_idle_s"], int)
        self.assertGreaterEqual(j["reviewer_idle_s"], 10)
        self.assertLess(j["reviewer_idle_s"], 270)
        self.assertEqual(list(j)[-1], "reviewer_idle_s")

    def test_follow_up_architect_review_prepare_is_numeric(self):
        self.architect_outputs()
        self.write("architect/architect_review.json", {"decision": "request_changes", "issues": []})
        ai_run.complete_stage(TICKET, "architect_review_complete", "Architect reviewer decision: request_changes")
        ai_run.complete_stage(TICKET, "architect_fix_complete")
        self.stamp("architect_review_complete", 30)
        j = driver.route(TICKET, False)
        self.assertEqual((j["kind"], j["step"]), ("prepare", "architect-review-prepare"))
        self.assertGreaterEqual(j["reviewer_idle_s"], 30)

    def test_uses_the_last_review_complete_entry(self):
        self.follow_up_review_state()
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: request_changes")
        ai_run.complete_stage(TICKET, "dev_fix_complete")
        data = json.loads((self.run_dir / "status.json").read_text())
        stamps = [h for h in data["history"] if h["stage"] == "review_complete"]
        stamps[0]["time"] = (datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds")
        stamps[-1]["time"] = (datetime.now() - timedelta(seconds=5)).isoformat(timespec="seconds")
        (self.run_dir / "status.json").write_text(json.dumps(data))
        idle = driver.route(TICKET, False)["reviewer_idle_s"]
        self.assertGreaterEqual(idle, 5)
        self.assertLess(idle, 100)

    def test_null_for_first_review_prepares(self):
        self.architect_outputs()
        ai_run.complete_stage(TICKET, "architect_complete")
        j = driver.route(TICKET, False)
        self.assertEqual(j["step"], "architect-review-prepare")
        self.assertIsNone(j["reviewer_idle_s"])
        self.approved_architect()
        self.write("dev/implementation_report.md", REPORT)
        ai_run.complete_stage(TICKET, "dev_complete")
        j = driver.route(TICKET, False)
        self.assertEqual(j["step"], "review-prepare")
        self.assertIsNone(j["reviewer_idle_s"])

    def test_null_for_non_review_steps_and_complete_routes(self):
        self.follow_up_review_state()
        self.stamp("review_complete", 10)
        self.write("review/review_report.json", {"decision": "approve", "issues": []})
        self.set_stage("review_prepare")
        j = driver.route(TICKET, False)
        self.assertEqual((j["kind"], j["step"]), ("complete", "review-complete"))
        self.assertIsNone(j["reviewer_idle_s"])
        (self.run_dir / "dev" / "implementation_report.md").unlink()
        j = driver.route(TICKET, False)
        self.assertEqual((j["kind"], j["step"]), ("prepare", "dev-prepare"))
        self.assertIsNone(j["reviewer_idle_s"])

    def test_null_for_prior_entry_without_time_or_bad_time_or_not_done(self):
        self.follow_up_review_state()
        for value in (False, "not-a-time", "2020-01-01T00:00:00+00:00"):
            self.stamp("review_complete", 0, time_value=value)
            self.assertIsNone(driver.route(TICKET, False)["reviewer_idle_s"], value)
        self.stamp("review_complete", 10)
        path = self.run_dir / "status.json"
        data = json.loads(path.read_text())
        for h in data["history"]:
            if h["stage"] == "review_complete":
                h["status"] = "failed"
        path.write_text(json.dumps(data))
        self.assertIsNone(driver.route(TICKET, False)["reviewer_idle_s"])

    def test_helper_clamps_and_never_raises(self):
        now = datetime(2026, 1, 1, 12, 0, 0)
        entry = {"stage": "review_complete", "status": "done", "time": "2026-01-01T12:00:30"}
        self.assertEqual(driver.reviewer_idle_s("review-prepare", [entry], False, now), 0)
        entry["time"] = "2026-01-01T11:55:00"
        value = driver.reviewer_idle_s("review-prepare", [entry], False, now)
        self.assertIs(type(value), int)
        self.assertEqual(value, 300)
        self.assertIsNone(driver.reviewer_idle_s("review-prepare", [entry], True, now))
        self.assertIsNone(driver.reviewer_idle_s("qa-prepare", [entry], False, now))
        self.assertIsNone(driver.reviewer_idle_s("architect-review-prepare", [entry], False, now))
        for history in ([], None, [{"stage": "review_complete", "status": "done"}], ["junk"]):
            self.assertIsNone(driver.reviewer_idle_s("review-prepare", history, False, now))

    def test_threshold_rule_selects_fresh_or_resume(self):
        self.follow_up_review_state()
        self.stamp("review_complete", 10)
        idle = driver.route(TICKET, False)["reviewer_idle_s"]
        self.assertGreater(idle, 1)
        self.assertLess(idle, 270)
        self.assertFalse(idle < 1)  # threshold 1 -> fresh reviewer
        self.assertTrue(idle < 10_000)  # large threshold -> resume

    def test_route_is_read_only(self):
        self.follow_up_review_state()
        before = self.status_bytes()
        driver.route(TICKET, False)
        self.assertEqual(self.status_bytes(), before)

    def test_stage_start_recomputes_after_the_prepare(self):
        self.follow_up_review_state()
        self.stamp("review_complete", 10)
        pre = driver.route(TICKET, False)["reviewer_idle_s"]
        code, j = self.start()
        self.assertEqual((code, j["step"], j["ran"]), (0, "review-prepare", True))
        self.assertIsInstance(j["reviewer_idle_s"], int)
        self.assertGreaterEqual(j["reviewer_idle_s"], pre)
        self.assertEqual(list(j).index("reviewer_idle_s"), list(driver.route(TICKET, False)).index("reviewer_idle_s"))

    def test_stage_start_recompute_includes_prepare_duration(self):
        self.follow_up_review_state()
        self.stamp("review_complete", 10)
        real = driver._run_captured
        later = datetime.now() + timedelta(seconds=200)

        with mock.patch.object(driver, "datetime", wraps=datetime) as dt:
            def slow(ticket, step):
                out = real(ticket, step)
                dt.now.return_value = later  # clock moves while the prepare runs
                return out

            with mock.patch.object(driver, "_run_captured", slow):
                code, j = self.start()
        self.assertTrue(j["ran"])
        self.assertGreaterEqual(j["reviewer_idle_s"], 200)

    def test_held_fix_prepare_keeps_null(self):
        self.approved_architect()
        self.write("dev/implementation_report.md", REPORT)
        self.write("review/review_report.json", {"decision": "request_changes", "issues": []})
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: request_changes")
        code, j = self.start("--max-fix-round", "0")
        self.assertEqual((code, j["step"], j["held"], j["ran"]), (0, "dev-fix-prepare", "fix_round_cap", False))
        self.assertIsNone(j["reviewer_idle_s"])


class DispatchFlagTests(DriverCase):
    def test_merged_mode_state_is_not_dispatched(self):
        self.merged_state()
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: approve")
        j = ai_wrap.route(TICKET, False)
        self.assertEqual((j["kind"], j["step"]), ("complete", "qa-complete"))
        code, j = self.start()
        self.assertEqual((code, j["kind"], j["step"]), (0, "complete", "qa-complete"))
        self.assertIs(j["dispatch"], False)

    def test_qa_report_absent_routes_prepare(self):
        self.merged_state(qa_report=False)
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: approve")
        j = ai_wrap.route(TICKET, False)
        self.assertEqual((j["kind"], j["step"]), ("prepare", "qa-prepare"))
        self.assertIs(driver.dispatch_required(TICKET, "qa-complete"), True)

    def test_resume_entry_with_pending_qa_dispatches(self):
        self.merged_state()
        self.set_stage("qa_prepare")
        code, j = self.start()
        self.assertEqual((j["kind"], j["step"]), ("complete", "qa-complete"))
        self.assertIs(j["dispatch"], True)

    def test_other_complete_steps_dispatch(self):
        self.merged_state()
        for step in ("review-complete", "dev-complete", "architect-complete", "distill-complete"):
            self.assertIs(driver.dispatch_required(TICKET, step), True, step)

    def test_blank_qa_report_or_unapproved_review_dispatches(self):
        self.merged_state()
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: approve")
        self.write("qa/qa_report.json", "   ")
        self.assertIs(driver.dispatch_required(TICKET, "qa-complete"), True)
        self.write("qa/qa_report.json", {"summary": "s"})
        self.write("review/review_report.json", {"decision": "request_changes"})
        self.assertIs(driver.dispatch_required(TICKET, "qa-complete"), True)


class StageFinishTests(DriverCase):
    def test_routed_complete_confirms(self):
        self.start()
        self.architect_outputs()
        code, j = self.finish("architect-complete")
        self.assertEqual(code, 0)
        self.assertTrue(j["confirmed"])
        self.assertEqual(j["completed"], ["architect-complete"])
        status = json.loads(self.status_bytes())
        self.assertEqual(j["current_stage"], status["current_stage"])
        self.assertEqual(j["current_stage"], "architect_complete")
        self.assertEqual(j["last_history"], {"stage": "architect_complete", "status": "done"})
        self.assertEqual(j["state"], status["state"])
        self.assertEqual(j["next"], "architect-review-prepare")
        self.assertEqual(j["gates"], {})
        self.assertIsNone(j["distill"])
        self.assertIsNone(j["distill_skipped"])

    def test_refuses_other_steps_without_mutation(self):
        self.start()
        self.architect_outputs()
        before = self.status_bytes()
        for step in ("dev-complete", "architect-prepare", "architect-review-complete", "bogus"):
            with self.subTest(step):
                code, j = self.finish(step)
                self.assertEqual(code, 1)
                self.assertFalse(j["confirmed"])
                self.assertTrue(j["refused"])
                self.assertEqual(j["expected"], "architect-complete")
                self.assertTrue(j["error"])
                self.assertEqual(self.status_bytes(), before)

    def test_refuses_when_route_is_done(self):
        self.merged_state(qa_report=False)
        self.write("qa/qa_report.json", {"decision": "pass", "missing_tests": [], "risks": []})
        self.set_stage("qa_complete")
        before = self.status_bytes()
        code, j = self.finish("qa-complete")
        self.assertEqual((code, j["refused"], j["expected"]), (1, True, "done"))
        self.assertEqual(self.status_bytes(), before)

    def test_failed_complete_unconfirmed_then_retry_succeeds(self):
        self.start()
        self.write("architect/task_spec.md", "x")  # routes to architect-complete, other outputs missing
        code, j = self.finish("architect-complete")
        self.assertEqual(code, 1)
        self.assertFalse(j["confirmed"])
        self.assertEqual((j["state"], j["current_stage"]), ("failed", "architect_complete"))
        self.assertEqual(j["next"], "architect-complete")
        self.assertEqual(j["completed"], [])
        self.assertTrue(j["error"])
        self.architect_outputs()
        code, j = self.finish("architect-complete")
        self.assertEqual((code, j["confirmed"]), (0, True))

    def test_complete_that_raises_without_failed_entry_is_unconfirmed_and_retryable(self):
        self.approved_architect()
        self.write("dev/implementation_report.md", REPORT)
        self.write("review/review_report.json", "{not json")
        self.set_stage("review_prepare")
        code, j = self.finish("review-complete")
        self.assertEqual(code, 1)
        self.assertFalse(j["confirmed"])
        self.assertIn("error", j)
        self.assertEqual(j["next"], "review-complete")
        self.write("review/review_report.json", {"decision": "approve", "issues": []})
        code, j = self.finish("review-complete")
        self.assertEqual((code, j["confirmed"]), (0, True))

    def test_chained_complete_in_merged_state(self):
        self.merged_state()
        code, j = self.finish("review-complete")
        self.assertEqual(code, 0)
        self.assertEqual(j["completed"], ["review-complete", "qa-complete"])
        self.assertTrue(j["confirmed"])
        self.assertEqual(j["current_stage"], "qa_complete")
        self.assertEqual(j["last_history"], {"stage": "qa_complete", "status": "done"})
        self.assertEqual(set(j["gates"]), {"review-complete", "qa-complete"})

    def test_no_chain_without_qa_report(self):
        self.merged_state(qa_report=False)
        code, j = self.finish("review-complete")
        self.assertEqual((code, j["completed"], j["next"]), (0, ["review-complete"], "qa-prepare"))
        self.assertEqual(set(j["gates"]), {"review-complete"})

    def test_gate_fields_match_reports(self):
        self.merged_state()
        _, j = self.finish("review-complete")
        review = json.loads((self.run_dir / "review" / "review_report.json").read_text())
        qa = json.loads((self.run_dir / "qa" / "qa_report.json").read_text())
        self.assertEqual(j["gates"]["review-complete"], {"decision": "approve", "issues": review["issues"]})
        self.assertIsNone(j["gates"]["qa-complete"]["decision"])
        self.assertEqual(j["gates"]["qa-complete"]["missing_tests"], qa["missing_tests"])
        self.assertEqual(j["gates"]["qa-complete"]["risks"], qa["risks"])
        self.assertNotIn("missing_tests", j["gates"]["review-complete"])

    def test_architect_review_gate_and_unreadable_report(self):
        self.architect_outputs()
        ai_run.complete_stage(TICKET, "architect_complete")
        self.write("architect/architect_review.json", {"decision": "request_changes", "issues": [{"message": "m"}]})
        self.set_stage("architect_review_prepare")
        code, j = self.finish("architect-review-complete")
        self.assertEqual(code, 0)
        self.assertEqual(j["gates"]["architect-review-complete"],
                         {"decision": "request_changes", "issues": [{"message": "m"}]})
        self.assertEqual(j["next"], "architect-fix-prepare")
        self.assertIsNone(driver._gate_report("review-complete", TICKET)["decision"])

    def test_distill_skipped_echoed_and_gate_decision(self):
        self.merged_state(qa_report=False)
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: approve")
        self.write("qa/qa_report.json", {"decision": "pass", "missing_tests": [], "risks": [], "summary": "s"})
        self.set_stage("qa_prepare")
        with mock.patch("ai_runner.dev_qa_stages.vault_root", return_value=Path(".ai/vault")):
            code, j = self.finish("qa-complete")
        self.assertEqual(code, 0)
        self.assertEqual(j["distill_skipped"], {"reason": "architecture impact none"})
        self.assertEqual(j["gates"]["qa-complete"]["decision"], "pass")
        self.assertEqual(j["next"], "done")

    def test_one_json_line_despite_inner_output(self):
        self.start()
        self.architect_outputs()
        code, out, err = run_cli("stage-finish", TICKET, "architect-complete", "--json")
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertNotIn("[OK]", out + err)

    def test_warnings_are_surfaced(self):
        self.architect_outputs()
        ai_run.complete_stage(TICKET, "architect_complete")
        self.write("architect/architect_review.json", {"decision": "weird"})
        self.set_stage("architect_review_prepare")
        _, j = self.finish("architect-review-complete")
        self.assertTrue(any("[WARN]" in w for w in j["warnings"]))


class DistillFinishTests(DriverCase):
    vault = True
    overview_cap = 5

    def distill_ready(self):
        self.approved_architect()
        self.write("dev/implementation_report.md",
                   REPORT.replace("\nnone\n", "\n- **Components:** new X\n", 1))
        self.write("review/review_report.json", {"decision": "approve", "issues": []})
        self.write("qa/qa_report.json", {"decision": "pass", "missing_tests": [], "risks": []})
        ai_run.complete_stage(TICKET, "qa_complete", "QA decision: pass")
        arch = self.tmp / ".ai" / "vault" / "architecture"
        (arch / "modules").mkdir(parents=True)
        (arch / "modules" / "backend.md").write_text("# m\n")
        return arch

    def test_retry_then_blocked_then_success(self):
        arch = self.distill_ready()
        (arch / "system-overview.md").write_text("line\n" * 10)
        code, j = self.start()
        self.assertEqual((code, j["step"], j["ran"]), (0, "distill-prepare", True))
        code, j = self.finish("distill-complete")
        self.assertEqual((code, j["confirmed"], j["distill"]), (1, False, "retry"))
        self.assertEqual(j["current_stage"], "distill_prepare")
        code, j = self.finish("distill-complete")
        self.assertEqual((code, j["confirmed"], j["distill"]), (1, False, "blocked"))
        self.assertEqual(j["state"], "failed")
        (arch / "system-overview.md").write_text("ok\n")
        code, j = self.finish("distill-complete")
        self.assertEqual((code, j["confirmed"], j["distill"]), (0, True, None))
        self.assertEqual(j["next"], "done")


class ConfigDefaultsTests(DriverCase):
    def test_step_models_failure_is_json_error(self):
        (self.tmp / ".ai" / "step_models.json").write_text("{bad")
        code, j = self.start()
        self.assertEqual(code, 1)
        self.assertFalse(j["ran"])
        self.assertTrue(j["error"])


class AiWrapAndFacadeTests(DriverCase):
    def run_py(self, script, *args):
        return subprocess.run([sys.executable, "-B", str(BIN / script), *args],
                              cwd=self.tmp, capture_output=True, text=True)

    def test_ai_wrap_matches_driver_route_and_is_read_only(self):
        self.start()
        before = hashlib.sha256(self.status_bytes()).hexdigest()
        r = self.run_py("ai_wrap.py", "next", TICKET, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(j, driver.route(TICKET, False))
        self.assertEqual(list(j)[-1], "reviewer_idle_s")
        self.assertIsNone(j["reviewer_idle_s"])
        self.assertEqual(hashlib.sha256(self.status_bytes()).hexdigest(), before)

    def test_ai_wrap_follow_up_review_is_numeric_and_read_only(self):
        self.approved_architect()
        self.write("dev/implementation_report.md", REPORT)
        self.write("review/review_report.json", {"decision": "request_changes", "issues": []})
        ai_run.complete_stage(TICKET, "review_complete", "Reviewer decision: request_changes")
        ai_run.complete_stage(TICKET, "dev_fix_complete")
        (self.run_dir / "review" / "review_report.json").unlink()
        before = hashlib.sha256(self.status_bytes()).hexdigest()
        r = self.run_py("ai_wrap.py", "next", TICKET, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(j["step"], "review-prepare")
        self.assertIsInstance(j["reviewer_idle_s"], int)
        self.assertEqual(list(j)[-1], "reviewer_idle_s")
        self.assertEqual(hashlib.sha256(self.status_bytes()).hexdigest(), before)

    def test_ai_wrap_epic_route_carries_null_key(self):
        run_cli("epic-init", "E-1", "req")
        r = self.run_py("ai_wrap.py", "epic-next", "E-1", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIsNone(json.loads(r.stdout)["reviewer_idle_s"])

    def test_facade_exposes_driver_names(self):
        for name in ("route", "fix_round", "missing_outputs", "stage_start", "stage_finish",
                     "dispatch_required"):
            self.assertIs(getattr(ai_run, name), getattr(driver, name), name)
        for name in ("route", "fix_round", "missing_outputs"):
            self.assertIs(getattr(ai_wrap, name), getattr(driver, name), name)

    def test_driver_imports_nothing_from_wezterm_or_autoflow(self):
        tree = ast.parse((BIN / "ai_runner" / "driver.py").read_text())
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                modules.add(node.module or "")
            elif isinstance(node, ast.Import):
                modules.update(a.name for a in node.names)
        self.assertFalse({m for m in modules if "wezterm" in m or "autoflow" in m or "ai_run" in m.split(".")})
        r = subprocess.run(
            [sys.executable, "-B", "-c",
             "import sys, ai_runner.driver; "
             "bad = [m for m in ('ai_runner.autoflow', 'ai_runner.cli') if m in sys.modules]; "
             "sys.exit(1 if bad else 0)"],
            cwd=BIN, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
