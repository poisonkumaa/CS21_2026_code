"""Hand-computable frozen-reference checks for the benchmark comparison view."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from visualizer.benchmark import benchmark_comparison  # noqa: E402


def instance(name="ft10", reference=None, mean=980, best=955, reached=0, better=0):
    return {
        "instance": name, "reference": reference, "seed_count": 3,
        "methods": {"ga": {
            "seed_count": 3, "mean_makespan": mean, "min_makespan": best,
            "mean_gap_percent": 100 * (mean / reference["value"] - 1) if reference else None,
            "reference_reached_count": reached if reference else None,
            "better_than_reference_count": better if reference else None,
        }},
    }


class BenchmarkVisualizerTests(unittest.TestCase):
    def test_raw_scores_mean_and_best_gaps_use_frozen_reference(self):
        reference = {"value": 930, "kind": "optimal", "lower_bound": 930,
                     "upper_bound": 930, "source": "not-opened/bks.json",
                     "dataset_status": "closed"}
        metadata = {"path": "not-opened/bks.json", "sha256": "frozen-hash"}
        experiment = {"analysis": {"references_file_metadata": metadata,
                                    "instances": [instance(reference=reference)]}}
        comparison = benchmark_comparison(experiment)
        self.assertEqual(comparison["source"], "archived_manifest")
        self.assertEqual(comparison["reference_file"], metadata)
        self.assertEqual(comparison["optimal_instance_count"], 1)
        row = comparison["instances"][0]
        self.assertEqual(row["reference"], reference)
        ga = row["methods"]["ga"]
        self.assertEqual((ga["mean_makespan"], ga["best_makespan"]), (980, 955))
        self.assertAlmostEqual(ga["mean_gap_percent"], 5.3763440860215)
        self.assertAlmostEqual(ga["best_gap_percent"], 2.68817204301075)
        self.assertEqual((ga["mean_difference"], ga["best_difference"]), (50, 25))
        self.assertEqual(ga["seed_count"], 3)
        self.assertEqual(ga["equal_reference_count"], 0)
        row["reference"]["source"] = "changed display copy"
        comparison["reference_file"]["sha256"] = "changed copy"
        self.assertEqual(reference["source"], "not-opened/bks.json")
        self.assertEqual(metadata["sha256"], "frozen-hash")

    def test_exact_hits_and_below_reference_are_distinct_and_optimum_is_flagged(self):
        optimum = {"value": 100, "kind": "optimal", "source": "archived"}
        upper_bound = {"value": 100, "kind": "best_known", "lower_bound": 80,
                       "upper_bound": 100, "source": "archived"}
        comparison = benchmark_comparison({"analysis": {"instances": [
            instance("proven", optimum, mean=100, best=90, reached=2, better=1),
            instance("open", upper_bound, mean=100, best=90, reached=2, better=1),
        ]}})
        self.assertEqual(comparison["optimal_instance_count"], 1)
        self.assertEqual(comparison["best_known_instance_count"], 1)
        for row in comparison["instances"]:
            stats = row["methods"]["ga"]
            self.assertEqual(stats["equal_reference_count"], 1)
            self.assertEqual(stats["at_or_better_count"], 2)
            self.assertEqual(stats["better_than_reference_count"], 1)
            self.assertAlmostEqual(stats["best_gap_percent"], -10)
        self.assertEqual(len(comparison["warnings"]), 1)
        self.assertIn("proven/ga", comparison["warnings"][0])
        self.assertIn("証明済み最適値", comparison["warnings"][0])
        self.assertEqual(comparison["instances"][1]["reference"]["kind"], "best_known")

    def test_missing_reference_keeps_scores_but_not_gaps_or_hit_counts(self):
        row = instance()
        # Even a stale derived statistic must not imply an available reference.
        row["methods"]["ga"]["mean_gap_percent"] = 12
        result = benchmark_comparison({"analysis": {"instances": [row]}})
        self.assertEqual(result["unreferenced_instance_count"], 1)
        self.assertIsNone(result["instances"][0]["reference"])
        stats = result["instances"][0]["methods"]["ga"]
        self.assertEqual(stats["best_makespan"], 955)
        for field in ("mean_gap_percent", "best_gap_percent", "mean_difference",
                      "best_difference", "equal_reference_count", "at_or_better_count",
                      "better_than_reference_count"):
            self.assertIsNone(stats[field], field)

    def test_unrecognized_reference_kind_is_not_promoted_to_optimal_or_best_known(self):
        reference = {"value": 900, "kind": "lower_bound", "source": "archived"}
        result = benchmark_comparison({"analysis": {"instances": [instance(reference=reference)]}})
        self.assertEqual(result["optimal_instance_count"], 0)
        self.assertEqual(result["best_known_instance_count"], 0)
        self.assertEqual(result["other_reference_instance_count"], 1)
        self.assertEqual(result["instances"][0]["reference"]["kind"], "lower_bound")
        self.assertTrue(result["warnings"])

    def test_single_result_has_no_external_benchmark_comparison(self):
        self.assertIsNone(benchmark_comparison({"analysis": None, "references": {"ft10": {"value": 930}}}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
