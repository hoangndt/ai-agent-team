"""Read-only transcript cost report. Run: python3 -m unittest discover -s tests"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / ".ai" / "bin"
sys.path.insert(0, str(BIN))
sys.dont_write_bytecode = True

import cost_report  # noqa: E402


def usage(out, cw, cr, inp=1):
    return {"input_tokens": inp, "output_tokens": out,
            "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr}


def assistant(mid, u, tool_id=None):
    content = [{"type": "tool_use", "id": tool_id, "name": "Read"}] if tool_id else [{"type": "text", "text": "x"}]
    return {"type": "assistant", "message": {"id": mid, "usage": u, "content": content}}


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def tool_result(text):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": text}]}}


def write_jsonl(path, records, extra_lines=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r) for r in records] + list(extra_lines)
    path.write_text("\n".join(lines) + "\n")


class CostReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, ignore_errors=True)
        self.proj = self.tmp / "proj"
        self.sid = "abcdef12-0000"
        self.session = self.proj / f"{self.sid}.jsonl"
        self.subdir = self.proj / self.sid / "subagents"

    def make_basic(self):
        write_jsonl(self.session, [
            user("go"),
            assistant("m1", usage(100, 1000, 5000)),
            {"type": "cost-state", "totalCostUSD": 1.5, "modelUsage": {}},
        ])
        write_jsonl(self.subdir / "agent-a.jsonl", [
            user("Read and execute .ai/runs/T/architect/architect_prompt.md. Final message: x"),
            assistant("a1", usage(200, 24000, 18000), "t1"),
            assistant("a2", usage(300, 100, 42000)),
        ])
        write_jsonl(self.subdir / "agent-b.jsonl", [
            user("Read and execute .ai/runs/T/dev/dev_prompt.md. Final message: x"),
            assistant("b1", usage(400, 25000, 17000)),
        ])

    def report(self, **kw):
        return cost_report.build_report(self.proj, kw.get("session"), kw.get("rates", cost_report.DEFAULT_RATES), kw.get("runs"))

    def test_per_stage_rows_and_totals(self):
        self.make_basic()
        rep = self.report()
        sess = rep["sessions"][0]
        self.assertEqual(sess["total_cost_usd"], 1.5)
        stages = {r["stage"]: r for r in rep["stages"]}
        self.assertEqual(set(stages), {"architect_prompt", "dev_prompt"})
        arch = stages["architect_prompt"]
        self.assertEqual(arch["calls_per_agent"], 2.0)
        self.assertEqual(arch["output_per_agent"], 500)
        self.assertEqual(arch["cache_write_per_agent"], 24100)
        self.assertEqual(arch["cache_read_per_agent"], 60000)
        agents = {a["stage"]: a for a in sess["agents"]}
        self.assertEqual(agents["architect_prompt"]["first_call_cache_read"], 18000)
        self.assertEqual(agents["architect_prompt"]["first_call_cache_write"], 24000)
        self.assertEqual(agents["dev_prompt"]["calls"], 1)

    def test_duplicate_message_ids_count_once_last_wins(self):
        write_jsonl(self.subdir / "agent-a.jsonl", [
            user("Read and execute .ai/runs/T/qa/qa_prompt.md"),
            assistant("m", usage(10, 0, 0), "t1"),
            assistant("m", usage(50, 0, 0), "t2"),
        ])
        write_jsonl(self.session, [user("go")])
        agent = self.report()["sessions"][0]["agents"][0]
        self.assertEqual(agent["calls"], 1)
        self.assertEqual(agent["tokens"]["output"], 50)
        self.assertEqual(agent["tool_calls"], 2)

    def test_alias_dispatch_labels_by_role_header(self):
        write_jsonl(self.session, [user("go")])
        alias = "Read and execute .ai/runs/T/current_prompt.md. Final message: x"
        for name, role, label in (
            ("a", "Developer", "dev_prompt"),
            ("b", "Architect Reviewer", "architect_review_prompt"),
            ("c", "QA", "qa_prompt"),
        ):
            write_jsonl(self.subdir / f"agent-{name}.jsonl", [
                user(alias),
                tool_result(f"1\t# Role Instruction\n2\tYou are {role} agent.\n"),
                assistant(f"m{name}", usage(1, 1, 1)),
            ])
        labels = {a["agent"]: a["stage"] for a in self.report()["sessions"][0]["agents"]}
        self.assertEqual(labels, {"agent-a": "dev_prompt", "agent-b": "architect_review_prompt", "agent-c": "qa_prompt"})

    def test_fix_prompt_named_in_result_wins(self):
        label = cost_report.stage_label(
            "Read and execute .ai/runs/T/current_prompt.md",
            ["# Role Instruction\nYou are Developer agent.\n see .ai/runs/T/fix/dev_fix_prompt.md"], None)
        self.assertEqual(label, "dev_fix_prompt")

    def test_unrecognizable_falls_back_to_meta_then_other(self):
        alias = "Read and execute .ai/runs/T/current_prompt.md"
        write_jsonl(self.session, [user("go")])
        write_jsonl(self.subdir / "agent-a.jsonl", [user(alias), tool_result("nothing"), assistant("m1", usage(1, 1, 1))])
        (self.subdir / "agent-a.meta.json").write_text(json.dumps({"description": "QA stage"}))
        write_jsonl(self.subdir / "agent-b.jsonl", [user(alias), assistant("m2", usage(1, 1, 1))])
        labels = {a["agent"]: a["stage"] for a in self.report()["sessions"][0]["agents"]}
        self.assertEqual(labels, {"agent-a": "QA stage", "agent-b": "other"})
        self.assertNotIn("current_prompt", labels.values())

    def test_rates_override_changes_estimate(self):
        self.make_basic()
        base = self.report()["sessions"][0]["subagents"]["est_usd"]
        doubled = dict(cost_report.DEFAULT_RATES, output=30.0, cache_write=6.0, cache_read=0.126, input=6.0)
        self.assertAlmostEqual(self.report(rates=doubled)["sessions"][0]["subagents"]["est_usd"], base * 2, places=3)
        self.assertEqual(cost_report.parse_rates('{"output": 1}')["output"], 1.0)
        self.assertEqual(cost_report.parse_rates('{"output": 1}')["cache_write"], 3.0)

    def test_robust_to_bad_input(self):
        write_jsonl(self.session, [user("go"), assistant("m", {"output_tokens": 5})],
                    extra_lines=["{not json", "", "[1,2]"])
        sess = self.report()["sessions"][0]
        self.assertIsNone(sess["total_cost_usd"])
        self.assertEqual(sess["subagents"]["count"], 0)
        self.assertEqual(sess["main"]["tokens"]["output"], 5)
        self.assertEqual(sess["main"]["tokens"]["cache_read"], 0)

    def test_fix_loop_counts(self):
        runs = self.tmp / "runs" / "T1"
        runs.mkdir(parents=True)
        (runs / "status.json").write_text(json.dumps({"history": [
            {"stage": "architect_review_complete", "status": "done"},
            {"stage": "architect_fix_complete", "status": "done"},
            {"stage": "architect_review_complete", "status": "failed"},
        ]}))
        loops = self.report(runs=self.tmp / "runs")["fix_loops"]["T1"]
        self.assertEqual(loops["architect_review_complete"], 1)
        self.assertEqual(loops["architect_fix_complete"], 1)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(BIN / "cost_report.py"), *args],
                              capture_output=True, text=True)

    def test_cli_help_and_no_data(self):
        self.assertEqual(self.run_cli("--help").returncode, 0)
        r = self.run_cli("--projects-dir", str(self.tmp / "missing"))
        self.assertEqual(r.returncode, 0)
        self.assertIn("No data", r.stdout)
        self.assertNotIn("Traceback", r.stderr)
        self.proj.mkdir()
        r = self.run_cli("--projects-dir", str(self.proj))
        self.assertEqual(r.returncode, 0)
        self.assertIn("No data", r.stdout)

    def test_cli_json_and_session_filter(self):
        self.make_basic()
        r = self.run_cli("--projects-dir", str(self.proj), "--json", "--rates", '{"output": 30}')
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["rates_usd_per_mtok"]["output"], 30.0)
        self.assertEqual(data["sessions"][0]["total_cost_usd"], 1.5)
        r = self.run_cli("--projects-dir", str(self.proj), "--session", "zzz")
        self.assertEqual(r.returncode, 0)
        self.assertIn("no matching session", r.stdout)

    def test_script_is_stdlib_only_and_read_only(self):
        text = (BIN / "cost_report.py").read_text()
        for banned in ("ai_run", "ai_runner", ".write_text(", ".write_bytes(", "open(path, \"w", "shutil"):
            self.assertNotIn(banned, text, banned)


if __name__ == "__main__":
    unittest.main()
