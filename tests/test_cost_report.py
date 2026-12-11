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


def tool_turn(mid, u, *uses):
    """Assistant record issuing tool_use blocks; each use is (id, name, input)."""
    content = [{"type": "tool_use", "id": i, "name": n, "input": inp} for i, n, inp in uses]
    return {"type": "assistant", "message": {"id": mid, "usage": u, "content": content}}


def result_for(tid, text):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": text}]}}


def call(name, key, marked=False, cid=[0]):
    cid[0] += 1
    return {"id": f"c{cid[0]}", "name": name, "msg": "m", "key": key, "marked": marked}


def bash(command, marked=False):
    return call("Bash", {"command": command}, marked)


class ClassifyTests(unittest.TestCase):
    def test_named_tools(self):
        cases = {"Read": "read", "Grep": "search", "Glob": "search", "Edit": "edit", "Write": "edit",
                 "MultiEdit": "edit", "NotebookEdit": "edit", "Agent": "agent", "Task": "agent",
                 "SendMessage": "agent", "TaskStop": "agent", "SubagentHandback": "agent",
                 "mcp__x__y": "mcp", "ToolSearch": "other", "Skill": "other"}
        for name, expected in cases.items():
            self.assertEqual(cost_report.classify_call(name, {}), expected, name)

    def test_bash_classes(self):
        cases = {
            "grep -rn foo src": "bash_search", "rg foo": "bash_search", "find . -name x": "bash_search",
            "ls -la": "bash_search", "cat a.py": "bash_read", "head -5 a": "bash_read",
            "tail -f a": "bash_read", "sed -n '1,5p' a": "bash_read", "rtk read a.py": "bash_read",
            "pytest -q": "bash_test", "python -m unittest discover": "bash_test",
            "python3 -m pytest x": "bash_test", "npm test": "bash_test", "dotnet test": "bash_test",
            "git status": "bash_git", "rtk git diff": "bash_git", "make build": "bash_other",
            "sed -i s/a/b/ f": "bash_other", "cd /x && FOO=1 rtk proxy grep a b": "bash_search",
            "cd x && git log | head -5": "bash_git", "cat f | grep a": "bash_search",
            "python build.py | head": "bash_other", "grep -E \"a|b\" f": "bash_search",
            "git diff && pytest": "bash_test",
            "uv run pytest -q": "bash_test", "poetry run pytest": "bash_test", "npx vitest run": "bash_test",
            "npx jest": "bash_test", "python -B -m unittest x": "bash_test",
        }
        for command, expected in cases.items():
            self.assertEqual(cost_report.classify_call("Bash", {"command": command}), expected, command)

    def test_shell_writes_are_not_reads(self):
        cases = {
            "cat > a.py <<'EOF'\nimport x\nEOF": "bash_other",
            "cat <<EOF > f\nbody\nEOF": "bash_other",
            "cat a > b": "bash_other", "head -5 f >> out": "bash_other", "sed -n 1,5p f > g": "bash_other",
            "cat <<'EOF'\ngit status\nEOF": "bash_other",
            "cat > f <<'EOF'\nrm -rf x; grep a b\nEOF\ngit status": "bash_git",
            "cat a 2>/dev/null": "bash_read", "cat a 2>&1": "bash_read", "cat a <<< hi": "bash_read",
            "echo \"a<<b\" && cat f": "bash_read",
        }
        for command, expected in cases.items():
            self.assertEqual(cost_report.classify_bash(command), expected, command)

    def test_other_buckets(self):
        cases = {
            "cat > f <<'EOF'\nx\nEOF": "shell_write", "echo x >> f": "shell_write",
            "sed -i s/a/b/ f": "shell_write", "tee f": "shell_write", "cat a | tee out.txt": "shell_write",
            "perl -pi -e s/a/b/ f": "shell_write", "patch -p1 < x.diff": "shell_write",
            "python3 script.py": "script_run", "python - <<'EOF'\nprint(1)\nEOF": "script_run",
            "node a.js": "script_run", "./run.sh": "script_run", "bash x.sh": "script_run",
            "uv run python x.py": "script_run", "go run .": "script_run",
            "npm install": "build_pkg", "make build": "build_pkg", "pip install x": "build_pkg",
            "dotnet build": "build_pkg", "docker ps": "build_pkg", "uv sync": "build_pkg",
            "ffmpeg -i a b.mp4": "media_tool", "yt-dlp u": "media_tool",
            "mkdir -p x": "fs_nav", "rm -f y": "fs_nav", "mv a b": "fs_nav",
            "ps aux": "proc_env", "sleep 1": "proc_env", "echo hi": "proc_env", "echo hi 2>&1": "proc_env",
            "gh pr list": "net_cli", "curl -s u": "net_cli",
            "zzz --flag": "unknown", "cd x": "unknown", "": "unknown",
        }
        for command, expected in cases.items():
            self.assertEqual(cost_report.classify_other(command), expected, command)

    def test_other_bucket_redirects_and_priority(self):
        cases = {
            "python x.py > /dev/null": "script_run", "python x.py 2>&1": "script_run",
            "python x.py 2>/dev/null": "script_run", "python x.py > out.log": "shell_write",
            "cd x && ./run.sh && echo ok > log": "shell_write", "mkdir x && ffmpeg -i a b": "media_tool",
            "ps aux; zzz": "proc_env", "zzz && zzz2": "unknown", "echo a > f": "shell_write",
        }
        for command, expected in cases.items():
            self.assertEqual(cost_report.classify_other(command), expected, command)

    def test_other_bucket_names_are_ordered_and_unique(self):
        self.assertEqual(len(set(cost_report.OTHER_BUCKETS)), len(cost_report.OTHER_BUCKETS))
        self.assertEqual(cost_report.OTHER_BUCKETS[0], "shell_write")
        self.assertEqual(cost_report.OTHER_BUCKETS[-1], "unknown")
        self.assertEqual(cost_report._classify_other("/opt/bin/zzz --token secret x")[1], "zzz")

    def test_other_garbled_input_never_raises(self):
        for command in (None, 5, [], {}, "", "   ", "cd /x", "echo 'unterminated", "cat <<EOF", ">", "&&"):
            self.assertIn(cost_report.classify_other(command), cost_report.OTHER_BUCKETS, repr(command))
        self.assertEqual(cost_report._classify_other(None), ("unknown", "(none)"))

    def test_garbled_input_never_raises(self):
        self.assertEqual(cost_report.classify_call("Bash", {}), "bash_other")
        self.assertEqual(cost_report.classify_call("Bash", {"command": 5}), "bash_other")
        self.assertEqual(cost_report.classify_call("Bash", None), "bash_other")
        self.assertEqual(cost_report.classify_call(None, {}), "other")
        self.assertEqual(cost_report.classify_call("Weird", "x"), "other")


