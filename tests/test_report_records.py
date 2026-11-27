"""日付ごとの可視化が、同時生成や再集計をまたいで元の記録を保持することを確認する。"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
from report_records import dated_report, latest_file
from visualizer import hybrid_budget_comparison, plateau_comparison


class DatedReportTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / "build"
        scratch.mkdir(exist_ok=True)
        folder = TemporaryDirectory(dir=scratch)
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)

    def publish(self, content):
        with dated_report(self.out, "test") as (stage, published):
            (stage / "index.html").write_text(content, encoding="utf-8")
            (stage / "data.json").write_text(content, encoding="utf-8")
        return published

    def test_concurrent_exports_are_distinct_with_matching_assets(self):
        values = ["初回", "再生成", "別の条件"]
        with ThreadPoolExecutor(max_workers=3) as executor:
            versions = list(executor.map(self.publish, values))
        self.assertEqual(len(set(versions)), len(values))
        for version, value in zip(versions, values):
            self.assertRegex(version.parent.name, r"^\d{4}-\d\d-\d\d$")
            self.assertEqual((version / "index.html").read_text(encoding="utf-8"), value)
            self.assertEqual((version / "data.json").read_text(encoding="utf-8"), value)
        first = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn(first, values)
        self.assertEqual((self.out / "data.json").read_text(encoding="utf-8"), first)

    def test_partial_legacy_output_and_failed_render_are_preserved(self):
        (self.out / "data.json").write_text("旧データ", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "描画中断"):
            with dated_report(self.out, "test") as (stage, broken):
                (stage / "index.html").touch()
                raise ValueError("描画中断")
        self.assertFalse(broken.exists())
        version = self.publish("新しい値")
        self.assertEqual(latest_file(self.out, "test", "data.json"), version / "data.json")
        self.assertEqual((self.out / "data.json").read_text(encoding="utf-8"), "旧データ")
        self.assertFalse((self.out / "index.html").exists())

    def test_plateau_includes_exact_input_versions_and_leaves_legacy_page(self):
        (self.out / "index.html").write_text("初回の表示", encoding="utf-8")
        (self.out / "archive.json").write_text("1", encoding="utf-8")
        (self.out / "extension.json").write_text("2", encoding="utf-8")
        with dated_report(self.out, "archive-data", first_export=False) as (stage, _):
            (stage / "archive.json").write_text("3", encoding="utf-8")

        def fake_render(a, b, location):
            (location / "index.html").write_text(f"{a}/{b}", encoding="utf-8")

        with patch.object(plateau_comparison, "OUT", self.out), patch.object(plateau_comparison, "render", fake_render):
            self.assertEqual(plateau_comparison.main([]), 0)
        page = latest_file(self.out, "plateau", "index.html")
        self.assertEqual(page.read_text(encoding="utf-8"), "3/2")
        self.assertEqual((page.parent / "archive.json").read_text(encoding="utf-8"), "3")
        self.assertEqual((page.parent / "extension.json").read_text(encoding="utf-8"), "2")
        self.assertEqual((self.out / "index.html").read_text(encoding="utf-8"), "初回の表示")
        self.assertEqual((self.out / "archive.json").read_text(encoding="utf-8"), "1")

    def test_hybrid_record_carries_related_page_and_opens_this_version(self):
        base = self.out / "hybrid_budget_comparison"
        related = self.out / "plateau_comparison"
        for directory in (base, related):
            directory.mkdir()
        old_link = '<a href="../plateau_comparison/index.html">以前の記録</a>'
        (base / "index.html").write_text(old_link, encoding="utf-8")
        (related / "index.html").write_text("以前の停滞比較", encoding="utf-8")
        with dated_report(related, "plateau") as (stage, _):
            (stage / "index.html").write_text('<img src="difficulty.png">', encoding="utf-8")
            for f in ("extension.json", "archive.json", "extension.png", "extension.svg",
                      "archive.png", "archive.svg", "difficulty.png", "difficulty.svg"):
                (stage / f).write_text(f, encoding="utf-8")

        data = {"evaluations": {"instances": {}, "groups": {}}, "time": {"groups": {}}}
        with patch.object(hybrid_budget_comparison, "OUT", base), patch.object(
                hybrid_budget_comparison, "collect", return_value=data), patch.object(
                hybrid_budget_comparison, "section", return_value=""), patch.object(
                hybrid_budget_comparison, "chart"), patch.object(hybrid_budget_comparison.webbrowser, "open") as browser:
            self.assertEqual(hybrid_budget_comparison.main(["--open"]), 0)
        page = latest_file(base, "hybrid-budget", "index.html")
        browser.assert_called_once_with(page.as_uri())
        self.assertIn('href="plateau/index.html"', page.read_text(encoding="utf-8"))
        self.assertIn("difficulty.png", (page.parent / "plateau/index.html").read_text(encoding="utf-8"))
        self.assertTrue((page.parent / "plateau/difficulty.png").is_file())
        self.assertEqual((base / "index.html").read_text(encoding="utf-8"), old_link)
        self.assertEqual((related / "index.html").read_text(encoding="utf-8"), "以前の停滞比較")
