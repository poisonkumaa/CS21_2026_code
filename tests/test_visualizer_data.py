"""Checks for honest plotted support and strict paired-trial selection."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from visualizer.data import (history_warnings, instance_runs, load_experiment,  # noqa: E402
                             load_single, sampled_summary, select_representative, trajectory)


METHODS = ("ga", "ga_periodic_sa", "ga_entropy_sa")


def record(method="ga", seed=0, makespan=70, evaluations=10, history=None):
    return {
        "schema_version": 1, "status": "ok", "method": method, "seed": seed,
        "instance": {"name": "tiny", "jobs": 1, "machines": 1},
        "config": {"method": method, "max_evaluations": 1000,
                   "time_limit_seconds": 0, "max_generations": 10000,
                   "stop_at_lower_bound": False},
        "result": {"valid": True, "makespan": makespan,
                   "termination_reason": "evaluation_limit"},
        "budget": {"evaluations": evaluations, "ga_evaluations": evaluations,
                   "sa_evaluations": 0, "sa_calls": 0, "elapsed_seconds": evaluations / 10},
        "schedule": [{"job": 0, "step": 0, "machine": 0,
                      "start": makespan - 1, "end": makespan}],
        "history": history if history is not None else [entry(2, 100), entry(6, 80)],
        "environment": {},
        "run_metadata": {"instance_name": "tiny", "requested_method": method,
                         "requested_seed": seed, "instance_sha256": "same-input",
                         "binary_sha256": "same-binary"},
    }


def entry(x, best, entropy=0.5, complete=True):
    return {"evaluations": x, "elapsed_seconds": x / 10, "best_makespan": best,
            "entropy_before_sa": entropy, "entropy_after_sa": entropy,
            "generation_complete": complete}


def wrapped(payload, path="run.json"):
    return {"path": path, "record": payload}


class VisualizerDataTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / "build"
        scratch.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="visualizer-data-test-", dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)

    def write(self, path, payload):
        path.write_text(json.dumps(payload), encoding="utf-8")

    def test_step_carry_uses_past_observations_and_common_support(self):
        first = record()
        second = record(seed=1, makespan=80, evaluations=12,
                        history=[entry(4, 120), entry(8, 90)])
        summary = sampled_summary([wrapped(first), wrapped(second)], "evaluations", points=4)
        self.assertEqual(summary["x"], [4, 6, 8, 10])
        self.assertEqual(summary["median"], [110, 100, 85, 80])
        self.assertEqual(summary["q25"][0], 105)
        self.assertEqual(summary["q75"][0], 115)
        self.assertEqual(summary["n"], [2, 2, 2, 2])
        gap = sampled_summary([wrapped(first)], "evaluations", reference={"value": 50}, points=3)
        self.assertAlmostEqual(gap["median"][-1], 40)
        seconds = sampled_summary([wrapped(first), wrapped(second)], "elapsed_seconds", points=4)
        self.assertAlmostEqual(seconds["x"][0], 0.4)
        self.assertAlmostEqual(seconds["x"][-1], 1)

    def test_duplicate_coordinates_keep_last_and_use_actual_terminal_result(self):
        payload = record(makespan=85, evaluations=4,
                         history=[entry(2, 100), entry(2, 95), entry(4, 90)])
        self.assertEqual(trajectory(payload), [(2, 95), (4, 85)])
        self.assertLess(trajectory(payload)[-1][0], payload["config"]["max_evaluations"])
        payload["budget"]["evaluations"] = 6
        self.assertEqual(trajectory(payload), [(2, 95), (4, 90), (6, 85)])

    def test_requested_support_clips_grid_without_extrapolation(self):
        first = [wrapped(record())]
        second = [wrapped(record(seed=1, makespan=80, evaluations=12,
                                 history=[entry(4, 120), entry(8, 90)]))]
        shared = (4.0, 8.0)
        a = sampled_summary(first, "evaluations", points=3, support=shared)
        b = sampled_summary(second, "evaluations", points=3, support=shared)
        self.assertEqual(a["x"], [4, 6, 8])
        self.assertEqual(a["x"], b["x"])
        expanded = sampled_summary(first, "evaluations", points=3, support=(-10, 1000))
        self.assertEqual(expanded["x"], [2, 6, 10])
        for unsupported in ((0, 1), (11, 20)):
            self.assertEqual(sampled_summary(first, "evaluations", support=unsupported)["x"], [])

    def test_null_entropy_is_a_gap_and_terminal_entropy_is_not_synthesized(self):
        first = record(history=[entry(2, 100, 0.9), entry(4, 90, None), entry(6, 80, 0.5)])
        second = record(seed=1, history=[entry(2, 100, 0.7), entry(4, 90, 0.6), entry(6, 80, 0.4)])
        summary = sampled_summary([wrapped(first), wrapped(second)], "evaluations",
                                  value="entropy_after_sa", points=5)
        self.assertEqual(summary["x"], [2, 3, 4, 5, 6])
        self.assertEqual(summary["n"], [2, 2, 1, 1, 2])
        self.assertEqual(summary["median"][2:4], [None, None])
        self.assertEqual(summary["q25"][2:4], [None, None])
        self.assertAlmostEqual(summary["median"][-1], 0.45)
        self.assertTrue(any("欠損として表示" in warning for warning in history_warnings(first)))

    def test_partial_generation_entropy_is_unobserved(self):
        payload = record(history=[entry(2, 100, 0.9), entry(4, 90, 0.9, False), entry(6, 80, 0.5)])
        summary = sampled_summary([wrapped(payload)], "evaluations", value="entropy_after_sa", points=3)
        self.assertEqual(summary["median"], [0.9, None, 0.5])
        self.assertTrue(any("未完了世代" in warning for warning in history_warnings(payload)))
        payload["history"][-1]["generation_complete"] = False
        self.assertEqual(sampled_summary([wrapped(payload)], "evaluations",
                                        value="entropy_after_sa")["x"], [2])

    def test_missing_or_malformed_history_disables_curve_not_final_record(self):
        cases = []
        missing = record(history=[])
        cases.append(missing)
        decreasing_x = record(history=[entry(6, 100), entry(2, 80)])
        cases.append(decreasing_x)
        increasing_best = record(history=[entry(2, 90), entry(6, 100)])
        cases.append(increasing_best)
        beyond_stop = record(history=[entry(2, 100), entry(12, 80)])
        cases.append(beyond_stop)
        impossible_final = record(makespan=90, history=[entry(2, 100), entry(6, 80)])
        cases.append(impossible_final)
        nonfinite = record()
        nonfinite["history"][0]["evaluations"] = float("inf")
        cases.append(nonfinite)
        for payload in cases:
            with self.subTest(history=payload["history"]):
                self.assertEqual(trajectory(payload), [])
                self.assertTrue(history_warnings(payload))
                self.assertEqual(sampled_summary([wrapped(record()), wrapped(payload)],
                                                "evaluations")["x"], [])
        path = self.directory / "missing_history.json"
        self.write(path, missing)
        loaded = load_single(path)
        self.assertEqual(len(loaded["runs"]), 1)
        self.assertTrue(loaded["warnings"])

    def test_experiment_only_loads_complete_unique_accepted_triplets(self):
        self.write(self.directory / "manifest.json", {
            "experiment": {"instances": ["not-present/tiny.txt"], "seeds": [0, 1, 2, 3]},
            "references": {"tiny": {"value": 50, "kind": "optimal", "source": "not-read.json"}},
        })
        self.write(self.directory / "environment.json", {})
        paths = {}
        for seed in range(4):
            for method in METHODS:
                path = self.directory / f"run_{len(paths):06d}.json"
                paths[seed, method] = path
                self.write(path, record(method=method, seed=seed))
        paths[1, "ga_entropy_sa"].unlink()
        (self.directory / "run_duplicate.json").write_bytes(paths[2, "ga"].read_bytes())
        failed = record(method="ga_periodic_sa", seed=3)
        failed["status"] = "error"
        self.write(paths[3, "ga_periodic_sa"], failed)
        (self.directory / "run_corrupt.json").write_text("{broken", encoding="utf-8")
        loaded = load_experiment(self.directory)
        self.assertEqual(loaded["analysis"]["instances"][0]["paired_seeds"], [0])
        self.assertEqual(len(loaded["runs"]), 3)
        self.assertEqual({wrapper["record"]["seed"] for wrapper in loaded["runs"]}, {0})
        self.assertEqual(loaded["references"]["tiny"]["value"], 50)
        self.assertEqual(len(instance_runs(loaded, "tiny")), 3)
        self.assertEqual(instance_runs(loaded, "missing"), [])
        self.assertRegex(loaded["id"], r"^[a-z0-9-]+$")
        self.assertTrue(any("除外" in warning for warning in loaded["warnings"]))

    def test_inconsistent_configurations_are_excluded_by_comparison_analysis(self):
        self.write(self.directory / "manifest.json", {
            "experiment": {"instances": ["tiny.txt"], "seeds": [0]}, "references": {},
        })
        for index, method in enumerate(METHODS):
            payload = record(method=method)
            if method == "ga_periodic_sa":
                payload["config"]["max_evaluations"] = 2000
            self.write(self.directory / f"run_{index:06d}.json", payload)
        loaded = load_experiment(self.directory)
        self.assertEqual(loaded["runs"], [])
        self.assertTrue(loaded["warnings"])

    def test_single_raw_json_is_validated_without_external_reference(self):
        path = self.directory / "raw.json"
        payload = record()
        payload.pop("run_metadata")
        self.write(path, payload)
        loaded = load_single(path)
        self.assertIsNone(loaded["analysis"])
        self.assertEqual(loaded["references"], {})
        self.assertEqual(loaded["runs"][0]["path"], str(path.resolve()))
        payload["schedule"][0]["end"] += 1
        self.write(path, payload)
        with self.assertRaisesRegex(ValueError, "結果ファイルの内容が不正"):
            load_single(path)

    def test_representative_selection_is_deterministic_and_respects_seed(self):
        candidates = [wrapped(record(seed=0, makespan=90), "z.json"),
                      wrapped(record(seed=2, makespan=80), "c.json"),
                      wrapped(record(seed=1, makespan=80), "b.json"),
                      wrapped(record(seed=1, makespan=80), "a.json"),
                      wrapped(record(method="ga_entropy_sa", makespan=60), "other.json")]
        self.assertEqual(select_representative(candidates, "ga")["path"], "a.json")
        self.assertEqual(select_representative(candidates, "ga", 2)["path"], "c.json")
        self.assertIsNone(select_representative(candidates, "ga", 99))


if __name__ == "__main__":
    unittest.main(verbosity=2)