class SignalTests(unittest.TestCase):
    def sig(self, calls, usd=None):
        return cost_report.detect_signals(calls, usd)

    def test_truncation_marker_regex(self):
        hit = ["x [full output: ~/rtk/tee/1.log]", "rows\n[+22 more]", "... +5 more", "(12 lines truncated)",
               "[full diff: rtk git diff]", "[… earlier output omitted; full output: /tmp/x]"]
        miss = ["_TRUNCATION_TAIL = '...'", "slug truncated to 80 chars", "OMITTED_LEVEL = 5",
                "the design omitted a field", "truncate the table first"]
        for text in hit:
            self.assertTrue(cost_report.TRUNCATION_RE.search(text), text)
        for text in miss:
            self.assertFalse(cost_report.TRUNCATION_RE.search(text), text)

    def test_marked_results_come_from_tool_use_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.jsonl"
            write_jsonl(path, [
                tool_turn("m1", usage(1, 0, 0), ("a", "Bash", {"command": "rtk grep x"})),
                result_for("a", "hits\n[+3 more]"),
                tool_turn("m2", usage(1, 0, 0), ("b", "Read", {"file_path": "f"})),
                result_for("b", "def truncated_value(): pass"),
                result_for("orphan", "[+9 more]"),
                {"type": "user", "message": {"content": [{"type": "tool_result", "content": "[+1 more]"}]}},
            ])
            uses = cost_report.parse_transcript(path)["tool_uses"]
        self.assertEqual([(u["id"], u["marked"]) for u in uses], [("a", True), ("b", False)])
        self.assertEqual(self.sig(uses)["truncated_results"], 1)

    def test_rtk_proxy_any_segment(self):
        s = self.sig([bash("rtk proxy git diff"), bash("cd x && rtk proxy grep a b"), bash("rtk grep a"),
                      bash("echo rtk proxy")])
        self.assertEqual(s["rtk_proxy"], 2)

    def test_rerun_same_narrower_and_different(self):
        s = self.sig([bash("grep -rn foo src"), bash("grep -rn foo src")])
        self.assertEqual((s["rerun_same"], s["rerun_narrower"]), (1, 0))
        s = self.sig([bash("grep -rn foo src"), bash("grep -rn foo src/a | head -5")])
        self.assertEqual((s["rerun_same"], s["rerun_narrower"]), (0, 1))
        s = self.sig([bash("grep -rn foo src"), bash("grep -rn bar src")])
        self.assertEqual((s["rerun_same"], s["rerun_narrower"]), (0, 0))
        s = self.sig([call("Grep", {"pattern": "foo", "path": "a"}), call("Grep", {"pattern": "foo", "path": "a"}),
                      call("Grep", {"pattern": "foo", "path": "a", "head_limit": 5})])
        self.assertEqual((s["rerun_same"], s["rerun_narrower"]), (1, 1))

    def test_rerun_window_and_unextractable_pattern(self):
        filler = [call("Read", {"file_path": f"f{i}"}) for i in range(3)]
        s = self.sig([bash("grep foo src")] + filler + [bash("grep foo src")])
        self.assertEqual(s["rerun_same"], 0)
        s = self.sig([bash("ls a"), bash("ls a -l")])
        self.assertEqual((s["rerun_same"], s["rerun_narrower"]), (0, 0))
        s = self.sig([bash("ls a"), bash("ls a")])
        self.assertEqual(s["rerun_same"], 1)

    def test_repeat_reads_and_edit_resets(self):
        s = self.sig([call("Read", {"file_path": "a.py"}), call("Read", {"file_path": "a.py", "offset": 5}),
                      bash("cat a.py"), bash("sed -n '1,9p' b.py"), bash("rtk read b.py")])
        self.assertEqual(s["repeat_reads"], 3)
        s = self.sig([call("Read", {"file_path": "a.py"}), call("Edit", {"file_path": "a.py"}),
                      call("Read", {"file_path": "a.py"})])
        self.assertEqual(s["repeat_reads"], 0)

    def test_repeated_shell_writes_are_not_repeat_reads(self):
        s = self.sig([bash("cat > a.py <<'EOF'\nx\nEOF"), bash("cat > a.py <<'EOF'\ny\nEOF"),
                      bash("cat a.py > b.py"), bash("cat a.py > b.py")])
        self.assertEqual(s["repeat_reads"], 0)
        s = self.sig([bash("cat a.py"), bash("cat a.py 2>/dev/null")])
        self.assertEqual(s["repeat_reads"], 1)

    def test_retry_after_truncation(self):
        counted = self.sig([bash("rtk grep foo src", marked=True), bash("rtk proxy grep foo src")])
        self.assertEqual(counted["retry_after_truncation"], 1)
        far = [bash("rtk grep foo src", marked=True)] + [call("Read", {"file_path": f"f{i}"}) for i in range(3)]
        unrelated = self.sig(far + [bash("rtk proxy git log")])
        self.assertEqual((unrelated["rtk_proxy"], unrelated["retry_after_truncation"]), (1, 0))

    def test_suspect_is_union_and_sums_usd(self):
        first, second = bash("grep foo src", marked=True), bash("rtk proxy grep foo src")
        s = self.sig([first, second], {first["id"]: 1.0, second["id"]: 0.25})
        self.assertEqual((s["rtk_proxy"], s["rerun_same"], s["suspect_calls"]), (1, 1, 1))
        self.assertEqual(s["suspect_usd"], 0.25)


