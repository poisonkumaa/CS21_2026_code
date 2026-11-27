"""End-to-end offline exports, input preservation, and report boundary checks."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from visualizer.report import render_html  # noqa: E402
from visualizer.data import detail_methods, load_single  # noqa: E402
from visualizer.visualizer import checked_output, generate, reference_conflicts  # noqa: E402


class VisualizerExportTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / "build"
        allowed = ROOT / "visualizer" / "output"
        scratch.mkdir(exist_ok=True)
        allowed.mkdir(exist_ok=True)
        self.input_tmp = tempfile.TemporaryDirectory(prefix="viewer-input-", dir=scratch)
        self.output_tmp = tempfile.TemporaryDirectory(prefix="viewer-test-", dir=allowed)
        self.addCleanup(self.input_tmp.cleanup)
        self.addCleanup(self.output_tmp.cleanup)
        self.input = Path(self.input_tmp.name) / "single.json"
        self.output = Path(self.output_tmp.name)
        self.assertTrue(self.output.resolve().is_relative_to(allowed.resolve()))
        self.record = {
            "schema_version": 1, "status": "ok", "method": "ga", "seed": 0,
            "instance": {"name": "tiny", "jobs": 2, "machines": 2},
            "config": {"method": "ga", "max_evaluations": 4},
            "result": {"valid": True, "makespan": 6, "termination_reason": "evaluation_limit"},
            "budget": {"evaluations": 4, "ga_evaluations": 4, "sa_evaluations": 0,
                       "sa_calls": 0, "elapsed_seconds": 0.21},
            "environment": {},
            "schedule": [
                {"job": 0, "step": 0, "machine": 0, "start": 0, "end": 3},
                {"job": 0, "step": 1, "machine": 1, "start": 3, "end": 5},
                {"job": 1, "step": 0, "machine": 1, "start": 0, "end": 2},
                {"job": 1, "step": 1, "machine": 0, "start": 3, "end": 6},
            ],
            "history": [
                {"evaluations": 2, "elapsed_seconds": 0.1, "best_makespan": 8,
                 "entropy_before_sa": 0.75, "entropy_after_sa": 0.75,
                 "generation": 0, "generation_complete": True, "sa_applied": False},
                {"evaluations": 4, "elapsed_seconds": 0.2, "best_makespan": 6,
                 "entropy_before_sa": None, "entropy_after_sa": None,
                 "generation": 1, "generation_complete": False, "sa_applied": False},
            ],
        }
        self.input.write_text(json.dumps(self.record), encoding="utf-8")

    def test_cli_from_other_directory_exports_and_preserves_input(self):
        before = hashlib.sha256(self.input.read_bytes()).hexdigest()
        sentinel = self.output / "user-notes.txt"
        sentinel.write_text("keep me", encoding="utf-8")
        process = subprocess.run(
            [sys.executable, str(ROOT / "visualizer" / "visualizer.py"),
             "--input", str(self.input), "--output-dir", str(self.output)],
            cwd=self.input.parent, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90,
        )
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        report = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual({asset["kind"] for asset in report["assets"]}, {"convergence", "entropy", "schedule"})
        self.assertEqual(report["experiments"][0]["included_run_count"], 1)
        self.assertIsNone(report["experiments"][0]["analysis"])
        for asset in report["assets"]:
            for suffix in ("png", "svg"):
                path = (self.output / asset[suffix]).resolve()
                self.assertTrue(path.is_relative_to(self.output.resolve()))
                self.assertGreater(path.stat().st_size, 500)
                if suffix == "png":
                    self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                else:
                    self.assertTrue(ET.parse(path).getroot().tag.endswith("svg"))
        page = (self.output / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="report-data"', page)
        self.assertNotIn('<script src="http', page)
        self.assertNotIn("fetch(", page)
        self.assertEqual(before, hashlib.sha256(self.input.read_bytes()).hexdigest())
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep me")

    def test_reject_output_outside_requested_folder_or_overlapping_input(self):
        with self.assertRaisesRegex(ValueError, "出力先はvisualizer/output"):
            checked_output(ROOT / "results" / "visualized", [self.input])
        with self.assertRaisesRegex(ValueError, "別のディレクトリ"):
            checked_output(self.output, [self.output / "original.json"])

    def test_single_stagnation_result_exports_all_details_without_extending_comparison(self):
        self.record["method"] = self.record["config"]["method"] = "ga_stagnation_sa"
        self.record["config"]["entropy_threshold"] = 0.35
        self.record["budget"].update(ga_evaluations=3, sa_evaluations=1, sa_calls=1)
        self.record["history"][-1].update(generation_complete=True, entropy_before_sa=0.3,
                                           entropy_after_sa=0.25, sa_applied=True)
        self.input.write_text(json.dumps(self.record), encoding="utf-8")
        before = self.input.read_bytes()
        loaded = load_single(self.input)
        self.assertEqual(detail_methods(loaded), ("ga_stagnation_sa",))
        # An experiment with comparative analysis must retain the historical trio.
        self.assertEqual(detail_methods({**loaded, "analysis": {}}),
                         ("ga", "ga_periodic_sa", "ga_entropy_sa"))
        process = subprocess.run(
            [sys.executable, str(ROOT / "visualizer" / "visualizer.py"),
             "--input", str(self.input), "--output-dir", str(self.output)],
            cwd=self.input.parent, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90,
        )
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        report = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        assets = {asset["kind"]: asset for asset in report["assets"]}
        self.assertEqual(set(assets), {"convergence", "entropy", "schedule"})
        self.assertEqual(len(report["assets"]), 3)
        self.assertEqual(assets["schedule"]["method"], "ga_stagnation_sa")
        self.assertEqual(assets["entropy"]["representatives"][0]["method"], "ga_stagnation_sa")
        self.assertEqual(assets["entropy"]["representatives"][0]["observed_sa_markers"], 1)
        self.assertIn("発動条件に使いません", assets["entropy"]["caption"])
        self.assertIsNone(report["experiments"][0]["analysis"])
        self.assertIsNone(report["experiments"][0]["benchmark"])
        for asset in assets.values():
            self.assertIn("Stagnation SA", (self.output / asset["svg"]).read_text(encoding="utf-8"))
            self.assertEqual((self.output / asset["png"]).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertNotIn("Entropy threshold", (self.output / assets["entropy"]["svg"]).read_text(encoding="utf-8"))
        self.assertEqual(self.input.read_bytes(), before)

    def test_invalid_result_leaves_previous_report_unchanged(self):
        previous = self.output / "index.html"
        previous.write_text("previous report", encoding="utf-8")
        self.record["schedule"][3]["start"] = 1  # Machine and precedence conflict.
        self.input.write_text(json.dumps(self.record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "結果ファイルの内容が不正"):
            generate([self.input], self.output)
        self.assertEqual(previous.read_text(encoding="utf-8"), "previous report")

    def test_render_failure_does_not_replace_existing_report(self):
        previous = self.output / "index.html"
        previous.write_text("previous report", encoding="utf-8")
        with patch("visualizer.plots.render_instance", side_effect=RuntimeError("render interrupted")):
            with self.assertRaisesRegex(RuntimeError, "render interrupted"):
                generate([self.input], self.output)
        self.assertEqual(previous.read_text(encoding="utf-8"), "previous report")
        self.assertFalse(list(self.output.glob(".render-*")))

    def test_json_in_script_cannot_close_script_element(self):
        attack = "</script><script>alert('x')</script>"
        page = render_html({"generated_at": attack, "experiments": [{"label": attack}]})
        self.assertNotIn(attack, page)
        embedded = page.split('<script id="report-data" type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(embedded)["experiments"][0]["label"], attack)

    def test_reference_conflict_warns_both_experiments(self):
        experiments = [{"id": "one", "references": {"tiny": {"value": 5, "kind": "optimal"}}, "warnings": []},
                       {"id": "two", "references": {"tiny": {"value": 6, "kind": "best_known"}}, "warnings": []}]
        self.assertIn("tiny", reference_conflicts(experiments))
        self.assertTrue(all(experiment["warnings"] for experiment in experiments))


if __name__ == "__main__":
    unittest.main()
