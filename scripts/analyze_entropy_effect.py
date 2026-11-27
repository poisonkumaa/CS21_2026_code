"""GA系5方式を同一問題・seedで照合し、集団Hと最良値の停滞を比較する。"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time
from itertools import product
from math import isfinite
from pathlib import Path
from statistics import mean, median
import sys
from time import perf_counter

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, json_hash, read_instance, read_json, success_errors, write_json
from research_records import JST, reserve_dated_directory


SEEDS = range(20)
GENERATIONS = range(100, 501, 10)
FLAT = 3_000
LIMIT = 30_000
DIFFICULTIES = ("toy", "easy", "medium", "hard")
FAMILY = {"ga": "ga", "periodic": "ga_periodic_sa", "stagnation": "ga_stagnation_sa",
          "h035": "ga_entropy_sa", "h0025": "ga_entropy_sa"}
PAIRS = [(h, other) for h in ("h035", "h0025") for other in ("stagnation", "periodic", "ga")]
SOURCES = {
    "original": {"difficulty_balanced_evaluations": {"ga": "ga", "periodic_sa": "periodic"},
                 "sa_trigger_evaluations": {"entropy_sa": "h035", "stagnation_sa": "stagnation"},
                 "sa_threshold_0025_original": {"entropy_sa": "h0025"}},
    "holdout": {"sa_only_controls_holdout": {"ga": "ga", "periodic_sa": "periodic"},
                "sa_threshold_035_holdout": {"entropy_sa": "h035"},
                "sa_threshold_0025_holdout": {"entropy_sa": "h0025", "stagnation_sa": "stagnation"}},
}


def has_recovery(history):
    anchor = history[0]
    previous = anchor
    for row in history[1:]:
        if row["best_makespan"] < previous["best_makespan"]:
            if previous["evaluations"] - anchor["evaluations"] >= FLAT:
                return True
            anchor = row
        previous = row
    return False


def metrics(r, optimum, method):
    history, budget = r["history"], r["budget"]
    complete = {p["generation"]: p for p in history if p["generation_complete"]}
    if not (set(GENERATIONS) <= complete.keys() and history[-1]["evaluations"] == LIMIT
            and history[-1]["best_makespan"] == r["result"]["makespan"]
            and all(isfinite(p["entropy_after_sa"]) and 0 <= p["entropy_after_sa"] <= 1 for p in history)
            and all(a["evaluations"] <= b["evaluations"] and a["best_makespan"] >= b["best_makespan"]
                    for a, b in zip(history, history[1:]))):
        raise ValueError("完了世代のH・最良解・評価回数の記録に不整合があります")
    counts = r.get("diagnostics", {}).get("trigger_counts", {})
    out = {
        "makespan": r["result"]["makespan"],
        "gap_pct": 100 * (r["result"]["makespan"] - optimum) / optimum,
        "mean_h_100_500": mean(complete[g]["entropy_after_sa"] for g in GENERATIONS),
        "final_h": history[-1]["entropy_after_sa"],
        "h_by_generation": [complete[g]["entropy_after_sa"] for g in range(0, 501, 10)],
        "recovery_observed": has_recovery(history),
        "sa_calls": budget["sa_calls"], "sa_evaluations": budget["sa_evaluations"],
        "elapsed_seconds": budget["elapsed_seconds"],
        "process_elapsed_seconds": r["execution"]["process_elapsed_seconds"],
        "gates": {k: counts[k] for k in ("stagnation_interval_eligible", "entropy_blocked_eligible")
                  if k in counts},
    }
    if method in ("stagnation", "h035"):
        # The gate labels depend on the configured threshold, including in the ungated control.
        events = [[e[k] for k in ("generation", "target_index", "entropy_before_sa", "evaluations_before",
                   "neighbor_evaluations", "accepted_moves", "accepted_worsening_moves", "global_best_after")]
                  for e in r["sa_events"]]
        out["trajectory_hash"] = json_hash([
            [{k: v for k, v in p.items() if k != "elapsed_seconds"} for p in history],
            events, r["chromosome"], r["schedule"], r["result"],
        ])
    return out


def load(directory, methods, trials, problems):
    src = ROOT / "results" / directory
    manifest, summary = read_json(src / "manifest.json"), read_json(src / "summary.json")
    n = manifest["run_count"]
    if (n != len(manifest["trial_plan"]) or n != summary["successful_runs"] or n != summary["total_runs"]
            or summary["failed_runs"] or sorted(manifest["experiment"]["seeds"]) != list(SEEDS)):
        raise ValueError(f"{directory}の試行計画と正常終了数を確認できません")
    inputs = {a["path"]: a["sha256"] for a in manifest["instances"]}
    configs = {a["path"]: a["sha256"] for a in manifest["configs"]}
    instances = {}
    for rel in manifest["experiment"]["instances"]:
        local = ROOT / rel
        instances[local.stem] = read_instance(local)
        expected = manifest["difficulty_catalog"]["instances"][local.stem]["sha256"]
        if file_hash(local) != expected:
            raise ValueError(f"問題 {local.stem} のファイルが計測時の版と異なります")
    settings = {}
    for plan in manifest["trial_plan"]:
        setting = Path(plan["config"].replace("\\", "/")).stem
        if setting not in methods:
            continue
        method = methods[setting]
        name = Path(plan["instance"].replace("\\", "/")).stem
        seed = plan["seed"]
        r = read_json(src / (plan["run_id"] + ".json"))
        meta, cfg = r["run_metadata"], r["config"]
        errors = success_errors(r, instances[name], expected_method=FAMILY[method], expected_seed=seed)
        cat, ref = manifest["difficulty_catalog"]["instances"][name], manifest["references"][name]
        if (errors or r["run_id"] != plan["run_id"] or r["execution"]["returncode"] != 0
                or r["validation"]["independent_schedule_check"] is not True
                or meta["config_sha256"] != configs[plan["config"]] or meta["config_path"] != plan["config"]
                or meta["binary_sha256"] != manifest["executable"]["sha256"]
                or meta["experiment_sha256"] != manifest["experiment_file"]["sha256"]
                or not (meta["instance_sha256"] == inputs[plan["instance"]] == cat["sha256"])
                or ref["kind"] != "optimal" or not (ref["value"] == ref["lower_bound"] == ref["upper_bound"])
                or cfg["method"] != FAMILY[method] or cfg["log_interval"] != 10
                or cfg["population_size"] != 40 or cfg["max_evaluations"] != LIMIT or r["budget"]["evaluations"] != LIMIT
                or r["result"]["termination_reason"] != "evaluation_limit" or cfg["time_limit_seconds"] != 0
                or (method in ("h035", "h0025") and cfg["entropy_threshold"] != {"h035": .35, "h0025": .025}[method])):
            raise ValueError(f"{directory}/{plan['run_id']} の入力・解・設定を照合できません。" + "、".join(errors))
        info = {"difficulty": cat["difficulty"], "optimum": ref["value"], "instance_sha256": cat["sha256"]}
        key = (name, seed, method)
        if problems.setdefault(name, info) != info or key in trials or cfg != settings.setdefault(method, cfg):
            raise ValueError(f"試行の重複または保存元間での入力の不一致があります：{key}")
        trials[key] = metrics(r, info["optimum"], method)
    return {"directory": directory, "manifest_sha256": file_hash(src / "manifest.json"),
            "binary_sha256": manifest["executable"]["sha256"],
            "configs_sha256": {Path(p.replace("\\", "/")).stem: sha for p, sha in configs.items()},
            "settings": settings,
            "reference_sha256": manifest["references_file"]["sha256"],
            "difficulty_catalog_sha256": manifest["difficulty_catalog_file"]["sha256"]}


def summarize_method(rows):
    avg = {field: mean(r[field] for r in rows) for field in
           ("gap_pct", "mean_h_100_500", "final_h", "sa_calls", "sa_evaluations", "elapsed_seconds",
            "process_elapsed_seconds")}
    return {**avg, "runs": len(rows), "recovery_observed_count": sum(r["recovery_observed"] for r in rows),
            "elapsed_seconds_median": median(r["elapsed_seconds"] for r in rows),
            "sum_elapsed_seconds": sum(r["elapsed_seconds"] for r in rows),
            "sum_gates": {k: sum(r["gates"].get(k, 0) for r in rows)
                          for k in sorted({k for r in rows for k in r["gates"]})},
            "mean_h_by_generation": [mean(point) for point in zip(*(r["h_by_generation"] for r in rows))]}


def lower_equal_higher(values):
    return [sum(x < 0 for x in values), sum(x == 0 for x in values), sum(x > 0 for x in values)]


def aggregate(names, trials):
    keys = list(product(names, SEEDS))
    methods = {m: summarize_method([trials[n, s, m] for n, s in keys]) for m in FAMILY}
    comparisons = {}
    for left, right in PAIRS:
        result = {}
        for field in ("gap_pct", "mean_h_100_500", "final_h", "recovery_observed"):
            differences = [trials[n, s, left][field] - trials[n, s, right][field] for n, s in keys]
            problem_d = [mean(trials[n, s, left][field] - trials[n, s, right][field] for s in SEEDS)
                         for n in names]
            result[field] = {"mean_difference": mean(differences),
                             "lower_equal_higher": lower_equal_higher(differences),
                             "problem_mean_lower_equal_higher": lower_equal_higher(problem_d)}
        comparisons[f"{left}-{right}"] = result
    return {"methods": methods, "pairs": comparisons}


def collect(cohort):
    trials, problems = {}, {}
    sources = [load(d, mapping, trials, problems) for d, mapping in SOURCES[cohort].items()]
    settings = {json_hash({k: v for k, v in cfg.items() if k not in ("method", "entropy_threshold")})
                for src in sources for cfg in src["settings"].values()}
    if (set(trials) != set(product(problems, SEEDS, FAMILY))
            or Counter(p["difficulty"] for p in problems.values()) != {d: 3 for d in DIFFICULTIES}
            or len({(s["reference_sha256"], s["difficulty_catalog_sha256"]) for s in sources}) != 1
            or len(settings) != 1):
        raise ValueError(f"{cohort}の5方式・4難易度各3問・20 seedが揃っていません")
    matches = sum(trials[n, s, "h035"]["trajectory_hash"] == trials[n, s, "stagnation"]["trajectory_hash"]
                  for n, s in product(problems, SEEDS))
    return {"sources": sources, "unique_runs": len(trials), "identity_035_vs_stagnation": matches,
            "groups": {g: aggregate([n for n, p in problems.items() if g == "all" or p["difficulty"] == g], trials)
                       for g in ("all", *DIFFICULTIES)},
            "instances": {n: {**p, **aggregate([n], trials)} for n, p in sorted(problems.items())}}


def main():
    parser = JapaneseArgumentParser(description="既存のGA系5方式の集団H・停滞・Gapを日付別の新規記録に保存します。")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(JST).date(),
                        help="記録日（YYYY-MM-DD、省略時は日本時間の本日）")
    args = parser.parse_args()
    try:
        started = datetime.now(JST)
        t0 = perf_counter()
        cohorts = {g: collect(g) for g in SOURCES}
        if cohorts["original"]["instances"].keys() & cohorts["holdout"]["instances"].keys():
            raise ValueError("元の問題集合と検証用集合に重複があります")
        report = {
            "schema_version": 1, "record_date": args.date.isoformat(), "analysis_started_jst": started.isoformat(),
            "analysis_script_sha256": file_hash(Path(__file__)),
            "analysis_seconds": perf_counter() - t0, "unique_runs": sum(c["unique_runs"] for c in cohorts.values()),
            "budget": LIMIT, "seeds": list(SEEDS), "h_generations": list(range(0, 501, 10)),
            "definitions": {
                "mean_h_100_500": "各完了世代のSA適用後Hを100〜500世代の10世代刻み41点で試行内平均した値。軸はGA世代数。",
                "final_h": "初期集団を含む総評価30,000回終了時に記録した集団H。未完の子集団は採用されず、現行集団のHを用いる。",
                "recovery_observed_count": "最良値が同一の保存行が3,000総評価以上離れ、その後に厳密改善を観測できた試行数。記録は10世代刻みのため下限。",
                "elapsed_seconds": "各試行のソルバー内部探索時間の平均秒。過去の同時負荷を含み得る。sum_elapsed_seconds は選んだ試行の経過秒の和。",
                "pairs": "各差は先頭方式から後の方式を引いた値。件数は小さい／等しい／大きいの順。",
            }, "cohorts": cohorts,
        }
        folder = reserve_dated_directory(ROOT / "results/research_records", "entropy_effects",
                                         when=datetime.combine(args.date, time(), JST))
        write_json(folder / "analysis.json", report)
        print(f"集計を保存しました。{folder / 'analysis.json'}")
        return 0
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"エントロピーの集計に失敗しました。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
