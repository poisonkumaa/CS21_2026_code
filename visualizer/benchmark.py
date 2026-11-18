"""Compare our paired final outcomes with the experiment's frozen reference.

This module never opens a benchmark/BKS file. A best-known upper bound is kept
distinct from a reference explicitly declared optimal in the archived manifest.
"""

from __future__ import annotations

from copy import deepcopy
import math
from typing import Any


def _finite(value: Any) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _count(value: Any) -> bool:
    return type(value) is int and value >= 0


def benchmark_comparison(experiment: dict[str, Any]) -> dict[str, Any] | None:
    """Prepare reference/mean/best/gap rows without changing the paired cohort.

    Equality and an outcome below the reference are separate counts. An outcome
    below a declared optimum is a consistency warning, not an optimum success.
    Raw outcomes and the full frozen reference remain available for inspection.
    """
    analysis = experiment.get("analysis")
    if analysis is None:
        return None
    if not isinstance(analysis, dict) or not isinstance(analysis.get("instances"), list):
        raise ValueError("実験の分析結果にはinstancesの配列が必要です")
    result: dict[str, Any] = {
        "source": "archived_manifest",
        "reference_file": deepcopy(analysis.get("references_file_metadata")),
        "optimal_instance_count": 0,
        "best_known_instance_count": 0,
        "other_reference_instance_count": 0,
        "unreferenced_instance_count": 0,
        "instances": [],
        "warnings": [],
    }
    for row in analysis["instances"]:
        if not isinstance(row, dict) or not isinstance(row.get("methods"), dict):
            raise ValueError("分析対象の各問題には手法別の統計値が必要です")
        name = row.get("instance")
        reference = deepcopy(row.get("reference"))
        reference = reference if isinstance(reference, dict) else None
        value = reference.get("value") if reference is not None else None
        valid_reference = _finite(value) and value >= 1
        kind = reference.get("kind") if reference is not None else None
        if not valid_reference:
            result["unreferenced_instance_count"] += 1
            if reference is not None:
                result["warnings"].append(
                    f"{name}: 保存された参照値が不正なため、相対差・差分・参照値への到達数を算出できません。"
                )
        elif kind == "optimal":
            result["optimal_instance_count"] += 1
        elif kind == "best_known":
            result["best_known_instance_count"] += 1
        else:
            result["other_reference_instance_count"] += 1
            result["warnings"].append(
                f"{name}: 保存された参照値の種別{kind!r}は'optimal'でも'best_known'でもないため、"
                "証明済み最適値・既知最良値のいずれにも分類しません。"
            )
        output_row = {
            "instance": name, "reference": reference,
            "seed_count": row.get("seed_count", 0), "methods": {},
        }
        for method, stats in row["methods"].items():
            if not isinstance(stats, dict):
                raise ValueError(f"統計値が不正です: {name}/{method}")
            mean = stats.get("mean_makespan")
            best = stats.get("min_makespan")
            mean = mean if _finite(mean) else None
            best = best if _finite(best) else None
            seed_count = stats.get("seed_count", output_row["seed_count"])
            reached = stats.get("reference_reached_count") if valid_reference else None
            better = stats.get("better_than_reference_count") if valid_reference else None
            if (not _count(reached) or not _count(better) or better > reached
                    or (_count(seed_count) and reached > seed_count)):
                reached, better = None, None
            equal = reached - better if reached is not None else None
            mean_gap = stats.get("mean_gap_percent") if valid_reference else None
            mean_gap = mean_gap if _finite(mean_gap) else None
            output_row["methods"][method] = {
                "mean_makespan": mean,
                "best_makespan": best,
                "mean_gap_percent": mean_gap,
                "best_gap_percent": 100 * (best / value - 1)
                    if valid_reference and best is not None else None,
                "mean_difference": mean - value
                    if valid_reference and mean is not None else None,
                "best_difference": best - value
                    if valid_reference and best is not None else None,
                "equal_reference_count": equal,
                "at_or_better_count": reached,
                "better_than_reference_count": better,
                "seed_count": seed_count,
            }
            if valid_reference and kind == "optimal" and (
                    (better is not None and better > 0) or (best is not None and best < value)):
                result["warnings"].append(
                    f"{name}/{method}: 保存された証明済み最適値より小さい結果があります。"
                    "参照値・問題の同一性・目的関数を確認してください。最適値を改善できた結果とは解釈しないでください。"
                )
        result["instances"].append(output_row)
    return result
