"""Difficulty provenance and subgroup arithmetic, using hand-computable data."""

from copy import deepcopy
from itertools import combinations
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from visualizer.difficulty import (CATEGORY_IDS, METHODS, difficulty_summary,  # noqa: E402
                                  filter_experiment, prepare_difficulty)


def fixture():
    specifications = {
        "a": ("toy", 100, [110, 105, 100], 1, "a" * 64),
        "b": ("toy", 1000, [1300, 1200, 1100], 3, "b" * 64),
        "c": ("hard", 10, [20, 18, 16], 2, "c" * 64),
    }
    rows, runs, catalog_entries = [], [], {}
    for name, (difficulty, reference_value, makespans, n, fingerprint) in specifications.items():
        reference = {"value": reference_value, "kind": "optimal", "source": "archived-reference"}
        stats = {}
        for method, makespan in zip(METHODS, makespans):
            stats[method] = {
                "seed_count": n, "mean_makespan": makespan, "min_makespan": makespan,
                "sample_std_makespan": 0 if n > 1 else None,
                "mean_gap_percent": 100 * (makespan / reference_value - 1),
                "reference_reached_count": n if makespan <= reference_value else 0,
                "mean_elapsed_seconds": n / 10,
            }
            for seed in range(n):
                runs.append({
                    "path": f"/archive/{name}-{method}-{seed}.json",
                    "record": {"instance": {"name": name, "jobs": 2, "machines": 2},
                               "method": method, "seed": seed,
                               "run_metadata": {"instance_sha256": fingerprint}},
                })
        pairs = [{"method_a": a, "method_b": b,
                  "paired_seed_differences": [{"seed": seed,
                                               "makespan_difference": stats[a]["mean_makespan"] - stats[b]["mean_makespan"]}
                                              for seed in range(n)]}
                 for a, b in combinations(METHODS, 2)]
        rows.append({"instance": name, "reference": reference, "paired_seeds": list(range(n)),
                     "seed_count": n, "methods": stats, "mean_winners": ["ga_entropy_sa"], "pairwise": pairs})
        catalog_entries[name] = {
            "difficulty": difficulty, "jobs": 2, "machines": 2,
            "path": f"/never-read/{name}.txt", "sha256": fingerprint,
            "supported_standard_jssp": True, "evidence": "Frozen external classification evidence",
            "source_line": 123, "lower_bound": reference_value, "upper_bound": reference_value,
        }
    experiment = {
        "id": "archive-id", "label": "archived experiment", "source_directory": "/never-read/archive",
        "runs": runs, "references": {row["instance"]: row["reference"] for row in rows}, "warnings": [],
        "analysis": {"instances": rows, "overall": {"must_be_recomputed": 999},
                     "quality": {"complete_triplets": 6, "expected_triplets": 8, "failed_files": 2},
                     "budget": {"label": "1,000 evaluations"},
                     "references_snapshot": {row["instance"]: row["reference"] for row in rows},
                     "experiment_snapshot": {"seeds": [0, 1, 2], "instances": ["a.txt", "b.txt", "c.txt"]}},
    }
    catalog = {
        "schema_version": 1, "source": {"path": "/never-read/README.md", "sha256": "f" * 64},
        "categories": [{"id": category, "label": category, "description": f"Definition of {category}"}
                       for category in CATEGORY_IDS], "instances": catalog_entries,
    }
    return experiment, catalog


