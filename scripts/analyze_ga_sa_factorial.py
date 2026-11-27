"""11月25日の4条件・固定時間延長を元の工程表と突き合わせて対応集計する。"""
from __future__ import annotations

import csv
from itertools import product
from pathlib import Path
import sys

import numpy as np

from analyze_elite_selection import analyze_trial
from cli_ja import JapaneseArgumentParser
from common import ROOT, chromosome_errors, file_hash, read_instance, read_json, success_errors, write_json

DAY = ROOT / "results/research_records/2026-11-25"
PREVIOUS = ROOT / "results/research_records/2026-11-24/friday_new_instances/manifest.json"
GA = ("ga_entropy4", "ga_random4")
HYBRID = ("entropy4", "random4")
NBOOT = 20_000
RNG = 112427


def require(ok, message):
    if not ok:
        raise ValueError(message)


def collect(folder, methods, seeds, timed, baseline):
    path = folder / "manifest.json"
    plan, summary = read_json(path), read_json(folder / "summary.json")
    names = [Path(p).stem for p in baseline["experiment"]["instances"]]
    expected = set(product(names, seeds, methods))
    require(plan["run_count"] == summary["total_runs"] == summary["successful_runs"] == len(expected)
            and summary["failed_runs"] == 0, f"完了試行数が計画と異なります {folder}")
    require(plan["experiment"]["instances"] == baseline["experiment"]["instances"]
            and plan["experiment"]["seeds"] == list(seeds), "問題・seedが計画と異なります")
    for artifact in [plan["executable"], plan["experiment_file"], plan["references_file"],
                     plan["difficulty_catalog_file"], *plan["configs"], *plan["instances"]]:
        require(file_hash(Path(artifact["path"])) == artifact["sha256"], f"原本ハッシュが一致しません {artifact['path']}")
    require(plan["executable"]["sha256"] == baseline["executable"]["sha256"]
            and plan["instances"] == baseline["instances"] and plan["references"] == baseline["references"],
            "前回とソルバー・問題・参照値が異なります")
    if timed:
        require(plan["workers"] == 1, "固定時間実験が逐次実行されていません")
    inputs = {a["path"]: read_instance(Path(a["path"])) for a in plan["instances"]}
    hashes = {a["path"]: a["sha256"] for a in [*plan["configs"], *plan["instances"]]}
    configs = {a["path"]: read_json(Path(a["path"])) for a in plan["configs"]}
    for file, cfg in configs.items():
        variant = Path(file).stem
        control = variant.removeprefix("ga_")
        original_dir = "2026-11-24_friday_equal_time" if timed else "2026-11-20_entropy_selection"
        original = read_json(ROOT / "configs" / original_dir / (control + ".json"))
        if variant in GA:
            original["method"] = "ga"
        require(cfg == original, f"比較条件に予定外の変更があります {variant}")
    rows = {}
    for item in plan["trial_plan"]:
        variant, seed = item["variant"], item["seed"]
        name = Path(item["instance"]).stem
        key = (name, seed, variant)
        require(key in expected and key not in rows, f"計画外または重複の試行です {key}")
        run_id = item["run_id"]
        record = read_json(folder / (run_id + ".json"))
        meta, budget, result = record["run_metadata"], record["budget"], record["result"]
        raw = folder / "raw" / (run_id + ".json")
        require(file_hash(raw) == meta["raw_sha256"] and
                all(record.get(k) == val for k, val in read_json(raw).items()), f"生ログ不一致 {run_id}")
        cfg = configs[item["config"]]
        require(meta["binary_sha256"] == plan["executable"]["sha256"]
                and meta["experiment_sha256"] == plan["experiment_file"]["sha256"]
                and meta["config_sha256"] == hashes[item["config"]]
                and meta["instance_sha256"] == hashes[item["instance"]]
                and meta["variant"] == variant and meta["requested_seed"] == seed
                and record["run_id"] == run_id and record["execution"]["returncode"] == 0
                and all(record["config"].get(k) == v for k, v in cfg.items()), f"測定条件の不一致 {key}")
        instance = inputs[item["instance"]]
        errors = success_errors(record, instance, expected_seed=seed, expected_method=cfg["method"])
        require(not errors, f"工程表が不正です {key} {errors}")
        errors = chromosome_errors(record, instance)
        require(not errors, f"染色体の独立復号に失敗しました {key} {errors}")
        ref = plan["references"][name]
        require(ref["lower_bound"] == ref["value"] == ref["upper_bound"] and ref["kind"] == "optimal",
                f"既知最適値を確認できません {name}")
        row = dict(problem=name, difficulty=plan["difficulty_catalog"]["instances"][name]["difficulty"],
                   seed=seed, variant=variant, run_id=run_id, source=folder.name, optimum=ref["value"],
                   makespan=result["makespan"], gap=100 * (result["makespan"] - ref["value"]) / ref["value"],
                   **{k: budget[k] for k in ("evaluations", "ga_evaluations", "sa_evaluations",
                                              "sa_calls", "elapsed_seconds")}, generations=result["generations"])
        require(row["gap"] >= 0 and budget["evaluations"] == budget["ga_evaluations"] + budget["sa_evaluations"],
                f"最適値または評価予算の不整合 {key}")
        if timed:
            require(result["termination_reason"] == "time_limit" and cfg["time_limit_seconds"] == 3
                    and cfg["max_evaluations"] == 0 and budget["elapsed_seconds"] >= 3, f"3秒の停止条件不一致 {key}")
        else:
            goal = (100001, 0, 0) if variant in GA else (64401, 35600, 178)
            require(result["termination_reason"] == "evaluation_limit" and
                    (budget["ga_evaluations"], budget["sa_evaluations"], budget["sa_calls"]) == goal,
                    f"固定評価数またはSA発動数が一致しません {key}")
            trial = analyze_trial(record, variant.removeprefix("ga_"), ref["value"])
            row["mean_h"] = trial["mean_h"]
        rows[key] = row
    require(set(rows) == expected, "対応する問題・seed・方式が不足しています")
    return rows, {"manifest_sha256": file_hash(path), "timing": summary["timing"]}