class ToolBreakdownTests(unittest.TestCase):
    setUp = CostReportTests.setUp
    report = CostReportTests.report
    run_cli = CostReportTests.run_cli
    make_basic = CostReportTests.make_basic

    def make_tools(self):
        write_jsonl(self.session, [
            user("go"),
            tool_turn("o1", usage(10, 0, 0), ("o1a", "Bash", {"command": "git status"})),
            {"type": "cost-state", "totalCostUSD": 1.0, "modelUsage": {}},
        ])
        write_jsonl(self.subdir / "agent-a.jsonl", [
            user("Read and execute .ai/runs/T/dev/dev_prompt.md"),
            tool_turn("m1", usage(100, 0, 0), ("t1", "Read", {"file_path": "a"}), ("t2", "Grep", {"pattern": "x"}),
                      ("t3", "Edit", {"file_path": "a"}), ("t4", "Bash", {"command": "pytest -q"})),
            result_for("t4", "ok"),
            tool_turn("m1", usage(100, 0, 0), ("t1", "Read", {"file_path": "a"})),
            assistant("m2", usage(50, 0, 0)),
            tool_turn("m3", usage(20, 0, 0), ("t5", "mcp__srv__tool", {})),
        ])

    def test_split_equal_per_turn_and_reconciles(self):
        self.make_tools()
        agent = self.report()["sessions"][0]["agents"][0]
        tools = agent["tools"]
        def turn_usd(out):
            return cost_report.estimate_usd(cost_report.usage_counts(usage(out, 0, 0)), cost_report.DEFAULT_RATES)

        self.assertEqual({t: e["calls"] for t, e in tools.items() if e["calls"]},
                         {"read": 1, "search": 1, "edit": 1, "bash_test": 1, "mcp": 1})
        self.assertAlmostEqual(tools["read"]["usd"], turn_usd(100) / 4, places=6)
        self.assertAlmostEqual(tools["mcp"]["usd"], turn_usd(20), places=6)
        self.assertAlmostEqual(tools["no_tool"]["usd"], turn_usd(50), places=6)
        self.assertEqual(agent["tool_calls"], 5)
        self.assertAlmostEqual(sum(e["usd"] for e in tools.values()), agent["est_usd"], places=3)

    def test_breakdown_shares_ratios_and_orchestrator(self):
        self.make_tools()
        rep = self.report()
        self.assertEqual([r["stage"] for r in rep["stages"]], ["dev_prompt"])
        rows = {r["stage"]: r for r in rep["tool_breakdown"]}
        self.assertEqual(set(rows), {"dev_prompt", "orchestrator"})
        dev = rows["dev_prompt"]
        self.assertEqual(dev["calls"], 5)
        self.assertAlmostEqual(sum(t["call_share"] for t in dev["types"].values()), 1.0, places=2)
        self.assertAlmostEqual(sum(t["cost_share"] for t in dev["types"].values()), 1.0, places=2)
        self.assertEqual(dev["explore_share"], 0.4)
        self.assertEqual(dev["edit_share"], 0.2)
        self.assertEqual(dev["test_share"], 0.2)
        self.assertEqual(dev["explore_to_edit"], 2.0)
        orch = rows["orchestrator"]
        self.assertEqual((orch["types"]["bash_git"]["calls"], orch["explore_to_edit"]), (1, None))
        sess = rep["sessions"][0]
        self.assertEqual(sess["main"]["tools"]["bash_git"]["calls"], 1)

    def test_signals_in_report_and_text(self):
        write_jsonl(self.session, [user("go")])
        write_jsonl(self.subdir / "agent-a.jsonl", [
            user("Read and execute .ai/runs/T/dev/dev_prompt.md"),
            tool_turn("m1", usage(10, 0, 0), ("a", "Bash", {"command": "rtk grep foo"})),
            result_for("a", "[+4 more]"),
            tool_turn("m2", usage(10, 0, 0), ("b", "Bash", {"command": "rtk proxy grep foo"})),
        ])
        rep = self.report()
        row = rep["rtk_signals"][0]
        self.assertEqual((row["truncated_results"], row["retry_after_truncation"], row["rtk_proxy"],
                          row["rerun_same"], row["suspect_calls"]), (1, 1, 1, 1, 1))
        self.assertEqual(row["suspect_call_share"], 0.5)
        self.assertEqual(row["suspect_cost_share"], 0.5)
        text = cost_report.render_text(rep)
        self.assertIn("Tool mix per stage", text)
        self.assertIn("rtk truncation / retry signals (heuristic", text)
        self.assertLess(text.index("Per stage (all sessions)"), text.index("Tool mix per stage"))

    def test_zero_tool_calls_and_empty_transcripts(self):
        write_jsonl(self.session, [user("go")])
        write_jsonl(self.subdir / "agent-a.jsonl", [user("x"), assistant("m", usage(5, 0, 0))])
        (self.subdir / "agent-b.jsonl").write_text("")
        rep = self.report()
        for row in rep["tool_breakdown"]:
            self.assertEqual(row["explore_share"], 0)
            self.assertIsNone(row["explore_to_edit"])
        text = cost_report.render_text(rep)
        self.assertIn("n/a", text)

    def test_backward_compatible_keys(self):
        self.make_basic()
        rep = self.report()
        sess = rep["sessions"][0]
        old_agent = {"agent": "agent-a", "stage": "architect_prompt", "calls": 2, "tool_calls": 1,
                     "tool_calls_per_message": 0.5,
                     "tokens": {"input": 2, "output": 500, "cache_write": 24100, "cache_read": 60000},
                     "est_usd": 0.1, "first_call_cache_read": 18000, "first_call_cache_write": 24000}
        extra = ("tools", "signals", "bash_other_split")
        agent = {k: v for k, v in sess["agents"][0].items() if k not in extra}
        self.assertEqual(agent, dict(old_agent, est_usd=agent["est_usd"]))
        self.assertEqual(set(sess), {"session", "total_cost_usd", "main", "subagents", "agents"})
        self.assertEqual({k for k in sess["main"] if k not in extra}, {"calls", "tokens", "est_usd"})
        self.assertEqual(set(rep), {"rates_usd_per_mtok", "sessions", "stages", "tool_breakdown", "rtk_signals"})
        self.assertEqual({r["stage"] for r in rep["stages"]}, {"architect_prompt", "dev_prompt"})

    def make_other(self):
        write_jsonl(self.session, [
            user("go"),
            tool_turn("o1", usage(10, 0, 0), ("o1a", "Bash", {"command": "sleep 1"})),
        ])
        write_jsonl(self.subdir / "agent-a.jsonl", [
            user("Read and execute .ai/runs/T/dev/dev_prompt.md"),
            tool_turn("m1", usage(100, 0, 0), ("r1", "Read", {"file_path": "a"}), ("r2", "Read", {"file_path": "b"}),
                      ("r3", "Edit", {"file_path": "a"}), ("b1", "Bash", {"command": "cat > f <<'EOF'\nx\nEOF"})),
            tool_turn("m2", usage(60, 0, 0), ("b2", "Bash", {"command": "python3 s.py"})),
            tool_turn("m3", usage(40, 0, 0), ("b3", "Bash", {"command": "zzz --opt secret"}),
                      ("b4", "Bash", {"command": "zzz again"})),
            tool_turn("m4", usage(20, 0, 0), ("b5", "Bash", {"command": 7}), ("b6", "Read", {"file_path": "c"})),
        ])
        write_jsonl(self.subdir / "agent-b.jsonl", [
            user("Read and execute .ai/runs/T/dev/dev_prompt.md"),
            tool_turn("n1", usage(30, 0, 0), ("c1", "Bash", {"command": "mkdir -p x"}),
                      ("c2", "Bash", {"command": "yyy q"})),
        ])

    def test_other_split_reconciles_per_agent_stage_and_session(self):
        self.make_other()
        rep = self.report()
        sess = rep["sessions"][0]
        for unit in (*sess["agents"], sess["main"]):
            split, other = unit["bash_other_split"], unit["tools"]["bash_other"]
            self.assertEqual(sum(b["calls"] for b in split["buckets"].values()), other["calls"])
            self.assertAlmostEqual(sum(b["usd"] for b in split["buckets"].values()), other["usd"], places=5)
        dev = {r["stage"]: r for r in rep["tool_breakdown"]}["dev_prompt"]
        buckets = dev["other_buckets"]
        self.assertEqual(sum(b["calls"] for b in buckets.values()), dev["types"]["bash_other"]["calls"])
        self.assertAlmostEqual(sum(b["usd"] for b in buckets.values()), dev["types"]["bash_other"]["usd"], places=3)
        self.assertEqual({b: e["calls"] for b, e in buckets.items() if e["calls"]},
                         {"shell_write": 1, "script_run": 1, "fs_nav": 1, "unknown": 4})
        self.assertEqual(buckets["shell_write"]["call_share"], round(1 / dev["calls"], 3))
        self.assertEqual(set(buckets), set(cost_report.OTHER_BUCKETS))

    def test_edit_like_and_unknown_commands(self):
        self.make_other()
        dev = {r["stage"]: r for r in self.report()["tool_breakdown"]}["dev_prompt"]
        self.assertEqual(dev["calls"], 11)
        self.assertEqual((dev["edit_like_calls"], dev["edit_share"]), (2, round(1 / 11, 3)))
        self.assertEqual(dev["edit_like_share"], round(2 / 11, 3))
        self.assertEqual(dev["explore_to_edit"], 3.0)
        self.assertEqual(dev["explore_to_edit_like"], 1.5)
        self.assertGreater(dev["edit_like_cost_share"], dev["edit_cost_share"])
        self.assertEqual(dev["unknown_commands"],
                         [{"cmd": "zzz", "calls": 2}, {"cmd": "(none)", "calls": 1}, {"cmd": "yyy", "calls": 1}])
        self.assertNotIn("secret", json.dumps(dev))

    def test_zero_other_and_zero_edit_like(self):
        self.make_tools()
        rep = self.report()
        for row in rep["tool_breakdown"]:
            self.assertEqual(sum(b["calls"] for b in row["other_buckets"].values()), 0)
            self.assertEqual(row["unknown_commands"], [])
            self.assertEqual(row["edit_like_calls"], row["types"]["edit"]["calls"])
        orch = {r["stage"]: r for r in rep["tool_breakdown"]}["orchestrator"]
        self.assertEqual((orch["edit_like_share"], orch["edit_like_cost_share"]), (0, 0))
        self.assertIsNone(orch["explore_to_edit_like"])
        text = cost_report.render_text(rep)
        self.assertIn("Explore vs edit-like per stage", text)
        self.assertNotIn("Largest unknown bash_other commands", text)
        self.assertFalse([ln for ln in text.splitlines() if ln.split()[1:2] and ln.split()[1].startswith(".")])
        orch_line = [ln for ln in text.split("Explore vs edit-like per stage")[1].splitlines()
                     if ln.strip().startswith("orchestrator")][0]
        self.assertIn("n/a", orch_line)

    def test_text_is_additive_for_buckets(self):
        self.make_other()
        text = cost_report.render_text(self.report())
        lines = text.splitlines()
        own = [i for i, ln in enumerate(lines) if ln.startswith("  dev_prompt") and " bash_other " in ln]
        self.assertEqual(len(own), 1)
        subs = lines[own[0] + 1:own[0] + 5]
        self.assertTrue(all(ln.split()[1].startswith(".") for ln in subs), subs)
        self.assertEqual([ln.split()[1] for ln in subs], [".shell_write", ".script_run", ".fs_nav", ".unknown"])
        self.assertIn("Largest unknown bash_other commands per stage", text)
        self.assertIn("zzz (2)", text)
        self.assertLess(text.index("Explore vs edit vs test"), text.index("Explore vs edit-like per stage"))
        self.assertLess(text.index("Largest unknown"), text.index("rtk truncation / retry signals"))
        # Dropping the new sub-rows and sections leaves the original rendering intact.
        kept, skipping = [], False
        for ln in lines:
            if ln.startswith("Explore vs edit-like") or ln.startswith("Largest unknown"):
                skipping = True
            elif skipping and ln.startswith("rtk truncation"):
                skipping = False
            if skipping or (len(ln.split()) > 1 and ln.split()[1].startswith(".")):
                continue
            kept.append(ln)
        self.assertEqual([ln for ln in kept if ln.strip().startswith("dev_prompt") and " bash_other " in ln], [lines[own[0]]])
        self.assertIn("Explore vs edit vs test per stage (explore = read + search + bash_search + bash_read)", kept)
        self.assertIn("rtk truncation / retry signals (heuristic, suspected only)", kept)

    def test_cli_json_and_rates(self):
        self.make_tools()
        base = json.loads(self.run_cli("--projects-dir", str(self.proj), "--json").stdout)
        dbl = json.loads(self.run_cli("--projects-dir", str(self.proj), "--json", "--rates", '{"output": 30}').stdout)
        b = {r["stage"]: r for r in base["tool_breakdown"]}["dev_prompt"]["usd"]
        d = {r["stage"]: r for r in dbl["tool_breakdown"]}["dev_prompt"]["usd"]
        self.assertAlmostEqual(d, b * 2, places=3)
        r = self.run_cli("--projects-dir", str(self.proj))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Explore vs edit vs test", r.stdout)

    def test_cli_other_buckets_json_and_rates(self):
        self.make_other()
        base = json.loads(self.run_cli("--projects-dir", str(self.proj), "--json").stdout)
        dbl = json.loads(self.run_cli("--projects-dir", str(self.proj), "--json", "--rates", '{"output": 30}').stdout)
        b = {r["stage"]: r for r in base["tool_breakdown"]}["dev_prompt"]["other_buckets"]
        d = {r["stage"]: r for r in dbl["tool_breakdown"]}["dev_prompt"]["other_buckets"]
        self.assertGreater(b["unknown"]["usd"], 0)
        for name in b:
            self.assertAlmostEqual(d[name]["usd"], b[name]["usd"] * 2, places=3)


if __name__ == "__main__":
    unittest.main()
