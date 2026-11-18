"""Snapshot JSPLib README difficulty labels and partition current experiments.

Difficulty comes from the seven-column README tables, not the `status` field
of bks.json. Local benchmark originals are only read, never extracted or edited.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from typing import Any

from common import ROOT, file_hash, is_int, read_instance, read_json, resolve_path, write_json
from cli_ja import JapaneseArgumentParser, format_error


CATEGORY_IDS = ("toy", "easy", "medium", "hard", "closed", "open")
DESCRIPTIONS = {
    "toy": "少なくとも1つの参照エンジンが1分以内に最適性を証明した問題。",
    "easy": "少なくとも1つの参照エンジンが10分以内に最適性を証明した問題。",
    "medium": "少なくとも1つの参照エンジンが1時間以内に最適性を証明した問題。",
    "hard": "少なくとも1つの参照エンジンが1時間を超える時間で最適性を証明した問題。",
    "closed": "最適解が得られたと報告されているが、参照エンジンでの再現に基づく時間区分は未確定の問題。",
    "open": "最適性の証明がない問題。",
}
HEADER = ("instance", "size", "problem", "lb", "ub", "type", "solved by")
DEFAULT_README = ROOT / "benchmarks-main/jobshop/README.md"
DEFAULT_TEXT_DIRECTORY = ROOT / "benchmarks-main/jobshop/instances/text"
DEFAULT_CATALOG = ROOT / "configs/benchmarks/catalog.json"
DEFAULT_PRESETS = ROOT / "configs/comparison/by_difficulty"
DEFAULT_EXPERIMENTS = [ROOT / "configs/comparison/experiment_evaluations.json",
                       ROOT / "configs/comparison/experiment_time.json"]


class _DifficultyTables(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[dict[str, Any]] = []
        self.rows: list[tuple[list[str], int]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.tables.append({"rows": [], "row": None, "cell": None})
        elif self.tables:
            table = self.tables[-1]
            if tag == "tr":
                table["row"] = {"cells": [], "line": self.getpos()[0]}
            elif tag in ("td", "th") and table["row"] is not None:
                table["cell"] = []
            elif tag == "br" and table["cell"] is not None:
                table["cell"].append(" ")

    def handle_data(self, data: str) -> None:
        if self.tables and self.tables[-1]["cell"] is not None:
            self.tables[-1]["cell"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if not self.tables:
            return
        table = self.tables[-1]
        if tag in ("td", "th") and table["cell"] is not None:
            text = " ".join("".join(table["cell"]).split())
            if table["row"] is not None:
                table["row"]["cells"].append(text)
            table["cell"] = None
        elif tag == "tr" and table["row"] is not None:
            table["rows"].append(table["row"])
            table["row"] = None
        elif tag == "table":
            self.tables.pop()
            relevant = False
            for row in table["rows"]:
                if tuple(cell.lower() for cell in row["cells"]) == HEADER:
                    relevant = True
                elif relevant and row["cells"]:
                    self.rows.append((row["cells"], row["line"]))


def _bound(text: str) -> int | None:
    if text.strip().lower() in ("", "-", "—", "?", "unknown", "n/a"):
        return None
    normalized = text.replace(",", "").replace(" ", "")
    if not normalized.isdecimal():
        raise ValueError(f"READMEの上界・下界の値が不正です: {text!r}")
    return int(normalized)


def parse_readme(text: str) -> dict[str, dict[str, Any]]:
    """Parse only tables with the exact difficulty header; reject ambiguity."""
    parser = _DifficultyTables()
    parser.feed(text)
    parser.close()
    instances: dict[str, dict[str, Any]] = {}
    for cells, line in parser.rows:
        if len(cells) != 7:
            raise ValueError(f"READMEの難易度表は7列である必要があります（{line}行目）")
        name, size, problem_type, lower, upper, difficulty, evidence = cells
        dimensions = re.fullmatch(r"(\d+)\s*[x×]\s*(\d+)", size)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or dimensions is None:
            raise ValueError(f"READMEの問題名または規模が不正です（{line}行目）")
        if name in instances:
            raise ValueError(f"READMEの難易度情報が重複しています: {name}（{line}行目）")
        if difficulty not in CATEGORY_IDS:
            raise ValueError(f"未対応の難易度が指定されています: {name} / {difficulty!r}")
        jobs, machines = map(int, dimensions.groups())
        if min(jobs, machines) <= 0:
            raise ValueError(f"ジョブ数または機械数が不正です: {name}")
        instances[name] = {
            "difficulty": difficulty, "jobs": jobs, "machines": machines,
            "evidence": evidence, "lower_bound": _bound(lower), "upper_bound": _bound(upper),
            "problem_type": problem_type, "source_line": line,
        }
    if not instances:
        raise ValueError("READMEに7列のJSPLib難易度表が見つかりません")
    return instances


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError as error:
        raise ValueError(f"カタログ内のパスはプロジェクト内を指定してください: {path}") from error


def _input_candidates(directory: Path) -> dict[str, list[Path]]:
    candidates: dict[str, list[Path]] = defaultdict(list)
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix.lower() in (".txt", ".zip"):
            name = path.stem
            if path.suffix.lower() == ".zip" and name.endswith(".txt"):
                name = name[:-4]
            candidates[name].append(path)
    return candidates


def _check_standard(path: Path, jobs: int, machines: int) -> tuple[bool, str]:
    if path.suffix.lower() != ".txt":
        return False, "圧縮ファイルは展開してから使用してください。内部の問題データは検証していません。"
    try:
        instance = read_instance(path)
        if instance["jobs"] != jobs or instance["machines"] != machines:
            return False, "入力のジョブ数または機械数がREADMEの分類表と一致しません。"
        if jobs * machines > 0x7FFFFFFF:
            return False, "工程数がソルバーの符号付き32ビット識別番号で扱える範囲を超えています。"
        total_duration = sum(duration for job in instance["operations"] for _, duration in job)
        if total_duration > 0x7FFFFFFFFFFFFFFF:
            return False, "総処理時間がソルバーの符号付き64ビット時刻で扱える範囲を超えています。"
        return True, "規模が一致する標準JSSPのテキスト形式として検証済みです。"
    except (OSError, UnicodeError, ValueError) as error:
        return False, format_error(error)


def generate_catalog(readme_path: Path = DEFAULT_README,
                     text_directory: Path = DEFAULT_TEXT_DIRECTORY) -> dict[str, Any]:
    readme_path, text_directory = resolve_path(readme_path), resolve_path(text_directory)
    if not text_directory.is_dir():
        raise ValueError(f"ローカルの問題ディレクトリが見つかりません: {text_directory}")
    text = readme_path.read_text(encoding="utf-8-sig")
    instances = parse_readme(text)
    candidates = _input_candidates(text_directory)
    for name, entry in instances.items():
        paths = candidates.get(name, [])
        # An already-extracted text is directly usable, unlike its zip archive.
        text_paths = [path for path in paths if path.suffix.lower() == ".txt"]
        preferred = text_paths or paths
        if len(preferred) > 1:
            raise ValueError(f"対応するローカルファイルが複数あり、一意に選べません: {name} / {preferred}")
        path = preferred[0] if preferred else None
        entry["path"] = _relative(path) if path is not None else None
        entry["sha256"] = file_hash(path) if path is not None else None
        if path is None:
            supported, reason = False, "対応するローカルのテキストファイルまたは圧縮ファイルが見つかりません。"
        else:
            supported, reason = _check_standard(path, entry["jobs"], entry["machines"])
        entry["supported_standard_jssp"], entry["support_reason"] = supported, reason
    categories = []
    lines = text.splitlines()
    for category in CATEGORY_IDS:
        item = {"id": category, "label": category, "description": DESCRIPTIONS[category]}
        pattern = re.compile(r"<strong\b[^>]*>" + category + r"</strong>\s*:", re.IGNORECASE)
        definition_line = next((index for index, line in enumerate(lines, 1) if pattern.search(line)), None)
        if definition_line is not None:
            item["source_line"] = definition_line
        categories.append(item)
    return validate_catalog({
        "schema_version": 1,
        "source": {"path": _relative(readme_path), "sha256": file_hash(readme_path)},
        "categories": categories,
        "instances": instances,
    })


def _valid_hash(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _valid_relative(value: Any) -> bool:
    return (isinstance(value, str) and bool(value) and not Path(value).is_absolute()
            and ":" not in value and ".." not in value.replace("\\", "/").split("/"))


def validate_catalog(catalog: Any) -> dict[str, Any]:
    """Validate a snapshot without reopening its archived source or data paths."""
    if (not isinstance(catalog, dict) or type(catalog.get("schema_version")) is not int
            or catalog["schema_version"] != 1):
        raise ValueError("ベンチマークカタログの形式またはバージョンに対応していません")
    source = catalog.get("source")
    if (not isinstance(source, dict) or not _valid_relative(source.get("path"))
            or not _valid_hash(source.get("sha256"))):
        raise ValueError("カタログの出典にはREADMEの相対パスとSHA-256が必要です")
    categories = catalog.get("categories")
    if not isinstance(categories, list) or len(categories) != len(CATEGORY_IDS):
        raise ValueError("カタログには6種類すべての難易度を定義してください")
    ids = []
    for category in categories:
        if not isinstance(category, dict) or any(not isinstance(category.get(field), str)
                                                or not category[field] for field in ("id", "label", "description")):
            raise ValueError("カタログの難易度定義が不正です")
        ids.append(category["id"])
    if len(set(ids)) != len(CATEGORY_IDS) or set(ids) != set(CATEGORY_IDS):
        raise ValueError("カタログの難易度IDはtoy/easy/medium/hard/closed/openを重複なく指定してください")
    instances = catalog.get("instances")
    if not isinstance(instances, dict) or not instances:
        raise ValueError("カタログに問題情報がありません")
    for name, entry in instances.items():
        if not isinstance(name, str) or not name or not isinstance(entry, dict):
            raise ValueError("カタログの問題情報が不正です")
        if entry.get("difficulty") not in CATEGORY_IDS:
            raise ValueError(f"難易度が不正です: {name}")
        if not is_int(entry.get("jobs"), 1) or not is_int(entry.get("machines"), 1):
            raise ValueError(f"ジョブ数または機械数が不正です: {name}")
        if type(entry.get("supported_standard_jssp")) is not bool:
            raise ValueError(f"標準入力への対応フラグがないか、真偽値ではありません: {name}")
        path, checksum = entry.get("path"), entry.get("sha256")
        if (path is not None and not _valid_relative(path)) or (checksum is not None and not _valid_hash(checksum)):
            raise ValueError(f"入力ファイルのパスまたはSHA-256が不正です: {name}")
        if entry["supported_standard_jssp"] and (path is None or checksum is None):
            raise ValueError(f"対応済みの問題には検証した入力ファイルのパスとSHA-256が必要です: {name}")
        if not isinstance(entry.get("evidence"), str):
            raise ValueError(f"難易度分類の根拠が記録されていません: {name}")
        for field in ("lower_bound", "upper_bound"):
            if field not in entry or (entry[field] is not None and not is_int(entry[field])):
                raise ValueError(f"{field}の値が不正です: {name}")
        if (entry["lower_bound"] is not None and entry["upper_bound"] is not None
                and entry["lower_bound"] > entry["upper_bound"]):
            raise ValueError(f"下界が上界を超えています: {name}")
    return catalog


def load_catalog(path: Path) -> dict[str, Any]:
    return validate_catalog(read_json(resolve_path(path)))


def write_presets(catalog: dict[str, Any], catalog_path: Path,
                  experiment_paths: list[Path], output_directory: Path) -> dict[str, Any]:
    """Partition each existing experiment, preserving every other setting."""
    validate_catalog(catalog)
    output_directory = resolve_path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    catalog_path = resolve_path(catalog_path)
    protected_experiments = {resolve_path(path) for path in experiment_paths}
    groups: dict[str, list[str]] = {
        category: [name for name, entry in catalog["instances"].items() if entry["difficulty"] == category]
        for category in CATEGORY_IDS
    }
    available = [{"id": category, "label": category, "count": len(groups[category]),
                  "supported_standard_count": sum(catalog["instances"][name]["supported_standard_jssp"]
                                                  for name in groups[category])}
                 for category in CATEGORY_IDS]
    union: dict[str, list[str]] = {category: [] for category in CATEGORY_IDS}
    output_experiments = []
    for source_path in experiment_paths:
        source_path = resolve_path(source_path)
        original = read_json(source_path)
        inputs = original.get("instances") if isinstance(original, dict) else None
        if not isinstance(inputs, list) or not inputs or any(not isinstance(item, str) for item in inputs):
            raise ValueError(f"実験設定には空でない問題一覧が必要です: {source_path}")
        by_category: dict[str, list[str]] = {category: [] for category in CATEGORY_IDS}
        seen: set[str] = set()
        for path_text in inputs:
            path = resolve_path(path_text)
            name = path.stem
            if name in seen:
                raise ValueError(f"実験設定の問題名が重複しています: {name}")
            seen.add(name)
            entry = catalog["instances"].get(name)
            if entry is None:
                raise ValueError(f"実験対象の問題がカタログにありません: {name}")
            if not entry["supported_standard_jssp"]:
                raise ValueError(f"実験対象の問題は現在対応している標準JSSPのテキスト形式ではありません: {name}")
            if file_hash(path) != entry["sha256"]:
                raise ValueError(f"実験対象の入力ファイルのSHA-256がカタログと一致しません: {name}")
            category = entry["difficulty"]
            by_category[category].append(path_text)
            if name not in union[category]:
                union[category].append(name)
        presets = []
        for category in CATEGORY_IDS:
            if not by_category[category]:
                continue
            destination = output_directory / f"{source_path.stem}_{category}.json"
            if destination.resolve() in protected_experiments:
                raise ValueError("分類別設定で元の実験設定を上書きすることはできません")
            preset = deepcopy(original)
            preset["instances"] = by_category[category]
            preset["difficulty_catalog"] = _relative(catalog_path)
            preset["difficulty_filter"] = category
            write_json(destination, preset, overwrite=True)
            presets.append({"difficulty": category, "instance_count": len(by_category[category]),
                            "instances": [Path(value.replace("\\", "/")).stem for value in by_category[category]],
                            "path": _relative(destination)})
        output_experiments.append({"source_experiment": _relative(source_path),
                                   "source_sha256": file_hash(source_path),
                                   "instance_count": len(inputs), "presets": presets})
    selection = {
        "schema_version": 1,
        "catalog": {"path": _relative(catalog_path), "sha256": file_hash(catalog_path),
                    "source": deepcopy(catalog["source"])},
        "current_categories": [{"id": category, "label": category, "count": len(union[category]),
                                "instances": union[category]}
                               for category in CATEGORY_IDS if union[category]],
        "missing_categories": [{**row, "available_instances": groups[row["id"]]}
                               for row in available if not union[row["id"]]],
        "available_categories": available,
        "experiments": output_experiments,
    }
    write_json(output_directory / "selection.json", selection, overwrite=True)
    return selection


def main() -> int:
    parser = JapaneseArgumentParser(description="JSPLibのREADMEから難易度カタログを作成し、既存の実験設定を難易度別に分割します。")
    parser.add_argument("--readme", type=Path, default=DEFAULT_README, help="分類の出典となるローカルREADME")
    parser.add_argument("--instances-dir", type=Path, default=DEFAULT_TEXT_DIRECTORY, help="問題ファイルのディレクトリ")
    parser.add_argument("--output", type=Path, default=DEFAULT_CATALOG, help="カタログJSONの保存先")
    parser.add_argument("--presets-dir", type=Path, default=DEFAULT_PRESETS, help="難易度別の実験設定の保存先")
    parser.add_argument("--experiments", nargs="+", type=Path, default=DEFAULT_EXPERIMENTS, help="分割する元の実験設定（複数指定可）")
    arguments = parser.parse_args()
    try:
        catalog = generate_catalog(arguments.readme, arguments.instances_dir)
        output = resolve_path(arguments.output)
        protected_sources = {resolve_path(arguments.readme),
                             *(resolve_path(path) for path in arguments.experiments)}
        if output in protected_sources or output.is_relative_to(resolve_path(arguments.instances_dir)):
            raise ValueError("カタログの出力先にベンチマーク原本や元の実験設定は指定できません")
        output.parent.mkdir(parents=True, exist_ok=True)
        write_json(output, catalog, overwrite=True)
        selection = write_presets(catalog, output, arguments.experiments, arguments.presets_dir)
        supported = sum(entry["supported_standard_jssp"] for entry in catalog["instances"].values())
        print(f"カタログ: 分類済み {len(catalog['instances'])} 問題、直接入力できるテキスト形式 {supported} 問題")
        for row in selection["current_categories"]:
            print(f"現在の対象 {row['id']}: {row['count']} 問題")
        print(f"カタログを {output} に、難易度別設定を {resolve_path(arguments.presets_dir)} に保存しました")
        return 0
    except (OSError, UnicodeError, ValueError) as error:
        print(f"カタログの作成に失敗しました: {format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