class DifficultyTests(unittest.TestCase):
    def test_verified_categories_and_equal_problem_macro_with_unequal_seeds(self):
        experiment, catalog = fixture()
        info = prepare_difficulty(experiment, catalog)
        self.assertEqual(info["counts"]["toy"], 2)
        self.assertEqual(info["counts"]["hard"], 1)
        self.assertEqual(info["source_type"], "annotation_at_visualization")
        self.assertTrue(info["warnings"])
        summary = difficulty_summary(experiment, info)
        toy = summary["groups"]["toy"]
        self.assertEqual(toy["instance_names"], ["a", "b"])
        self.assertEqual(toy["instance_count"], 2)
        self.assertAlmostEqual(toy["analysis"]["overall"]["methods"]["ga"]["macro_mean_gap_percent"], 20)
        self.assertAlmostEqual(toy["analysis"]["overall"]["methods"]["ga_periodic_sa"]["macro_mean_gap_percent"], 12.5)
        self.assertAlmostEqual(toy["analysis"]["overall"]["methods"]["ga_entropy_sa"]["macro_mean_gap_percent"], 5)
        pair = toy["analysis"]["overall"]["pairwise"][0]
        self.assertEqual(pair["seed_win_tie_loss"], {"wins": 0, "ties": 0, "losses": 4})
        self.assertEqual(pair["instance_mean_win_tie_loss"], {"wins": 0, "ties": 0, "losses": 2})

    def test_filter_preserves_complete_cohorts_and_original_analysis(self):
        experiment, catalog = fixture()
        original = deepcopy(experiment)
        info = prepare_difficulty(experiment, catalog)
        filtered = filter_experiment(experiment, "toy", info)
        self.assertEqual(len(filtered["runs"]), 12)
        self.assertEqual(filtered["analysis"]["quality"]["complete_triplets"], 4)
        self.assertEqual(filtered["analysis"]["original_quality"], original["analysis"]["quality"])
        self.assertNotIn("expected_triplets", filtered["analysis"]["quality"])
        self.assertEqual(filtered["analysis"]["instances"][1]["paired_seeds"], [0, 1, 2])
        self.assertEqual(set(filtered["references"]), {"a", "b"})
        self.assertNotEqual(filtered["id"], experiment["id"])
        filtered["analysis"]["instances"][0]["methods"]["ga"]["mean_gap_percent"] = -999
        filtered["analysis"]["original_quality"]["failed_files"] = -999
        filtered["references"]["a"]["value"] = -999
        self.assertEqual(experiment, original)

    def test_absent_groups_are_present_with_zero_count_and_null_means(self):
        experiment, catalog = fixture()
        summary = difficulty_summary(experiment, prepare_difficulty(experiment, catalog))
        self.assertEqual(set(summary["groups"]), {*CATEGORY_IDS, "unknown"})
        for category in ("easy", "medium", "closed", "open", "unknown"):
            group = summary["groups"][category]
            self.assertEqual(group["instance_count"], 0)
            self.assertEqual(group["instance_names"], [])
            self.assertEqual(group["analysis"]["instances"], [])
            self.assertIsNone(group["analysis"]["overall"]["methods"]["ga"]["macro_mean_gap_percent"])

    def test_missing_hash_mismatched_hash_dimensions_and_unsupported_are_unknown(self):
        mutations = {
            "missing": lambda experiment, catalog: experiment["runs"][0]["record"]["run_metadata"].pop("instance_sha256"),
            "mismatch": lambda experiment, catalog: experiment["runs"][0]["record"]["run_metadata"].update(instance_sha256="e" * 64),
            "dimensions": lambda experiment, catalog: catalog["instances"]["a"].update(jobs=3),
            "unsupported": lambda experiment, catalog: catalog["instances"]["a"].update(supported_standard_jssp=False),
            "not_catalogued": lambda experiment, catalog: catalog["instances"].pop("a"),
        }
        for label, mutate in mutations.items():
            with self.subTest(reason=label):
                experiment, catalog = fixture()
                mutate(experiment, catalog)
                info = prepare_difficulty(experiment, catalog)
                self.assertEqual(info["by_instance"]["a"]["difficulty"], "unknown")
                self.assertTrue(info["by_instance"]["a"]["reasons"])
                self.assertEqual(filter_experiment(experiment, "toy", info)["difficulty_filter"]["instance_names"], ["b"])
                self.assertEqual(filter_experiment(experiment, "unknown", info)["difficulty_filter"]["instance_names"], ["a"])

    def test_archived_catalog_takes_precedence_over_new_annotation(self):
        experiment, fallback = fixture()
        archived = deepcopy(fallback)
        archived["instances"]["a"]["difficulty"] = "hard"
        archived["instances"]["a"]["evidence"] = "Archived evidence"
        experiment["analysis"]["difficulty_catalog_snapshot"] = archived
        fallback["source"]["sha256"] = "e" * 64
        info = prepare_difficulty(experiment, fallback)
        self.assertEqual(info["source_type"], "archived")
        self.assertEqual(info["source"]["sha256"], "f" * 64)
        self.assertEqual(info["by_instance"]["a"]["difficulty"], "hard")
        self.assertEqual(info["by_instance"]["a"]["evidence"], "Archived evidence")
        self.assertFalse(info["warnings"])
        experiment["analysis"]["difficulty_catalog_snapshot"] = {}
        with self.assertRaises(ValueError):
            prepare_difficulty(experiment, fallback)

    def test_single_json_without_hash_stays_unknown_without_rereading_inputs(self):
        experiment, catalog = fixture()
        wrapper = deepcopy(experiment["runs"][0])
        wrapper["record"].pop("run_metadata")
        single = {"id": "raw-json", "label": "single", "analysis": None,
                  "runs": [wrapper], "references": {}, "warnings": []}
        info = prepare_difficulty(single, catalog)
        self.assertEqual(info["by_instance"]["a"]["difficulty"], "unknown")
        summary = difficulty_summary(single, info)
        self.assertEqual(summary["groups"]["unknown"]["instance_count"], 1)
        self.assertTrue(all(group["analysis"] is None for group in summary["groups"].values()))

    def test_pairwise_counts_are_explicitly_omitted_if_archived_differences_are_missing(self):
        experiment, catalog = fixture()
        experiment["analysis"]["instances"][0]["pairwise"] = []
        filtered = filter_experiment(experiment, "toy", prepare_difficulty(experiment, catalog))
        self.assertEqual(filtered["analysis"]["overall"]["pairwise"], [])
        self.assertIn("省略", filtered["analysis"]["overall"]["pairwise_note"])
        self.assertAlmostEqual(filtered["analysis"]["overall"]["methods"]["ga"]["macro_mean_gap_percent"], 20)

    def test_comparison_bars_use_equal_problem_means_and_omit_empty_categories(self):
        from visualizer import plots
        experiment, catalog = fixture()
        summary = difficulty_summary(experiment, prepare_difficulty(experiment, catalog))
        captured = {}

        def capture(figure, *args, **metadata):
            captured["figure"] = figure
            return metadata

        with patch.object(plots, "_save", side_effect=capture):
            assets = plots.render_difficulty_comparison(experiment, ROOT / "build", summary)
        figure = captured["figure"]
        try:
            axis = figure.axes[0]
            # a has one seed and b has three: their toy means get equal weight.
            expected = (20, 100, 12.5, 80, 5, 60)
            self.assertEqual(len(axis.patches), len(expected))
            for bar, value in zip(axis.patches, expected):
                self.assertAlmostEqual(bar.get_height(), value)
            self.assertEqual([text.get_text() for text in axis.get_xticklabels()],
                             ["toy\n集計 2 問題", "easy\n集計 0 問題", "medium\n集計 0 問題", "hard\n集計 1 問題"])
            self.assertEqual(sum(text.get_text() == "データなし" for text in axis.texts), 2)
            self.assertEqual(assets[0]["kind"], "overview")
            self.assertEqual(assets[0]["difficulty"], "all")
            self.assertEqual(assets[0]["overview_type"], "difficulty_comparison")
        finally:
            plots.plt.close(figure)

    def test_comparison_without_reference_shows_missing_instead_of_zero(self):
        from visualizer import plots
        experiment, catalog = fixture()
        experiment["analysis"]["instances"][2]["reference"] = None
        summary = difficulty_summary(experiment, prepare_difficulty(experiment, catalog))
        captured = {}

        def capture(figure, *args, **metadata):
            captured["figure"] = figure
            return metadata

        with patch.object(plots, "_save", side_effect=capture):
            plots.render_difficulty_comparison(experiment, ROOT / "build", summary)
        figure = captured["figure"]
        try:
            axis = figure.axes[0]
            self.assertEqual(len(axis.patches), 3)
            self.assertIn("hard\n集計 0 問題 / 有効 1 問題", [text.get_text() for text in axis.get_xticklabels()])
            self.assertIn("参照値なし", [text.get_text() for text in axis.texts])
        finally:
            plots.plt.close(figure)

    def test_default_inputs_prefer_only_two_completed_balanced_archives(self):
        from visualizer import visualizer
        with tempfile.TemporaryDirectory(prefix="difficulty-default-", dir=ROOT / "build") as temporary:
            root = Path(temporary)
            old = [root / "results" / name for name in ("comparison_evaluations", "comparison_time")]
            new = [root / "results" / name for name in ("difficulty_balanced_evaluations", "difficulty_balanced_time")]
            for directory in [*old, *new]:
                directory.mkdir(parents=True)
                (directory / "manifest.json").write_text(json.dumps({"run_count": 1}), encoding="utf-8")
            with patch.object(visualizer, "ROOT", root):
                self.assertEqual(visualizer.default_inputs(), old)
                complete = {"total_runs": 1, "successful_runs": 1, "failed_runs": 0}
                for directory in new:
                    (directory / "summary.json").write_text(json.dumps(complete), encoding="utf-8")
                    self.assertEqual(visualizer.default_inputs(), old)
                    (directory / "run_000001.json").write_text("{}", encoding="utf-8")
                self.assertEqual(visualizer.default_inputs(), new)
                for incomplete in ({"total_runs": 1, "successful_runs": 0, "failed_runs": 1},
                                   {"total_runs": 0, "successful_runs": 0, "failed_runs": 0},
                                   {"total_runs": True, "successful_runs": True, "failed_runs": 0}):
                    (new[1] / "summary.json").write_text(json.dumps(incomplete), encoding="utf-8")
                    self.assertEqual(visualizer.default_inputs(), old)
                (new[1] / "summary.json").write_text("{", encoding="utf-8")
                self.assertEqual(visualizer.default_inputs(), old)


if __name__ == "__main__":
    unittest.main(verbosity=2)
