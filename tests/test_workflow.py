"""Regression checks for independent validation and failed experiment handling."""

from __future__ import annotations

import contextlib
import copy
import io
import math
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from aggregate import aggregate_results, load_references, main as aggregate_main
from common import read_instance, read_json, success_errors, write_json
from run_experiments import run_experiment
from research_records import reserve_dated_directory


def valid_result(makespan: int = 2, seed: int = 0) -> dict:
    delay = makespan - 2
    return {
        "schema_version": 1, "status": "ok", "method": "ga", "seed": seed,
        "config": {"method": "ga"},
        "instance": {"name": "tiny", "jobs": 2, "machines": 2, "lower_bound": 2},
        "result": {"makespan": makespan, "valid": True,
                   "termination_reason": "evaluation_limit"},
        "budget": {"evaluations": 4, "ga_evaluations": 4, "sa_evaluations": 0,
                   "sa_calls": 0, "elapsed_seconds": 0.1},
        "schedule": [
            {"job": 0, "step": 0, "machine": 0, "start": delay, "end": delay + 1},
            {"job": 0, "step": 1, "machine": 1, "start": delay + 1, "end": delay + 2},
            {"job": 1, "step": 0, "machine": 1, "start": delay, "end": delay + 1},
            {"job": 1, "step": 1, "machine": 0, "start": delay + 1, "end": delay + 2},
        ],
        "history": [], "environment": {},
    }


class WorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="jssp_workflow_")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.instance_path = self.directory / "tiny.txt"
        self.instance_path.write_text("2 2\n0 1 1 1\n1 1 0 1\n", encoding="utf-8")
        self.instance = read_instance(self.instance_path)
        self.config = self.directory / "ga.json"
        write_json(self.config, {"method": "ga"})
        self.experiment = self.directory / "experiment.json"
        write_json(self.experiment, {
            "instances": [str(self.instance_path)], "configs": [str(self.config)],
            "seeds": [0, 1], "timeout_seconds": 1,
        })

    def test_independent_schedule_check_rejects_overlap_and_wrong_duration(self) -> None:
        original = valid_result()
        self.assertEqual(success_errors(original, self.instance), [])
        overlapping = copy.deepcopy(original)
        overlapping["schedule"][3].update(start=0, end=1)
        errors = success_errors(overlapping, self.instance)
        self.assertTrue(any("処理時間帯が重複" in error for error in errors), errors)
        changed_duration = valid_result(3)
        changed_duration["schedule"][0]["start"] = 0
        errors = success_errors(changed_duration, self.instance)
        self.assertTrue(any("入力と一致しません" in error for error in errors), errors)

    def test_aggregation_keeps_failed_and_corrupt_runs(self) -> None:
        results = self.directory / "results"
        results.mkdir()
        write_json(results / "run_000001.json", valid_result(2))
        write_json(results / "run_000002.json", valid_result(4, 1))
        failed = valid_result()
        failed["status"] = "error"
        failed["error"] = {"kind": "timeout"}
        write_json(results / "run_000003.json", failed)
        (results / "run_000004.json").write_text("{broken", encoding="utf-8")
        # Neither the previous summary nor raw solver files are counted twice.
        write_json(results / "summary.json", {"ignore": True})
        (results / "raw").mkdir()
        write_json(results / "raw/run_000001.json", valid_result())
        summary = aggregate_results(results, {
            "tiny": {"value": 2, "kind": "optimal", "source": "unit test"},
        })
        self.assertEqual((summary["total_runs"], summary["successful_runs"],
                          summary["failed_runs"]), (4, 2, 2))
        group = next(group for group in summary["groups"] if group["instance"] == "tiny")
        self.assertEqual(group["failed_runs"], 1)
        self.assertEqual(group["makespan"]["mean"], 3)
        self.assertAlmostEqual(group["makespan"]["sample_std"], math.sqrt(2))
        self.assertEqual(group["relative_gap_percent"]["mean"], 50)
        self.assertNotIn("makespan", summary)
        self.assertEqual(summary["timing"]["solver_process_measured"],
                         {"measured_runs": 0, "sum_seconds": None, "mean_seconds": None})

    def test_dated_directories_are_exclusive_on_the_japanese_date(self) -> None:
        # November 19 UTC is already November 20 in Japan.
        instant = datetime(2026, 11, 19, 15, tzinfo=timezone.utc)
        base = self.directory / "records"
        with ThreadPoolExecutor(max_workers=4) as pool:
            paths = list(pool.map(lambda _: reserve_dated_directory(base, "反復", when=instant),
                                  range(4)))
        self.assertTrue(all(p.parent == base / "2026-11-20" for p in paths))
        self.assertEqual({p.name for p in paths}, {"反復", "反復-002", "反復-003", "反復-004"})

    def test_aggregate_cli_preserves_a_previous_summary(self) -> None:
        source = self.directory / "example"
        source.mkdir()
        write_json(source / "run_000001.json", valid_result())
        existing = source / "summary.json"
        existing.write_bytes(b"old summary")
        args = ["aggregate.py", "--input-dir", str(source)]
        with patch.object(sys, "argv", args + ["--output", str(existing)]), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(aggregate_main(), 1)
        self.assertEqual(existing.read_bytes(), b"old summary")
        with patch.object(sys, "argv", args), patch("aggregate.ROOT", self.directory), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(aggregate_main(), 0)
        paths = list((self.directory / "results/research_records").glob("*/example-summary/summary.json"))
        self.assertEqual(len(paths), 1)
        self.assertEqual(read_json(paths[0])["successful_runs"], 1)

    def test_default_runner_keeps_both_archives_and_records_batch_times(self) -> None:
        with patch("run_experiments.ROOT", self.directory), contextlib.redirect_stdout(io.StringIO()):
            first = run_experiment(self.experiment, executable=self.directory / "missing.exe")
            path = Path(first["input_directory"])
            original = (path / "summary.json").read_bytes()
            second = run_experiment(self.experiment, executable=self.directory / "missing.exe")
        self.assertEqual(path.parent.parent, self.directory / "results/research_records")
        self.assertEqual(Path(second["input_directory"]).name, path.name + "-002")
        self.assertEqual(original, (path / "summary.json").read_bytes())
        timing = first["timing"]
        self.assertGreater(timing["batch_wall_seconds"], 0)
        self.assertLessEqual(timing["batch_started_at"], timing["batch_finished_at"])
        self.assertEqual(timing["workers"], 1)
        self.assertEqual(timing["solver_process_measured"]["measured_runs"], 0)

    def test_corrupt_success_schema_is_a_failure(self) -> None:
        result = valid_result()
        result["schema_version"] = True
        result["budget"]["elapsed_seconds"] = "0.1"
        self.assertTrue(success_errors(result))

    def test_overflowing_json_number_is_recorded_as_a_failed_run(self) -> None:
        results = self.directory / "nonfinite_results"
        results.mkdir()
        (results / "run_000001.json").write_text('{"elapsed": 1e999}', encoding="utf-8")
        summary = aggregate_results(results)
        self.assertEqual(summary["failed_runs"], 1)
        self.assertEqual(summary["successful_runs"], 0)

    def test_loads_original_jsplib_best_known_bounds(self) -> None:
        references = self.directory / "bks.json"
        write_json(references, [
            {"instance": "closed", "lower_bound": 55, "upper_bound": 55, "status": "closed"},
            {"instance": "open", "lower_bound": 70, "upper_bound": 80, "status": "open"},
            {"instance": "unknown", "lower_bound": 5, "upper_bound": None},
        ])
        loaded = load_references(references)
        self.assertEqual(loaded["closed"]["kind"], "optimal")
        self.assertEqual(loaded["open"]["kind"], "best_known")
        self.assertEqual(loaded["open"]["value"], 80)
        self.assertNotIn("unknown", loaded)

    def test_launch_failures_are_recorded_and_output_directory_is_protected(self) -> None:
        destination = self.directory / "failed_runs"
        with contextlib.redirect_stdout(io.StringIO()):
            summary = run_experiment(self.experiment, destination,
                                     self.directory / "missing_solver.exe")
        self.assertEqual(summary["failed_runs"], 2)
        first = read_json(destination / "run_000001.json")
        self.assertEqual(first["error"]["kind"], "launch_error")
        self.assertIsNone(first["execution"]["returncode"])
        before = (destination / "run_000001.json").read_bytes()
        with self.assertRaises(FileExistsError):
            run_experiment(self.experiment, destination, self.directory / "missing_solver.exe")
        self.assertEqual(before, (destination / "run_000001.json").read_bytes())

    def test_timeout_and_invalid_json_do_not_stop_later_trials(self) -> None:
        counter = 0

        def fake_solver(command: list[str], timeout: float) -> subprocess.CompletedProcess:
            nonlocal counter
            counter += 1
            if counter == 1:
                raise subprocess.TimeoutExpired(command, timeout, stderr=b"timeout details")
            output = Path(command[command.index("--output") + 1])
            output.write_text("not JSON", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="second trial")

        destination = self.directory / "mixed_failures"
        with patch("run_experiments.run_solver", side_effect=fake_solver), \
                contextlib.redirect_stdout(io.StringIO()):
            summary = run_experiment(self.experiment, destination, Path(sys.executable))
        self.assertEqual(counter, 2)
        self.assertEqual(summary["failed_runs"], 2)
        first = read_json(destination / "run_000001.json")
        second = read_json(destination / "run_000002.json")
        self.assertEqual(first["error"]["kind"], "timeout")
        self.assertEqual(first["execution"]["stderr"], "timeout details")
        self.assertEqual(second["error"]["kind"], "invalid_output")
        self.assertEqual(summary["timing"]["solver_process_measured"]["measured_runs"], 2)

    def test_runner_checks_schedule_and_retains_reproducibility_metadata(self) -> None:
        def fake_solver(command: list[str], timeout: float) -> subprocess.CompletedProcess:
            seed = int(command[command.index("--seed") + 1])
            result = valid_result(seed=seed)
            if seed == 1:
                result["schedule"][0]["machine"] = 1
            output = Path(command[command.index("--output") + 1])
            write_json(output, result)
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        destination = self.directory / "verified_runs"
        with patch("run_experiments.run_solver", side_effect=fake_solver), \
                contextlib.redirect_stdout(io.StringIO()):
            summary = run_experiment(self.experiment, destination, Path(sys.executable), workers=2)
        self.assertEqual(read_json(destination / "manifest.json")["workers"], 2)
        self.assertEqual(summary["successful_runs"], 1)
        self.assertEqual(summary["failed_runs"], 1)
        first = read_json(destination / "run_000001.json")
        second = read_json(destination / "run_000002.json")
        self.assertTrue(first["validation"]["independent_schedule_check"])
        self.assertEqual(len(first["run_metadata"]["instance_sha256"]), 64)
        self.assertEqual(len(first["run_metadata"]["binary_sha256"]), 64)
        self.assertEqual(second["error"]["kind"], "validation_error")
        self.assertTrue((destination / "raw/run_000002.json").is_file())
        self.assertEqual(summary["timing"]["workers"], 2)
        self.assertEqual(summary["timing"]["solver_search_successful"],
                         {"measured_runs": 1, "sum_seconds": 0.1, "mean_seconds": 0.1})
        self.assertEqual(summary["timing"]["solver_process_measured"]["measured_runs"], 2)
        self.assertLessEqual(first["execution"]["solver_process_elapsed_seconds"],
                             first["execution"]["process_elapsed_seconds"])

    def test_trial_order_is_reproducible_recorded_and_optional(self) -> None:
        other_config = self.directory / "other_ga.json"
        write_json(other_config, {"method": "ga", "population_size": 12})
        experiment = read_json(self.experiment)
        experiment.update(configs=[str(self.config), str(other_config)],
                          seeds=[0, 1, 2], trial_order_seed=42)
        write_json(self.experiment, experiment, overwrite=True)
        observed: list[tuple[str, str, int]] = []

        def fake_solver(command: list[str], timeout: float) -> subprocess.CompletedProcess:
            seed = int(command[command.index("--seed") + 1])
            observed.append((command[command.index("--instance") + 1],
                             command[command.index("--config") + 1], seed))
            write_json(Path(command[command.index("--output") + 1]), valid_result(seed=seed))
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        plans = []
        with patch("run_experiments.run_solver", side_effect=fake_solver), \
                contextlib.redirect_stdout(io.StringIO()):
            for name in ("shuffled_first", "shuffled_repeat", "original_order"):
                if name == "original_order":
                    experiment.pop("trial_order_seed")
                    write_json(self.experiment, experiment, overwrite=True)
                destination = self.directory / name
                observed.clear()
                summary = run_experiment(self.experiment, destination, Path(sys.executable))
                self.assertEqual(summary["successful_runs"], 6)
                manifest = read_json(destination / "manifest.json")
                plan = manifest["trial_plan"]
                self.assertEqual(observed, [(trial["instance"], trial["config"], trial["seed"])
                                            for trial in plan])
                self.assertEqual(manifest["trial_order_seed"], experiment.get("trial_order_seed"))
                self.assertEqual(manifest["experiment"].get("trial_order_seed"),
                                 experiment.get("trial_order_seed"))
                for trial in plan:
                    record = read_json(destination / (trial["run_id"] + ".json"))
                    self.assertEqual(record["run_id"], trial["run_id"])
                    self.assertEqual(record["seed"], trial["seed"])
                    self.assertEqual(record["run_metadata"]["config_path"], trial["config"])
                plans.append(plan)
        self.assertEqual(plans[0], plans[1])
        self.assertNotEqual(plans[0], plans[2])
        self.assertEqual([(trial["config"], trial["seed"]) for trial in plans[2]],
                         [(str(config), seed) for config in (self.config, other_config)
                          for seed in (0, 1, 2)])
        for invalid_seed in (-1, True, 0.5, None):
            with self.subTest(invalid_seed=invalid_seed):
                experiment["trial_order_seed"] = invalid_seed
                write_json(self.experiment, experiment, overwrite=True)
                with self.assertRaisesRegex(ValueError, "trial_order_seed"):
                    run_experiment(self.experiment, self.directory / "invalid_order")


if __name__ == "__main__":
    unittest.main()