def effects(rows, names, seeds, methods, contrasts):
    # 固定問題内の同一seedを全条件で同時に引き直す。問題間では別々に再標本化。
    draws = np.random.default_rng(RNG).integers(len(seeds), size=(NBOOT, len(names), len(seeds)))
    problem_index = np.arange(len(names))[None, :, None]
    metrics = ["gap", "elapsed_seconds", "evaluations", "ga_evaluations", "sa_evaluations", "sa_calls", "generations"]
    if "mean_h" in next(iter(rows.values())):
        metrics.append("mean_h")
    averages = {m: {k: float(np.mean([rows[n, s, m][k] for n in names for s in seeds]))
                    for k in metrics} for m in methods}
    outcomes = {}
    for label, terms in contrasts.items():
        # 先に整数makespanの線形対比を計算し、差が厳密にゼロの組を保持する。
        cost = np.array([[sum(sign * rows[n, s, m]["makespan"] for m, sign in terms)
                          for s in seeds] for n in names])
        optima = np.array([rows[n, seeds[0], methods[0]]["optimum"] for n in names])
        difference = cost * 100.0 / optima[:, None]
        boot = difference[problem_index, draws].mean(axis=(1, 2))
        def counts(arr):
            return [int((arr < 0).sum()), int((arr == 0).sum()), int((arr > 0).sum())]
        outcomes[label] = {"diff": float(difference.mean()), "ci95": np.quantile(boot, [.025, .975]).tolist(),
                           "lower_equal_higher_pairs": counts(cost), "lower_equal_higher_problems": counts(cost.sum(axis=1))}
    return {"conditions": averages, "contrasts": outcomes}


def main():
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["factorial", "time"], help="4条件比較または3秒比較")
    parser.add_argument("--out", type=Path, help="新規の保存先フォルダ")
    args = parser.parse_args()
    timed = args.mode == "time"
    seeds = list(range(2026113000, 2026113005 if timed else 2026113015))
    baseline = read_json(PREVIOUS)
    names = [Path(p).stem for p in baseline["experiment"]["instances"]]
    folders = [(DAY/"equal_time_8", HYBRID)] if timed else [(DAY/"all_pairs_extension", HYBRID), (DAY/"ga_only_factorial", GA)]
    methods = HYBRID if timed else (*HYBRID, *GA)
    contrasts = {"h_with_sa": [(HYBRID[0], 1), (HYBRID[1], -1)]}
    if not timed:
        contrasts.update(h_without_sa=[(GA[0], 1), (GA[1], -1)], sa_with_h=[(HYBRID[0], 1), (GA[0], -1)],
                         sa_with_random=[(HYBRID[1], 1), (GA[1], -1)],
                         interaction=[(HYBRID[0], 1), (HYBRID[1], -1), (GA[0], -1), (GA[1], 1)])
    rows, timing = {}, {}
    for folder, group in folders:
        batch_rows, timing[folder.name] = collect(folder, group, seeds, timed, baseline)
        rows.update(batch_rows)
    stats = dict(overall=effects(rows, names, seeds, methods, contrasts),
                 by_problem={n: effects(rows, [n], seeds, methods, contrasts) for n in names}, sources=timing,
                 problems=names, seeds=seeds, trials=len(rows), blocks=len(names)*len(seeds),
                 bootstrap={"resamples": NBOOT, "seed": RNG, "unit": "固定問題内の対応する全条件のseed"})
    out = args.out or DAY / ("equal_time_8_analysis" if timed else "ga_sa_factorial")
    out.mkdir(parents=True, exist_ok=False)
    write_json(out/"analysis.json", stats)
    with (out/"runs.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(next(iter(rows.values()))))
        writer.writeheader()
        writer.writerows(rows[k] for k in sorted(rows))
    with (out/"paired_blocks.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["problem", "seed", "optimum", *methods, *[k+"_gap_pp" for k in contrasts]])
        for name, seed in product(names, seeds):
            opt = rows[name, seed, methods[0]]["optimum"]
            scores = {m: rows[name, seed, m]["makespan"] for m in methods}
            writer.writerow([name, seed, opt, *scores.values(),
                             *[100*sum(sign*scores[m] for m, sign in terms)/opt for terms in contrasts.values()]])
    print(f"{len(rows)}試行を検証し、{stats['blocks']}組の対応差を保存しました {out}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError) as exc:
        sys.exit(f"照合・集計に失敗しました。{exc}")
