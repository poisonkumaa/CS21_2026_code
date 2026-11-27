"""Paired SA diagnostics: hand-computable outcomes and event-accounting failures."""

from copy import deepcopy
import json
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from visualizer.sa_diagnostics import (COUNTERS, METHODS, analyze_sa_directory,
                                       diagnostic_errors, generate, main, render_html)


class SaDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / "build"
        scratch.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="sa-diagnostic-test-", dir=scratch)
        self.directory = Path(self.temporary.name)
        self.assertTrue(self.directory.resolve().is_relative_to(scratch.resolve()))
        self.addCleanup(self.temporary.cleanup)
        self.paths = {}
        self.manifest = {
            "experiment": {"instances": ["never-read/a.txt", "never-read/b.txt"], "seeds": [0, 1]},
            "instances": [{"path": f"never-read/{name}.txt", "sha256": name * 64} for name in ("a", "b")],
            "configs": [{"path": f"never-read/{method}.json", "sha256": str(index + 1) * 64} for index, method in enumerate(METHODS)],
            "executable": {"sha256": "e" * 64}, "experiment_file": {"sha256": "f" * 64},
            "references": {"a": {"value": 100, "kind": "optimal"}, "b": {"value": 1000, "kind": "best_known"}},
        }
        self.write(self.directory / "manifest.json", self.manifest)
        for name, scores in {"a": ([110, 130], [120, 110]), "b": ([1200, 1200], [1100, 1100])}.items():
            for index, method in enumerate(METHODS):
                for seed, makespan in enumerate(scores[index]):
                    record = self.record(name, method, index, seed, makespan)
                    path = self.directory / f"run_{len(self.paths) + 1:06d}.json"
                    self.write(path, record)
                    self.paths[name, seed, method] = path

    @staticmethod
    def write(path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    @staticmethod
    def record(name, method, index, seed, makespan):
        counts = {key: 1 for key in COUNTERS}
        counts.update(entropy_blocked_eligible=0, entropy_unobserved_eligible=0)
        return {
            "schema_version": 1, "status": "ok", "method": method, "seed": seed,
            "instance": {"name": name, "jobs": 2, "machines": 1},
            "config": {"method": method, "max_evaluations": 100, "time_limit_seconds": 0,
                       "stagnation_generations": 2, "sa_interval": 3, "sa_target_count": 1,
                       "entropy_threshold": 0.8, "sa_iterations": 5},
            "result": {"valid": True, "makespan": makespan, "termination_reason": "evaluation_limit"},
            "budget": {"evaluations": 100, "ga_evaluations": 95, "sa_evaluations": 5,
                       "sa_calls": 1, "elapsed_seconds": 0.2, "sa_seconds": 0.01},
            "history": [], "environment": {}, "execution": {"returncode": 0},
            "schedule": [{"job": 0, "step": 0, "machine": 0, "start": 0, "end": 1},
                         {"job": 1, "step": 0, "machine": 0, "start": makespan - 1, "end": makespan}],
            "run_metadata": {"instance_name": name, "requested_seed": seed, "requested_method": method,
                             "instance_sha256": name * 64, "binary_sha256": "e" * 64,
                             "experiment_sha256": "f" * 64, "config_sha256": str(index + 1) * 64},
            "diagnostics": {"schema_version": 1, "trigger_counts": counts},
            "sa_events": [{"call_index": 1, "generation": 4, "target_index": 0, "entropy_before_sa": 0.5,
                           "stagnation": 2, "generations_since_last_sa": 4, "stagnation_condition_met": True,
                           "interval_condition_met": True, "entropy_condition_met": True,
                           "individual_makespan_before": makespan + 5, "individual_makespan_after": makespan,
                           "current_makespan_after": makespan + 1, "global_best_before": makespan + 5,
                           "global_best_after": makespan, "evaluations_before": 40, "evaluations_after": 45,
                           "sa_evaluations_before": 0, "sa_evaluations_after": 5, "neighbor_evaluations": 5,
                           "accepted_moves": 3, "accepted_improving_moves": 1, "accepted_equal_moves": 1,
                           "accepted_worsening_moves": 1, "local_best_improvements": 1,
                           "initial_temperature": 10.0, "final_temperature": 9.0,
                           "elapsed_seconds_before": 0.1, "elapsed_seconds_after": 0.11, "duration_seconds": 0.01,
                           "interrupted": False, "termination_reason": "iteration_limit"}],
        }

    def mutate(self, key, mutate):
        path = self.paths[key]
        record = json.loads(path.read_text(encoding="utf-8"))
        mutate(record)
        self.write(path, record)

    def test_macro_gap_and_complete_timing_sequences(self):
        result = analyze_sa_directory(self.directory)
        self.assertEqual(result["quality"]["complete_pairs"], 4)
        self.assertEqual(result["overall"]["matching_trigger_pairs"], 4)
        self.assertAlmostEqual(result["overall"]["macro_mean_gap_difference_pp"], 7.5)
        self.assertAlmostEqual(result["overall"]["methods"][METHODS[0]]["macro_mean_gap_percent"], 20)
        self.assertEqual(result["overall"]["seed_win_tie_loss"], {"wins": 1, "ties": 0, "losses": 3})
        self.assertEqual(result["pairs"][0]["methods"][METHODS[0]]["trigger_generations"], [4])
        self.assertEqual(result["pairs"][0]["methods"][METHODS[0]]["sa_events"][0]["accepted_worsening_moves"], 1)

    def test_missing_duplicate_and_invalid_event_exclude_entire_pair(self):
        self.paths["a", 1, METHODS[0]].unlink()
        duplicate = self.paths["b", 0, METHODS[0]]
        (self.directory / "run_999999.json").write_bytes(duplicate.read_bytes())
        self.mutate(("b", 1, METHODS[1]), lambda record: record["sa_events"][0].update(accepted_moves=99))
        result = analyze_sa_directory(self.directory)
        self.assertEqual(result["quality"]["complete_pairs"], 1)
        self.assertEqual(len(result["quality"]["duplicates"]), 1)
        self.assertEqual(len(result["quality"]["missing_runs"]), 1)
        self.assertEqual(len(result["quality"]["failures"]), 1)
        self.assertEqual(len(result["quality"]["excluded_pairs"]), 3)

    def test_missing_reference_keeps_pair_but_never_fills_gap(self):
        self.manifest["references"].pop("b")
        self.write(self.directory / "manifest.json", self.manifest)
        result = analyze_sa_directory(self.directory)
        self.assertEqual(result["quality"]["complete_pairs"], 4)
        self.assertAlmostEqual(result["overall"]["macro_mean_gap_difference_pp"], 5)
        self.assertIsNone(result["instances"][1]["mean_gap_difference_pp"])
        self.assertTrue(result["warnings"])

    def test_changed_hash_and_method_parameters_are_not_pooled(self):
        self.mutate(("a", 0, METHODS[0]), lambda record: record["run_metadata"].update(instance_sha256="c" * 64))
        for seed in (0, 1):
            self.mutate(("b", seed, METHODS[1]), lambda record: record["config"].update(sa_interval=4))
        result = analyze_sa_directory(self.directory)
        self.assertEqual(result["quality"]["complete_pairs"], 0)
        self.assertTrue(result["quality"]["failures"])

    def test_h_counter_is_not_inferred_from_sparse_history(self):
        self.mutate(("a", 0, METHODS[0]), lambda record: record["diagnostics"]["trigger_counts"].update(
            total_decisions=3, entropy_observed=3, stagnation_met=3, interval_met=3,
            stagnation_interval_eligible=3, entropy_blocked_eligible=2))
        self.mutate(("a", 0, METHODS[1]), lambda record: record["sa_events"][0].update(generation=5, generations_since_last_sa=5))
        result = analyze_sa_directory(self.directory)
        self.assertEqual(result["quality"]["complete_pairs"], 4)
        self.assertEqual(result["overall"]["matching_trigger_pairs"], 3)
        self.assertEqual(result["overall"]["methods"][METHODS[0]]["trigger_counts"]["entropy_blocked_eligible"], 2)

    def test_disabled_sa_counters_and_corrupt_accounting(self):
        record = self.record("a", METHODS[0], 0, 0, 110)
        disabled = deepcopy(record)
        disabled["config"]["sa_iterations"] = 0
        disabled["sa_events"] = []
        disabled["budget"].update(sa_evaluations=0, sa_calls=0, ga_evaluations=100, sa_seconds=0)
        disabled["diagnostics"]["trigger_counts"].update(selected_decisions=0, started_decisions=0)
        self.assertEqual(diagnostic_errors(disabled), [])
        for field, value in (("neighbor_evaluations", 6), ("entropy_before_sa", 1.1),
                             ("individual_makespan_after", 200), ("elapsed_seconds_after", 0.09)):
            with self.subTest(field=field):
                invalid = deepcopy(record)
                invalid["sa_events"][0][field] = value
                self.assertTrue(diagnostic_errors(invalid))

    def test_difficulty_uses_verified_archived_catalog_only(self):
        categories = ("toy", "easy", "medium", "hard", "closed", "open")
        self.manifest["difficulty_catalog"] = {
            "schema_version": 1, "source": {"path": "never-read/README.md", "sha256": "d" * 64},
            "categories": [{"id": category, "label": category, "description": category} for category in categories],
            "instances": {name: {"difficulty": difficulty, "jobs": 2, "machines": 1,
                                  "path": f"never-read/{name}.txt", "sha256": name * 64,
                                  "supported_standard_jssp": True, "evidence": "Archived test classification",
                                  "lower_bound": 100, "upper_bound": 100}
                          for name, difficulty in (("a", "toy"), ("b", "hard"))}}
        self.write(self.directory / "manifest.json", self.manifest)
        result = analyze_sa_directory(self.directory)
        self.assertEqual([row["difficulty"] for row in result["instances"]], ["toy", "hard"])
        self.manifest["difficulty_catalog"]["instances"]["b"]["sha256"] = "c" * 64
        self.write(self.directory / "manifest.json", self.manifest)
        result = analyze_sa_directory(self.directory)
        self.assertEqual(result["instances"][1]["difficulty"], "unknown")
        self.assertEqual(result["quality"]["complete_pairs"], 4)

    def test_cli_default_alias_and_browser_flag(self):
        with patch("visualizer.sa_diagnostics.generate", return_value={"experiments": [], "record_directory": str(self.directory)}) as generator, \
                patch("visualizer.sa_diagnostics.webbrowser.open") as browser, patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(main([]), 0)
            self.assertEqual(generator.call_args.args[0], [Path("results/sa_trigger_evaluations")])
            self.assertFalse(browser.called)
            self.assertEqual(main(["--input", str(self.directory), "--seed", "1", "--open"]), 0)
            self.assertEqual(generator.call_args.args[0], [self.directory])
            self.assertEqual(generator.call_args.args[2], 1)
            self.assertTrue(browser.called)

    def test_offline_output_contains_all_events_and_preserves_old_files(self):
        allowed = ROOT / "visualizer" / "output" / "sa_diagnostics"
        allowed.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="test-", dir=allowed) as directory:
            output = Path(directory)
            sentinel = output / "user-notes.txt"
            sentinel.write_text("keep", encoding="utf-8")
            # Real plotting is checked separately; exercise publication without a full render here.
            with patch("visualizer.sa_diagnostics.render_figures", return_value=[]):
                report = generate([self.directory], output)
            exported = json.loads((output / "diagnostics.json").read_text(encoding="utf-8"))
            self.assertEqual(len(exported["experiments"][0]["pairs"]), 4)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
            page = (output / "index.html").read_text(encoding="utf-8")
            self.assertNotIn('<script src="http', page)
            self.assertIn("個体ごとの全SAイベント", page)
            report["experiments"][0]["label"] = "</script><script>alert(1)</script>"
            self.assertNotIn(report["experiments"][0]["label"], render_html(report))
        with self.assertRaisesRegex(ValueError, "出力先"):
            generate([self.directory], ROOT / "results" / "unsafe")


if __name__ == "__main__":
    unittest.main(verbosity=2)
