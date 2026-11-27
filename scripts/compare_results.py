"""Compare GA variants on complete instance/seed triplets; keep budgets separate."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path
import statistics
import sys
from typing import Any

from common import (ROOT, file_hash, is_finite_number, is_int, json_hash, read_json,
                    resolve_path, success_errors, utc_now, write_json)
from research_records import reserve_dated_directory
from cli_ja import JapaneseArgumentParser, format_error


METHODS = ("ga", "ga_periodic_sa", "ga_entropy_sa")
NAMES = {"ga": "GA", "ga_periodic_sa": "Periodic SA", "ga_entropy_sa": "Entropy SA"}
COLORS = {"ga": "#2878b5", "ga_periodic_sa": "#e58a2b", "ga_entropy_sa": "#32965c"}
LIMIT_FIELDS = ("max_evaluations", "time_limit_seconds", "max_generations", "stop_at_lower_bound")
GA_FIELDS = ("population_size", "elite_count", "tournament_size", "crossover_rate", "mutation_rate", "log_interval")
SA_FIELDS = ("sa_iterations", "sa_target_count", "sa_initial_temperature", "sa_cooling",
             "sa_min_temperature", "sa_interval")


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _stem(value: str) -> str:
    return Path(value.replace("\\", "/")).stem


def _mean(values: list[float] | list[int]) -> float | None:
    return statistics.mean(values) if values else None


def _std(values: list[float] | list[int]) -> float | None:
    return statistics.stdev(values) if len(values) >= 2 else None


def _wtl(differences: list[float] | list[int]) -> dict[str, int]:
    # Lower makespan/gap wins. Integer makespan differences determine ties.
    return {"wins": sum(value < 0 for value in differences),
            "ties": sum(value == 0 for value in differences),
            "losses": sum(value > 0 for value in differences)}


def _key(record: dict[str, Any]) -> tuple[str, int, str] | None:
    metadata, instance = _dict(record.get("run_metadata")), _dict(record.get("instance"))
    name = metadata.get("instance_name", instance.get("name"))
    seed = metadata.get("requested_seed", record.get("seed"))
    method = metadata.get("requested_method", record.get("method"))
    if not isinstance(name, str) or not name or not is_int(seed) or seed > 0xFFFFFFFF:
        return None
    if not isinstance(method, str):
        return None
    return name, seed, method


def _identity(key: tuple[str, int, str]) -> dict[str, Any]:
    return dict(zip(("instance", "seed", "method"), key))


def _budget(configs: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    variants = {}
    for snapshots in configs.values():
        for config in snapshots:
            limits = {field: config.get(field) for field in LIMIT_FIELDS}
            variants[json_hash(limits)] = limits
    limits = list(variants.values())
    kind, label = "mixed_or_unknown", "Mixed or unknown limits"
    if len(limits) == 1:
        cap = limits[0]
        evaluations = cap.get("max_evaluations")
        seconds = cap.get("time_limit_seconds")
        if is_int(evaluations, 1) and seconds == 0:
            kind, label = "evaluation_limit", f"{evaluations:,} evaluations"
        elif evaluations == 0 and is_finite_number(seconds) and seconds > 0:
            kind, label = "time_limit", f"{seconds:g} s search time"
        elif is_int(cap.get("max_generations")) and evaluations == 0 and seconds == 0:
            kind, label = "generation_limit", f"{cap['max_generations']:,} generations"
    return {"kind": kind, "label": label, "configured_limits": limits}


def _method_statistics(records: list[dict[str, Any]], reference: dict[str, Any] | None) -> dict[str, Any]:
    makespans = [record["result"]["makespan"] for record in records]
    elapsed = [record["budget"]["elapsed_seconds"] for record in records]
    evaluations = [record["budget"]["evaluations"] for record in records]
    sa_evaluations = [record["budget"]["sa_evaluations"] for record in records]
    reference_value = reference["value"] if reference else None
    gaps = [100 * (value / reference_value - 1) for value in makespans] if reference else []
    return {
        "seed_count": len(records), "mean_makespan": _mean(makespans),
        "sample_std_makespan": _std(makespans),
        "min_makespan": min(makespans) if makespans else None,
        "mean_gap_percent": _mean(gaps), "sample_std_gap_percent": _std(gaps),
        "reference_reached_count": sum(value <= reference_value for value in makespans) if reference else None,
        "better_than_reference_count": sum(value < reference_value for value in makespans) if reference else None,
        "mean_elapsed_seconds": _mean(elapsed),
        "mean_sa_calls": _mean([record["budget"]["sa_calls"] for record in records]),
        "mean_evaluations": _mean(evaluations),
        "sa_evaluation_ratio": sum(sa_evaluations) / sum(evaluations) if sum(evaluations) else None,
        "termination_counts": dict(sorted(Counter(record["result"]["termination_reason"] for record in records).items())),
    }


def analyze_directory(input_dir: Path) -> dict[str, Any]:
    """Read archived artifacts only; never reopen config, benchmark or BKS paths."""
    input_dir = resolve_path(input_dir)
    manifest_path = input_dir / "manifest.json"
    manifest = read_json(manifest_path)
    if not isinstance(manifest, dict):
        raise ValueError(f"manifest.jsonはJSONオブジェクトである必要があります: {input_dir}")
    experiment = _dict(manifest.get("experiment"))
    warnings: list[str] = []
    references: dict[str, Any] = {}
    raw_references = manifest.get("references", {})
    if not isinstance(raw_references, dict):
        raise ValueError(f"manifest.referencesは問題名をキーとする参照値のスナップショットである必要があります: {input_dir}")
    for name, reference in raw_references.items():
        if isinstance(reference, dict) and is_finite_number(reference.get("value"), 1):
            references[name] = reference
        else:
            warnings.append(f"{name}: 保存された参照値が不正なため、Gapを計算できません。")

    files = sorted(input_dir.glob("run_*.json"))
    if not files:
        raise ValueError(f"入力ディレクトリ直下にrun_*.json形式の結果ファイルが見つかりません: {input_dir}")
    groups: dict[tuple[str, int, str], list[dict[str, Any]]] = defaultdict(list)
    failures, unidentified = [], []
    variants: dict[str, dict[str, dict[str, Any]]] = {method: {} for method in METHODS}
    validated_count = 0
    missing_metadata = 0
    for path in files:
        try:
            payload = read_json(path)
            record = _dict(payload)
            key = _key(record)
            errors = success_errors(payload, expected_seed=key[1] if key else None,
                                    expected_method=key[2] if key else None)
            if key and _dict(record.get("instance")).get("name") != key[0]:
                errors.append("結果の問題名が指定された問題名と一致しません")
            if key and _dict(record.get("config")).get("method") != key[2]:
                errors.append("設定内の手法が指定された手法と一致しません")
            budget = _dict(record.get("budget"))
            if all(is_int(budget.get(field)) for field in ("evaluations", "ga_evaluations", "sa_evaluations")):
                if budget["evaluations"] != budget["ga_evaluations"] + budget["sa_evaluations"]:
                    errors.append("GA評価回数とSA評価回数の合計が全評価回数と一致しません")
            execution = _dict(record.get("execution"))
            if "returncode" in execution and execution["returncode"] != 0:
                errors.append("実験実行記録の終了コードが0ではないか、取得できていません")
        except (OSError, ValueError) as error:
            record, key, errors = {}, None, [f"結果を読み込めません: {format_error(error)}"]
        # Histories and full schedules are validated above, then released. Only
        # scalar trial outcomes and archived identity/configuration are pooled.
        record = {field: record[field] for field in
                  ("result", "budget", "config", "run_metadata", "instance", "method", "seed")
                  if field in record}
        entry = {"file": path.name, "record": record, "errors": errors}
        if key is None:
            unidentified.append(path.name)
        else:
            groups[key].append(entry)
        if errors:
            failures.append({"file": path.name, **(_identity(key) if key else {}), "errors": errors})
        else:
            validated_count += 1
            if not _dict(record.get("run_metadata")):
                missing_metadata += 1
            if key and key[2] in METHODS:
                config = record["config"]
                variants[key[2]][json_hash(config)] = config

    configs = {method: list(variants[method].values()) for method in METHODS}
    inconsistent_methods = [method for method in METHODS if len(configs[method]) > 1]
    if inconsistent_methods:
        warnings.append("同じ手法に複数の設定があるため、該当する3手法の組を比較から除外します: "
                        + ", ".join(inconsistent_methods))
    if missing_metadata:
        warnings.append(f"有効な記録{missing_metadata}件に実験実行時の識別情報がないため、結果内の識別項目を使用します。")

    planned_instances = experiment.get("instances")
    names = list(dict.fromkeys(_stem(value) for value in planned_instances if isinstance(value, str))) if isinstance(planned_instances, list) else []
    if not names:
        names = sorted({key[0] for key in groups})
        warnings.append("manifestに対象問題の一覧がないため、結果内の問題名を比較対象にします。")
    elif len(names) != len(planned_instances):
        raise ValueError("manifestの問題名が重複しているか不正なため、問題を一意に識別できません")
    planned_seeds = experiment.get("seeds")
    seeds = sorted(set(planned_seeds)) if isinstance(planned_seeds, list) and all(is_int(seed) for seed in planned_seeds) else []
    if not seeds:
        seeds = sorted({key[1] for key in groups})
        warnings.append("manifestに有効なseed一覧がないため、結果内のseedを比較対象にします。")

    expected_keys = set(product(names, seeds, METHODS))
    missing = [_identity(key) for key in sorted(expected_keys) if key not in groups]
    unexpected = [{**_identity(key), "files": [item["file"] for item in groups[key]]}
                  for key in sorted(groups) if key not in expected_keys]
    duplicates = [{**_identity(key), "files": [item["file"] for item in entries]}
                  for key, entries in sorted(groups.items()) if len(entries) > 1]
    excluded = []
    paired: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for name, seed in product(names, seeds):
        reasons, trio = [], {}
        for method in METHODS:
            entries = groups.get((name, seed, method), [])
            if not entries:
                reasons.append(f"{method}: 結果がありません")
            elif len(entries) != 1:
                reasons.append(f"{method}: 結果が重複しています")
            elif entries[0]["errors"]:
                reasons.append(f"{method}: 実行に失敗したか、結果が不正です")
            elif method in inconsistent_methods:
                reasons.append(f"{method}: 複数の設定が混在しています")
            else:
                trio[method] = entries[0]["record"]
        if not reasons:
            for fields, label in ((LIMIT_FIELDS, "停止条件"), (GA_FIELDS, "GAパラメータ")):
                signatures = {json_hash({field: record["config"].get(field) for field in fields})
                              for record in trio.values()}
                if len(signatures) != 1:
                    reasons.append(f"手法間で{label}が異なります")
            sa_signatures = {json_hash({field: trio[method]["config"].get(field) for field in SA_FIELDS})
                             for method in ("ga_periodic_sa", "ga_entropy_sa")}
            if len(sa_signatures) != 1:
                reasons.append("SAを使う手法間で探索・温度パラメータが異なります")
            for field in ("instance_sha256", "binary_sha256"):
                fingerprints = {_dict(record.get("run_metadata")).get(field) for record in trio.values()}
                fingerprints.discard(None)
                if len(fingerprints) > 1:
                    reasons.append(f"手法間で{field}が異なります")
        if reasons:
            excluded.append({"instance": name, "seed": seed, "reasons": reasons})
        else:
            paired[name].append((seed, trio))

    instance_results = []
    for name in names:
        rows, reference = paired[name], references.get(name)
        if not reference:
            warnings.append(f"{name}: 有効な保存済み参照値がないため、全体の平均Gapから除外します。")
        stats = {method: _method_statistics([trio[method] for _, trio in rows], reference)
                 for method in METHODS}
        sums = {method: sum(trio[method]["result"]["makespan"] for _, trio in rows) for method in METHODS}
        winners = [method for method in METHODS if sums[method] == min(sums.values())] if rows else []
        comparisons = []
        for a, b in combinations(METHODS, 2):
            differences = [{"seed": seed,
                            "makespan_difference": trio[a]["result"]["makespan"] - trio[b]["result"]["makespan"],
                            "gap_difference_pp": 100 * (trio[a]["result"]["makespan"] - trio[b]["result"]["makespan"]) / reference["value"] if reference else None}
                           for seed, trio in rows]
            values = [item["makespan_difference"] for item in differences]
            gap_values = [item["gap_difference_pp"] for item in differences if item["gap_difference_pp"] is not None]
            comparisons.append({"method_a": a, "method_b": b, "seed_win_tie_loss": _wtl(values),
                                "mean_makespan_difference": _mean(values),
                                "mean_gap_difference_pp": _mean(gap_values),
                                "sample_std_gap_difference_pp": _std(gap_values),
                                "paired_seed_differences": differences})
        instance_results.append({"instance": name, "reference": reference,
                                 "paired_seeds": [seed for seed, _ in rows], "seed_count": len(rows),
                                 "methods": stats, "mean_winners": winners, "pairwise": comparisons})

    included = [row for row in instance_results if row["seed_count"]]
    referenced = [row for row in included if row["reference"]]
    overall = {"included_instance_count": len(included), "referenced_instance_count": len(referenced),
               "methods": {}, "pairwise": []}
    for method in METHODS:
        reached = sum(row["methods"][method]["reference_reached_count"] for row in referenced)
        overall["methods"][method] = {
            "macro_mean_gap_percent": _mean([row["methods"][method]["mean_gap_percent"] for row in referenced]),
            "macro_mean_elapsed_seconds": _mean([row["methods"][method]["mean_elapsed_seconds"] for row in included]),
            "instance_mean_wins_including_ties": sum(method in row["mean_winners"] for row in included),
            "reference_reached_count": reached,
            "reference_trial_count": sum(row["seed_count"] for row in referenced),
        }
    for index, (a, b) in enumerate(combinations(METHODS, 2)):
        pairs = [row["pairwise"][index] for row in included]
        seed_differences = [item["makespan_difference"] for pair in pairs for item in pair["paired_seed_differences"]]
        # Sums (not rounded floating means) determine each instance-level winner.
        instance_differences = [sum(item["makespan_difference"] for item in pair["paired_seed_differences"]) for pair in pairs]
        overall["pairwise"].append({
            "method_a": a, "method_b": b, "seed_win_tie_loss": _wtl(seed_differences),
            "instance_mean_win_tie_loss": _wtl(instance_differences),
            "macro_mean_gap_difference_pp": _mean([pair["mean_gap_difference_pp"] for pair in pairs if pair["mean_gap_difference_pp"] is not None]),
        })

    environment = None
    environment_path = input_dir / "environment.json"
    try:
        environment = read_json(environment_path)
    except (OSError, ValueError) as error:
        warnings.append(f"保存されたenvironment.jsonを読み込めません: {format_error(error)}")
    return {
        "input_directory": str(input_dir), "manifest_sha256": file_hash(manifest_path),
        "budget": _budget(configs), "experiment_snapshot": experiment,
        "references_snapshot": raw_references, "references_file_metadata": manifest.get("references_file"),
        "difficulty_catalog_snapshot": manifest.get("difficulty_catalog"),
        "difficulty_catalog_file_metadata": manifest.get("difficulty_catalog_file"),
        "environment_snapshot": environment, "config_snapshots": configs,
        "quality": {"run_files": len(files), "validated_success_files": validated_count,
                    "failed_files": len(failures), "expected_triplets": len(names) * len(seeds),
                    "complete_triplets": sum(len(rows) for rows in paired.values()),
                    "missing_runs": missing, "duplicates": duplicates, "failures": failures,
                    "unidentified_files": unidentified, "unexpected_runs": unexpected,
                    "excluded_triplets": excluded},
        "instances": instance_results, "overall": overall, "warnings": warnings,
    }


def _number(value: Any, digits: int = 3) -> str:
    return "—" if value is None else f"{value:,.{digits}f}"


def _wtl_text(value: dict[str, int]) -> str:
    return f"{value['wins']} / {value['ties']} / {value['losses']}"


def markdown_report(report: dict[str, Any]) -> str:
    lines = ["# GA・SA 3手法の比較", "",
             "同じ問題・seedで3手法の成功記録が一意に揃う組だけを主比較に使います。"
             "Gapは `100 × (makespan / 参照値 − 1)`、小さいほど良い値です。"
             "全体のGapは問題ごとの平均Gapを等重みで平均し、異なる問題の生のmakespanは平均しません。", "",
             "参照値は各 `manifest.json` に保存された固定スナップショットです。現在のBKSファイルは読み直していません。", "",
             "![比較図](comparison.png)", ""]
    for dataset in report["experiments"]:
        quality, overall = dataset["quality"], dataset["overall"]
        lines += [f"## {dataset['budget']['label']}", "",
                  f"入力: `{dataset['input_directory']}`", "",
                  f"採用: {quality['complete_triplets']} / {quality['expected_triplets']} 組。"
                  f"失敗ファイル {quality['failed_files']}、欠損 {len(quality['missing_runs'])}、"
                  f"重複キー {len(quality['duplicates'])}、除外組 {len(quality['excluded_triplets'])}。", "",
                  "### 全体（問題を等重み）", "",
                  "| 手法 | 平均Gap % | 問題平均で最小（同率含む） | 参照値到達 / 試行 | 平均探索時間 s |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for method in METHODS:
            row = overall["methods"][method]
            lines.append(f"| {NAMES[method]} | {_number(row['macro_mean_gap_percent'])} | "
                         f"{row['instance_mean_wins_including_ties']} / {overall['included_instance_count']} | "
                         f"{row['reference_reached_count']} / {row['reference_trial_count']} | "
                         f"{_number(row['macro_mean_elapsed_seconds'], 4)} |")
        lines += ["", f"Gapの対象は固定参照値がある {overall['referenced_instance_count']} 問題です。"
                  "参照値到達は `makespan <= 参照値` です。", "",
                  "### 問題別の平均Gap", "",
                  "| 問題 | 対応seed数 | 参照値（種別） | GA % | Periodic SA % | Entropy SA % | 平均で最小 |",
                  "| --- | ---: | --- | ---: | ---: | ---: | --- |"]
        for row in dataset["instances"]:
            ref = row["reference"]
            reference = f"{ref['value']} ({ref.get('kind', 'reference')})" if ref else "—"
            values = " | ".join(_number(row["methods"][method]["mean_gap_percent"]) for method in METHODS)
            winners = ", ".join(NAMES[method] for method in row["mean_winners"]) or "—"
            lines.append(f"| {row['instance']} | {row['seed_count']} | {reference} | {values} | {winners} |")
        lines += ["", "### 対応比較（左の手法から見た勝 / 同 / 負）", "",
                  "| 比較 | 各seedのmakespan | 各問題の平均makespan | 平均Gap差 pp（左−右） |",
                  "| --- | ---: | ---: | ---: |"]
        for pair in overall["pairwise"]:
            lines.append(f"| {NAMES[pair['method_a']]} − {NAMES[pair['method_b']]} | "
                         f"{_wtl_text(pair['seed_win_tie_loss'])} | {_wtl_text(pair['instance_mean_win_tie_loss'])} | "
                         f"{_number(pair['macro_mean_gap_difference_pp'])} |")
        lines += ["", "### 問題別の詳細", "",
                  "| 問題 | 手法 | n | 平均Cmax | 標本SD | 最小Cmax | 到達数 | 平均時間 s | 平均SA回数 | SA評価比率 % |",
                  "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for row in dataset["instances"]:
            for method in METHODS:
                values = row["methods"][method]
                ratio = values["sa_evaluation_ratio"]
                lines.append(f"| {row['instance']} | {NAMES[method]} | {values['seed_count']} | "
                             f"{_number(values['mean_makespan'], 2)} | {_number(values['sample_std_makespan'], 2)} | "
                             f"{_number(values['min_makespan'], 0)} | {_number(values['reference_reached_count'], 0)} | "
                             f"{_number(values['mean_elapsed_seconds'], 4)} | {_number(values['mean_sa_calls'], 2)} | "
                             f"{_number(100 * ratio if ratio is not None else None, 2)} |")
        lines += ["", "標本SDはseed間のmakespanの標準偏差（分母n−1）。n=1では未定義です。"
                  "SA評価比率は採用試行のSA評価回数合計 / 全評価回数合計です。", "",
                  "### 実行条件", "",
                  "| 手法 | 評価上限 | 時間上限 s | 世代上限 | 個体数 | H閾値 / 停滞 / 間隔 |",
                  "| --- | ---: | ---: | ---: | ---: | --- |"]
        for method in METHODS:
            snapshots = dataset["config_snapshots"][method]
            if len(snapshots) == 1:
                config = snapshots[0]
                fields = [config.get(field, "—") for field in (*LIMIT_FIELDS[:3], "population_size")]
                trigger = " / ".join(str(config.get(field, "—")) for field in ("entropy_threshold", "stagnation_generations", "sa_interval"))
                lines.append(f"| {NAMES[method]} | " + " | ".join(map(str, fields)) + f" | {trigger} |")
            else:
                lines.append(f"| {NAMES[method]} | — | — | — | — | 設定 {len(snapshots)} 種 |")
        seed_plan = dataset["experiment_snapshot"].get("seeds", [])
        lines += ["", f"固定seed一覧: `{seed_plan}`。実行順shuffle seed: "
                  f"`{dataset['experiment_snapshot'].get('trial_order_seed', '未記録')}`。"
                  "その他の確定設定・環境・停止理由別件数は `comparison.json` に保存しています。", ""]
        if dataset["warnings"]:
            lines += ["注意点:", ""] + [f"- {warning}" for warning in dataset["warnings"]] + [""]
        if quality["excluded_triplets"] or quality["unexpected_runs"] or quality["unidentified_files"]:
            lines += ["除外組の理由、欠損・重複・失敗ファイル名は `comparison.json` の `quality` に全件記録しています。", ""]
    lines += ["## 読み取り上の限界", "",
              "- この問題集合・固定seed・現在の未調整パラメータでの記述的比較です。有意差や一般的な優越性を主張しません。",
              "- 同じseedを対応付けていますが、GAとSAでは乱数の消費順と到達世代数が違い、同一の探索経路にはなりません。",
              "- 全手法がエントロピーを計測します。共通の計測処理があり、GAとSAでは世代数が異なるため、その総コストも異なります。",
              "- Entropy SAはH閾値・停滞世代数・適用間隔の複合条件です。差をエントロピー単独の効果とは解釈できません。",
              "- 固定評価回数と固定時間は別々に比較します。時間制限は処理単位で確認し、処理の途中では停止しないため、実測時間は上限を超過し得ます。",
              "- 図の差分点は同一問題・seedの `Entropy SA − Periodic SA`、大きい菱形はその問題の平均です。負値はEntropy SAが小さいことを示します。点の広がりは信頼区間ではありません。",
              "- 問題×seedを独立な問題数として扱わず、問題別の平均とseed対応を保持しています。欠損・失敗・重複のある組は3手法とも主比較から除外します。", ""]
    if report["reference_conflicts"]:
        lines += ["入力ディレクトリ間で参照値が異なる問題があります。各表はそれぞれの固定参照値で計算しており、予算間のGapを直接同一基準とはみなしません。", ""]
    return "\n".join(lines)


def render_plot(report: dict[str, Any], output_dir: Path) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
        import numpy as np
    except ImportError as error:
        raise RuntimeError("図の作成には、使用中のPython環境にmatplotlibとnumpyが必要です") from error

    available_fonts = {font.name for font in font_manager.fontManager.ttflist}
    japanese_font = next((name for name in ("Yu Gothic", "Meiryo", "Noto Sans CJK JP",
                                           "IPAexGothic", "IPAGothic", "MS Gothic")
                          if name in available_fonts), None)
    message_font = {"fontfamily": japanese_font} if japanese_font else {}
    datasets = report["experiments"]
    macro_values = [dataset["overall"]["methods"][method]["macro_mean_gap_percent"]
                    for dataset in datasets for method in METHODS
                    if dataset["overall"]["methods"][method]["macro_mean_gap_percent"] is not None]
    instance_values = [row["methods"][method]["mean_gap_percent"]
                       for dataset in datasets for row in dataset["instances"] for method in METHODS
                       if row["methods"][method]["mean_gap_percent"] is not None]
    paired_values = [item["gap_difference_pp"]
                     for dataset in datasets for row in dataset["instances"] for pair in row["pairwise"]
                     if pair["method_a"] == "ga_periodic_sa" and pair["method_b"] == "ga_entropy_sa"
                     for item in pair["paired_seed_differences"] if item["gap_difference_pp"] is not None]
    # Match each panel's scale across budgets; otherwise equal-looking bars can
    # suggest equal quality even when the numerical gaps differ substantially.
    macro_limits = (min([0, *macro_values]) * 1.12, max(0.4, max([0, *macro_values]) * 1.22))
    instance_limits = (min([0, *instance_values]) * 1.12, max(0.4, max([0, *instance_values]) * 1.12))
    difference_extent = max(0.5, max([abs(value) for value in paired_values] or [0]) * 1.12)
    figure, axes = plt.subplots(len(datasets), 3, figsize=(22, 6.4 * len(datasets)),
                                squeeze=False, gridspec_kw={"width_ratios": [1.1, 2.4, 1.7]},
                                constrained_layout=True)
    for index, dataset in enumerate(datasets):
        macro, instance_axis, difference_axis = axes[index]
        prefix = dataset["budget"]["label"]
        values = [dataset["overall"]["methods"][method]["macro_mean_gap_percent"] for method in METHODS]
        if all(value is not None for value in values):
            bars = macro.bar(range(3), values, color=[COLORS[method] for method in METHODS], width=0.65)
            for bar, value in zip(bars, values):
                macro.annotate(f"{value:.2f}", (bar.get_x() + bar.get_width() / 2, value),
                               xytext=(0, 5), textcoords="offset points", ha="center", fontsize=10)
        else:
            macro.text(0.5, 0.5, "参照値と3手法の結果が揃う組がありません", ha="center",
                       transform=macro.transAxes, **message_font)
        macro.set_ylim(*macro_limits)
        macro.set_xticks(range(3), ["GA", "Periodic\nSA", "Entropy\nSA"])
        macro.set_ylabel("Mean gap to frozen reference (%)")
        macro.set_title(f"{prefix}\nEqual weight per instance", fontsize=12, pad=12)

        rows = [row for row in dataset["instances"] if row["seed_count"] and row["reference"]]
        positions = np.arange(len(rows))
        width = 0.24
        for offset, method in enumerate(METHODS):
            instance_axis.bar(positions + (offset - 1) * width,
                              [row["methods"][method]["mean_gap_percent"] for row in rows],
                              width=width, color=COLORS[method], label=NAMES[method])
        instance_axis.set_xticks(positions, [row["instance"] for row in rows], rotation=45, ha="right")
        instance_axis.set_ylabel("Mean gap (%)")
        instance_axis.set_ylim(*instance_limits)
        instance_axis.set_title("Instance means on matched seeds", fontsize=12, pad=12)
        instance_axis.legend(loc="upper left", frameon=False, fontsize=9)

        for y, row in enumerate(rows):
            pair = next(pair for pair in row["pairwise"]
                        if pair["method_a"] == "ga_periodic_sa" and pair["method_b"] == "ga_entropy_sa")
            # JSON uses a-b; the visual explicitly shows Entropy minus Periodic.
            differences = [-item["gap_difference_pp"] for item in pair["paired_seed_differences"]]
            jitter = np.linspace(-0.16, 0.16, len(differences)) if len(differences) > 1 else [0]
            difference_axis.scatter(differences, y + np.asarray(jitter), s=14,
                                    color="#8e98a4", alpha=0.55, edgecolors="none")
            difference_axis.scatter([-pair["mean_gap_difference_pp"]], [y], s=48,
                                    marker="D", color=COLORS["ga_entropy_sa"], edgecolors="white", linewidths=0.6, zorder=3)
        difference_axis.axvline(0, color="#555d66", linewidth=1, linestyle="--")
        difference_axis.set_xlim(-difference_extent, difference_extent)
        difference_axis.set_yticks(positions, [row["instance"] for row in rows])
        difference_axis.invert_yaxis()
        difference_axis.set_xlabel("Gap difference (percentage points)\nEntropy SA - Periodic SA; negative favors Entropy")
        difference_axis.set_title("Paired-seed differences and instance mean", fontsize=12, pad=12)
        for axis in axes[index]:
            axis.spines[["top", "right"]].set_visible(False)
            axis.set_axisbelow(True)
        macro.grid(axis="y", alpha=0.2)
        instance_axis.grid(axis="y", alpha=0.2)
        difference_axis.grid(axis="x", alpha=0.2)
    figure.suptitle("JSSP: GA / Periodic SA / Entropy SA\nComplete matched triplets; descriptive comparison, no confidence intervals", fontsize=17)
    try:
        for suffix in ("png", "svg"):
            with (output_dir / f"comparison.{suffix}").open("xb") as image:
                figure.savefig(image, format=suffix, dpi=220, facecolor="white")
    finally:
        plt.close(figure)


def compare(input_dirs: list[Path], output_dir: Path | None = None) -> dict[str, Any]:
    inputs = [resolve_path(path) for path in input_dirs]
    parent = ROOT / "visualizer/output/research_records"
    destination = resolve_path(output_dir) if output_dir is not None else parent
    if len(set(inputs)) != len(inputs):
        raise ValueError("同じ入力ディレクトリが複数回指定されています")
    if any(destination == path or destination.is_relative_to(path) for path in inputs):
        raise ValueError("比較結果の出力先は、入力実験ディレクトリの外に指定してください")
    datasets = [analyze_directory(path) for path in inputs]
    reference_versions: dict[str, dict[str, Any]] = defaultdict(dict)
    for dataset in datasets:
        for name, reference in dataset["references_snapshot"].items():
            if isinstance(reference, dict):
                signature = json_hash({key: reference.get(key) for key in ("value", "kind")})
                reference_versions[name][signature] = reference
    report = {
        "schema_version": 1, "generated_at": utc_now(), "methods": list(METHODS),
        "comparison_basis": "同じ問題・seedで3手法の成功記録が一意に揃う組だけを使用し、問題ごとに等重みの平均Gapを計算",
        "reference_source": "保存済みのmanifest.referencesだけを使用し、外部のBKS・設定ファイルは読み直さない",
        "reference_conflicts": {name: list(values.values()) for name, values in reference_versions.items() if len(values) > 1},
        "experiments": datasets,
    }
    if output_dir is None:
        output_dir = reserve_dated_directory(parent, "comparison")
    else:
        output_dir = destination
        output_dir.mkdir(parents=True, exist_ok=True)
    for name in ("comparison.json", "comparison.md", "comparison.png", "comparison.svg"):
        target = output_dir / name
        if target.is_symlink() or target.exists():
            raise ValueError(f"既存の比較記録があります。新しい保存先を指定するか、--output-dirを省略してください：{target}")
    report["output_directory"] = str(output_dir)
    write_json(output_dir / "comparison.json", report)
    with (output_dir / "comparison.md").open("x", encoding="utf-8") as handle:
        handle.write(markdown_report(report))
    render_plot(report, output_dir)
    return report


def main() -> int:
    parser = JapaneseArgumentParser(description="同じ問題・seedで3手法の結果が揃う組を比較します。異なる予算は分けて集計します。")
    parser.add_argument("--input-dir", nargs="+", required=True, help="比較する実験結果ディレクトリ（複数指定可）")
    parser.add_argument("--output-dir", help="比較JSON・説明文・図の保存先。省略時はvisualizer/output/research_recordsの日付別フォルダに保存します")
    arguments = parser.parse_args()
    try:
        report = compare([Path(path) for path in arguments.input_dir],
                         Path(arguments.output_dir) if arguments.output_dir else None)
        print(f"comparison.json・comparison.md・comparison.png・comparison.svgを保存しました: {report['output_directory']}")
        for dataset in report["experiments"]:
            quality = dataset["quality"]
            print(f"{dataset['budget']['label']}: 3手法の結果が揃った組は {quality['complete_triplets']} / {quality['expected_triplets']} 組です")
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(f"比較に失敗しました: {format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
