"""単独SAと保存集団v2の性能計測を原本から照合し、比較可能な履歴を取り出す。"""

from collections import defaultdict
from math import isclose
from itertools import product
from pathlib import Path
from statistics import mean

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, json_hash, read_instance, read_json, resolve_path, success_errors, write_json


OLD = ROOT / "results/research_records/2026-11-24"
METHODS = ("single_sa", "v2_entropy", "v2_random")
PROBLEMS = ("la37", "dmu03", "dmu13")
SEEDS = tuple(range(100, 105))
GRID = set(product(PROBLEMS, SEEDS, METHODS))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def method_name(config):
    if config["method"] == "sa":
        return "single_sa"
    require(config["method"] == "elite_pool_sa"
            and config["archive_update_rule"] == "band_selected_only_v2", "v2の更新規則と異なります。")
    return {"band_entropy": "v2_entropy", "band_random": "v2_random"}[config["archive_selection"]]


def verify_folder(folder, variant_filter=None):
    manifest = read_json(folder / "manifest.json")
    source_hash = file_hash(folder / "manifest.json")
    input_files = {item["path"]: item for item in manifest["instances"]}
    config_files = {item["path"]: item for item in manifest["configs"]}
    for item in [*input_files.values(), *config_files.values(), manifest["executable"],
                 manifest["references_file"], manifest["experiment_file"]]:
        require(file_hash(resolve_path(item["path"])) == item["sha256"], f"入力のSHA-256が異なります。{item['path']}")
    inputs = {name: read_instance(resolve_path(name)) for name in input_files}
    rows = []
    for t in manifest["trial_plan"]:
        if variant_filter and t["variant"] not in variant_filter:
            continue
        fullpath = folder / (t["run_id"] + ".json")
        checked = read_json(fullpath)
        meta = checked["run_metadata"]
        rawfile = folder / meta["raw_result"]
        require(file_hash(rawfile) == meta["raw_sha256"], f"生ログのSHA-256が異なります。{rawfile}")
        raw = read_json(rawfile)
        require(all(checked.get(k) == v for k, v in raw.items()), f"ランナー結果と生ログが一致しません。{fullpath}")
        cfg = raw["config"]
        method = method_name(cfg)
        budget = cfg["max_evaluations"]
        problem = Path(t["instance"]).stem
        ref = manifest["references"][problem]
        require(ref["kind"] == "optimal" and ref["lower_bound"] == ref["upper_bound"] == ref["value"],
                f"参照最適値の上下界が一致しません。{problem}")
        require(meta["instance_sha256"] == input_files[t["instance"]]["sha256"]
                and meta["config_sha256"] == config_files[t["config"]]["sha256"]
                and meta["binary_sha256"] == manifest["executable"]["sha256"]
                and meta["experiment_sha256"] == manifest["experiment_file"]["sha256"]
                and checked["run_id"] == t["run_id"] and meta["variant"] == t["variant"],
                f"試行の出所記録が一致しません。{fullpath}")
        errors = success_errors(checked, inputs[t["instance"]], expected_seed=t["seed"], expected_method=cfg["method"])
        require(not errors and checked["validation"]["independent_chromosome_decode"]
                and checked["validation"]["independent_schedule_check"] and checked["execution"]["returncode"] == 0,
                f"工程表・独立復号・実行記録を確認できません。{fullpath} {'、'.join(errors)}")
        require(raw["result"]["termination_reason"] == "evaluation_limit"
                and raw["budget"]["evaluations"] == budget and cfg["time_limit_seconds"] == 0
                and not cfg["stop_at_lower_bound"] and cfg.get("plateau_patience_evaluations", 0) == 0,
                f"固定評価予算の条件が一致しません。{fullpath}")
        history = [(r["evaluations"], r["makespan"]) for r in raw["best_improvements"]]
        best = raw["result"]["makespan"]
        require(history[0][0] == 1 and history[-1][0] <= budget and history[-1][1] == best >= ref["value"]
                and all(i < j and va > vb for (i, va), (j, vb) in zip(history, history[1:])),
                f"厳密な最良更新履歴が不正です。{fullpath}")
        require(raw["budget"]["elapsed_seconds"] > 0, f"探索時間を確認できません。{fullpath}")
        events = raw["best_improvements"]
        require(all(0 <= event["elapsed_seconds"] <= raw["budget"]["elapsed_seconds"] for event in events)
                and all(a["elapsed_seconds"] <= b["elapsed_seconds"] for a, b in zip(events, events[1:])),
                f"改善時刻が探索時間の範囲または記録順と一致しません。{fullpath}")
        if method == "single_sa":
            require(len(raw["sa_events"]) == 1
                    and raw["sa_events"][0]["neighbor_evaluations"] == budget - 1
                    and isclose(raw["sa_events"][0]["initial_temperature"], 10.)
                    and isclose(raw["sa_events"][0]["final_temperature"], .01),
                    f"単独SAの全予算冷却の開始・終了温度または近傍回数が異なります。{fullpath}")
            require(raw["budget"]["sa_evaluations"] == budget and raw["budget"]["ga_evaluations"] == 0
                    and raw["diagnostics"]["cooling_schedule"] == "geometric_budget"
                    and cfg.get("sa_cooling_evaluations", 0) in (0, budget),
                    f"単独SAの評価内訳か冷却が不正です。{fullpath}")
        else:
            pool = raw["elite_pool"]
            require(pool["initial_evaluations"] == 4040
                    and pool["initial_candidate_evaluations"] + pool["sa_neighbor_evaluations"]
                    + pool["child_evaluations"] == budget, f"v2の初期化か評価内訳が一致しません。{fullpath}")
        normalized_config = {k: v for k, v in cfg.items() if k not in {"max_evaluations", "log_interval", "pool_compact_log"}}
        rows.append({"effective_search_sha256": json_hash(normalized_config), "method": method, "problem": problem, "seed": t["seed"], "budget": budget,
                     "run": fullpath.relative_to(ROOT).as_posix(), "raw_sha256": meta["raw_sha256"],
                     "manifest_sha256": source_hash, "input_sha256": meta["instance_sha256"],
                     "config_sha256": meta["config_sha256"], "binary_sha256": meta["binary_sha256"],
                     "reference": ref["value"], "makespan": best, "gap_pct": 100 * (best - ref["value"]) / ref["value"],
                     "search_seconds": raw["budget"]["elapsed_seconds"], "strict_improvements": history,
                     "initial_state": raw.get("elite_pool", {}).get("initial_state", {}).get("fingerprint")})
    return rows


