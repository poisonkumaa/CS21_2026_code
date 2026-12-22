"""全対Hと最長経路上の機械隣接対によるHの比較を照合し、対応差を保存する。"""
from __future__ import annotations

import csv
import json
from itertools import product
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
import sys

import numpy as np

from analyze_elite_selection import analyze_trial
from cli_ja import format_error
from common import chromosome_errors, read_instance, success_errors
from friday_critical_transfer.analyze import without_runtime

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "results/research_records/2026-12-08/critical_vs_all"
OLD = ROOT / "results/research_records/2026-11-24/friday_critical_transfer"
PREVIOUS = ROOT / "results/research_records/2026-11-25/all_pairs_extension"
DEST = SOURCE.parent / "critical_vs_all_analysis"
METHODS = {"all": "entropy4", "limited": "critical4"}
COHORTS = {"old5": OLD, "new15": SOURCE}


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_csv(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def collect():
    prior = read(PREVIOUS / "manifest.json")
    original = {(Path(r["instance"]).stem, r["seed"]): r["run_id"] for r in prior["trial_plan"] if r["variant"] == "entropy4"}
    frozen = read(ROOT / "configs/2026-11-24_friday_critical_transfer/frozen_inputs.json")
    previous_binary = frozen["build/2026-11-24_friday_critical_entropy/jssp.exe"]
    expected_names = [Path(p).stem for p in prior["experiment"]["instances"]]
    seeds_by_cohort = {"new15": prior["experiment"]["seeds"], "old5": list(range(2026112700,2026112705))}
    require(not set(seeds_by_cohort["new15"]) & set(seeds_by_cohort["old5"]), "2期間のseedが重複しています。")
    pairs, audit, timing = [], [], {}
    for cohort, source in COHORTS.items():
        manifest = read(source / "manifest.json")
        summary = read(source / "summary.json")
        require(summary["failed_runs"] == 0 and summary["successful_runs"] == manifest["run_count"], "失敗または未完了の試行があります。")
        require(manifest["executable"]["sha256"] == previous_binary, "実験バイナリが以前と異なります。")
        timing[cohort] = summary["timing"]["batch_wall_seconds"]
        lookup = {}
        for spec in manifest["trial_plan"]:
            method = spec["variant"]
            if method not in METHODS.values():
                continue
            run_id = spec["run_id"]
            name = Path(spec["instance"]).stem
            seed = spec["seed"]
            key = (name, seed, method)
            run = read(source / (run_id + ".json"))
            meta = run["run_metadata"]
            require(key not in lookup and (run["instance"]["name"],run["seed"],meta["variant"]) == key, "問題・seed・方式の対応が不正です。")
            require(meta["config_sha256"] == frozen[Path(spec["config"]).relative_to(ROOT).as_posix()], "選抜設定が旧実験と異なります。")
            reference = manifest["references"][name]
            require(reference["kind"] == "optimal", "対応する公開最適値がありません。")
            budget = run["budget"]
            require([budget[k] for k in ("evaluations","ga_evaluations","sa_evaluations","sa_calls")] == [100001,64401,35600,178], "GAまたはSAの評価配分が異なります。")
            require(run["validation"]["valid"] and run["validation"]["independent_schedule_check"], "工程表の検証結果が異常です。")
            if cohort == "new15":
                instance = read_instance(Path(spec["instance"]))
                require(not success_errors(run,instance,expected_seed=seed,expected_method="ga_periodic_sa") and
                        not chromosome_errors(run,instance), f"最終工程表を独立検証できません：{run_id}")
                if method == "entropy4":
                    previous_id = original[name, seed]
                    require(without_runtime(read(source/"raw"/(run_id+".json"))) ==
                            without_runtime(read(PREVIOUS/"raw"/(previous_id+".json"))),
                            f"全対Hの再実行で時間以外の出力が異なります：{run_id}")
                    audit.append(dict(problem=name,seed=seed,current_run=run_id,previous_run=previous_id))
            trial = analyze_trial(run, "entropy4", reference["value"])
            lookup[key] = dict(run_id=run_id, makespan=trial["makespan"], gap=trial["gap_pct"], h=trial["mean_h"],
                               seconds=trial["elapsed_seconds"], optimum=reference["value"])
        seeds = seeds_by_cohort[cohort]
        require(set(lookup) == set(product(expected_names, seeds, METHODS.values())), "計画した全対応組が揃っていません。")
        for name, seed in product(expected_names, seeds):
            row = dict(cohort=cohort,problem=name,difficulty=manifest["difficulty_catalog"]["instances"][name]["difficulty"],seed=seed)
            for label, method in METHODS.items():
                record = lookup[name, seed, method]
                row["optimum"] = record["optimum"]
                for k in ("run_id","makespan","gap","h","seconds"):
                    row[f"{label}_{k}"] = record[k]
            row["gap_diff_pt"] = (row["limited_makespan"] - row["all_makespan"]) * 100 / row["optimum"]
            row["h_diff"] = row["limited_h"] - row["all_h"]
            pairs.append(row)
    require(len(audit) == len(original) == 120, "照合した旧全対Hの試行数が一致しません。")
    return expected_names, pairs, audit, timing


def summarize(pairs, names, rng):
    groups = [[r for r in pairs if r["problem"] == n] for n in names]
    deltas = np.array([[r["gap_diff_pt"] for r in group] for group in groups])
    avg = np.zeros(20000)
    for values in deltas:
        avg += rng.choice(values, size=(len(avg),len(values))).mean(axis=1) / len(names)
    ci = np.quantile(avg,[.025,.975])
    sums = [sum(r["limited_makespan"]-r["all_makespan"] for r in group) for group in groups]
    res = dict(n=len(pairs),diff=float(deltas.mean()),ci_low=float(ci[0]),ci_high=float(ci[1]),
               limited_wins=int((deltas<0).sum()),ties=int((deltas==0).sum()),all_wins=int((deltas>0).sum()),
               problems_limited=sum(x<0 for x in sums),problems_tie=sum(x==0 for x in sums),problems_all=sum(x>0 for x in sums))
    for label in METHODS:
        for k in ("gap","h","seconds"):
            res[f"{label}_{k}"] = mean(mean(r[f"{label}_{k}"] for r in group) for group in groups)
    return res


def main():
    if DEST.exists():
        raise ValueError(f"既に集計済みです。出力先を確認してください：{DEST}")
    names, pairs, audit, timing = collect()
    rng = np.random.default_rng(20261208)
    summaries = []
    for cohort in ("new15","old5","pooled20"):
        subset = [r for r in pairs if cohort == "pooled20" or r["cohort"] == cohort]
        for name in ["ALL", *names]:
            local = subset if name == "ALL" else [r for r in subset if r["problem"]==name]
            summaries.append(dict(cohort=cohort,problem=name, **summarize(local, names if name=="ALL" else [name],rng)))
    with TemporaryDirectory(dir=SOURCE.parent) as temp:
        stage = Path(temp) / "analysis"
        stage.mkdir()
        write_csv(stage/"paired.csv",pairs)
        write_csv(stage/"summary.csv",summaries)
        write_csv(stage/"reproduction.csv",audit)
        (stage/"analysis.json").write_text(json.dumps(dict(problems=names,summary=summaries,timing=timing,
                 reproduced_full_h=len(audit),bootstrap=dict(draws=20000,seed=20261208,unit="各問題内の対応seed")),
                 ensure_ascii=False,indent=2),encoding="utf-8")
        stage.rename(DEST)
    print(f"対応比較の保存先：{DEST}")


if __name__ == "__main__":
    try:
        main()
    except (OSError,KeyError,ValueError) as error:
        sys.exit("対応比較を集計できませんでした。" + format_error(error))

