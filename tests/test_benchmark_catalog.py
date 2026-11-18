"""Verify README classification provenance, format support and exact partitions."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from benchmark_catalog import (CATEGORY_IDS, DEFAULT_CATALOG, DEFAULT_EXPERIMENTS,  # noqa: E402
                               DEFAULT_PRESETS, generate_catalog, load_catalog,
                               parse_readme, validate_catalog, write_presets)
from common import file_hash, read_json, write_json  # noqa: E402


HEADER = "<tr><th>Instance</th><th>Size</th><th>Problem</th><th>LB</th><th>UB</th><th>Type</th><th>Solved by</th></tr>"


def row(name, difficulty="toy", evidence="Engine in &lt; 1m"):
    return (f"<tr><td>{name}</td><td>2 x 2</td><td>random</td><td>2</td><td>2</td>"
            f"<td><strong>{difficulty}</strong></td><td>{evidence}</td></tr>")


class BenchmarkCatalogTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / "build"
        scratch.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="catalog-test-", dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)

    def tiny_catalog(self):
        readme = self.directory / "README.md"
        readme.write_text("<table>\n" + HEADER + "\n" + "\n".join([
            row("normal"), row("reentrant", "easy"), row("archived", "open"), row("missing", "medium")
        ]) + "\n</table>", encoding="utf-8")
        inputs = self.directory / "inputs"
        inputs.mkdir()
        (inputs / "normal.txt").write_text("2 2\n0 1 1 1\n1 1 0 1\n", encoding="utf-8")
        (inputs / "reentrant.txt").write_text("2 2\n0 1 0 1 -1 -1\n1 1 0 1 -1 -1\n", encoding="utf-8")
        (inputs / "archived.zip").write_bytes(b"unexpanded archive fixture")
        return generate_catalog(readme, inputs), readme

    def test_parser_ignores_unrelated_tables_and_preserves_line_and_evidence(self):
        unrelated = "<table><tr><th>Unrelated</th></tr>" + row("normal", "hard") + "</table>"
        text = unrelated + "\n<table>\n" + HEADER + "\n" + row("normal") + "\n</table>"
        parsed = parse_readme(text)
        self.assertEqual(list(parsed), ["normal"])
        self.assertEqual(parsed["normal"]["difficulty"], "toy")
        self.assertEqual(parsed["normal"]["source_line"], 4)
        self.assertEqual(parsed["normal"]["evidence"], "Engine in < 1m")

    def test_duplicate_classification_is_an_error(self):
        text = "<table>" + HEADER + row("same", "toy") + row("same", "hard") + "</table>"
        with self.assertRaisesRegex(ValueError, "難易度情報が重複"):
            parse_readme(text)

    def test_standard_reentrant_archive_and_missing_inputs_are_distinguished(self):
        catalog, readme = self.tiny_catalog()
        self.assertEqual(catalog["source"]["sha256"], file_hash(readme))
        self.assertEqual(catalog["instances"]["normal"]["source_line"], 3)
        self.assertTrue(catalog["instances"]["normal"]["supported_standard_jssp"])
        for name in ("reentrant", "archived", "missing"):
            self.assertFalse(catalog["instances"][name]["supported_standard_jssp"])
        self.assertEqual(len(catalog["instances"]["archived"]["sha256"]), 64)
        self.assertIn("圧縮ファイル", catalog["instances"]["archived"]["support_reason"])
        self.assertIsNone(catalog["instances"]["missing"]["path"])
        self.assertIsNone(catalog["instances"]["missing"]["sha256"])

    def test_load_validates_schema_and_does_not_reopen_source_files(self):
        catalog, readme = self.tiny_catalog()
        path = self.directory / "catalog.json"
        write_json(path, catalog)
        readme.unlink()
        self.assertEqual(load_catalog(path), catalog)
        invalid = deepcopy(catalog)
        invalid["instances"]["normal"]["supported_standard_jssp"] = "true"
        with self.assertRaisesRegex(ValueError, "対応フラグ"):
            validate_catalog(invalid)
        invalid = deepcopy(catalog)
        invalid["categories"][-1] = invalid["categories"][0]
        with self.assertRaisesRegex(ValueError, "難易度ID"):
            validate_catalog(invalid)

    def test_official_current_set_uses_difficulty_not_closed_bks_status(self):
        catalog = load_catalog(DEFAULT_CATALOG)
        self.assertEqual(len(catalog["instances"]), 376)
        self.assertEqual([item["id"] for item in catalog["categories"]], list(CATEGORY_IDS))
        current = read_json(DEFAULT_EXPERIMENTS[0])["instances"]
        groups = {category: set() for category in CATEGORY_IDS}
        for path in current:
            name = Path(path).stem
            entry = catalog["instances"][name]
            groups[entry["difficulty"]].add(name)
            self.assertTrue(entry["supported_standard_jssp"])
        self.assertEqual(groups["toy"], {"ft06", "ft10", "ft20", "la01", "la16", "la21",
                                        "la26", "la36", "abz5", "orb01"})
        self.assertEqual(groups["easy"], {"abz7"})
        self.assertEqual(groups["hard"], {"yn1"})
        self.assertEqual(groups["medium"] | groups["closed"] | groups["open"], set())
        bounds = {item["instance"]: item for item in read_json(ROOT / "benchmarks-main/jobshop/solutions/bks.json")}
        self.assertEqual(bounds["abz7"]["status"], "closed")
        self.assertEqual(bounds["yn1"]["status"], "closed")
        self.assertNotEqual(catalog["instances"]["abz7"]["difficulty"], bounds["abz7"]["status"])
        self.assertNotEqual(catalog["instances"]["yn1"]["difficulty"], bounds["yn1"]["status"])

    def test_generated_presets_partition_originals_and_preserve_all_settings(self):
        selection = read_json(DEFAULT_PRESETS / "selection.json")
        self.assertEqual({item["id"]: item["count"] for item in selection["current_categories"]},
                         {"toy": 10, "easy": 1, "hard": 1})
        self.assertEqual({item["id"] for item in selection["missing_categories"]}, {"medium", "closed", "open"})
        for experiment in selection["experiments"]:
            source_path = ROOT / experiment["source_experiment"]
            original = read_json(source_path)
            self.assertEqual(file_hash(source_path), experiment["source_sha256"])
            collected = []
            for entry in experiment["presets"]:
                preset = read_json(ROOT / entry["path"])
                self.assertTrue(preset["instances"])
                self.assertEqual(preset["difficulty_filter"], entry["difficulty"])
                self.assertEqual(preset["difficulty_catalog"], "configs/benchmarks/catalog.json")
                collected.extend(preset["instances"])
                remainder = {key: value for key, value in preset.items()
                             if key not in ("instances", "difficulty_catalog", "difficulty_filter")}
                self.assertEqual(remainder, {key: value for key, value in original.items() if key != "instances"})
            self.assertEqual(len(collected), len(set(collected)))
            self.assertEqual(set(collected), set(original["instances"]))

    def test_partition_writer_does_not_change_original_configuration(self):
        catalog, _ = self.tiny_catalog()
        catalog_path = self.directory / "catalog.json"
        write_json(catalog_path, catalog)
        experiment_path = self.directory / "experiment.json"
        original = {"instances": [catalog["instances"]["normal"]["path"]], "configs": ["original-config.json"],
                    "seeds": [0, 3], "timeout_seconds": 99, "trial_order_seed": 42}
        write_json(experiment_path, original)
        original_bytes = experiment_path.read_bytes()
        destination = self.directory / "presets"
        result = write_presets(catalog, catalog_path, [experiment_path], destination)
        self.assertEqual(experiment_path.read_bytes(), original_bytes)
        self.assertEqual(len(result["experiments"][0]["presets"]), 1)
        self.assertTrue((destination / "experiment_toy.json").is_file())
        self.assertFalse((destination / "experiment_easy.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
