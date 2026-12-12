"""Stable per-ticket dispatch alias written by prepare steps. Run: python3 -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import shutil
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
from ai_runner import cli, routing  # noqa: E402

TICKET = "T-1"
CONFIG = {
    "project_name": "Demo",
    "default_domain": "backend",
    "vault": {"enabled": False},
    "git": {"base_branch": "main"},
    "domains": {"backend": {"paths": ["api/"], "skills": {}}},
}


def run_cli(*argv):
    out = io.StringIO()
    with mock.patch.object(sys, "argv", ["ai_run.py", *argv]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = cli.main()
    return code, out.getvalue()


class AliasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prev = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addCleanup(os.chdir, self.prev)
        shutil.copytree(ROOT / ".ai" / "agents", self.tmp / ".ai" / "agents")
        (self.tmp / ".ai" / "project_config.json").write_text(json.dumps(CONFIG))
        shutil.copy(ROOT / ".ai" / "step_models.json", self.tmp / ".ai" / "step_models.json")
        run_cli("init", TICKET, "Do the thing")
        self.run_dir = self.tmp / ".ai" / "runs" / TICKET
        self.alias = self.run_dir / "current_prompt.md"
        for name in ("task_spec", "design_note", "acceptance_criteria", "assumptions"):
            p = self.run_dir / "architect" / f"{name}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"{name} body")

    def prepare(self, step):
        code, out = run_cli(step, TICKET)
        self.assertEqual(code, 0, out)

    def test_cli_prepare_publishes_exact_copy(self):
        self.prepare("architect-prepare")
        stage = ai_run.architect_prompt_path(TICKET)
        self.assertEqual(self.alias.read_bytes(), stage.read_bytes())

    def test_second_prepare_overwrites_alias(self):
        self.prepare("architect-prepare")
        self.prepare("dev-prepare")
        dev = ai_run.dev_prompt_path(TICKET)
        self.assertEqual(self.alias.read_bytes(), dev.read_bytes())
        self.assertNotEqual(self.alias.read_bytes(), ai_run.architect_prompt_path(TICKET).read_bytes())

    def test_run_named_step_publishes(self):
        routing.run_named_step(TICKET, "dev-prepare")
        self.assertEqual(self.alias.read_bytes(), ai_run.dev_prompt_path(TICKET).read_bytes())

    def test_stage_start_publishes_alias_and_reports_it(self):
        code, out = run_cli("stage-start", TICKET, "--json")
        self.assertEqual(code, 0, out)
        info = json.loads(out)
        self.assertEqual(info["dispatch_path"], f".ai/runs/{TICKET}/current_prompt.md")
        self.assertEqual(info["step"], "architect-review-prepare")
        self.assertEqual(self.alias.read_bytes(), ai_run.architect_review_prompt_path(TICKET).read_bytes())

    def test_stage_finish_does_not_publish(self):
        run_cli("stage-start", TICKET, "--json")
        self.alias.write_text("sentinel")
        (self.run_dir / "architect" / "architect_review.json").write_text('{"decision": "approve"}')
        code, out = run_cli("stage-finish", TICKET, "architect-review-complete", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.alias.read_text(), "sentinel")

    def test_complete_and_status_do_not_publish(self):
        self.prepare("dev-prepare")
        before = self.alias.read_bytes()
        self.alias.write_text("sentinel")
        run_cli("dev-complete", TICKET)
        run_cli("status", TICKET)
        self.assertEqual(self.alias.read_text(), "sentinel")
        self.assertNotEqual(before, b"sentinel")

    def test_every_prepare_step_is_published_when_prompt_is_fresh(self):
        for step, path_fn in routing._PREPARE_STEP_PROMPT.items():
            with self.subTest(step):
                prompt = path_fn(TICKET)
                prompt.parent.mkdir(parents=True, exist_ok=True)
                prompt.write_text(f"prompt for {step}")
                routing.publish_current_prompt(TICKET, step, time.time() - 5)
                self.assertEqual(self.alias.read_text(), f"prompt for {step}")

    def test_failed_prepare_leaves_alias_untouched(self):
        stage = ai_run.dev_prompt_path(TICKET)
        stage.parent.mkdir(parents=True, exist_ok=True)
        stage.write_text("old stage prompt")
        old = time.time() - 3600
        os.utime(stage, (old, old))
        self.alias.write_text("other alias")
        with mock.patch.object(cli, "dev_prepare", side_effect=RuntimeError("boom")):
            code, _ = run_cli("dev-prepare", TICKET)
        self.assertEqual(code, 1)
        self.assertEqual(self.alias.read_text(), "other alias")

    def test_stale_empty_or_missing_prompt_not_published(self):
        stage = ai_run.qa_prompt_path(TICKET)
        self.alias.write_text("keep")
        routing.publish_current_prompt(TICKET, "qa-prepare", time.time())
        self.assertEqual(self.alias.read_text(), "keep")
        stage.parent.mkdir(parents=True, exist_ok=True)
        stage.write_text("")
        routing.publish_current_prompt(TICKET, "qa-prepare", time.time() - 5)
        self.assertEqual(self.alias.read_text(), "keep")
        stage.write_text("stale")
        old = time.time() - 3600
        os.utime(stage, (old, old))
        routing.publish_current_prompt(TICKET, "qa-prepare", time.time())
        self.assertEqual(self.alias.read_text(), "keep")

    def test_non_prepare_steps_are_ignored(self):
        self.alias.write_text("keep")
        routing.publish_current_prompt(TICKET, "dev-complete", 0)
        self.assertEqual(self.alias.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
