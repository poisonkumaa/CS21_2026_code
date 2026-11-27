"""CLI integration tests: python -m unittest discover -s tests -p test_solver.py -v.

Build the solver first, or set JSSP_EXE to an existing executable. The schedule
checker below uses only the instance and result JSON, independently of C++ code.
"""

from collections import Counter, defaultdict
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FT06 = (
    ROOT / "benchmarks-main" / "jobshop" / "instances" / "text"
    / "FisherThompson1963" / "ft06.txt"
)
BASE_CONFIG = {
    "method": "ga",
    "population_size": 8,
    "elite_count": 1,
    "tournament_size": 3,
    "max_generations": 3,
    "max_evaluations": 0,
    "time_limit_seconds": 0,
    "sa_interval": 1,
    "sa_iterations": 6,
    "sa_target_count": 1,
    "entropy_threshold": 1,
    "stagnation_generations": 0,
    "log_interval": 1,
    "stop_at_lower_bound": False,
}


def read_instance(path):
    """Read the small standard-format fixtures, without using solver helpers."""
    tokens = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        tokens.extend(int(token) for token in line.split("#")[0].split("//")[0].split())
    jobs, machines = tokens[:2]
    if len(tokens) != 2 + 2 * jobs * machines:
        raise ValueError("結合テスト用の問題データが不正です。")
    operations = {}
    for job in range(jobs):
        for step in range(machines):
            position = 2 + 2 * (job * machines + step)
            operations[job, step] = tuple(tokens[position:position + 2])
    return jobs, machines, operations


def without_timings(value):
    if isinstance(value, dict):
        timing_fields = {"process_seconds", "elapsed_seconds", "ga_seconds", "sa_seconds",
                         "elapsed_seconds_before", "elapsed_seconds_after", "duration_seconds"}
        return {key: without_timings(item) for key, item in value.items() if key not in timing_fields}
    if isinstance(value, list):
        return [without_timings(item) for item in value]
    return value


class SolverIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        executable = Path(os.environ.get("JSSP_EXE", str(ROOT / "build" / "jssp.exe")))
        cls.executable = (ROOT / executable).resolve() if not executable.is_absolute() else executable.resolve()
        if not cls.executable.is_file():
            raise unittest.SkipTest(
                f"ソルバーが未ビルドです: {cls.executable}。先にビルドするか JSSP_EXE を指定してください。"
            )
        if not FT06.is_file():
            raise unittest.SkipTest(f"ローカルのJSPLib ft06がありません: {FT06}")
        cls.build_dir = (ROOT / "build").resolve()
        if not cls.build_dir.is_relative_to(ROOT) or cls.build_dir == ROOT:
            raise RuntimeError("結合テストの一時ディレクトリは build/ 内に置いてください。")
        cls.build_dir.mkdir(exist_ok=True)
        cls.process_env = os.environ.copy()
        # Also permit a developer's dynamic MinGW build; the normal build is static.
        compiler = shutil.which("g++")
        if os.name == "nt" and compiler:
            cls.process_env["PATH"] = str(Path(compiler).parent) + os.pathsep + cls.process_env.get("PATH", "")

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="solver-test-", dir=self.build_dir)
        self.work = Path(self.temporary.name).resolve()
        if not self.work.is_relative_to(self.build_dir) or self.work == self.build_dir:
            raise RuntimeError("テスト用の一時ディレクトリが許可範囲外です。")
        self.addCleanup(self.cleanup_temporary)
        self.config_number = 0

    def cleanup_temporary(self):
        # Resolve the target immediately before recursive TemporaryDirectory cleanup.
        resolved = Path(self.temporary.name).resolve()
        if not resolved.is_relative_to(self.build_dir) or resolved == self.build_dir:
            raise RuntimeError("テスト用ディレクトリ外の削除はできません。")
        self.temporary.cleanup()

    def config_file(self, overrides=None):
        self.config_number += 1
        path = self.work / f"config_{self.config_number}.json"
        path.write_text(json.dumps({**BASE_CONFIG, **(overrides or {})}), encoding="utf-8")
        return path

    def invoke(self, overrides=None, *, instance=FT06, config_path=None,
               seed=1729, output=None, extra=()):
        config_path = config_path or self.config_file(overrides)
        arguments = ["--instance", str(instance),
                     "--config", str(config_path), "--seed", str(seed)]
        if output is not None:
            arguments.extend(["--output", str(output)])
        arguments.extend(extra)
        return self.invoke_arguments(arguments)

    def invoke_arguments(self, arguments):
        return subprocess.run(
            [str(self.executable), *map(str, arguments)],
            cwd=self.work, env=self.process_env, capture_output=True,
            text=True, encoding="utf-8", errors="strict", timeout=20, check=False,
        )

    def parse_json(self, contents):
        def reject_constant(value):
            raise ValueError(f"JSONで許可されていない定数です: {value}")

        result = json.loads(contents, parse_constant=reject_constant)

        def finite(value):
            if isinstance(value, float):
                self.assertTrue(math.isfinite(value), "JSONに有限でない数値が含まれています。")
            elif isinstance(value, dict):
                for item in value.values():
                    finite(item)
            elif isinstance(value, list):
                for item in value:
                    finite(item)

        finite(result)
        return result

    def successful(self, process, *, instance=FT06):
        self.assertEqual(process.returncode, 0, process.stderr)
        result = self.parse_json(process.stdout)
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["status"], "ok")
        self.assertIs(result["result"]["valid"], True)
        self.assert_schedule(result, instance)
        budget = result["budget"]
        self.assertEqual(budget["evaluations"], budget["ga_evaluations"] + budget["sa_evaluations"])
        self.assertEqual(result["history"][-1]["evaluations"], budget["evaluations"])
        previous_best = math.inf
        for entry in result["history"]:
            self.assertLessEqual(entry["best_makespan"], previous_best)
            previous_best = entry["best_makespan"]
            for field in ("entropy_before_sa", "entropy_after_sa"):
                self.assertGreaterEqual(entry[field], 0)
                self.assertLessEqual(entry[field], 1)
        return result

    def assert_schedule(self, result, instance):
        """Check coverage, assignment, durations, precedence and machine capacity."""
        jobs, machines, expected = read_instance(instance)
        self.assertEqual(result["instance"]["jobs"], jobs)
        self.assertEqual(result["instance"]["machines"], machines)
        self.assertEqual(len(result["schedule"]), jobs * machines)
        scheduled = {}
        by_machine = defaultdict(list)
        for operation in result["schedule"]:
            for field in ("job", "step", "machine", "start", "end"):
                self.assertIs(type(operation[field]), int, field)
            key = operation["job"], operation["step"]
            self.assertIn(key, expected)
            self.assertNotIn(key, scheduled, "工程が重複しています。")
            machine, duration = expected[key]
            self.assertEqual(operation["machine"], machine)
            self.assertGreaterEqual(operation["start"], 0)
            self.assertEqual(operation["end"] - operation["start"], duration)
            scheduled[key] = operation
            by_machine[machine].append(operation)
        self.assertEqual(set(scheduled), set(expected))
        for job in range(jobs):
            for step in range(1, machines):
                self.assertLessEqual(scheduled[job, step - 1]["end"], scheduled[job, step]["start"])
        for operations in by_machine.values():
            ordered = sorted(operations, key=lambda item: item["start"])
            for earlier, later in zip(ordered, ordered[1:]):
                self.assertLessEqual(earlier["end"], later["start"], "同じ機械で処理時間が重複しています。")
        self.assertEqual(result["result"]["makespan"], max(item["end"] for item in scheduled.values()))
        self.assertEqual(Counter(result["chromosome"]), Counter({job: machines for job in range(jobs)}))

    def assert_error(self, process):
        self.assertNotEqual(process.returncode, 0)
        self.assertTrue(process.stderr.strip())
        result = self.parse_json(process.stdout)
        self.assertEqual(result["status"], "error")
        self.assertIs(result["result"]["valid"], False)
        self.assertTrue(result["error"])
        self.assertRegex(result["error"], r"[ぁ-んァ-ヶ一-龠]")
        self.assertIn(result["error"], process.stderr)
        self.assertNotIn("[json.exception", result["error"])
        return result

    def test_argument_errors_and_giant_seed_are_reported_in_japanese(self):
        cases = [
            ([], "--instance は必須"),
            (["--unknown"], "未対応の引数"),
            (["--instance"], "値が指定されていません"),
            (["--seed", "9" * 200], "seed が上限"),
            (["--seed", "4294967296"], "seed が上限"),
            (["--seed", "abc"], "整数で指定"),
        ]
        for arguments, expected in cases:
            with self.subTest(arguments=arguments):
                result = self.assert_error(self.invoke_arguments(arguments))
                self.assertIn(expected, result["error"])
                self.assertNotIn("stoull", result["error"])
                self.assertEqual(result["result"]["termination_reason"], "error")

    def test_json_parse_type_and_numeric_range_errors_are_contextual_japanese(self):
        cases = [
            ('{"method":', "設定JSONの書式"),
            ('{"method":1}', "method は文字列"),
            ('{"max_evaluations":18446744073709551615}', "整数が大きすぎます"),
            ('{"sa_initial_temperature":1e999}', "設定JSONの数値"),
        ]
        for index, (contents, expected) in enumerate(cases):
            with self.subTest(contents=contents):
                path = self.work / f"日本語の不正設定 {index}.json"
                path.write_text(contents, encoding="utf-8")
                result = self.assert_error(self.invoke(config_path=path))
                self.assertIn(expected, result["error"])

    def test_bad_instance_numeric_token_is_reported_in_japanese(self):
        path = self.work / "不正な問題.txt"
        path.write_text("1 1\n0 " + "9" * 100 + "\n", encoding="utf-8")
        result = self.assert_error(self.invoke(instance=path))
        self.assertIn("問題データの値を64ビット整数", result["error"])

    def test_japanese_error_json_and_help_remain_utf8(self):
        config = self.work / "日本語の設定.json"
        config.write_text('{"method":', encoding="utf-8")
        output = self.work / "日本語のエラー結果.json"
        process = self.invoke(config_path=config, output=output)
        self.assertEqual(process.returncode, 2)
        self.assertEqual(process.stdout, "")
        result = self.parse_json(output.read_bytes().decode("utf-8", errors="strict"))
        self.assertEqual(result["status"], "error")
        self.assertIn("設定JSONの書式", result["error"])
        self.assertIn(str(config), result["error"])
        self.assertIn(result["error"], process.stderr)
        self.assertNotIn("\ufffd", process.stderr)
        help_process = self.invoke_arguments(["--help"])
        self.assertEqual(help_process.returncode, 0)
        self.assertIn("使い方", help_process.stdout)
        self.assertIn("--instance", help_process.stdout)
        self.assertEqual(help_process.stderr, "")

    def test_three_methods_emit_feasible_schedules_and_sa_is_triggered(self):
        for method in ("ga", "ga_periodic_sa", "ga_entropy_sa"):
            with self.subTest(method=method):
                result = self.successful(self.invoke({"method": method}))
                self.assertEqual(result["method"], method)
                self.assertEqual(result["config"]["method"], method)
                self.assertEqual(result["result"]["termination_reason"], "generation_limit")
                if method == "ga":
                    self.assertEqual(result["budget"]["sa_evaluations"], 0)
                    self.assertFalse(any(entry["sa_applied"] for entry in result["history"]))
                else:
                    self.assertGreater(result["budget"]["sa_evaluations"], 0)
                    self.assertTrue(any(entry["sa_applied"] for entry in result["history"]))

    def test_fixed_seed_reproduces_all_nontiming_output(self):
        config = {"method": "ga_entropy_sa", "crossover_rate": 1, "mutation_rate": 1}
        first = self.successful(self.invoke(config, seed=4294967295))
        second = self.successful(self.invoke(config, seed=4294967295))
        self.assertEqual(without_timings(first), without_timings(second))

    def test_evaluation_budget_interrupts_initialization_ga_and_sa(self):
        cases = [
            ("initialization", "ga", 2, 0, False),
            ("offspring", "ga", 5, 1, False),
            ("annealing", "ga_periodic_sa", 8, 1, True),
        ]
        for label, method, limit, partial_generation, did_sa in cases:
            with self.subTest(stage=label):
                result = self.successful(self.invoke({
                    "method": method, "population_size": 4, "max_evaluations": limit,
                }))
                self.assertEqual(result["result"]["termination_reason"], "evaluation_limit")
                self.assertEqual(result["budget"]["evaluations"], limit)
                self.assertEqual(result["result"]["generations"], 0)
                last = result["history"][-1]
                self.assertEqual(last["generation"], partial_generation)
                self.assertFalse(last["generation_complete"])
                self.assertEqual(last["sa_applied"], did_sa)

    def test_zero_generations_still_outputs_an_initial_solution(self):
        result = self.successful(self.invoke({"max_generations": 0}))
        self.assertEqual(result["result"]["generations"], 0)
        self.assertEqual(result["budget"]["evaluations"], BASE_CONFIG["population_size"])
        self.assertEqual(len(result["history"]), 1)
        self.assertTrue(result["history"][0]["generation_complete"])

    def test_one_job_finishes_without_invalid_neighbors(self):
        instance = self.work / "single_job.txt"
        instance.write_text("1 3\n2 4 0 2 1 3\n", encoding="utf-8")
        result = self.successful(self.invoke({"method": "ga_entropy_sa"}, instance=instance), instance=instance)
        self.assertEqual(result["result"]["makespan"], 9)
        self.assertEqual(result["result"]["generations"], BASE_CONFIG["max_generations"])

    def test_invalid_config_is_rejected_with_machine_readable_error(self):
        cases = {
            "unknown_field": '{"population_szie":8}',
            "wrong_type": '{"population_size":"8"}',
            "boolean_as_integer": '{"max_generations":true}',
            "negative": '{"max_evaluations":-1}',
            "nan": '{"mutation_rate":NaN}',
            "not_an_object": '[]',
        }
        for label, contents in cases.items():
            with self.subTest(config=label):
                path = self.work / f"invalid_{label}.json"
                path.write_text(contents, encoding="utf-8")
                self.assert_error(self.invoke(config_path=path))

    def test_malformed_instances_are_rejected(self):
        cases = {
            "missing_pair": "2 2\n0 1 1 2\n1 3\n",
            "duplicate_machine": "1 2\n0 1 0 2\n",
            "negative_duration": "1 1\n0 -2\n",
            "machine_out_of_range": "1 1\n1 2\n",
        }
        for label, contents in cases.items():
            with self.subTest(instance=label):
                path = self.work / f"invalid_{label}.txt"
                path.write_text(contents, encoding="utf-8")
                self.assert_error(self.invoke(instance=path))

    def test_unicode_and_space_paths_round_trip(self):
        directory = self.work / "日本語 空白"
        directory.mkdir()
        instance = directory / "問題 ft06.txt"
        instance.write_bytes(FT06.read_bytes())
        config = directory / "設定 条件.json"
        config.write_text(json.dumps(BASE_CONFIG), encoding="utf-8")
        output = directory / "結果 01.json"
        process = self.invoke(instance=instance, config_path=config, output=output)
        self.assertEqual(process.returncode, 0, process.stderr)
        result = self.parse_json(output.read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["instance"]["path"], str(instance))
        self.assertEqual(result["instance"]["name"], instance.stem)
        self.assert_schedule(result, instance)

    def test_existing_output_requires_explicit_force(self):
        output = self.work / "previous_result.json"
        sentinel = b"existing experiment result\n"
        output.write_bytes(sentinel)
        process = self.invoke(output=output)
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(output.read_bytes(), sentinel)
        process = self.invoke(output=output, extra=("--force",))
        self.assertEqual(process.returncode, 0, process.stderr)
        result = self.parse_json(output.read_text(encoding="utf-8"))
        self.assert_schedule(result, FT06)

    def test_force_cannot_overwrite_instance_or_config(self):
        instance = self.work / "protected_instance.txt"
        instance.write_bytes(FT06.read_bytes())
        config = self.config_file()
        original_instance = instance.read_bytes()
        original_config = config.read_bytes()
        for target in (instance, config):
            with self.subTest(target=target.name):
                process = self.invoke(instance=instance, config_path=config, output=target, extra=("--force",))
                self.assertNotEqual(process.returncode, 0)
                self.assertEqual(instance.read_bytes(), original_instance)
                self.assertEqual(config.read_bytes(), original_config)

    def test_argument_error_cannot_write_over_input(self):
        instance = self.work / "protected_on_error.txt"
        instance.write_bytes(FT06.read_bytes())
        original = instance.read_bytes()
        process = self.invoke(instance=instance, output=instance, extra=("--force", "--unknown"))
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(instance.read_bytes(), original)

    def test_early_argument_error_protects_not_yet_parsed_config(self):
        config = self.config_file()
        original = config.read_bytes()
        process = self.invoke_arguments([
            "--output", config, "--force", "--seed", "abc",
            "--config", config, "--instance", FT06,
        ])
        self.assert_error(process)
        self.assertEqual(config.read_bytes(), original)

    def plateau_run(self, settings):
        process = self.invoke({"max_generations": 1000, **settings})
        self.assertEqual(process.returncode, 0, process.stderr)
        result = self.parse_json(process.stdout)
        self.assert_schedule(result, FT06)
        return result

    def test_best_improvements_match_independent_budget_cutoffs(self):
        for method in ("ga", "ga_entropy_sa", "ga_periodic_sa", "sa"):
            with self.subTest(method=method):
                cfg = {"method": method, "log_interval": 15}
                if method == "sa":
                    cfg["sa_cooling_evaluations"] = 32
                measured = self.plateau_run({**cfg, "max_evaluations": 32, "log_best_improvements": True})
                expected = []
                for evaluations in range(1, 33):
                    baseline = self.plateau_run({**cfg, "max_evaluations": evaluations})
                    self.assertNotIn("best_improvements", baseline)
                    best = baseline["result"]["makespan"]
                    if not expected or best < expected[-1]["makespan"]:
                        expected.append({"evaluations": evaluations, "makespan": best})
                self.assertEqual(measured["best_improvements"], expected)
                self.assertEqual(measured["chromosome"], baseline["chromosome"])

    def test_plateau_first_met_with_same_trajectory_and_budget_tie(self):
        for method in ("ga", "ga_periodic_sa", "ga_entropy_sa", "sa"):
            with self.subTest(method=method):
                cfg = {"method": method, "max_evaluations": 400, "log_best_improvements": True}
                if method == "sa":
                    cfg["sa_cooling_evaluations"] = 200
                full = self.plateau_run(cfg)
                updates = [p["evaluations"] for p in full["best_improvements"]]
                min_evals, patience = 70, 16
                stop = next(e for e in range(min_evals, 401)
                            if e - max(p for p in updates if p <= e) >= patience)
                trial = {**cfg, "plateau_min_evaluations": min_evals,
                         "plateau_patience_evaluations": patience}
                for cap in (stop, 400):
                    result = self.plateau_run({**trial, "max_evaluations": cap})
                    self.assertEqual(result["result"]["termination_reason"], "plateau")
                    self.assertEqual(result["budget"]["evaluations"], stop)
                    self.assertEqual(result["best_improvements"],
                                     [p for p in full["best_improvements"] if p["evaluations"] <= stop])
                short = self.plateau_run({**trial, "max_evaluations": stop - 1})
                self.assertEqual(short["result"]["termination_reason"], "evaluation_limit")

    def test_pinned_cooling_preserves_legacy_prefix_and_holds_minimum(self):
        cfg = {"method": "sa", "max_evaluations": 37, "sa_min_temperature": 0.125}
        baseline = self.plateau_run(cfg)
        extended = self.plateau_run({**cfg, "max_evaluations": 81, "sa_cooling_evaluations": 37})
        self.assertEqual(extended["diagnostics"]["cooling_schedule"], "geometric_fixed_horizon")
        self.assertEqual(without_timings(baseline["history"]), without_timings(extended["history"][:37]))
        for row in extended["history"][36:]:
            self.assertEqual((row["sa_temperature"], row["sa_progress"]), (0.125, 1))
        for horizon in (1, 2):
            result = self.plateau_run({**cfg, "sa_cooling_evaluations": horizon})
            self.assertTrue(all(h["sa_temperature"] == 0.125 for h in result["history"][1:]))

    def test_elite_selection_controls(self):
        base = dict(method="ga_periodic_sa", population_size=16, elite_count=4,
                    max_generations=30, sa_interval=5, log_best_improvements=True)
        observed = []
        for mode in ("fitness", "band_random", "band_entropy"):
            run = self.successful(self.invoke({**base, "elite_selection": mode, "elite_band_size": 1}))
            observed.append((run["best_improvements"], run["chromosome"], without_timings(run["history"])))
        self.assertEqual(observed[0], observed[1])
        self.assertEqual(observed[0], observed[2])
        config = dict(base, elite_selection="band_entropy", elite_band_size=4)
        a = self.successful(self.invoke(config))
        b = self.successful(self.invoke(config))
        self.assertEqual(without_timings(a["history"]), without_timings(b["history"]))
        counts = a["elite_selection_counts"]
        self.assertEqual(counts["band_decisions"], 3 * 30)
        self.assertGreater(counts["strict_gain_over_first"], 0)
        for changes in ({"elite_band_size": 6}, {"elite_selection": "unknown"}, {"method": "sa"}):
            self.assert_error(self.invoke({**config, **changes}))

    def test_invalid_plateau_settings(self):
        for cfg in ({"log_best_improvements": 1}, {"sa_cooling_evaluations": 17},
                    {"method": "sa", "sa_cooling_evaluations": -2},
                    {"method": "sa", "time_limit_seconds": 1, "sa_cooling_evaluations": 17},
                    {"plateau_patience_evaluations": -1}, {"plateau_min_evaluations": 14},
                    {"time_limit_seconds": 0.5, "plateau_patience_evaluations": 3}):
            with self.subTest(cfg=cfg):
                self.assert_error(self.invoke(cfg))

    def test_force_cannot_overwrite_input_through_hardlink_alias(self):
        instance = self.work / "hardlink_source.txt"
        instance.write_bytes(FT06.read_bytes())
        alias = self.work / "different_output_name.json"
        try:
            os.link(instance, alias)
        except OSError as error:
            self.skipTest(f"このファイルシステムではハードリンクを作成できません: {error}")
        original = instance.read_bytes()
        process = self.invoke(instance=instance, output=alias, extra=("--force",))
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(instance.read_bytes(), original)
        self.assertEqual(alias.read_bytes(), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
