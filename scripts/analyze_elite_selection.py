"""事前計画に従い、エリート選択法を同じ問題・seed・評価回数で比較する。"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from datetime import datetime
from itertools import product
from math import isfinite
from pathlib import Path
from statistics import mean, median
import sys
from time import perf_counter

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_instance, read_json, resolve_path, success_errors, write_json
from research_records import JST, reserve_dated_directory

SOURCE = ROOT / "results/research_records/2026-11-20/entropy_elite_100k"
METHODS = ("periodic2", "fitness4", "random4", "entropy4", "trigger035", "ga", "sa")
CONTROLS = ("random4", "fitness4", "periodic2", "trigger035")
DIFFICULTIES = ("toy", "easy", "medium", "hard")
SEEDS = range(20, 40)
BEGIN, LIMIT, QUIET = 10_001, 100_001, 10_000
CHECKPOINTS = (40, 1_001, 5_001, *range(BEGIN, LIMIT + 1, 10_000))


def population_h(history, independent_check):
    complete = [row for row in history if row["generation_complete"]]
    if (not complete or complete[0]["evaluations"] != 40
            or any(row["generation"] != i for i, row in enumerate(complete))):
        raise ValueError("初期集団以降の全完了世代が記録されていません")
    ticks = [r["evaluations"] for r in complete]
    values = [r["entropy_after_sa"] for r in complete]
    end_h = history[-1]["entropy_after_sa"]
    if (any(a >= b for a, b in zip(ticks, ticks[1:])) or ticks[-1] > LIMIT
            or not all(isfinite(h) and 0 <= h <= 1 for h in [*values, end_h])):
        raise ValueError("集団Hまたは世代交代の評価番号が不正です")
    # Each committed population remains active on [its evaluation, the next commit).
    area = sum(h * max(0, stop - max(start, BEGIN))
               for h, start, stop in zip(values, ticks, [*ticks[1:], LIMIT]))
    average = area / (LIMIT - BEGIN)
    if independent_check:
        exact = mean(values[bisect_right(ticks, e) - 1] for e in range(BEGIN, LIMIT))
        if abs(exact - average) > 1e-12:
            raise ValueError("階段積分と各評価時点での集団Hの再計算が一致しません")
    return average, end_h, [values[bisect_right(ticks, e) - 1] for e in CHECKPOINTS]


def analyze_trial(raw, method, optimum, independent_check=False):
    history, budget, best = raw["history"], raw["budget"], raw["best_improvements"]
    ticks, scores = [r["evaluations"] for r in best], [r["makespan"] for r in best]
    if (not ticks or ticks[0] != 1 or ticks[-1] > LIMIT or any(a >= b for a, b in zip(ticks, ticks[1:]))
            or any(a <= b for a, b in zip(scores, scores[1:])) or scores[-1] < optimum
            or scores[-1] != raw["result"]["makespan"] or history[-1]["evaluations"] != LIMIT
            or any(r["best_makespan"] != scores[bisect_right(ticks, r["evaluations"]) - 1] for r in history)
            or budget["evaluations"] != budget["ga_evaluations"] + budget["sa_evaluations"]
            or budget["sa_calls"] != len(raw["sa_events"])):
        raise ValueError("評価配分・最良値の更新列・世代履歴・最終スコアが一致しません")
    gap = lambda score: 100 * (score - optimum) / optimum
    h, final_h, h_curve = (None, None, None) if method == "sa" else population_h(history, independent_check)
    band = raw.get("elite_selection_counts", {})
    if method in ("entropy4", "random4"):
        choices, gains = band["band_decisions"], band["strict_gain_over_first"]
        if (choices != 3 * history[-1]["generation"] or not 0 <= gains <= choices
                or (method == "random4" and gains != 0)):
            raise ValueError("順位帯での選択回数とエントロピーによる変更回数を照合できません")
    return {"makespan": scores[-1], "gap_pct": gap(scores[-1]), "mean_h": h, "final_h": final_h,
            "last_improvement_evaluation": ticks[-1], "late_stagnation": LIMIT - ticks[-1] >= QUIET,
            "recovery": any(b - a - 1 >= QUIET for a, b in zip(ticks, ticks[1:])),
            "sa_calls": budget["sa_calls"], "sa_evaluations": budget["sa_evaluations"],
            "band_decisions": band.get("band_decisions"), "strict_gain_over_first": band.get("strict_gain_over_first"),
            "elapsed_seconds": budget["elapsed_seconds"], "ga_seconds": budget["ga_seconds"],
            "sa_seconds": budget["sa_seconds"], "process_elapsed_seconds": raw["execution"]["process_elapsed_seconds"],
            "solver_process_elapsed_seconds": raw["execution"].get("solver_process_elapsed_seconds"),
            "h_curve": h_curve, "gap_curve": [gap(scores[bisect_right(ticks, e) - 1]) for e in CHECKPOINTS]}


def profile(rows):
    means = {key: mean(r[key] for r in rows) for key in (
        "gap_pct", "sa_calls", "sa_evaluations", "elapsed_seconds", "ga_seconds", "sa_seconds",
        "process_elapsed_seconds")}
    has_population = rows[0]["mean_h"] is not None
    band = [r for r in rows if r["band_decisions"] is not None]
    decisions = sum(r["band_decisions"] for r in band)
    gains = sum(r["strict_gain_over_first"] for r in band)
    return {**means, "runs": len(rows),
            "sum_band_decisions": decisions if band else None, "sum_strict_gain_over_first": gains if band else None,
            "strict_gain_fraction": gains / decisions if decisions else None,
            "mean_h": mean(r["mean_h"] for r in rows) if has_population else None,
            "final_h": mean(r["final_h"] for r in rows) if has_population else None,
            "late_stagnation_count": sum(r["late_stagnation"] for r in rows),
            "recovery_count": sum(r["recovery"] for r in rows),
            "sum_elapsed_seconds": sum(r["elapsed_seconds"] for r in rows),
            "solver_process_elapsed_seconds": (mean(r["solver_process_elapsed_seconds"] for r in rows)
                                              if all(r["solver_process_elapsed_seconds"] is not None for r in rows)
                                              else None),
            "median_elapsed_seconds": median(r["elapsed_seconds"] for r in rows),
            "mean_h_curve": [mean(v) for v in zip(*(r["h_curve"] for r in rows))] if has_population else None,
            "mean_gap_curve": [mean(v) for v in zip(*(r["gap_curve"] for r in rows))]}


def signs(values):
    return [sum(x < 0 for x in values), sum(x == 0 for x in values), sum(x > 0 for x in values)]


def summarize(names, records):
    keys = list(product(names, SEEDS))
    groups = {m: profile([records[n, s, m] for n, s in keys]) for m in METHODS}
    pairs = {}
    for control in CONTROLS:
        out = {}
        for field in ("gap_pct", "mean_h", "final_h", "recovery", "late_stagnation"):
            by_problem = [[records[n, s, "entropy4"][field] - records[n, s, control][field]
                           for s in SEEDS] for n in names]
            ds = [d for problem in by_problem for d in problem]
            # Eliminate floating-point tie ambiguity for equal sums of integer makespans.
            problem_differences = [mean(x) for x in by_problem]
            if field == "gap_pct":
                problem_differences = [sum(records[n, s, "entropy4"]["makespan"] -
                                           records[n, s, control]["makespan"] for s in SEEDS) for n in names]
            out[field] = {"mean_difference": mean(ds), "lower_equal_higher": signs(ds),
                          "problem_mean_lower_equal_higher": signs(problem_differences)}
        pairs[f"entropy4-{control}"] = out
    return {"methods": groups, "pairs": pairs}


def collect(folder):
    manifest = read_json(folder / "manifest.json")
    summary = read_json(folder / "summary.json")
    n = len(METHODS) * len(SEEDS) * 12
    if not (manifest["run_count"] == len(manifest["trial_plan"]) == summary["total_runs"]
            == summary["successful_runs"] == n and summary["failed_runs"] == 0
            and sorted(manifest["experiment"]["seeds"]) == list(SEEDS)):
        raise ValueError("予定した1,680試行の正常終了を確認できません")
    h_input = {i["path"]: i["sha256"] for i in manifest["instances"]}
    h_cfg = {c["path"]: c["sha256"] for c in manifest["configs"]}
    inputs, configs, fingerprint = {}, {}, {}
    for rel in manifest["experiment"]["instances"]:
        p = resolve_path(rel)
        inputs[p.stem] = read_instance(p)
        fingerprint[p.stem] = file_hash(p)
    config_hashes = {}
    for rel in manifest["experiment"]["configs"]:
        p = resolve_path(rel)
        configs[p.stem], config_hashes[p.stem] = read_json(p), file_hash(p)
    if set(configs) != set(METHODS):
        raise ValueError("比較計画の7方式と設定ファイルが一致しません")
    for m, policy in (("entropy4", "band_entropy"), ("random4", "band_random"), ("fitness4", "fitness")):
        cfg = configs[m]
        if (cfg.get("elite_selection", "fitness") != policy or cfg["elite_count"] != 4
                or cfg["method"] != "ga_periodic_sa" or cfg["sa_iterations"] != 200
                or cfg["sa_interval"] != 10 or cfg["population_size"] != 40):
            raise ValueError(f"{m}の事前設定が一致しません")
    normalized = [{k: v for k, v in configs[m].items() if k not in ("elite_selection", "elite_band_size")}
                  for m in ("entropy4", "random4", "fitness4")]
    if (not normalized[0] == normalized[1] == normalized[2] or configs["entropy4"]["elite_band_size"] != 4
            or configs["random4"]["elite_band_size"] != 4):
        raise ValueError("主要3方式で選択方式・順位帯以外の条件が一致しません")
    records, problems, starts, finishes = {}, {}, [], []
    for plan in manifest["trial_plan"]:
        name = Path(plan["instance"].replace("\\", "/")).stem
        method = Path(plan["config"].replace("\\", "/")).stem
        seed = plan["seed"]
        run_id = plan["run_id"]
        raw = read_json(folder / (run_id + ".json"))
        ref, cat = manifest["references"][name], manifest["difficulty_catalog"]["instances"][name]
        cfg, meta = raw["config"], raw["run_metadata"]
        family = configs[method]["method"]
        errors = success_errors(raw, inputs[name], expected_seed=seed, expected_method=family)
        if (errors or raw["run_id"] != run_id or raw["execution"]["returncode"] != 0
                or not raw["validation"].get("independent_schedule_check")
                or cfg["max_evaluations"] != LIMIT or cfg["time_limit_seconds"] != 0
                or cfg["log_best_improvements"] is not True or raw["budget"]["evaluations"] != LIMIT
                or (method != "sa" and cfg["log_interval"] != 1)
                or any(cfg.get(k, "fitness" if k == "elite_selection" else None) != v for k, v in configs[method].items())
                or raw["result"]["termination_reason"] != "evaluation_limit"
                or not (h_cfg[plan["config"]] == meta["config_sha256"] == config_hashes[method])
                or not (meta["instance_sha256"] == fingerprint[name] == h_input[plan["instance"]] == cat["sha256"])
                or meta["binary_sha256"] != manifest["executable"]["sha256"]
                or meta["experiment_sha256"] != manifest["experiment_file"]["sha256"]
                or ref["kind"] != "optimal" or not (ref["lower_bound"] == ref["value"] == ref["upper_bound"])):
            raise ValueError(f"{run_id}の入力・設定・予算・最終解の照合に失敗しました。" + "、".join(errors))
        key = (name, seed, method)
        if key in records:
            raise ValueError(f"試行が重複しています：{key}")
        problems[name] = {"optimum": ref["value"], "difficulty": cat["difficulty"],
                          "instance_sha256": fingerprint[name]}
        try:
            row = analyze_trial(raw, method, ref["value"], independent_check=seed == SEEDS.start)
        except ValueError as error:
            raise ValueError(f"{run_id}：{error}") from error
        records[key] = {"instance": name, "seed": seed, "method": method, "run_id": run_id, **row}
        starts.append(datetime.fromisoformat(raw["execution"]["started_at"]))
        finishes.append(datetime.fromisoformat(raw["execution"]["finished_at"]))
    if (set(records) != set(product(problems, SEEDS, METHODS))
            or Counter(p["difficulty"] for p in problems.values()) != {k: 3 for k in DIFFICULTIES}):
        raise ValueError("事前に定めた4難易度各3問題・20 seed・7方式の組が揃っていません")
    for name, seed in product(problems, SEEDS):
        allocation = {(records[name, seed, m]["sa_calls"], records[name, seed, m]["sa_evaluations"])
                      for m in ("entropy4", "random4", "fitness4")}
        if len(allocation) != 1:
            raise ValueError("主要3方式のSA発動回数・評価配分が揃っていません")
    protocol = resolve_path(manifest["experiment"]["configs"][0]).parent / "protocol.md"
    return {"schema_version": 1, "methods": list(METHODS), "seeds": list(SEEDS), "checkpoints": list(CHECKPOINTS),
            "checks": {"validated_schedules": len(records), "matched_sa_allocations_in_three_arms": len(problems) * len(SEEDS),
                       "independently_recomputed_h_integrals": len(problems) * (len(METHODS) - 1)},
            "source": {"directory": folder.name, "manifest_sha256": file_hash(folder / "manifest.json"),
                       "archive_path": (folder.relative_to(ROOT).as_posix() if folder.is_relative_to(ROOT)
                                        else str(folder)), "protocol_sha256": file_hash(protocol),
                       "experiment_sha256": manifest["experiment_file"]["sha256"],
                       "binary_sha256": manifest["executable"]["sha256"], "config_sha256": config_hashes,
                       "references_sha256": manifest["references_file"]["sha256"],
                       "difficulty_catalog_sha256": manifest["difficulty_catalog_file"]["sha256"]},
            "timing": {"workers": manifest.get("workers", 1), "trial_envelope_wall_seconds":
                       (max(finishes) - min(starts)).total_seconds(), **summary.get("timing", {})},
            "definitions": {"mean_h": "集団全体の世代交代直後のHを次の交代まで持続させ、評価10,001〜100,001の区間にわたり積分し区間長90,000で割った値。",
                            "final_h": "100,001評価での現行集団のH。単独SAの集団Hはnull。",
                            "gap_pct": "100 × (最良makespan − 公開最適値) / 公開最適値。",
                            "recovery": "連続10,000評価以上最良値を更新せず、その後厳密な改善を観測した試行。",
                            "late_stagnation": "終了前の連続10,000評価で最良値の更新なし。",
                            "pairs": "各差はentropy4から比較相手を引いた値。順序は小さい・等しい・大きい。",
                            "strict_gain_fraction": "シャッフル後の順位帯先頭候補から、すでに残すエリートと合わせたHが厳密に高い候補へ変更した割合。random4は常に先頭候補を採用。",
                            "timing": "elapsed_secondsはソルバー内部の探索秒、process_elapsed_secondsはランナーが測った起動・出力読込・検証を含む秒、solver_process_elapsed_secondsは起動から終了までの実測秒（旧記録はnull）。trial_envelope_wall_secondsは最初の試行開始から最後の試行終了まで。",
                            "curves": "各指定評価時点での厳密な最良値と直近完了世代の集団H。全方式でセル内の対象問題・seedを揃えた。"},
            "groups": {g: summarize([n for n, p in problems.items() if g == "all" or p["difficulty"] == g], records)
                       for g in ("all", *DIFFICULTIES)},
            "instances": {n: {**info, **summarize([n], records)} for n, info in sorted(problems.items())},
            "runs": [{k: v for k, v in r.items() if k not in ("gap_curve", "h_curve")}
                     for _, r in sorted(records.items())]}


def main():
    p = JapaneseArgumentParser(description="エリート選択実験の解品質・集団H・計算時間を集計します。")
    p.add_argument("--input", default=SOURCE, help="保存済み実験のフォルダ")
    args = p.parse_args()
    try:
        started = datetime.now(JST)
        begin = perf_counter()
        report = collect(resolve_path(args.input))
        report.update(record_date=started.date().isoformat(), analysis_script_sha256=file_hash(Path(__file__)),
                      analysis_started_jst=started.isoformat(),
                      analysis_finished_jst=datetime.now(JST).isoformat(), analysis_seconds=perf_counter() - begin)
        out = reserve_dated_directory(ROOT / "results/research_records", "entropy_elite_analysis", when=started)
        write_json(out / "analysis.json", report)
        print(f"エリート選択の対応比較を保存しました。{out / 'analysis.json'}")
        return 0
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"エリート選択の集計に失敗しました。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
