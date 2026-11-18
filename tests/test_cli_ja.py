"""User-facing failures must remain actionable in Japanese at CLI boundaries."""

from __future__ import annotations

import contextlib
import errno
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from common import read_json


class JapaneseDiagnosticsTests(unittest.TestCase):
    def run_cli(self, script, *arguments):
        return subprocess.run(
            [sys.executable, str(ROOT / script), *arguments], cwd=ROOT,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )

    def test_actual_entrypoints_explain_unknown_arguments_in_japanese(self):
        for script in ("scripts/build.py", "scripts/run_experiments.py",
                       "scripts/aggregate.py", "scripts/compare_results.py",
                       "scripts/benchmark_catalog.py", "visualizer/visualizer.py"):
            with self.subTest(script=script):
                process = self.run_cli(script, "--no-such-option")
                self.assertEqual(process.returncode, 2, process.stderr)
                self.assertIn("エラー:", process.stderr)
                self.assertIn("使い方:", process.stderr)
                self.assertNotIn("Traceback", process.stderr)
                self.assertNotIn("error:", process.stderr)
                self.assertNotIn("the following arguments", process.stderr)

    def test_argument_values_and_missing_values_remain_actionable(self):
        parser = JapaneseArgumentParser(prog="sample")
        parser.add_argument("--seed", type=int)
        parser.add_argument("--mode", choices=("debug", "release"))
        for arguments, expected in (
            (["--seed", "abc"], ("--seed", "整数", "abc")),
            (["--seed"], ("--seed", "値を1つ")),
            (["--mode", "fast"], ("--mode", "選択肢", "release")),
            (["--missing"], ("認識できない引数", "--missing")),
        ):
            with self.subTest(arguments=arguments), contextlib.redirect_stderr(io.StringIO()) as output:
                with self.assertRaises(SystemExit) as stopped:
                    parser.parse_args(arguments)
                self.assertEqual(stopped.exception.code, 2)
                for fragment in expected:
                    self.assertIn(fragment, output.getvalue())

    def test_library_errors_keep_location_and_japanese_filenames(self):
        with tempfile.TemporaryDirectory(prefix="diagnostics-") as directory:
            invalid = Path(directory) / "設定.json"
            invalid.write_text('{\n  "seed":\n}', encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                read_json(invalid)
            self.assertIn("JSONの書式が不正", str(caught.exception))
            self.assertIn("3行1列", str(caught.exception))
            self.assertIn("設定.json", str(caught.exception))
        message = format_error(FileNotFoundError(errno.ENOENT, "No such file or directory", "問題.txt"))
        self.assertIn("見つかりません", message)
        self.assertIn("問題.txt", message)
        self.assertNotIn("No such file", message)
        message = format_error(PermissionError(errno.EACCES, "Permission denied", "結果.json"))
        self.assertIn("アクセスが拒否", message)
        self.assertNotIn("Permission denied", message)

    def test_invalid_json_and_missing_file_exit_without_english_traceback(self):
        with tempfile.TemporaryDirectory(prefix="diagnostics-") as directory:
            invalid = Path(directory) / "設定.json"
            invalid.write_text("{broken", encoding="utf-8")
            process = self.run_cli("scripts/run_experiments.py", "--experiment", str(invalid),
                                   "--output-dir", str(Path(directory) / "output"))
            self.assertEqual(process.returncode, 1)
            self.assertIn("JSONの書式が不正", process.stderr)
            self.assertIn("1行2列", process.stderr)
            self.assertNotIn("Traceback", process.stderr)
            process = self.run_cli("visualizer/visualizer.py", "--input", str(Path(directory) / "missing.json"))
            self.assertEqual(process.returncode, 1)
            self.assertIn("存在しません", process.stderr)
            self.assertNotIn("Traceback", process.stderr)


if __name__ == "__main__":
    unittest.main()
