"""Provenance-checked difficulty annotations and equal-instance subgroup summaries.

This module never reopens a benchmark path. Historical run hashes identify the
input; catalog labels remain annotations from a documented external classifier,
not a difficulty estimate derived from the current GA/SA results.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import hashlib
from itertools import combinations
import json
import math
import re
import statistics
from typing import Any


METHODS = ("ga", "ga_periodic_sa", "ga_entropy_sa")
CATEGORY_IDS = ("toy", "easy", "medium", "hard", "closed", "open")
UNKNOWN = {
    "id": "unknown", "label": "unknown",
    "description": "カタログ未登録、入力SHA-256・寸法の不一致、または照合情報の不足により分類を確認できない問題。",
}
REASON_LABELS = {
    "not_in_catalog": "カタログに未登録",
    "invalid_catalog_category": "カタログの分類が不正",
    "catalog_input_not_supported_standard_jssp": "対応する標準JSSP形式として確認されていない",
    "catalog_input_hash_unavailable": "カタログの入力ハッシュが未確認",
    "no_accepted_run_to_verify": "照合できる有効な試行がない",
    "record_input_hash_unavailable": "試行の入力ハッシュが未記録または不正",
    "record_input_hash_mismatch": "試行とカタログの入力ハッシュが不一致",
    "catalog_dimensions_invalid": "カタログの問題サイズが不正",
    "record_dimensions_mismatch": "試行とカタログの問題サイズが不一致",
    "record_instance_name_mismatch": "記録された問題名が不一致",
}


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _sha256(value: Any) -> str | None:
    return value.lower() if isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value) else None


def _finite(value: Any) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _mean(values: list[float]) -> float | None:
    return statistics.mean(values) if values else None


def _validate_catalog(catalog: Any) -> None:
    if not isinstance(catalog, dict) or type(catalog.get("schema_version")) is not int or catalog["schema_version"] != 1:
        raise ValueError("難易度カタログのschema_versionは1である必要があります")
    source = _dict(catalog.get("source"))
    if not isinstance(source.get("path"), str) or not source["path"] or not _sha256(source.get("sha256")):
        raise ValueError("難易度カタログには出典のパスとSHA-256が必要です")
    categories = catalog.get("categories")
    if not isinstance(categories, list) or len(categories) != len(CATEGORY_IDS):
        raise ValueError("難易度カタログには6種類すべての分類定義が必要です")
    if any(not isinstance(item, dict) or item.get("id") not in CATEGORY_IDS
           or not isinstance(item.get("label"), str) or not item["label"]
           or not isinstance(item.get("description"), str) for item in categories):
        raise ValueError("難易度カタログの分類定義が不正です")
    if {item["id"] for item in categories} != set(CATEGORY_IDS):
        raise ValueError("難易度カタログの分類IDが重複しています")
    if not isinstance(catalog.get("instances"), dict):
        raise ValueError("難易度カタログのinstancesは問題名をキーとするJSONオブジェクトである必要があります")


def _classify(name: str, runs: list[dict[str, Any]], entry: Any) -> dict[str, Any]:
    catalog_entry = _dict(entry)
    record_hashes = sorted({_sha256(_dict(wrapper["record"].get("run_metadata")).get("instance_sha256"))
                            for wrapper in runs} - {None})
    missing_hashes = sum(_sha256(_dict(wrapper["record"].get("run_metadata")).get("instance_sha256")) is None
                         for wrapper in runs)
    dimensions = []
    for wrapper in runs:
        instance = _dict(wrapper["record"].get("instance"))
        dimension = {"jobs": instance.get("jobs"), "machines": instance.get("machines")}
        if dimension not in dimensions:
            dimensions.append(dimension)
    expected_hash = _sha256(catalog_entry.get("sha256"))
    reasons = []
    if not catalog_entry:
        reasons.append("not_in_catalog")
    else:
        if catalog_entry.get("difficulty") not in CATEGORY_IDS:
            reasons.append("invalid_catalog_category")
        if catalog_entry.get("supported_standard_jssp") is not True:
            reasons.append("catalog_input_not_supported_standard_jssp")
        if expected_hash is None:
            reasons.append("catalog_input_hash_unavailable")
        if not runs:
            reasons.append("no_accepted_run_to_verify")
        if missing_hashes:
            reasons.append("record_input_hash_unavailable")
        if record_hashes and expected_hash is not None and record_hashes != [expected_hash]:
            reasons.append("record_input_hash_mismatch")
        expected_dimensions = {"jobs": catalog_entry.get("jobs"), "machines": catalog_entry.get("machines")}
        if any(type(expected_dimensions[field]) is not int or expected_dimensions[field] <= 0
               for field in ("jobs", "machines")):
            reasons.append("catalog_dimensions_invalid")
        if dimensions and dimensions != [expected_dimensions]:
            reasons.append("record_dimensions_mismatch")
        if any(_dict(wrapper["record"].get("instance")).get("name") != name for wrapper in runs):
            reasons.append("record_instance_name_mismatch")
    verified = not reasons
    return {
        "difficulty": catalog_entry["difficulty"] if verified else "unknown",
        "verification": "sha256_and_dimensions" if verified else "unverified",
        "reasons": reasons,
        "accepted_run_count": len(runs), "record_input_sha256": record_hashes,
        "runs_without_input_hash": missing_hashes, "record_dimensions": dimensions,
        "catalog_input_sha256": expected_hash,
        "catalog_difficulty": catalog_entry.get("difficulty"),
        "evidence": deepcopy(catalog_entry.get("evidence")),
        "source_line": catalog_entry.get("source_line"),
        "catalog_entry": deepcopy(catalog_entry) if catalog_entry else None,
    }


def prepare_difficulty(experiment: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """Prefer an archived catalog; otherwise explicitly annotate at viewing time.

    All accepted records for an instance must have matching input SHA-256 and
    dimensions. A raw solver JSON without an input hash remains unknown even if
    its filename/dimensions look familiar; old input paths are never reread.
    """
    analysis = _dict(experiment.get("analysis"))
    archived = analysis.get("difficulty_catalog_snapshot")
    selected = archived if archived is not None else catalog
    _validate_catalog(selected)
    source_type = "archived" if archived is not None else "annotation_at_visualization"
    encoded = json.dumps(selected, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    definitions = {item["id"]: item for item in selected["categories"]}
    categories = [deepcopy(definitions[identifier]) for identifier in CATEGORY_IDS] + [deepcopy(UNKNOWN)]
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for wrapper in experiment.get("runs", []):
        record = _dict(wrapper.get("record"))
        name = _dict(record.get("instance")).get("name")
        if isinstance(name, str) and name:
            by_name[name].append(wrapper)
    names = [row["instance"] for row in analysis.get("instances", [])]
    names = list(dict.fromkeys([*names, *by_name.keys()]))
    by_instance = {name: _classify(name, by_name[name], selected["instances"].get(name)) for name in names}
    counts = {category["id"]: sum(item["difficulty"] == category["id"] for item in by_instance.values())
              for category in categories}
    warnings = []
    if source_type == "annotation_at_visualization":
        warnings.append("難易度は可視化時に付与した情報です。過去の実験記録には、この分類は保存されていませんでした。")
    for name, item in by_instance.items():
        if item["difficulty"] == "unknown":
            reasons = "、".join(REASON_LABELS.get(reason, reason) for reason in item["reasons"])
            warnings.append(f"{name}: 難易度を確認できません（{reasons}）。")
    return {
        "schema_version": 1, "experiment_id": experiment["id"],
        "source": deepcopy(selected["source"]), "source_type": source_type,
        "catalog_sha256": hashlib.sha256(encoded).hexdigest(),
        "categories": categories, "by_instance": by_instance, "counts": counts,
        "classification_policy": "有効な全試行の入力SHA-256と問題サイズがカタログに一致する場合だけ分類します。ハッシュ不明はunknownとし、入力ファイルは読み直しません。",
        "warnings": warnings,
    }


def _overall(rows: list[dict[str, Any]]) -> dict[str, Any]:
    included = [row for row in rows if row.get("seed_count", 0) > 0]
    referenced = [row for row in included if row.get("reference")
                  and all(_finite(row["methods"][method].get("mean_gap_percent")) for method in METHODS)]
    result: dict[str, Any] = {
        "included_instance_count": len(included), "referenced_instance_count": len(referenced),
        "methods": {}, "pairwise": [],
    }
    for method in METHODS:
        times = [row["methods"][method].get("mean_elapsed_seconds") for row in included]
        result["methods"][method] = {
            "macro_mean_gap_percent": _mean([row["methods"][method]["mean_gap_percent"] for row in referenced]),
            "macro_mean_elapsed_seconds": _mean([value for value in times if _finite(value)]),
            "instance_mean_wins_including_ties": sum(method in row.get("mean_winners", []) for row in included),
            "reference_reached_count": sum(row["methods"][method].get("reference_reached_count", 0) or 0 for row in referenced),
            "reference_trial_count": sum(row["seed_count"] for row in referenced),
        }
    if not included:
        result["pairwise_note"] = "この分類には集計対象となる有効な問題がありません。"
        return result
    for a, b in combinations(METHODS, 2):
        seed_differences, instance_differences = [], []
        for row in included:
            pair = next((item for item in row.get("pairwise", [])
                         if item.get("method_a") == a and item.get("method_b") == b), None)
            points = pair.get("paired_seed_differences", []) if pair else []
            values = [item.get("makespan_difference") for item in points]
            if len(points) != row["seed_count"] or any(type(value) is not int for value in values):
                result["pairwise"] = []
                result["pairwise_note"] = "保存済みの分析にseedごとの差分がないか整合しないため、対応比較の勝敗件数を省略します。"
                return result
            seed_differences.extend(values)
            instance_differences.append(sum(values))
        counts = lambda values: {"wins": sum(value < 0 for value in values),
                                 "ties": sum(value == 0 for value in values),
                                 "losses": sum(value > 0 for value in values)}
        result["pairwise"].append({
            "method_a": a, "method_b": b,
            "seed_win_tie_loss": counts(seed_differences),
            "instance_mean_win_tie_loss": counts(instance_differences),
            "macro_mean_gap_difference_pp": _mean([
                row["methods"][a]["mean_gap_percent"] - row["methods"][b]["mean_gap_percent"] for row in referenced]),
        })
    return result


def filter_experiment(experiment: dict[str, Any], difficulty: str,
                      info: dict[str, Any]) -> dict[str, Any]:
    """Return a subgroup with new analysis, preserving each complete seed cohort.

    Raw records/history are shared read-only to avoid copying the full archive
    for every category. Analysis rows, summaries, references and provenance are
    independent copies. This function never mutates the supplied experiment.
    """
    if info.get("experiment_id") != experiment["id"]:
        raise ValueError("難易度の付与情報が別の実験のものです")
    category = next((item for item in info["categories"] if item["id"] == difficulty), None)
    if category is None:
        raise ValueError(f"未定義の難易度分類です: {difficulty}")
    names = [name for name, item in info["by_instance"].items() if item["difficulty"] == difficulty]
    selected_names = set(names)
    result = {key: deepcopy(value) for key, value in experiment.items() if key not in ("analysis", "runs")}
    result["id"] = f"{experiment['id']}--difficulty-{difficulty}"
    result["label"] = f"{experiment.get('label', experiment['id'])} | difficulty: {category['label']}"
    result["runs"] = [dict(wrapper) for wrapper in experiment.get("runs", [])
                      if _dict(wrapper["record"].get("instance")).get("name") in selected_names]
    result["references"] = {name: deepcopy(value) for name, value in experiment.get("references", {}).items()
                            if name in selected_names}
    selection = {"id": difficulty, "label": category["label"], "instance_names": names,
                 "instance_count": len(names), "source_type": info["source_type"],
                 "catalog_sha256": info["catalog_sha256"]}
    result["difficulty_filter"] = selection
    analysis = experiment.get("analysis")
    if not isinstance(analysis, dict):
        result["analysis"] = None
        return result
    filtered = {key: deepcopy(value) for key, value in analysis.items()
                if key not in ("instances", "overall", "quality")}
    filtered["instances"] = [deepcopy(row) for row in analysis.get("instances", []) if row["instance"] in selected_names]
    filtered["overall"] = _overall(filtered["instances"])
    filtered["original_quality"] = deepcopy(analysis.get("quality", {}))
    filtered["quality"] = {
        "scope": "選択した難易度の有効な試行だけを集計しています。実験全体の診断情報はoriginal_qualityにあります。",
        "complete_triplets": sum(row["seed_count"] for row in filtered["instances"]),
        "selected_successful_runs": len(result["runs"]),
    }
    filtered["difficulty_filter"] = deepcopy(selection)
    if isinstance(filtered.get("references_snapshot"), dict):
        filtered["references_snapshot"] = {name: value for name, value in filtered["references_snapshot"].items()
                                           if name in selected_names}
    result["analysis"] = filtered
    return result


def difficulty_summary(experiment: dict[str, Any], info: dict[str, Any]) -> dict[str, Any]:
    """Keep every category, including zero-data groups with null macro means."""
    groups = {}
    for category in info["categories"]:
        filtered = filter_experiment(experiment, category["id"], info)
        selection = filtered["difficulty_filter"]
        groups[category["id"]] = {
            "label": category["label"], "instance_names": selection["instance_names"],
            "instance_count": selection["instance_count"], "analysis": filtered["analysis"],
        }
    return {
        "source": deepcopy(info["source"]), "source_type": info["source_type"],
        "catalog_sha256": info["catalog_sha256"], "categories": deepcopy(info["categories"]),
        "by_instance": deepcopy(info["by_instance"]), "groups": groups,
        "classification_policy": info["classification_policy"], "warnings": list(info["warnings"]),
    }
