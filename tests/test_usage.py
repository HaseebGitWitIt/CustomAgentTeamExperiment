"""Exercise cumulative counters with synthetic Codex events only."""
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from usage import copilot_snapshot, load_copilot_report, measure, timestamp, write_snapshot


def at(second):
    return f"2026-12-28T12:00:{second:02}Z"


def event(second, amount, last=None):
    def counts(n):
        return dict(input_tokens=n * 10, cached_input_tokens=n * 6,
                    output_tokens=n, total_tokens=n * 11)

    info = None if amount is None else dict(total_token_usage=counts(amount),
                                           last_token_usage=counts(last or 1))
    return json.dumps(dict(timestamp=at(second), type="event_msg",
                           payload=dict(type="token_count", info=info)))


class UsageTests(unittest.TestCase):
    def test_interval_and_repeat(self):
        rows = [event(0, 10), event(1, 12), event(2, 13), event(3, 14)]
        start, end = timestamp(at(1)), timestamp(at(2))
        result = measure(rows, start, end)
        self.assertEqual(result, measure(rows, start, end))
        self.assertEqual(result["input_tokens"], 30)
        self.assertEqual(result["cached_input_tokens"], 18)
        self.assertEqual(result["output_tokens"], 3)
        self.assertEqual(result["total_tokens"], 33)
        self.assertEqual(result["through"], end.isoformat())

    def test_proven_fresh_session(self):
        metadata = json.dumps(dict(type="session_meta", timestamp=at(1)))
        rows = [metadata, event(2, 5, last=5)]
        self.assertEqual(measure(rows, timestamp(at(1)), timestamp(at(3)))["total_tokens"], 55)
        with self.assertRaises(ValueError):
            measure(rows, timestamp(at(2)), timestamp(at(3)))

    def test_missing_baseline_incomplete_and_reset(self):
        for rows in ([], [event(0, 2)], [event(1, 2)], [event(0, 2), event(1, None)],
                     [event(0, 2), event(1, 1), event(2, 5)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                measure(rows, timestamp(at(1)), timestamp(at(2)))

    def test_models_and_optional_reasoning(self):
        def turn(second, model):
            return json.dumps(dict(timestamp=at(second), type="turn_context", payload=dict(model=model)))

        def observation(second, n):
            row = json.loads(event(second, n))
            row["payload"]["info"]["total_token_usage"]["reasoning_output_tokens"] = n // 2
            return json.dumps(row)

        rows = [turn(0, "first"), observation(0, 2), observation(1, 4), turn(2, "second"),
                observation(2, 6), turn(3, "later"), observation(3, 8)]
        result = measure(rows, timestamp(at(1)), timestamp(at(2)))
        self.assertEqual(result["model"], "first, second")
        self.assertEqual(result["reasoning_output_tokens"], 2)
        self.assertEqual(result["total_tokens"], 44)
        missing = measure([event(0, 1), event(1, 3)], timestamp(at(1)), timestamp(at(2)))
        self.assertEqual(missing["model"], "unavailable")
        self.assertIsNone(missing["reasoning_output_tokens"])


def copilot_model(input_tokens, output_tokens, cache_read, reasoning):
    return {"usage": {"inputTokens": input_tokens, "outputTokens": output_tokens,
                      "cacheReadTokens": cache_read, "reasoningTokens": reasoning}}


def copilot_report():
    return {
        "sessionStartTime": "2026-12-30T12:00:00Z",
        "totalApiDurationMs": 9000,
        "totalNanoAiu": 789,
        "totalPremiumRequestCost": 4,
        "tokenDetails": {
            "input": {"tokenCount": 90},
            "cache_read": {"tokenCount": 80},
            "cache_write": {"tokenCount": 3},
            "output": {"tokenCount": 40},
        },
        "modelMetrics": {
            "model-b": copilot_model(70, 10, 20, 2),
            "model-a": copilot_model(100, 30, 60, 8),
        },
        "agentMetrics": {
            "main": {
                "modelMetrics": {
                    "model-a": copilot_model(70, 20, 40, 5),
                    "model-b": copilot_model(50, 8, 15, 2),
                }
            },
            "worker": {
                "modelMetrics": {
                    "model-a": copilot_model(30, 10, 20, 3),
                    "model-b": copilot_model(20, 2, 5, 0),
                }
            },
        },
    }


class CopilotTests(unittest.TestCase):
    def test_agent_slices_partition_session_without_double_counting(self):
        main = copilot_snapshot(copilot_report(), "main")
        worker = copilot_snapshot(copilot_report(), "worker")
        self.assertEqual(main, {
            "model": "model-a, model-b",
            "from": "2026-12-30T12:00:00+00:00",
            "through": "unavailable",
            "input_tokens": 120,
            "cached_input_tokens": 55,
            "output_tokens": 28,
            "reasoning_output_tokens": 7,
            "total_tokens": 148,
        })
        self.assertEqual(worker["input_tokens"], 50)
        self.assertEqual(worker["cached_input_tokens"], 25)
        self.assertEqual(worker["output_tokens"], 12)
        self.assertEqual(worker["reasoning_output_tokens"], 3)
        self.assertEqual(worker["total_tokens"], 62)
        self.assertEqual(main["total_tokens"] + worker["total_tokens"], 210)
        with self.assertRaisesRegex(ValueError, "agent not found"):
            copilot_snapshot(copilot_report(), "unknown")

    def test_missing_optional_counters_and_time_are_explicit(self):
        report = copilot_report()
        for metrics in [report["modelMetrics"], *(a["modelMetrics"] for a in report["agentMetrics"].values())]:
            for model in metrics.values():
                model["usage"].pop("reasoningTokens")
                model["usage"].pop("cacheReadTokens")
        report.pop("sessionStartTime")
        result = copilot_snapshot(report, "main")
        self.assertIsNone(result["cached_input_tokens"])
        self.assertEqual(result["reasoning_output_tokens"], None)
        self.assertEqual(result["from"], "unavailable")

    def test_missing_cache_read_everywhere_is_unavailable(self):
        report = copilot_report()
        for metrics in [report["modelMetrics"], *(a["modelMetrics"] for a in report["agentMetrics"].values())]:
            for model in metrics.values():
                model["usage"].pop("cacheReadTokens")
        report["tokenDetails"].pop("cache_read")
        result = copilot_snapshot(report, "main")
        self.assertEqual(result["input_tokens"], 120)
        self.assertIsNone(result["cached_input_tokens"])

    def test_invalid_or_incomplete_counters_and_ambiguous_totals_rejected(self):
        mutations = (
            lambda r: r["modelMetrics"]["model-a"]["usage"].pop("inputTokens"),
            lambda r: r["modelMetrics"]["model-a"]["usage"].update(outputTokens=-1),
            lambda r: r["modelMetrics"]["model-a"]["usage"].update(inputTokens=True),
            lambda r: r["modelMetrics"]["model-a"]["usage"].update(cacheReadTokens=101),
            lambda r: r["modelMetrics"]["model-a"]["usage"].update(reasoningTokens=31),
            lambda r: r["agentMetrics"]["worker"]["modelMetrics"]["model-a"]["usage"].update(inputTokens=29),
            lambda r: r["tokenDetails"]["output"].update(tokenCount=39),
            lambda r: r["tokenDetails"].update(cache_read=None),
            lambda r: r.update(sessionStartTime=None),
        )
        for mutate in mutations:
            report = copilot_report()
            mutate(report)
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                copilot_snapshot(report, "main")


class CsvTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "usage.csv"

    def rows(self):
        with self.path.open(newline="", encoding="utf-8") as file:
            return list(csv.DictReader(file))

    def run_report(self, *args, task="demo", description="Example", error=None):
        tool = Path(__file__).resolve().parents[1] / "tools" / "usage.py"
        result = subprocess.run([sys.executable, "-B", str(tool), "--csv", str(self.path),
                                 "--task", task, "--description", description, *args],
                                text=True, capture_output=True)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            if result.stdout:
                return json.loads(result.stdout)

    def test_fresh_team_retry_and_follow_up(self):
        self.run_report("--check", error="Missing roles: manager, dev, writer")
        self.assertFalse(self.path.exists())
        self.run_report("--init")
        self.assertEqual([r["source"] for r in self.rows()], ["pending"] * 3)
        self.run_report("--snapshot", '{"total_tokens":36}', "--role", "manager")
        history = self.path.read_bytes()
        self.run_report("--init")
        self.assertEqual(self.path.read_bytes(), history)
        self.run_report("--check", error="Pending roles: dev, writer")
        self.run_report("--check", "--role", "manager", error="Pending roles: dev, writer")
        self.run_report("--snapshot", "{}", "--role", "writer", "--source", "Copilot")
        self.run_report("--snapshot", '{"total_tokens":12}', "--role", "dev")
        self.run_report("--init", task="follow-up", description="Fix")
        self.assertEqual(len(self.rows()), 6)
        self.run_report("--check", task="follow-up", description="Fix", error="Pending roles")
        self.assertEqual(self.run_report("--check"), dict(task="demo", total_tokens=48,
                         measured_roles=2, roles=3, unavailable_roles=["writer"]))
        self.assertEqual(self.rows()[0]["repository_share_pct"], "75.00")
        self.assertEqual(self.rows()[1]["repository_share_pct"], "unavailable")
        for action in ("--init", "--check"):
            self.run_report(action, description="New request", error="different description")

    def test_solo_and_partial_team(self):
        solo = ("--role", "manager")
        self.run_report("--init", *solo)
        self.run_report("--snapshot", "{}", *solo)
        self.assertEqual(self.run_report("--check", *solo)["total_tokens"], "unavailable")
        self.run_report("--check", error="Missing roles: dev, writer")
        pair = (*solo, "--role", "dev")
        self.run_report("--init", *pair)
        self.run_report("--snapshot", '{"total_tokens":0}', "--role", "dev")
        self.assertEqual(self.run_report("--check", *pair)["total_tokens"], 0)
        self.assertEqual(len(self.rows()), 2)

    def test_refuse_report_symlink(self):
        target = self.path.with_name("outside.csv")
        self.path.symlink_to(target)
        for args in [("--init",), ("--check",), ("--snapshot", "{}", "--role", "dev")]:
            self.run_report(*args, error="symbolic link")
            self.assertTrue(self.path.is_symlink())
            self.assertFalse(target.exists())

    def test_replace_and_recalculate(self):
        detail = dict(model="one, two", input_tokens=100, cached_input_tokens=25,
                      output_tokens=20, reasoning_output_tokens=5, total_tokens=120)
        write_snapshot(self.path, "app", "old", "Earlier", "dev", "Copilot", {"total_tokens": 60})
        write_snapshot(self.path, "app", "new", "Report", "manager", "Codex", {"total_tokens": 60})
        write_snapshot(self.path, "app", "new", "Draft", "dev", "Codex", {"total_tokens": 50})
        write_snapshot(self.path, "app", "new", "CSV, usage", "dev", "Codex", detail)
        old, manager, dev = self.rows()
        self.assertEqual(old["repository_share_pct"], "25.00")
        self.assertEqual(manager["repository_share_pct"], "25.00")
        self.assertEqual(dev["repository_share_pct"], "50.00")
        self.assertEqual(dev["cache_hit_pct"], "25.00")
        self.assertEqual(dev["model"], "one, two")
        self.assertEqual(dev["description"], "CSV, usage")
        self.assertEqual(old["model"], "unavailable")

    def test_missing_and_zero(self):
        write_snapshot(self.path, "app", "one", "Partial", "writer", "Copilot", {})
        write_snapshot(self.path, "app", "two", "Empty", "dev", "Codex",
                       dict(total_tokens=0, input_tokens=0, cached_input_tokens=0))
        for item in self.rows():
            self.assertEqual(item["cache_hit_pct"], "unavailable")
            self.assertEqual(item["repository_share_pct"], "unavailable")
        with self.assertRaises(ValueError):
            write_snapshot(self.path, "app", "two", "Bad", "dev", "Codex", dict(total_tokens=-1))
        self.assertEqual(len(self.rows()), 2)

    def test_copilot_import_retries_replace_and_preserve_other_tasks(self):
        tool = Path(__file__).resolve().parents[1] / "tools" / "usage.py"
        report_file = self.path.with_name("copilot.json")
        report_file.write_text(json.dumps(copilot_report()), encoding="utf-8")
        write_snapshot(self.path, self.path.parent.name, "prior", "Keep", "writer", "Codex",
                       {"total_tokens": 10})
        commands = [
            [sys.executable, "-B", str(tool), "--csv", str(self.path),
             "--task", "copilot", "--description", "Copilot report",
             "--role", "manager", "--copilot-usage-file", str(report_file),
             "--copilot-agent", "main"],
            [sys.executable, "-B", str(tool), "--csv", str(self.path),
             "--task", "copilot", "--description", "Copilot report",
             "--role", "dev", "--copilot-usage-file", str(report_file),
             "--copilot-agent", "worker"],
        ]
        for command in commands + [commands[1]]:
            result = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        imported = {row["task"]: row for row in self.rows()}
        self.assertEqual(set(imported), {"prior", "copilot"})
        self.assertEqual(imported["prior"]["total_tokens"], "10")
        rows = [row for row in self.rows() if row["task"] == "copilot"]
        by_role = {row["role"]: row for row in rows}
        self.assertEqual(by_role["manager"]["source"], "Copilot CLI agent=main")
        self.assertEqual(by_role["dev"]["source"], "Copilot CLI agent=worker")
        self.assertEqual(by_role["manager"]["total_tokens"], "148")
        self.assertEqual(by_role["dev"]["total_tokens"], "62")
        self.assertEqual(sum(int(row["total_tokens"]) for row in rows), 210)
        self.assertEqual(by_role["manager"]["cache_hit_pct"], "45.83")
        self.assertEqual(by_role["dev"]["cache_hit_pct"], "50.00")
        self.assertEqual(by_role["manager"]["through"], "unavailable")
        report_file.unlink()

    def test_copilot_import_requires_exact_agent(self):
        report_file = self.path.with_name("copilot.json")
        report_file.write_text(json.dumps(copilot_report()), encoding="utf-8")
        self.run_report("--copilot-usage-file", str(report_file), "--role", "manager",
                        error="Supply --copilot-agent")
        self.run_report("--copilot-usage-file", str(report_file), "--copilot-agent", "missing",
                        "--role", "manager", error="agent not found")
        self.assertFalse(self.path.exists())

    def test_copilot_report_file_guards_symlinks_and_size(self):
        report_file = self.path.with_name("copilot.json")
        report_file.write_text(json.dumps(copilot_report()), encoding="utf-8")
        link = self.path.with_name("copilot-link.json")
        link.symlink_to(report_file)
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            load_copilot_report(link, "main")
        oversized = self.path.with_name("oversized.json")
        oversized.write_bytes(b" " * (5 * 1024 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, "too large"):
            load_copilot_report(oversized, "main")

    def test_copilot_report_file_rejects_duplicate_json_fields(self):
        tool = Path(__file__).resolve().parents[1] / "tools" / "usage.py"
        report_file = self.path.with_name("copilot.json")
        report_file.write_text('{"modelMetrics": {}, "modelMetrics": {}}', encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", str(tool), "--csv", str(self.path),
                                 "--task", "copilot", "--description", "Copilot report",
                                 "--role", "dev", "--copilot-usage-file", str(report_file),
                                 "--copilot-agent", "main"],
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Duplicate JSON field", result.stderr)
        self.assertFalse(self.path.exists())
