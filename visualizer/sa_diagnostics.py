"""Offline, paired diagnostics for entropy-gated and stagnation-only SA.

This is intentionally independent of the three-method comparison pipeline.
Only archived manifest/record data are read; live inputs and BKS are not opened.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from html import escape
from itertools import product
import json
import math
from pathlib import Path
import shutil
import statistics
import sys
from typing import Any, Callable
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report
from benchmark_catalog import validate_catalog
from common import file_hash, is_finite_number, is_int, json_hash, read_json, resolve_path, success_errors, utc_now

METHODS = ("ga_entropy_sa", "ga_stagnation_sa")
NAMES = {"ga_entropy_sa": "Entropy SA", "ga_stagnation_sa": "Stagnation SA"}
COLORS = {"ga_entropy_sa": "#32965c", "ga_stagnation_sa": "#a05ac5"}
COUNTERS = ("total_decisions", "entropy_observed", "entropy_threshold_met", "stagnation_met", "interval_met",
            "stagnation_interval_eligible", "entropy_blocked_eligible", "entropy_unobserved_eligible",
            "selected_decisions", "started_decisions")
OUTPUT_ROOT = ROOT / "visualizer" / "output" / "sa_diagnostics"


def _mean(values):
    return statistics.mean(values) if values else None


def _stem(value: str) -> str:
    return Path(value.replace("\\", "/")).stem


def _hash(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def _key(record: Any) -> tuple[str, int, str] | None:
    if not isinstance(record, dict):
        return None
    metadata = record.get("run_metadata")
    if not isinstance(metadata, dict):
        return None
    name, seed, method = (metadata.get(field) for field in ("instance_name", "requested_seed", "requested_method"))
    return (name, seed, method) if isinstance(name, str) and name and is_int(seed) and seed <= 0xFFFFFFFF and isinstance(method, str) else None


def diagnostic_errors(record: dict[str, Any]) -> list[str]:
    """Validate complete event accounting separately from sparse GA history."""
    diagnostics, events = record.get("diagnostics"), record.get("sa_events")
    if not isinstance(diagnostics, dict) or diagnostics.get("schema_version") != 1:
        return ["全SA判定の診断情報（diagnostics schema_version=1）がありません"]
    counts = diagnostics.get("trigger_counts")
    if not isinstance(counts, dict) or any(not is_int(counts.get(key)) for key in COUNTERS):
        return ["SA発動判定の件数が未指定または不正です"]
    if not isinstance(events, list):
        return ["省略なしのSAイベント配列がありません"]
    config, budget, method = record["config"], record["budget"], record["method"]
    for field in ("stagnation_generations", "sa_interval", "sa_target_count"):
        if not is_int(config.get(field), 1 if field != "stagnation_generations" else 0):
            return [f"設定の{field}が不正です"]
    if not is_finite_number(config.get("entropy_threshold")) or config["entropy_threshold"] > 1:
        return ["設定のentropy_thresholdが不正です"]
    total, eligible = counts["total_decisions"], counts["stagnation_interval_eligible"]
    errors = []
    if (any(counts[field] > total for field in COUNTERS)
            or counts["entropy_threshold_met"] > counts["entropy_observed"]
            or eligible > min(counts["stagnation_met"], counts["interval_met"])
            or counts["entropy_blocked_eligible"] + counts["entropy_unobserved_eligible"] > eligible
            or counts["started_decisions"] > counts["selected_decisions"]):
        errors.append("SA発動判定の件数に矛盾があります")
    enabled = is_int(config.get("sa_iterations"), 1) and record["instance"]["jobs"] >= 2
    expected_selected = (eligible if method == METHODS[1] else eligible - counts["entropy_blocked_eligible"] - counts["entropy_unobserved_eligible"]) if enabled else 0
    if counts["selected_decisions"] != expected_selected:
        errors.append("SA発動条件の成立件数が手法の定義と一致しません")
    if len(events) != budget["sa_calls"]:
        errors.append("SAイベント数がbudget.sa_callsと一致しません")
    previous_generation = previous_evaluations = previous_sa_evaluations = 0
    previous_elapsed, previous_global = 0.0, None
    seen_targets, generations = set(), set()
    integer_fields = ("generation", "target_index", "stagnation", "generations_since_last_sa", "evaluations_before",
                      "evaluations_after", "sa_evaluations_before", "sa_evaluations_after", "neighbor_evaluations",
                      "accepted_moves", "accepted_improving_moves", "accepted_equal_moves", "accepted_worsening_moves",
                      "local_best_improvements")
    score_fields = ("individual_makespan_before", "individual_makespan_after", "current_makespan_after",
                    "global_best_before", "global_best_after")
    boolean_fields = ("stagnation_condition_met", "interval_condition_met", "entropy_condition_met", "interrupted")
    for index, event in enumerate(events, 1):
        prefix = f"SAイベント{index}: "
        if (not isinstance(event, dict) or any(not is_int(event.get(field)) for field in integer_fields)
                or any(not is_int(event.get(field), 1) for field in score_fields)
                or any(type(event.get(field)) is not bool for field in boolean_fields)
                or any(not is_finite_number(event.get(field)) for field in
                       ("initial_temperature", "final_temperature", "elapsed_seconds_before", "elapsed_seconds_after", "duration_seconds"))
                or type(event.get("call_index")) is not int or event["call_index"] != index
                or not isinstance(event.get("termination_reason"), str) or not event["termination_reason"]):
            errors.append(prefix + "必須項目の型・値が不正です")
            continue
        h = event.get("entropy_before_sa")
        if h is not None and (not is_finite_number(h) or h > 1):
            errors.append(prefix + "SA直前Hが0〜1の範囲外です")
            continue
        generation, target = event["generation"], event["target_index"]
        if generation < 1 or generation < previous_generation or target >= config["sa_target_count"] or (generation, target) in seen_targets:
            errors.append(prefix + "世代・対象順位の順序または重複が不正です")
        generations.add(generation)
        seen_targets.add((generation, target))
        before, after, used = event["evaluations_before"], event["evaluations_after"], event["neighbor_evaluations"]
        if (before < previous_evaluations or after - before != used or after > budget["evaluations"]
                or event["sa_evaluations_before"] != previous_sa_evaluations
                or event["sa_evaluations_after"] - event["sa_evaluations_before"] != used):
            errors.append(prefix + "評価回数の差分・累計・予算が一致しません")
        accepted = sum(event[field] for field in ("accepted_improving_moves", "accepted_equal_moves", "accepted_worsening_moves"))
        if accepted != event["accepted_moves"] or accepted > used or event["local_best_improvements"] > event["accepted_improving_moves"]:
            errors.append(prefix + "受理・改善件数が評価回数と整合しません")
        if (event["individual_makespan_after"] > event["individual_makespan_before"]
                or event["current_makespan_after"] < event["individual_makespan_after"]
                or event["global_best_after"] > min(event["global_best_before"], event["individual_makespan_after"])
                or event["global_best_before"] > event["individual_makespan_before"]
                or (previous_global is not None and event["global_best_before"] > previous_global)):
            errors.append(prefix + "開始解・局所最良・全体最良のmakespanが整合しません")
        if (event["elapsed_seconds_before"] < previous_elapsed
                or event["elapsed_seconds_after"] < event["elapsed_seconds_before"]
                or event["elapsed_seconds_after"] > budget["elapsed_seconds"] + 1e-8
                or not math.isclose(event["duration_seconds"], event["elapsed_seconds_after"] - event["elapsed_seconds_before"], abs_tol=1e-8)
                or event["final_temperature"] > event["initial_temperature"]):
            errors.append(prefix + "時刻・所要時間・温度が整合しません")
        flags = (event["stagnation"] >= config["stagnation_generations"],
                 event["generations_since_last_sa"] >= config["sa_interval"],
                 h is not None and h <= config["entropy_threshold"])
        if tuple(event[field] for field in boolean_fields[:3]) != flags or not all(flags[:2]) or (method == METHODS[0] and not flags[2]):
            errors.append(prefix + "発動条件と実際のSA開始が整合しません")
        previous_generation, previous_evaluations = generation, after
        previous_sa_evaluations, previous_elapsed = event["sa_evaluations_after"], event["elapsed_seconds_after"]
        previous_global = event["global_best_after"]
    if previous_sa_evaluations != budget["sa_evaluations"] or len(generations) != counts["started_decisions"]:
        errors.append("全SAイベントの評価回数・開始世代数が累計と一致しません")
    if "sa_seconds" in budget and (not is_finite_number(budget["sa_seconds"])
            or not math.isclose(sum(event.get("duration_seconds", 0) for event in events if isinstance(event, dict)
                                    and is_finite_number(event.get("duration_seconds"))), budget["sa_seconds"], abs_tol=1e-8)):
        errors.append("全SAイベントの所要時間合計がbudget.sa_secondsと一致しません")
    return errors


def analyze_sa_directory(directory: Path) -> dict[str, Any]:
    directory = resolve_path(directory)
    manifest = read_json(directory / "manifest.json")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("experiment"), dict):
        raise ValueError("manifestに実験条件が保存されていません")
    experiment = manifest["experiment"]
    paths, seeds = experiment.get("instances"), experiment.get("seeds")
    if not isinstance(paths, list) or not paths or any(not isinstance(path, str) or not path for path in paths):
        raise ValueError("manifestの問題一覧が不正です")
    names = [_stem(path) for path in paths]
    if (len(set(names)) != len(names) or not isinstance(seeds, list) or not seeds
            or any(not is_int(seed) or seed > 0xFFFFFFFF for seed in seeds) or len(set(seeds)) != len(seeds)):
        raise ValueError("manifestの問題名またはseedが不正・重複しています")
    references = manifest.get("references", {})
    if not isinstance(references, dict):
        raise ValueError("manifestの固定参照値がオブジェクトではありません")
    if (any(not isinstance(manifest.get(field), list) for field in ("instances", "configs"))
            or any(not isinstance(manifest.get(field), dict) for field in ("executable", "experiment_file"))):
        raise ValueError("manifestに入力・設定・実行ファイルのハッシュ記録がありません")
    instance_hashes = {_stem(item["path"]): item.get("sha256") for item in manifest.get("instances", [])
                       if isinstance(item, dict) and isinstance(item.get("path"), str)}
    expected_hashes = {"binary_sha256": manifest.get("executable", {}).get("sha256"),
                       "experiment_sha256": manifest.get("experiment_file", {}).get("sha256")}
    config_hashes = {item.get("sha256") for item in manifest.get("configs", []) if isinstance(item, dict)}
    catalog, catalog_warnings = None, []
    if manifest.get("difficulty_catalog") is not None:
        try:
            catalog = validate_catalog(manifest["difficulty_catalog"])
        except ValueError as error:
            catalog_warnings.append("保存された難易度分類を確認できません: " + format_error(error))
    entries, failures, unexpected, variants = defaultdict(list), [], [], {method: {} for method in METHODS}
    expected = set(product(names, seeds, METHODS))
    files = sorted(directory.glob("run_*.json"))
    for path in files:
        record, key, errors = {}, None, []
        try:
            record = read_json(path)
            key = _key(record)
            errors = success_errors(record, expected_seed=key[1] if key else None, expected_method=key[2] if key else None)
            if key is None:
                errors.append("実験実行時の問題・seed・手法の識別情報がありません")
            if not errors and key:
                metadata, config, budget = record["run_metadata"], record["config"], record["budget"]
                if record["instance"]["name"] != key[0] or config.get("method") != key[2]:
                    errors.append("問題・手法が実験実行時の識別情報と一致しません")
                for field, value in {**expected_hashes, "instance_sha256": instance_hashes.get(key[0])}.items():
                    if not _hash(value) or metadata.get(field) != value:
                        errors.append(f"{field}がmanifestの固定記録と一致しません")
                if not _hash(metadata.get("config_sha256")) or metadata["config_sha256"] not in config_hashes:
                    errors.append("設定ファイルのハッシュがmanifestにありません")
                if record.get("execution", {}).get("returncode") != 0:
                    errors.append("外部プロセスが正常終了していません")
                if budget["evaluations"] != budget["ga_evaluations"] + budget["sa_evaluations"]:
                    errors.append("GAとSAの評価回数が総評価回数と一致しません")
                if not is_int(config.get("max_evaluations"), 1) or config.get("time_limit_seconds") != 0:
                    errors.append("この診断は正の固定評価予算・時間制限なしの条件だけに対応します")
                elif budget["evaluations"] > config["max_evaluations"]:
                    errors.append("総評価回数が設定した上限を超えています")
                if key[2] in METHODS and not errors:
                    errors.extend(diagnostic_errors(record))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            errors = ["結果を読み込めません: " + format_error(error)]
        try:
            fingerprint = file_hash(path)
        except OSError as error:
            fingerprint = None
            errors.append("結果ファイルのハッシュを取得できません: " + format_error(error))
        entry = {"file": path.name, "sha256": fingerprint, "record": record, "errors": errors}
        if key:
            entries[key].append(entry)
            if key not in expected:
                unexpected.append({"file": path.name, "key": list(key)})
            elif not errors:
                variants[key[2]][json_hash(record["config"])] = record["config"]
        if errors:
            failures.append({"file": path.name, "errors": errors})
    pairs, excluded = [], []
    for name, seed in product(names, sorted(seeds)):
        group, reasons = {}, []
        for method in METHODS:
            candidates = entries.get((name, seed, method), [])
            if len(candidates) != 1:
                reasons.append(f"{NAMES[method]}: 結果なし" if not candidates else f"{NAMES[method]}: 結果が重複")
            elif candidates[0]["errors"]:
                reasons.append(f"{NAMES[method]}: 結果または全イベントの検証に失敗")
            elif len(variants[method]) != 1:
                reasons.append(f"{NAMES[method]}: 同一条件に複数設定が混在")
            else:
                group[method] = candidates[0]
        if not reasons and len({json_hash({key: value for key, value in item["record"]["config"].items() if key != "method"}) for item in group.values()}) != 1:
            reasons.append("2手法のmethod以外の設定が一致しません")
        if not reasons and len({(item["record"]["instance"]["jobs"], item["record"]["instance"]["machines"]) for item in group.values()}) != 1:
            reasons.append("2手法の問題サイズが一致しません")
        if reasons:
            excluded.append({"instance": name, "seed": seed, "reasons": reasons})
            continue
        reference = references.get(name)
        reference = reference if isinstance(reference, dict) and is_finite_number(reference.get("value"), 1) else None
        methods = {}
        for method, entry in group.items():
            record = entry["record"]
            methods[method] = {"file": entry["file"], "sha256": entry["sha256"], "makespan": record["result"]["makespan"],
                               "gap_percent": 100 * (record["result"]["makespan"] / reference["value"] - 1) if reference else None,
                               "budget": record["budget"], "termination_reason": record["result"]["termination_reason"],
                               "trigger_counts": record["diagnostics"]["trigger_counts"], "sa_events": record["sa_events"],
                               "trigger_generations": list(dict.fromkeys(event["generation"] for event in record["sa_events"]))}
        a, b = (methods[method] for method in METHODS)
        difference = a["makespan"] - b["makespan"]
        classification = catalog["instances"].get(name, {}) if catalog else {}
        instance = group[METHODS[0]]["record"]["instance"]
        difficulty = classification.get("difficulty", "unknown") if (
            classification.get("sha256") == instance_hashes.get(name)
            and classification.get("supported_standard_jssp") is True
            and classification.get("jobs") == instance["jobs"]
            and classification.get("machines") == instance["machines"]) else "unknown"
        pairs.append({"instance": name, "seed": seed, "difficulty": difficulty, "reference": reference, "methods": methods,
                      "makespan_difference": difference,
                      "gap_difference_pp": 100 * difference / reference["value"] if reference else None,
                      "trigger_generations_equal": a["trigger_generations"] == b["trigger_generations"],
                      "call_schedule_equal": [(event["generation"], event["target_index"]) for event in a["sa_events"]]
                                             == [(event["generation"], event["target_index"]) for event in b["sa_events"]]})
    rows = []
    for name in names:
        selected = [pair for pair in pairs if pair["instance"] == name]
        methods = {}
        for method in METHODS:
            runs = [pair["methods"][method] for pair in selected]
            makespans = [run["makespan"] for run in runs]
            gaps = [run["gap_percent"] for run in runs if run["gap_percent"] is not None]
            methods[method] = {"mean_makespan": _mean(makespans), "best_makespan": min(makespans) if makespans else None,
                               "sample_std_makespan": statistics.stdev(makespans) if len(makespans) > 1 else None,
                               "mean_gap_percent": _mean(gaps),
                               "trigger_counts": {field: sum(run["trigger_counts"][field] for run in runs) for field in COUNTERS},
                               "sa_calls": sum(run["budget"]["sa_calls"] for run in runs),
                               "sa_evaluations": sum(run["budget"]["sa_evaluations"] for run in runs)}
        classifications = {pair["difficulty"] for pair in selected}
        rows.append({"instance": name, "difficulty": next(iter(classifications)) if len(classifications) == 1 else "unknown",
                     "seed_count": len(selected), "methods": methods,
                     "mean_gap_difference_pp": _mean([pair["gap_difference_pp"] for pair in selected if pair["gap_difference_pp"] is not None]),
                     "matching_trigger_pairs": sum(pair["trigger_generations_equal"] for pair in selected)})
    overall = {"paired_seed_count": len(pairs), "included_instance_count": sum(row["seed_count"] > 0 for row in rows),
               "matching_trigger_pairs": sum(pair["trigger_generations_equal"] for pair in pairs),
               "matching_call_schedule_pairs": sum(pair["call_schedule_equal"] for pair in pairs),
               "macro_mean_gap_difference_pp": _mean([row["mean_gap_difference_pp"] for row in rows if row["mean_gap_difference_pp"] is not None]),
               "seed_win_tie_loss": {"wins": sum(pair["makespan_difference"] < 0 for pair in pairs),
                                     "ties": sum(pair["makespan_difference"] == 0 for pair in pairs),
                                     "losses": sum(pair["makespan_difference"] > 0 for pair in pairs)},
               "methods": {method: {"macro_mean_gap_percent": _mean([row["methods"][method]["mean_gap_percent"] for row in rows if row["methods"][method]["mean_gap_percent"] is not None]),
                                     "trigger_counts": {field: sum(row["methods"][method]["trigger_counts"][field] for row in rows) for field in COUNTERS}}
                           for method in METHODS}}
    warnings = catalog_warnings + [f"{row['instance']}: 固定参照値がないためGapを集計しません" for row in rows
                if row["seed_count"] and row["methods"][METHODS[0]]["mean_gap_percent"] is None]
    configs = {method: list(values.values()) for method, values in variants.items()}
    return {"id": "sa-" + json_hash(str(directory))[:12], "label": directory.name, "input_directory": str(directory),
            "manifest_sha256": file_hash(directory / "manifest.json"), "experiment_snapshot": experiment,
            "references_snapshot": references, "config_snapshots": configs,
            "difficulty_source": catalog.get("source") if catalog else None,
            "quality": {"run_files": len(files), "expected_pairs": len(names) * len(seeds), "complete_pairs": len(pairs),
                        "missing_runs": [list(key) for key in sorted(expected) if key not in entries],
                        "duplicates": [{"key": list(key), "files": [entry["file"] for entry in values]} for key, values in entries.items() if len(values) > 1],
                        "failures": failures, "unexpected_runs": unexpected, "excluded_pairs": excluded},
            "instances": rows, "pairs": pairs, "overall": overall, "warnings": warnings}


def render_figures(experiment: dict[str, Any], outdir: Path, seed: int | None = None) -> list[dict[str, Any]]:
    if __package__:
        from .plots import STYLE, _save
    else:
        from plots import STYLE, _save
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    import numpy as np
    assets = []
    rows = [row for row in experiment["instances"] if row["seed_count"]]
    if not rows:
        return assets
    with plt.rc_context(STYLE):
        figure, axes = plt.subplots(1, 2, figsize=(15, 5.6), layout="constrained")
        x, width = np.arange(len(rows)), 0.36
        for index, method in enumerate(METHODS):
            offset = (index - 0.5) * width
            gaps = [row["methods"][method]["mean_gap_percent"] for row in rows]
            for position, gap in zip(x + offset, gaps):
                if gap is not None:
                    axes[0].bar(position, gap, width=width, color=COLORS[method])
            axes[1].bar(x + offset, [row["methods"][method]["trigger_counts"]["entropy_blocked_eligible"] for row in rows],
                        width=width, color=COLORS[method], label=NAMES[method])
        for axis in axes:
            axis.set_xticks(x, [f"{row['instance']}\n(n={row['seed_count']})" for row in rows], rotation=35, ha="right")
            axis.grid(axis="y", alpha=0.2)
        axes[0].set_ylabel("平均Gap（%）")
        axes[0].set_title("最終解の品質（小さいほど良い）")
        for position, row in zip(x, rows):
            if row["methods"][METHODS[0]]["mean_gap_percent"] is None:
                axes[0].text(position, 0.05, "参照値なし", rotation=90, ha="center",
                             transform=axes[0].get_xaxis_transform())
        axes[1].set_ylabel("判定件数（全対応seedの合計）")
        axes[1].set_title("停滞・間隔を満たし、Hが閾値を超えた判定")
        maximum_blocked = max(row["methods"][method]["trigger_counts"]["entropy_blocked_eligible"] for row in rows for method in METHODS)
        axes[1].set_ylim(0, max(1, maximum_blocked * 1.15))
        axes[1].yaxis.set_major_locator(MaxNLocator(integer=True))
        axes[1].legend()
        figure.suptitle(experiment["label"], fontsize=14)
        assets.append(_save(figure, experiment, outdir, kind="sa-overview", title="最終Gapとエントロピー条件の影響",
                            caption="完全対応seedだけを集計しています。右は残予算と独立の条件判定数です。Stagnation SAでは仮にH条件を追加した場合の超過数で、実際の拒否数ではありません。"))
        for row in rows:
            available = [pair for pair in experiment["pairs"] if pair["instance"] == row["instance"] and (seed is None or pair["seed"] == seed)]
            if not available:
                continue
            pair = min(available, key=lambda item: item["seed"])
            figure, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True, layout="constrained")
            for method in METHODS:
                events = pair["methods"][method]["sa_events"]
                generations = [event["generation"] for event in events]
                axes[0].scatter(generations, [np.nan if event["entropy_before_sa"] is None else event["entropy_before_sa"] for event in events],
                                color=COLORS[method], marker="o" if method == METHODS[0] else "x", label=NAMES[method], alpha=0.8)
                axes[1].scatter(generations, [event["individual_makespan_before"] - event["individual_makespan_after"] for event in events],
                                color=COLORS[method], marker="o" if method == METHODS[0] else "x", alpha=0.8)
                axes[2].scatter(generations, [event["evaluations_after"] for event in events], color=COLORS[method],
                                marker="o" if method == METHODS[0] else "x", alpha=0.8)
            config = experiment["config_snapshots"][METHODS[0]][0]
            axes[0].axhline(config["entropy_threshold"], color="#687480", linestyle="--", label=f"H threshold={config['entropy_threshold']:g}")
            axes[0].set_ylim(-0.03, 1.05)
            axes[0].set_ylabel("SA直前の集団H")
            axes[0].legend(ncol=3)
            axes[1].set_ylabel("対象個体の改善量\n開始makespan − 最良makespan")
            maximum_improvement = max([0, *[event["individual_makespan_before"] - event["individual_makespan_after"]
                                             for method in METHODS for event in pair["methods"][method]["sa_events"]]])
            axes[1].set_ylim(0, max(1, maximum_improvement * 1.15))
            axes[2].set_ylabel("SA終了時点の累積評価回数")
            axes[2].set_xlabel("世代")
            axes[2].set_ylim(0, config["max_evaluations"])
            axes[2].xaxis.set_major_locator(MaxNLocator(integer=True))
            for axis in axes:
                axis.grid(alpha=0.2)
            if not any(pair["methods"][method]["sa_events"] for method in METHODS):
                axes[1].text(0.5, 0.5, "この対応seedではSAの開始がありません", transform=axes[1].transAxes, ha="center")
            figure.suptitle(f"{experiment['label']} | {row['instance']} | seed={pair['seed']}", fontsize=14)
            assets.append(_save(figure, experiment, outdir, kind="sa-events", instance=row["instance"], variant=pair["seed"], seed=pair["seed"],
                                title=f"全SAイベント：{row['instance']} / seed={pair['seed']}",
                                caption="両手法で同じseedを表示しています。既定は利用可能な最小seedで、最良結果を選んでいません。点は省略なしの個体別SA呼出しです。同世代の複数対象は重なります。Hは集団値、改善量は対象個体の局所最良で、全体最良の改善とは区別します。中断された呼出しも含みます。"))
    return assets


HTML_STYLE = """
body { font-family: system-ui, sans-serif; color: #243141; background: #f4f6f8; margin: 0; }
main { max-width: 1250px; margin: auto; padding: 30px; }
section, figure { background: white; padding: 24px; margin: 20px 0; border-radius: 10px; }
h1 { font-size: 32px; } p, figcaption { line-height: 1.8; }
img { width: 100%; height: auto; margin-top: 16px; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th, td { border-bottom: 1px solid #dce2e8; text-align: right; padding: 9px; }
th:first-child, td:first-child { text-align: left; }
.scroll { overflow: auto; } select { font-size: 16px; padding: 8px; margin: 8px; }
summary { cursor: pointer; margin: 12px 0; } a { color: #175fa5; }
.muted { color: #566575; } li { margin: 8px 0; overflow-wrap: anywhere; }
"""

EVENT_SCRIPT = """
"use strict";
(() => {
  const data = JSON.parse(document.getElementById("data").textContent);
  const condition = document.getElementById("condition");
  const pair = document.getElementById("pair");
  const output = document.getElementById("event-table");
  const names = {ga_entropy_sa: "Entropy SA", ga_stagnation_sa: "Stagnation SA"};
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  data.experiments.forEach((experiment, index) => {
    const option = element("option", experiment.label);
    option.value = index;
    condition.append(option);
  });
  function render() {
    output.replaceChildren();
    const experiment = data.experiments[condition.value];
    const selected = experiment?.pairs[pair.value];
    if (!selected) {
      output.append(element("p", "採用できる対応ペアがありません。"));
      return;
    }
    const table = element("table"), head = element("tr");
    ["手法", "call", "世代", "対象順位(0始まり)", "H直前", "開始値", "返却最良値",
     "最終現在値", "全体最良改善", "評価数", "受理 改善/同値/悪化", "局所best更新",
     "中断", "終了理由"].forEach(value => head.append(element("th", value)));
    table.append(head);
    let eventCount = 0;
    for (const method of data.methods) {
      for (const event of selected.methods[method].sa_events) {
        const row = element("tr");
        const accepted = [event.accepted_improving_moves, event.accepted_equal_moves,
                          event.accepted_worsening_moves].join("/");
        const values = [
          names[method], event.call_index, event.generation, event.target_index,
          event.entropy_before_sa === null ? "未計測" : event.entropy_before_sa.toFixed(4),
          event.individual_makespan_before, event.individual_makespan_after,
          event.current_makespan_after, event.global_best_before - event.global_best_after,
          event.neighbor_evaluations, accepted, event.local_best_improvements,
          event.interrupted ? "あり" : "なし", event.termination_reason
        ];
        values.forEach(value => row.append(element("td", value)));
        table.append(row);
        eventCount += 1;
      }
    }
    output.append(eventCount ? table : element("p", "この対応seedではSAの開始がありません。"));
  }
  function changeCondition() {
    pair.replaceChildren();
    data.experiments[condition.value]?.pairs.forEach((selected, index) => {
      const option = element("option", selected.instance + " / seed=" + selected.seed);
      option.value = index;
      pair.append(option);
    });
    render();
  }
  condition.addEventListener("change", changeCondition);
  pair.addEventListener("change", render);
  changeCondition();
})();
"""


def _html_table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{escape(value)}</th>" for value in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in row) + "</tr>"
                   for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _figure_html(asset: dict[str, Any], *, lazy: bool = True) -> str:
    title = escape(asset["title"], quote=True)
    png = escape(asset["png"], quote=True)
    svg = escape(asset["svg"], quote=True)
    loading = ' loading="lazy"' if lazy else ""
    return f"""
    <figure>
      <h3>{title}</h3>
      <a href="{svg}" download>SVG</a> · <a href="{png}" download>PNG</a>
      <img src="{png}" alt="{title}"{loading}>
      <figcaption>{escape(asset["caption"])}</figcaption>
    </figure>"""


def render_html(report: dict[str, Any]) -> str:
    def number(value):
        return "—" if value is None else f"{value:,.4f}"

    sections = []
    for experiment in report["experiments"]:
        overall, quality = experiment["overall"], experiment["quality"]
        count_rows = []
        for method in METHODS:
            counts = overall["methods"][method]["trigger_counts"]
            count_rows.append([
                NAMES[method], counts["total_decisions"], counts["stagnation_interval_eligible"],
                counts["entropy_blocked_eligible"], counts["entropy_unobserved_eligible"],
                counts["selected_decisions"], counts["started_decisions"]
            ])
        counts_table = _html_table(
            ["手法", "全判定", "停滞・間隔の候補", "候補中H超過", "候補中H未計測", "発動条件成立", "SA開始世代"],
            count_rows)
        problem_table = _html_table(
            ["問題", "公開難易度", "seed数", "Entropy Gap %", "Stagnation Gap %", "差 pp", "発動列一致"],
            [[row["instance"], row["difficulty"] if row["difficulty"] != "unknown" else "未分類",
              row["seed_count"], *[number(row["methods"][method]["mean_gap_percent"]) for method in METHODS],
              number(row["mean_gap_difference_pp"]), f"{row['matching_trigger_pairs']}/{row['seed_count']}"]
             for row in experiment["instances"]])
        timing_table = _html_table(
            ["問題", "seed", "世代列", "Entropy SAの世代", "Stagnation SAの世代", "Entropy H超過", "Stagnation 仮のH超過"],
            [[pair["instance"], pair["seed"], "一致" if pair["trigger_generations_equal"] else "不一致",
              *[", ".join(map(str, pair["methods"][method]["trigger_generations"])) or "開始なし" for method in METHODS],
              *[pair["methods"][method]["trigger_counts"]["entropy_blocked_eligible"] for method in METHODS]]
             for pair in experiment["pairs"]])
        figures = [_figure_html(asset) for asset in report["assets"] if asset["experiment"] == experiment["id"]]
        quality_items = [
            f"結果ファイル {quality['run_files']}件 / 不正・失敗 {len(quality['failures'])}件 / "
            f"欠損 {len(quality['missing_runs'])}件 / 重複キー {len(quality['duplicates'])}件 / "
            f"予定外 {len(quality['unexpected_runs'])}件",
            *experiment["warnings"],
            *[f"{row['instance']} / seed={row['seed']}: " + "、".join(row["reasons"])
              for row in quality["excluded_pairs"]],
            *[row["file"] + ": " + "、".join(row["errors"]) for row in quality["failures"]]
        ]
        quality_html = "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in quality_items) + "</ul>"
        limits = [config.get("max_evaluations") for values in experiment["config_snapshots"].values() for config in values]
        budget_text = f"固定 {limits[0]:,} 評価" if limits and len(set(limits)) == 1 else "条件不明・混在（QAを確認）"
        sections.append(f"""
        <section>
          <h2>{escape(experiment["label"])} <small>— {budget_text}</small></h2>
          <p>採用 {quality["complete_pairs"]}/{quality["expected_pairs"]} ペア。
             問題等重みの平均Gap差（Entropy − Stagnation）:
             <b>{number(overall["macro_mean_gap_difference_pp"])} pp</b>。
             発動世代列一致: {overall["matching_trigger_pairs"]}/{overall["paired_seed_count"]} ペア。</p>
          {counts_table}
          <h3>問題別の最終結果</h3>
          {problem_table}
          <p class="muted">公開難易度はmanifest内の分類と入力SHA-256・問題サイズが一致した場合だけ表示します。</p>
          {"".join(figures)}
          <details><summary>全seedの発動世代列とH閾値超過数</summary>{timing_table}</details>
          <details>
            <summary>QA・除外理由</summary>{quality_html}
            <p>固定参照値・設定・ファイルハッシュの詳細は <a href="diagnostics.json">診断JSON</a> に保存しています。</p>
          </details>
        </section>""")
    # The embedded payload contains only the event selector's data. QA and
    # configuration snapshots remain in the standalone JSON rather than duplicating them.
    event_data = {
        "methods": report["methods"],
        "experiments": [{"label": experiment["label"],
                         "pairs": [{"instance": pair["instance"], "seed": pair["seed"],
                                    "methods": {method: {"sa_events": pair["methods"][method]["sa_events"]}
                                                for method in METHODS}}
                                   for pair in experiment["pairs"]]}
                        for experiment in report["experiments"]]
    }
    payload = json.dumps(event_data, ensure_ascii=False, allow_nan=False)
    payload = (payload.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
               .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    overview = report.get("overview_figure")
    page_title = "エントロピー閾値の比較とSA発動記録" if overview else "SA発動条件の診断"
    return f"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{page_title}</title>
  <style>{HTML_STYLE}</style>
</head>
<body><main>
  <h1>{page_title}</h1>
  {_figure_html(overview, lazy=False) if overview else ""}
  <a href="diagnostics.json" download>全イベント・機械可読JSON</a>
  <p>Entropy SA と Stagnation SAを同じ問題・seed・固定評価予算で比較します。
     差は <b>Entropy − Stagnation</b> で、負値ならEntropy側のmakespanが小さいことを示します。
     全体のGapは問題別平均を等重みで平均します。</p>
  {"".join(sections)}
  <section>
    <h2>個体ごとの全SAイベント</h2>
    <p>試行を選ぶと、その試行の全呼出しを表示します。受理された現在解と返却された局所最良解は区別しています。
       historyの間引きには依存しません。</p>
    <label>条件 <select id="condition"></select></label>
    <label>問題・seed <select id="pair"></select></label>
    <div id="event-table" class="scroll"></div>
  </section>
  <section class="muted">
    <h2>数え方と比較範囲</h2>
    <p>H超過数は「停滞・間隔を満たす判定でHが閾値を超えた数」で、残予算の確認前に数えます。
       Stagnation側では仮のH条件による超過数です。発動条件成立と実際のSA開始世代数、対象個体ごとの呼出数は区別します。</p>
    <p>同じseedでも発動が分岐すると乱数の消費と探索経路も分岐します。
       発動列一致だけで探索全体の同一性は結論づけません。H条件の集計から因果的な効果を断定しません。</p>
    <p>参照値はmanifestの固定スナップショットです。既知最良値との差は真の最適値との差とは限りません。
       公開参照値は同じ計算予算で測った他ソルバーの成績ではありません。
       記述的な比較で、有意差・同等性・一般的な優越を判定するものではありません。</p>
  </section>
  <script id="data" type="application/json">{payload}</script>
  <script>{EVENT_SCRIPT}</script>
</main></body>
</html>"""


def generate(inputs: list[Path], output: Path, seed: int | None = None, *,
             overview_figure: dict[str, str] | None = None,
             write_overview: Callable[[Path], None] | None = None) -> dict[str, Any]:
    if __package__:
        from .visualizer import checked_output
    else:
        from visualizer import checked_output
    inputs = [resolve_path(path) for path in inputs]
    output = checked_output(output, inputs)
    if not inputs or len(set(inputs)) != len(inputs):
        raise ValueError("入力ディレクトリは重複なく1件以上指定してください")
    if seed is not None and (not is_int(seed) or seed > 0xFFFFFFFF):
        raise ValueError("seedには0以上4294967295以下の整数を指定してください")
    experiments = [analyze_sa_directory(path) for path in inputs]
    report = {"schema_version": 1, "generated_at": utc_now(), "methods": list(METHODS),
              "difference_direction": "ga_entropy_sa - ga_stagnation_sa", "selected_figure_seed": seed,
              "experiments": experiments, "assets": []}
    if overview_figure is not None:
        report["overview_figure"] = overview_figure
    with dated_report(output, "sa-diagnostics") as (staging, published):
        report["record_directory"] = str(published)
        if write_overview:
            write_overview(staging)
        elif overview_figure:
            for suffix in ("png", "svg"):
                rel = Path(overview_figure[suffix])
                if rel.is_absolute() or ".." in rel.parts:
                    raise ValueError("比較図には出力フォルダ内の相対パスを指定してください")
                (staging / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(output / rel, staging / rel)
        for experiment in experiments:
            report["assets"].extend(render_figures(experiment, staging, seed))
        (staging / "diagnostics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        (staging / "index.html").write_text(render_html(report), encoding="utf-8")
    return report


def main(argv=None) -> int:
    parser = JapaneseArgumentParser(description="Entropy SAとStagnation SAの最終結果・全発動イベントを対応比較します。")
    parser.add_argument("--input-dir", "--input", nargs="+", default=["results/sa_trigger_evaluations"],
                        help="2手法実験の結果ディレクトリ（既定: results/sa_trigger_evaluations）")
    parser.add_argument("--output-dir", default=str(OUTPUT_ROOT), help="診断レポートの保存先")
    parser.add_argument("--seed", type=int, help="イベント図のseed（省略時は各問題で利用可能な最小seed）。集計は全seed。")
    parser.add_argument("--open", action="store_true", help="生成後に既定ブラウザでレポートを開く")
    args = parser.parse_args(argv)
    try:
        report = generate([Path(path) for path in args.input_dir], Path(args.output_dir), args.seed)
        page = Path(report["record_directory"]) / "index.html"
        print(f"SA診断を保存しました: {page}")
        for experiment in report["experiments"]:
            q = experiment["quality"]
            print(f"{experiment['label']}: 完全対応 {q['complete_pairs']} / {q['expected_pairs']} ペア")
        if args.open:
            webbrowser.open(page.as_uri())
        return 0
    except (OSError, ValueError, RuntimeError, ImportError, KeyError, TypeError) as error:
        print(f"SA診断の生成に失敗しました: {format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
