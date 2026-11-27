"""Small, hand-computable checks for paired comparison and missing-data rules."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from compare_results import METHODS, analyze_directory, compare, markdown_report  # noqa: E402


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        build = (ROOT / "build").resolve()
        if not build.is_relative_to(ROOT) or build == ROOT:
            raise RuntimeError("Test scratch directory must remain within build/")
        build.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="comparison-test-", dir=build)
        self.directory = Path(self.temporary.name).resolve()
        if not self.directory.is_relative_to(build):
            raise RuntimeError("Unsafe temporary directory")
        self.addCleanup(self.temporary.cleanup)
        self.paths = {}
        self.create_fixture()

    def write(self, path, payload):
        path.write_text(json.dumps(payload), encoding="utf-8")

    def create_fixture(self):
        manifest = {
            "experiment": {"instances": ["missing/a.txt", "missing/b.txt"],
                           "configs": ["missing/ga.json", "missing/periodic.json", "missing/entropy.json"],
                           "seeds": [0, 1]},
            "references": {"a": {"value": 100, "kind": "optimal", "source": "not-read.json"},
                           "b": {"value": 1000, "kind": "optimal", "source": "not-read.json"}},
        }
        self.write(self.directory / "manifest.json", manifest)
        self.write(self.directory / "environment.json", {"test_fixture": True})
        observations = {
            "a": {"ga": [110, 130], "ga_periodic_sa": [105, 125], "ga_entropy_sa": [100, 120]},
            "b": {"ga": [1100, 1100], "ga_periodic_sa": [1100, 1100], "ga_entropy_sa": [1200, 1200]},
        }
        for name, methods in observations.items():
            for method, values in methods.items():
                for seed, makespan in enumerate(values):
                    sa_evaluations = {"ga": 0, "ga_periodic_sa": 50, "ga_entropy_sa": 25}[method]
                    record = {
                        "schema_version": 1, "status": "ok", "method": method, "seed": seed,
                        "instance": {"name": name, "jobs": 1, "machines": 1},
                        "config": {"method": method, "max_evaluations": 1000,
                                   "time_limit_seconds": 0, "max_generations": 100000,
                                   "stop_at_lower_bound": False},
                        "result": {"valid": True, "makespan": makespan, "termination_reason": "evaluation_limit"},
                        "budget": {"evaluations": 100, "ga_evaluations": 100 - sa_evaluations,
                                   "sa_evaluations": sa_evaluations, "sa_calls": int(sa_evaluations > 0),
                                   "elapsed_seconds": 0.1},
                        "schedule": [{"job": 0, "step": 0, "machine": 0, "start": makespan - 1, "end": makespan}],
                        "history": [], "environment": {},
                        "run_metadata": {"instance_name": name, "requested_method": method,
                                         "requested_seed": seed, "instance_sha256": name,
                                         "binary_sha256": "same-build"},
                    }
                    path = self.directory / f"run_{len(self.paths) + 1:06d}.json"
                    self.write(path, record)
                    self.paths[name, seed, method] = path

    def test_macro_weighting_and_paired_differences(self):
        result = analyze_directory(self.directory)
        self.assertEqual(result["quality"]["complete_triplets"], 4)
        self.assertEqual(result["budget"]["label"], "1,000 evaluations")
        expected = {"ga": 15, "ga_periodic_sa": 12.5, "ga_entropy_sa": 15}
        for method in METHODS:
            self.assertAlmostEqual(result["overall"]["methods"][method]["macro_mean_gap_percent"], expected[method])
        problem_a = next(row for row in result["instances"] if row["instance"] == "a")
        entropy = problem_a["methods"]["ga_entropy_sa"]
        self.assertEqual(entropy["mean_makespan"], 110)
        self.assertAlmostEqual(entropy["sample_std_makespan"], 200 ** 0.5)
        self.assertEqual(entropy["reference_reached_count"], 1)
        self.assertEqual(entropy["sa_evaluation_ratio"], 0.25)
        self.assertEqual(problem_a["mean_winners"], ["ga_entropy_sa"])
        pair = next(pair for pair in result["overall"]["pairwise"]
                    if pair["method_a"] == "ga_periodic_sa" and pair["method_b"] == "ga_entropy_sa")
        self.assertEqual(pair["seed_win_tie_loss"], {"wins": 2, "ties": 0, "losses": 2})
        self.assertEqual(pair["instance_mean_win_tie_loss"], {"wins": 1, "ties": 0, "losses": 1})
        self.assertAlmostEqual(pair["macro_mean_gap_difference_pp"], -2.5)

    def test_missing_failed_and_duplicate_runs_exclude_entire_triplet(self):
        self.paths["a", 1, "ga_entropy_sa"].unlink()
        source = self.paths["b", 0, "ga"]
        (self.directory / "run_999999.json").write_bytes(source.read_bytes())
        failed_path = self.paths["b", 1, "ga_periodic_sa"]
        failed = json.loads(failed_path.read_text(encoding="utf-8"))
        failed["status"] = "error"
        failed["result"]["valid"] = False
        self.write(failed_path, failed)
        result = analyze_directory(self.directory)
        quality = result["quality"]
        self.assertEqual(quality["complete_triplets"], 1)
        self.assertEqual(len(quality["missing_runs"]), 1)
        self.assertEqual(len(quality["duplicates"]), 1)
        self.assertEqual(quality["failed_files"], 1)
        self.assertEqual(len(quality["excluded_triplets"]), 3)
        problem_a = next(row for row in result["instances"] if row["instance"] == "a")
        self.assertEqual(problem_a["paired_seeds"], [0])
        self.assertIsNone(problem_a["methods"]["ga"]["sample_std_makespan"])

    def test_different_method_budgets_are_not_pooled(self):
        for (_, _, method), path in self.paths.items():
            if method == "ga_periodic_sa":
                record = json.loads(path.read_text(encoding="utf-8"))
                record["config"]["max_evaluations"] = 2000
                self.write(path, record)
        result = analyze_directory(self.directory)
        self.assertEqual(result["quality"]["complete_triplets"], 0)
        self.assertTrue(all("手法間で停止条件が異なります" in row["reasons"]
                            for row in result["quality"]["excluded_triplets"]))

    def test_missing_reference_keeps_raw_pairing_but_not_macro_gap(self):
        path = self.directory / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        del manifest["references"]["b"]
        self.write(path, manifest)
        result = analyze_directory(self.directory)
        self.assertEqual(result["quality"]["complete_triplets"], 4)
        self.assertEqual(result["overall"]["referenced_instance_count"], 1)
        self.assertAlmostEqual(result["overall"]["methods"]["ga"]["macro_mean_gap_percent"], 20)
        text = markdown_report({"experiments": [result], "reference_conflicts": {}})
        self.assertIn("固定参照値", text)
        self.assertIn("標本SD", text)

    def test_comparison_keeps_existing_records_and_allocates_a_new_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            existing = base / "report"
            existing.mkdir()
            image = existing / "comparison.png"
            image.write_bytes(b"old image")
            with self.assertRaisesRegex(ValueError, "既存の比較記録"):
                compare([self.directory], existing)
            self.assertEqual(image.read_bytes(), b"old image")
            self.assertFalse((existing / "comparison.json").exists())
            with patch("compare_results.ROOT", base), patch("compare_results.render_plot"):
                first = Path(compare([self.directory])["output_directory"])
                contents = (first / "comparison.json").read_bytes()
                second = Path(compare([self.directory])["output_directory"])
            self.assertEqual(first.parent, second.parent)
            self.assertEqual(second.name, first.name + "-002")
            self.assertEqual(contents, (first / "comparison.json").read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