def summarize(rows):
    by_budget = defaultdict(dict)
    for r in rows:
        key = (r["problem"], r["seed"], r["method"])
        group = by_budget[r["budget"]]
        require(key not in group, f"同一予算・条件で試行が重複しました。{key}")
        group[key] = r
    require(100000 in by_budget, "基準となる100,000評価がありません。")
    baseline = by_budget[100000]
    result = {}
    for budget, runs in sorted(by_budget.items()):
        require(runs.keys() == GRID, f"{budget:,}評価の問題・seed・方式に過不足があります。")
        stats = {}
        for method in METHODS:
            sample = [r for (_, _, m), r in runs.items() if m == method]
            paired = [r["makespan"] - runs[r["problem"], r["seed"], "single_sa"]["makespan"] for r in sample]
            stats[method] = {"problem_mean_gap_pct": {p: mean(r["gap_pct"] for r in sample if r["problem"] == p) for p in PROBLEMS},
                             "mean_gap_pct": mean(r["gap_pct"] for r in sample), "search_seconds_mean": mean(r["search_seconds"] for r in sample),
                             "wins_ties_losses_vs_sa": [sum(v < 0 for v in paired), sum(v == 0 for v in paired), sum(v > 0 for v in paired)]}
        for (p, seed, m), current in runs.items():
            prior = baseline[p, seed, m]
            require(current["input_sha256"] == prior["input_sha256"] and current["reference"] == prior["reference"]
                    and current["effective_search_sha256"] == prior["effective_search_sha256"],
                    f"長時間試行と100,000評価の問題・参照値・実効探索設定が異なります。{p}")
            if m == "single_sa":
                continue
            require(current["initial_state"] == baseline[p, seed, "v2_entropy"]["initial_state"],
                    f"v2の初期状態が一致しません。{p}, {seed}")
            for smaller in by_budget:
                if smaller >= budget:
                    continue
                other = by_budget[smaller][p, seed, m]
                require([t for t in current["strict_improvements"] if t[0] <= smaller] == other["strict_improvements"],
                        f"v2の{smaller:,}評価までの厳密改善履歴が一致しません。{p}, {seed}, {m}")
        result[str(budget)] = stats
    return result


def main():
    p = JapaneseArgumentParser(description=__doc__)
    p.add_argument("--long", nargs="+", type=Path, default=[], help="長時間試行を実行したランナー保存先。複数可。")
    p.add_argument("--output", type=Path, required=True, help="新規の照合記録JSON")
    p.add_argument("--include-histories", action="store_true", help="厳密な改善時点・makespanを出力に含める")
    args = p.parse_args()
    try:
        rows = verify_folder(OLD / "elite_sa_pilot", {"single_sa"})
        rows += verify_folder(OLD / "archive_update_v2_diagnostic", {"v2_entropy", "v2_random"})
        for name in args.long:
            rows += verify_folder(resolve_path(name))
        summary = summarize(rows)
        for r in rows:
            r["strict_history_points"] = len(r["strict_improvements"])
            if not args.include_histories:
                del r["strict_improvements"]
        out = resolve_path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        write_json(out, {"verified_trials": len(rows), "methods": METHODS, "seeds": SEEDS, "problems": PROBLEMS,
                         "summary": summary, "trials": rows})
        print(f"{len(rows)}試行の原本・工程表・厳密な改善履歴を照合しました。{out}")
    except (KeyError, ValueError, OSError, TypeError) as e:
        raise SystemExit("原本照合に失敗しました。" + format_error(e)) from e


if __name__ == "__main__":
    main()
