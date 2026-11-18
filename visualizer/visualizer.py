"""Render archived JSSP results into visualizer/output (no solver rerun required)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any
import webbrowser


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUTPUT_ROOT = HERE / "output"
sys.path.insert(0, str(ROOT / "scripts"))

from common import file_hash, read_json, resolve_path, utc_now  # noqa: E402
from cli_ja import JapaneseArgumentParser, format_error
from benchmark_catalog import load_catalog
if __package__:
    from .benchmark import benchmark_comparison
    from .data import load_experiment, load_single
    from .difficulty import prepare_difficulty, filter_experiment, difficulty_summary
    from .report import render_html
else:
    from benchmark import benchmark_comparison
    from data import load_experiment, load_single
    from difficulty import prepare_difficulty, filter_experiment, difficulty_summary
    from report import render_html


def _completed_archive(path: Path) -> bool:
    """Prefer new measurements only after every planned run was aggregated."""
    try:
        manifest = read_json(path / "manifest.json")
        summary = read_json(path / "summary.json")
    except (OSError, ValueError):
        return False
    if not isinstance(manifest, dict) or not isinstance(summary, dict):
        return False
    planned = manifest.get("run_count")
    if type(planned) is not int or planned <= 0:
        return False
    counts = [summary.get(field) for field in ("total_runs", "successful_runs", "failed_runs")]
    return (all(type(value) is int for value in counts) and counts == [planned, planned, 0]
            and len(list(path.glob("run_*.json"))) == planned)


def default_inputs() -> list[Path]:
    balanced = [ROOT / "results" / name for name in
                ("difficulty_balanced_evaluations", "difficulty_balanced_time")]
    if all(_completed_archive(path) for path in balanced):
        return balanced
    candidates = [ROOT / "results" / name for name in ("comparison_evaluations", "comparison_time")]
    available = [path for path in candidates if (path / "manifest.json").is_file()]
    if available:
        return available
    for path in (ROOT / "results" / "initial_verification", ROOT / "build" / "ft06_result.json"):
        if path.is_file() or (path / "manifest.json").is_file():
            return [path]
    raise ValueError("既定の結果ファイルが見つかりません。--inputで実験結果のディレクトリまたは結果JSONを指定してください。")


def checked_output(value: str | Path, inputs: list[Path]) -> Path:
    """Keep generated files in the user-requested visualizer/output subtree."""
    output = resolve_path(value)
    allowed = OUTPUT_ROOT.resolve()
    if allowed != OUTPUT_ROOT.absolute():
        raise ValueError("visualizer/outputに別のディレクトリへのリンクは使用できません")
    if not output.is_relative_to(allowed):
        raise ValueError(f"出力先はvisualizer/outputまたはその配下を指定してください：{output}")
    for source in inputs:
        source = source.resolve()
        if source == output or source.is_relative_to(output) or (source.is_dir() and output.is_relative_to(source)):
            raise ValueError("入力結果と可視化の出力先は別のディレクトリにしてください")
    if output.exists() and not output.is_dir():
        raise ValueError(f"出力先のパスがディレクトリではありません：{output}")
    return output


def _public_experiment(experiment: dict[str, Any], details: list[str]) -> dict[str, Any]:
    return {key: experiment[key] for key in ("id", "label", "source_directory", "analysis", "warnings")} | {
        "detail_instances": details,
        "included_run_count": len(experiment["runs"]),
        "benchmark": benchmark_comparison(experiment),
        "difficulty": difficulty_summary(experiment, experiment["_difficulty_info"]),
    }


def reference_conflicts(experiments: list[dict[str, Any]]) -> dict[str, Any]:
    versions: dict[str, dict[tuple, list[str]]] = {}
    for experiment in experiments:
        for name, reference in experiment["references"].items():
            key = (reference.get("value"), reference.get("kind"))
            versions.setdefault(name, {}).setdefault(key, []).append(experiment["id"])
    conflicts = {name: [{"value": key[0], "kind": key[1], "experiments": labels}
                        for key, labels in entries.items()]
                 for name, entries in versions.items() if len(entries) > 1}
    for experiment in experiments:
        affected = sorted(set(experiment["references"]) & set(conflicts))
        if affected:
            experiment["warnings"].append(
                "実験間で参照値が異なります。Gapを直接比較しないでください: " + ", ".join(affected))
    return conflicts


def generate(inputs: list[Path], output: Path, *, instances: list[str] | None = None,
             seed: int | None = None, difficulty_catalog: Path | None = None) -> dict[str, Any]:
    inputs = [resolve_path(path) for path in inputs]
    if not inputs:
        raise ValueError("入力を1件以上指定してください")
    if len(set(inputs)) != len(inputs):
        raise ValueError("同じ入力が複数回指定されています")
    catalog_path = resolve_path(difficulty_catalog or "configs/benchmarks/catalog.json")
    output = checked_output(output, [*inputs, catalog_path])
    catalog = load_catalog(catalog_path)
    experiments = []
    for path in inputs:
        print(f"読込中: {path.name}", flush=True)
        if path.is_dir():
            experiments.append(load_experiment(path))
        elif path.is_file():
            experiments.append(load_single(path))
        else:
            raise ValueError(f"入力ファイルまたはディレクトリが存在しません：{path}")
    for experiment in experiments:
        experiment["_difficulty_info"] = prepare_difficulty(experiment, catalog)
    known_instances = {run["record"]["instance"]["name"] for exp in experiments for run in exp["runs"]}
    if instances and set(instances) - known_instances:
        raise ValueError("指定した問題の有効な結果がありません：" + ", ".join(sorted(set(instances) - known_instances)))
    if not known_instances:
        # A failed experiment still deserves an inspectable exclusion report.
        print("3手法が揃った有効な比較組がないため、結果の検証レポートのみ作成します。", flush=True)
    if seed is not None and (isinstance(seed, bool) or seed < 0 or seed > 0xFFFFFFFF):
        raise ValueError("--seedには0以上4294967295以下の整数を指定してください")
    if seed is not None and not any(run["record"]["seed"] == seed
                                    for exp in experiments for run in exp["runs"]
                                    if not instances or run["record"]["instance"]["name"] in instances):
        raise ValueError(f"指定したseedの有効な詳細結果がありません：{seed}")
    if __package__:
        from .plots import render_benchmark, render_difficulty_comparison, render_instance, render_overview
    else:
        from plots import render_benchmark, render_difficulty_comparison, render_instance, render_overview
    import matplotlib
    import numpy

    report: dict[str, Any] = {
        "schema_version": 1, "generated_at": utc_now(),
        "generator": {"python": sys.version.split()[0], "matplotlib": matplotlib.__version__,
                      "numpy": numpy.__version__,
                      "source_sha256": {path.name: file_hash(path) for path in sorted(HERE.iterdir())
                                        if path.is_file() and path.suffix in (".py", ".css", ".js")}},
        "selection": {"detail_instances": instances, "representative_seed": seed,
                      "overview_and_convergence": "概要・収束曲線には対応が揃ったすべての有効なseedを使用します（--seedの絞り込み対象外）"},
        "inputs": [{"path": str(path),
                    "snapshot_sha256": file_hash(path / "manifest.json" if path.is_dir() else path)} for path in inputs],
        "experiments": [], "assets": [], "reference_conflicts": reference_conflicts(experiments),
        "difficulty_catalog_file": {"path": str(catalog_path), "sha256": file_hash(catalog_path)},
    }
    output.mkdir(parents=True, exist_ok=True)
    # Complete rendering before replacing an existing report. Never delete user files.
    with tempfile.TemporaryDirectory(prefix=".render-", dir=output) as temporary:
        staging = Path(temporary).resolve()
        if not staging.is_relative_to(output) or staging == output:
            raise ValueError("一時出力先が指定した出力ディレクトリの配下にありません")
        for experiment in experiments:
            available = sorted({run["record"]["instance"]["name"] for run in experiment["runs"]})
            selected = [name for name in available if not instances or name in instances]
            print(f"描画中: {experiment['label']}（詳細図の対象: {len(selected)}問題）", flush=True)
            public_experiment = _public_experiment(experiment, selected)
            report["assets"].extend(render_difficulty_comparison(experiment, staging, public_experiment["difficulty"]))
            overview = render_overview(experiment, staging)
            for asset in overview:
                asset["difficulty"] = "all"
            report["assets"].extend(overview)
            info = experiment["_difficulty_info"]
            for category in info["categories"]:
                group = filter_experiment(experiment, category["id"], info)
                if not group["runs"] or not group["analysis"]:
                    continue
                group["id"] = experiment["id"] + "--" + category["id"]
                group["label"] = experiment["label"] + " / " + category["id"]
                assets = render_overview(group, staging)
                for asset in assets:
                    asset["experiment"] = experiment["id"]
                    asset["difficulty"] = category["id"]
                report["assets"].extend(assets)
            for name in selected:
                print(f"  {name}", flush=True)
                report["assets"].extend(render_benchmark(experiment, name, staging))
                report["assets"].extend(render_instance(experiment, name, staging, seed=seed))
            report["experiments"].append(public_experiment)
        (staging / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        (staging / "index.html").write_text(render_html(report), encoding="utf-8")
        sources = sorted(path for path in staging.rglob("*") if path.is_file())
        # Check every destination before any file is replaced, including linked artifacts.
        destinations = []
        for source in sources:
            target = output / source.relative_to(staging)
            if not target.resolve().is_relative_to(output):
                raise ValueError(f"出力先が指定したディレクトリの外部を参照しています：{target}")
            if target.is_symlink() or (target.exists() and (not target.is_file() or target.stat().st_nlink > 1)):
                raise ValueError(f"リンクまたは通常ファイル以外の出力先は上書きできません：{target}")
            destinations.append((source, target))
        # Publish HTML last so it only references completed assets.
        destinations.sort(key=lambda pair: pair[1].name == "index.html")
        for source, target in destinations:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
    print(f"{len(report['assets'])}点の図を保存しました（PNG + SVG）。", flush=True)
    print(f"レポート: {output / 'index.html'}", flush=True)
    for experiment in report["experiments"]:
        if experiment["analysis"]:
            quality = experiment["analysis"]["quality"]
            print(f"  {experiment['label']}: 比較可能な組 {quality['complete_triplets']}/{quality['expected_triplets']}", flush=True)
        for warning in experiment["warnings"]:
            print(f"  警告: {warning}", file=sys.stderr)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = JapaneseArgumentParser(description="保存済みのJSSP実験結果を可視化し、visualizer/outputに出力します。")
    parser.add_argument("--input", "--input-dir", nargs="+", metavar="PATH",
                        help="manifest.jsonを含む実験結果ディレクトリ、または個別のソルバー結果JSON")
    parser.add_argument("--output-dir", default="visualizer/output",
                        help="visualizer/output配下の保存先（既定値: visualizer/output、プロジェクトルートからの相対パス）")
    parser.add_argument("--instance", nargs="+", metavar="NAME",
                        help="詳細図を指定した問題に絞ります。概要にはすべての問題を含めます")
    parser.add_argument("--seed", type=int,
                        help="エントロピー・ガント図のseedを指定します。概要・収束曲線にはすべての対応するseedを使います")
    parser.add_argument("--difficulty-catalog", default="configs/benchmarks/catalog.json",
                        help="難易度情報が保存されていない過去の結果に付与する分類カタログ")
    parser.add_argument("--open", action="store_true", help="描画完了後に既定のブラウザでindex.htmlを開きます")
    arguments = parser.parse_args(argv)
    try:
        inputs = [resolve_path(value) for value in arguments.input] if arguments.input else default_inputs()
        output = checked_output(arguments.output_dir, inputs)
        generate(inputs, output, instances=arguments.instance, seed=arguments.seed,
                 difficulty_catalog=resolve_path(arguments.difficulty_catalog))
        if arguments.open:
            webbrowser.open((output / "index.html").as_uri())
        return 0
    except ImportError as error:
        print(f"可視化に必要なライブラリを読み込めません：{format_error(error)}\nインストールコマンド: python -m pip install -r visualizer/requirements.txt", file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(f"可視化に失敗しました：{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
