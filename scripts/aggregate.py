"""Aggregate run_*.json records without mixing makespans across instances."""

from __future__ import annotations

import statistics
import sys
from pathlib import Path
from typing import Any

from common import (ROOT, is_finite_number, json_hash, read_json, resolve_path,
                    success_errors, utc_now, write_json)
from cli_ja import JapaneseArgumentParser, format_error
from research_records import reserve_dated_directory


def load_references(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    references = read_json(path)
    if isinstance(references, list):
        # JSPLib's original bks.json stores a list of lower/upper bounds.
        converted: dict[str, Any] = {}
        for item in references:
            if not isinstance(item, dict) or not isinstance(item.get("instance"), str):
                raise ValueError("JSPLibの既知最良値ファイルに不正な項目があります")
            name = item["instance"]
            if name in converted:
                raise ValueError(f"参照値の問題名が重複しています: {name}")
            upper, lower = item.get("upper_bound"), item.get("lower_bound")
            if upper is None:
                continue
            converted[name] = {
                "value": upper,
                "kind": "optimal" if lower == upper else "best_known",
                "source": str(path),
                "lower_bound": lower,
                "upper_bound": upper,
                "dataset_status": item.get("status"),
            }
        references = converted
    if not isinstance(references, dict):
        raise ValueError("参照値は問題名をキーとするJSONオブジェクト、またはJSPLibのbks.json形式の配列で指定してください")
    for name, reference in references.items():
        if not isinstance(reference, dict):
            raise ValueError(f"参照値の形式が不正です: {name}")
        value = reference.get("value")
        if not is_finite_number(value, 1):
            raise ValueError(f"参照値は1以上の有限の数で指定してください: {name}")
        if not isinstance(reference.get("kind"), str) or not reference["kind"]:
            raise ValueError(f"参照値の種別が指定されていません: {name}")
        if not isinstance(reference.get("source"), str) or not reference["source"]:
            raise ValueError(f"参照値の出典が指定されていません: {name}")
    return references


def statistics_for(values: list[int] | list[float]) -> dict[str, Any]:
    if not values:
        return {"best": None, "mean": None, "median": None, "sample_std": None}
    return {
        "best": min(values),
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "sample_std": statistics.stdev(values) if len(values) >= 2 else None,
    }


def timing_totals(values: list[float]) -> dict[str, Any]:
    return {"measured_runs": len(values), "sum_seconds": sum(values) if values else None,
            "mean_seconds": statistics.mean(values) if values else None}


def aggregate_results(input_dir: Path,
                      references: dict[str, Any] | None = None) -> dict[str, Any]:
    references = references or {}
    if not input_dir.is_dir():
        raise ValueError(f"入力ディレクトリが存在しません: {input_dir}")
    paths = sorted(input_dir.glob("run_*.json"))
    if not paths:
        raise ValueError(f"run_*.json形式の結果ファイルが見つかりません: {input_dir}")
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    total_successes = 0
    search_seconds: list[float] = []
    process_seconds: list[float] = []
    for path in paths:
        payload: Any = None
        try:
            payload = read_json(path)
            errors = success_errors(payload)
        except (OSError, ValueError) as error:
            errors = [f"結果JSONを読み込めません: {format_error(error)}"]
        record = payload if isinstance(payload, dict) else {}
        metadata = record.get("run_metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        instance = record.get("instance")
        instance = instance if isinstance(instance, dict) else {}
        name = metadata.get("instance_name", instance.get("name", "<unknown>"))
        name = name if isinstance(name, str) else "<unknown>"
        method = metadata.get("requested_method", record.get("method", "<unknown>"))
        method = method if isinstance(method, str) else "<unknown>"
        config_hash = metadata.get("config_sha256")
        if not isinstance(config_hash, str):
            config = record.get("config")
            config_hash = json_hash(config) if isinstance(config, dict) else "<unknown>"
        key = (name, method, config_hash)
        if key not in groups:
            groups[key] = {
                "instance": name, "method": method, "config_sha256": config_hash,
                "variant": metadata.get("variant") or (Path(metadata["config_path"]).stem
                           if isinstance(metadata.get("config_path"), str) else method),
                "total_runs": 0, "successful_runs": 0, "failed_runs": 0,
                "_makespans": [], "_elapsed": [],
            }
        group = groups[key]
        group["total_runs"] += 1
        execution = record.get("execution")
        process_elapsed = execution.get("solver_process_elapsed_seconds") if isinstance(execution, dict) else None
        if is_finite_number(process_elapsed):
            process_seconds.append(process_elapsed)
        if not errors:
            total_successes += 1
            group["successful_runs"] += 1
            group["_makespans"].append(record["result"]["makespan"])
            group["_elapsed"].append(record["budget"]["elapsed_seconds"])
            search_seconds.append(record["budget"]["elapsed_seconds"])
        else:
            group["failed_runs"] += 1
            failure = {"file": path.name, "run_id": record.get("run_id", path.stem),
                       "instance": name, "method": method, "errors": errors}
            if "error" in record:
                failure["solver_or_runner_error"] = record["error"]
            failures.append(failure)
    rendered_groups = []
    for key in sorted(groups):
        group = groups[key]
        makespans = group.pop("_makespans")
        elapsed = group.pop("_elapsed")
        group["makespan"] = statistics_for(makespans)
        group["elapsed_seconds"] = statistics_for(elapsed)
        reference = references.get(group["instance"])
        group["reference"] = reference
        group["relative_gap_percent"] = (
            statistics_for([100.0 * (value / reference["value"] - 1.0)
                            for value in makespans])
            if reference is not None else None
        )
        rendered_groups.append(group)
    return {
        "schema_version": 1,
        "generated_at": utc_now(),
        "input_directory": str(input_dir),
        "total_runs": len(paths),
        "successful_runs": total_successes,
        "failed_runs": len(paths) - total_successes,
        "timing": {
            "solver_search_successful": timing_totals(search_seconds),
            "solver_process_measured": timing_totals(process_seconds),
        },
        "groups": rendered_groups,
        "failures": failures,
    }


def main() -> int:
    parser = JapaneseArgumentParser(description="実験結果を問題・手法ごとに集計します。異なる問題のmakespanは混合しません。")
    parser.add_argument("--input-dir", required=True, help="run_*.jsonを保存した入力ディレクトリ")
    parser.add_argument("--output", help="新規の集計結果JSONの保存先。省略時はresults/research_recordsの日付別フォルダに保存します")
    parser.add_argument("--references", help="既知最適値・既知最良値のJSONファイル")
    arguments = parser.parse_args()
    try:
        input_dir = resolve_path(arguments.input_dir)
        output = resolve_path(arguments.output) if arguments.output else None
        if output and output.name.startswith("run_") and output.suffix.lower() == ".json":
            raise ValueError("集計結果の出力名に、試行結果用のrun_*.json形式は使用できません")
        references = load_references(resolve_path(arguments.references) if arguments.references else None)
        summary = aggregate_results(input_dir, references)
        if output is None:
            output = reserve_dated_directory(ROOT / "results/research_records", input_dir.name + "-summary") / "summary.json"
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
        write_json(output, summary)
        print(f"成功した試行: {summary['successful_runs']} / {summary['total_runs']}。集計結果を保存しました: {output}")
        return 0
    except (OSError, ValueError) as error:
        print(f"集計に失敗しました: {format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
