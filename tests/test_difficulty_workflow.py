"""Difficulty presets must describe the actual input and archive their evidence."""

import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from benchmark_catalog import load_catalog  # noqa: E402
from common import file_hash, read_json  # noqa: E402
from run_experiments import difficulty_snapshot, run_experiment  # noqa: E402
from visualizer.data import load_experiment  # noqa: E402
from visualizer.difficulty import prepare_difficulty  # noqa: E402


class DifficultyWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.catalog_path = ROOT / "configs/benchmarks/catalog.json"
        self.catalog = load_catalog(self.catalog_path)
        self.instance = ROOT / self.catalog["instances"]["ft06"]["path"]
        scratch = ROOT / "build"
        scratch.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="difficulty-workflow-", dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name).resolve()
        self.assertTrue(self.directory.is_relative_to(scratch.resolve()))
        self.experiment = {"instances": [str(self.instance)],
                           "difficulty_catalog": str(self.catalog_path), "difficulty_filter": "toy"}

    def test_wrong_category_and_changed_problem_are_rejected(self):
        wrong = dict(self.experiment, difficulty_filter="hard")
        with self.assertRaisesRegex(ValueError, "に属していません"):
            difficulty_snapshot(wrong)
        duplicate = self.directory / "ft06.txt"
        duplicate.write_bytes(self.instance.read_bytes() + b"\n")
        changed = dict(self.experiment, instances=[str(duplicate)])
        with self.assertRaisesRegex(ValueError, "難易度カタログの記録と一致しません"):
            difficulty_snapshot(changed)

    def test_future_runner_snapshot_overrides_later_catalog_annotation(self):
        config_paths = []
        for method in ("ga", "ga_periodic_sa", "ga_entropy_sa"):
            path = self.directory / f"{method}.json"
            path.write_text(json.dumps({"method": method, "max_generations": 0,
                                        "max_evaluations": 40}), encoding="utf-8")
            config_paths.append(str(path))
        experiment = dict(self.experiment, configs=config_paths, seeds=[0], timeout_seconds=10)
        path = self.directory / "experiment.json"
        path.write_text(json.dumps(experiment), encoding="utf-8")
        destination = self.directory / "results"
        with contextlib.redirect_stdout(io.StringIO()):
            summary = run_experiment(path, destination)
        self.assertEqual(summary["successful_runs"], 3)
        manifest = read_json(destination / "manifest.json")
        self.assertEqual(manifest["difficulty_catalog_file"]["sha256"], file_hash(self.catalog_path))
        self.assertEqual(manifest["difficulty_catalog"]["instances"]["ft06"]["difficulty"], "toy")
        later_catalog = copy.deepcopy(self.catalog)
        later_catalog["instances"]["ft06"]["difficulty"] = "hard"
        info = prepare_difficulty(load_experiment(destination), later_catalog)
        self.assertEqual(info["source_type"], "archived")
        self.assertEqual(info["by_instance"]["ft06"]["difficulty"], "toy")


if __name__ == "__main__":
    unittest.main()
