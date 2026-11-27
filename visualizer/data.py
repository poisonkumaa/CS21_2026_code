"""Archived experiment loading and conservative, stepwise history preparation.

Only complete triplets accepted by compare_results enter comparison plots.
Histories never borrow observations from the future or extrapolate to a
configured budget beyond the trial's actual stopping point.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
import hashlib
import os
from pathlib import Path
import re
import statistics
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from common import is_finite_number, is_int, read_json, success_errors  # noqa: E402
from compare_results import METHODS, analyze_directory  # noqa: E402
from cli_ja import format_error  # noqa: E402


def _path(value: Path) -> Path:
    path = Path(value).expanduser()
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def _identifier(path: Path) -> str:
    name = path.name if path.is_dir() else path.stem
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "experiment"
    digest = hashlib.sha256(os.path.normcase(str(path)).encode("utf-8")).hexdigest()[:10]
    return f"{slug}-{digest}"


def _key(record: Any) -> tuple[str, int, str] | None:
    if not isinstance(record, dict):
        return None
    metadata = record.get("run_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    instance = record.get("instance")
    instance = instance if isinstance(instance, dict) else {}
    name = metadata.get("instance_name", instance.get("name"))
    seed = metadata.get("requested_seed", record.get("seed"))
    method = metadata.get("requested_method", record.get("method"))
    if (not isinstance(name, str) or not name or not is_int(seed)
            or seed > 0xFFFFFFFF or not isinstance(method, str)):
        return None
    return name, seed, method


def _record_errors(record: Any, key: tuple[str, int, str] | None) -> list[str]:
    errors = success_errors(record, expected_seed=key[1] if key else None,
                            expected_method=key[2] if key else None)
    if not isinstance(record, dict):
        return errors
    if key and isinstance(record.get("instance"), dict):
        if record["instance"].get("name") != key[0]:
            errors.append("問題名が実行記録のメタデータと一致しません")
    if key and isinstance(record.get("config"), dict):
        if record["config"].get("method") != key[2]:
            errors.append("設定の手法名が記録された手法名と一致しません")
    budget = record.get("budget")
    if isinstance(budget, dict) and all(is_int(budget.get(field)) for field in
                                       ("evaluations", "ga_evaluations", "sa_evaluations")):
        if budget["evaluations"] != budget["ga_evaluations"] + budget["sa_evaluations"]:
            errors.append("GAとSAの評価回数の合計が全体の評価回数と一致しません")
    execution = record.get("execution")
    if isinstance(execution, dict) and "returncode" in execution and execution["returncode"] != 0:
        errors.append("ソルバーのプロセスが正常終了していません")
    return errors


def _history_warnings(runs: list[dict[str, Any]]) -> list[str]:
    counts: dict[str, int] = defaultdict(int)
    for wrapper in runs:
        for warning in history_warnings(wrapper["record"]):
            counts[warning] += 1
    return [f"対象の{count}試行: {warning}" for warning, count in counts.items()]


def load_experiment(path: Path) -> dict[str, Any]:
    """Load complete, successful, unique triplets from one archived experiment.

    References and configurations come only from the archived artifacts. Input
    benchmark paths or a current external BKS file are never reopened.
    """
    directory = _path(path)
    if not directory.is_dir():
        raise ValueError(f"実験結果のディレクトリが存在しません: {directory}")
    try:
        analysis = analyze_directory(directory)
    except (OSError, ValueError) as error:
        raise ValueError(f"実験結果を読み込めません: {directory}。{format_error(error)}") from error
    allowed = {
        (row["instance"], seed, method)
        for row in analysis["instances"] for seed in row["paired_seeds"] for method in METHODS
    }
    candidates: dict[tuple[str, int, str], list[dict[str, Any]]] = defaultdict(list)
    for result_path in sorted(directory.glob("run_*.json")):
        try:
            record = read_json(result_path)
        except (OSError, ValueError):
            # analyze_directory already retains these files in quality reports.
            continue
        key = _key(record)
        if key in allowed:
            candidates[key].append({"path": str(result_path), "record": record})
    runs = []
    for key in sorted(allowed):
        entries = candidates.get(key, [])
        if len(entries) != 1 or _record_errors(entries[0]["record"], key):
            raise ValueError("読み込み中に実験記録が変更されました。記録の更新が完了してから再実行してください: "
                             f"{directory} ({key})")
        runs.append(entries[0])
    warnings = list(analysis["warnings"])
    quality = analysis["quality"]
    if quality["excluded_triplets"]:
        warnings.append(f"予定していた対応組のうち{len(quality['excluded_triplets'])}組を除外しました。"
                        "失敗・欠損・重複・不整合のある試行は描画しません。")
    if quality["unexpected_runs"] or quality["unidentified_files"]:
        warnings.append("予定外の結果ファイルや試行を特定できない結果ファイルは描画から除外します。")
    if not runs:
        warnings.append("比較図に使える、3手法が揃った有効な対応組がありません。")
    warnings.extend(_history_warnings(runs))
    return {
        "id": _identifier(directory), "label": directory.name,
        "source_directory": str(directory), "analysis": analysis,
        "references": {row["instance"]: row["reference"] for row in analysis["instances"]
                       if row["reference"] is not None},
        "runs": runs, "warnings": warnings,
    }


def load_single(path: Path) -> dict[str, Any]:
    """Load one valid raw solver or runner JSON without attaching a BKS value."""
    result_path = _path(path)
    try:
        record = read_json(result_path)
    except (OSError, ValueError) as error:
        raise ValueError(f"結果ファイルを読み込めません: {result_path}。{format_error(error)}") from error
    errors = _record_errors(record, _key(record))
    if errors:
        raise ValueError(f"結果ファイルの内容が不正です: {result_path}。" + "、".join(errors))
    runs = [{"path": str(result_path), "record": record}]
    return {
        "id": _identifier(result_path), "label": result_path.stem,
        "source_directory": str(result_path.parent), "analysis": None,
        "references": {}, "runs": runs, "warnings": _history_warnings(runs),
    }


def instance_runs(experiment: dict[str, Any], instance: str) -> list[dict[str, Any]]:
    return [wrapper for wrapper in experiment["runs"]
            if wrapper["record"]["instance"]["name"] == instance]


def detail_methods(experiment: dict[str, Any]) -> tuple[str, ...]:
    """Include standalone methods when plotting a single solver record."""
    runs = experiment.get("runs", [])
    if experiment.get("analysis") is None and len(runs) == 1:
        method = runs[0]["record"].get("method")
        if method in ("sa", "ga_stagnation_sa"):
            return (method,)
    return METHODS


def select_representative(runs: list[dict[str, Any]], method: str,
                          seed: int | None = None) -> dict[str, Any] | None:
    """Choose the best makespan, then lowest seed/path, within the chosen method."""
    candidates = [wrapper for wrapper in runs if wrapper["record"]["method"] == method
                  and (seed is None or wrapper["record"]["seed"] == seed)]
    return min(candidates, key=lambda wrapper: (
        wrapper["record"]["result"]["makespan"], wrapper["record"]["seed"], wrapper["path"]
    )) if candidates else None


def _history_error(record: dict[str, Any], axis: str) -> str | None:
    history = record.get("history")
    budget = record.get("budget")
    result = record.get("result")
    if not isinstance(history, list) or not history:
        return "探索履歴が存在しないか、空です。"
    terminal = budget.get(axis) if isinstance(budget, dict) else None
    if not is_finite_number(terminal) or (axis == "evaluations" and not is_int(terminal)):
        return f"終了時の{axis}の値が不正です。"
    final = result.get("makespan") if isinstance(result, dict) else None
    if not is_int(final, 1):
        return "最終メイクスパンが不正です。"
    previous_x, previous_best = None, None
    for entry in history:
        if not isinstance(entry, dict):
            return "探索履歴にJSONオブジェクト以外の要素があります。"
        x, best = entry.get(axis), entry.get("best_makespan")
        if not is_finite_number(x) or (axis == "evaluations" and not is_int(x)):
            return f"探索履歴の{axis}に欠損値・負の値・有限でない値があります。"
        if previous_x is not None and x < previous_x:
            return f"探索履歴の{axis}が途中で減少しています。"
        if x > terminal:
            return f"探索履歴の{axis}が実際の終了時の値を超えています。"
        if not is_int(best, 1) or best > 0x7FFFFFFFFFFFFFFF:
            return "探索履歴の最良メイクスパンが不正です。"
        if previous_best is not None and best > previous_best:
            return "探索履歴の最良メイクスパンが途中で悪化しています。"
        previous_x, previous_best = x, best
    if previous_best is not None and final > previous_best:
        return "最終メイクスパンが履歴内の最良値より悪くなっています。"
    return None


def history_warnings(record: dict[str, Any]) -> list[str]:
    """Describe history issues without removing a valid final trial outcome."""
    warnings = []
    for axis in ("evaluations", "elapsed_seconds"):
        error = _history_error(record, axis)
        if error:
            warnings.append(f"{axis}の曲線を表示できません: {error}")
    history = record.get("history")
    if isinstance(history, list) and history and record.get("method") != "sa":
        if any(isinstance(entry, dict) and entry.get("generation_complete") is False
               for entry in history):
            warnings.append("未完了世代のエントロピーは前の個体群の値である可能性があるため、省略します。")
        if any(not isinstance(entry, dict) or any(
                not is_finite_number(entry.get(field)) or entry[field] > 1
                for field in ("entropy_before_sa", "entropy_after_sa")) for entry in history):
            warnings.append("欠損または不正なエントロピーは0に置き換えず、欠損として表示します。")
    return warnings


def _series(record: dict[str, Any], axis: str, value: str) -> list[tuple[float, float | None]]:
    if axis not in ("evaluations", "elapsed_seconds"):
        raise ValueError("axisには'evaluations'または'elapsed_seconds'を指定してください")
    if value not in ("best_makespan", "entropy_after_sa", "entropy_before_sa"):
        raise ValueError("対応していない履歴項目です: " + str(value))
    if _history_error(record, axis) is not None:
        return []
    history, budget = record["history"], record["budget"]
    terminal = budget[axis]
    series: list[tuple[float, float | None]] = []
    for entry in history:
        x = entry[axis]
        y = entry.get(value)
        if value != "best_makespan" and (entry.get("generation_complete") is False
                                         or not is_finite_number(y) or y > 1):
            y = None
        if series and series[-1][0] == x:
            series[-1] = (x, y)
        else:
            series.append((x, y))
    if not series:
        return []
    if value == "best_makespan":
        result = record.get("result")
        final_value = result.get("makespan") if isinstance(result, dict) else None
        if is_int(final_value, 1):
            if series[-1][0] == terminal:
                series[-1] = (terminal, final_value)
            else:
                series.append((terminal, final_value))
    # Entropy is deliberately not carried to a synthetic terminal observation.
    return series


def trajectory(record: dict[str, Any], axis: str = "evaluations") -> list[tuple[float, float]]:
    """Observed incumbent makespan plus the actual final outcome, no budget padding."""
    return [(x, y) for x, y in _series(record, axis, "best_makespan") if y is not None]


def _quantile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def sampled_summary(runs: list[dict[str, Any]], axis: str,
                    value: str = "best_makespan", reference: Any = None,
                    points: int = 200,
                    support: tuple[float, float] | None = None) -> dict[str, list[Any]]:
    """Summarize right-continuous step histories on their common observed support.

    Every supplied run must have an observable history. At an entropy gap, n
    records the number observed, but quantiles stay null unless all runs have an
    observation; this prevents a silent change of cohort along the curve.
    An optional external support clips this interval before sampling, allowing
    different methods to share an identical grid without extending any run.
    """
    empty = {"x": [], "median": [], "q25": [], "q75": [], "n": []}
    if type(points) is not int or points < 2:
        raise ValueError("pointsには2以上の整数を指定してください")
    if support is not None:
        if (not isinstance(support, (tuple, list)) or len(support) != 2
                or any(not is_finite_number(bound, -float("inf")) for bound in support)
                or support[0] > support[1]):
            raise ValueError("supportには有限な下限・上限を、この順序で指定してください")
    reference_value = reference.get("value") if isinstance(reference, dict) else reference
    if reference is not None:
        if value != "best_makespan":
            raise ValueError("参照値はメイクスパンの履歴にのみ指定できます")
        if not is_finite_number(reference_value, 1):
            raise ValueError("referenceには1以上の有限なメイクスパンを指定してください")
    series_list = [_series(wrapper["record"], axis, value) for wrapper in runs]
    if not series_list or any(not series for series in series_list):
        return empty
    supports = []
    for series in series_list:
        observed = [x for x, y in series if y is not None]
        if not observed:
            return empty
        supports.append((observed[0], observed[-1]))
    start = max(bounds[0] for bounds in supports)
    end = min(bounds[1] for bounds in supports)
    if support is not None:
        start, end = max(start, support[0]), min(end, support[1])
    if start > end:
        return empty
    grid = ([start] if start == end else
            [start + (end - start) * index / (points - 1) for index in range(points)])
    grid[-1] = end
    coordinates = [[point[0] for point in series] for series in series_list]
    result: dict[str, list[Any]] = {key: [] for key in empty}
    result["x"] = grid
    for x in grid:
        values = []
        for series, xs in zip(series_list, coordinates):
            index = bisect_right(xs, x) - 1
            y = series[index][1] if index >= 0 else None
            if y is not None:
                values.append(100 * (y / reference_value - 1) if reference is not None else y)
        result["n"].append(len(values))
        if len(values) != len(series_list):
            for field in ("median", "q25", "q75"):
                result[field].append(None)
        else:
            result["median"].append(statistics.median(values))
            result["q25"].append(_quantile(values, 0.25))
            result["q75"].append(_quantile(values, 0.75))
    return result
