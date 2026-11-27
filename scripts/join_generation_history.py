"""同一の探索経路について、元ログと観測再生の40個体平均Gapを結合する。"""
import csv
import gzip
from itertools import zip_longest
from math import isclose
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_json, write_json

DAY = ROOT / "results/research_records/2026-11-25"
METRICS = ("best_gap_pct", "population_h", "population_mean_gap_pct")
CHECKPOINTS = (0, 1, 2, 5, 10, 15, 16, 20, 50, 100, 250, 500, 519, 894, 1000, 1500, 1687, 1787)


def join(data, replay, out):
    started = perf_counter()
    output_names = ("run_generation_history.csv.gz", "population_gap_curves.csv.gz", "checkpoints.csv", "join_verification.json")
    out.mkdir(parents=True, exist_ok=True)
    if any((out / n).exists() for n in output_names):
        raise ValueError("既存の記録があります。別の出力先を指定してください。")
    base_path, obs_path = data / "base_history.csv.gz", replay / "population_means.csv.gz"
    main_hash = file_hash(base_path)
    if main_hash != read_json(data / "base_verification.json")["history_sha256"]:
        raise ValueError("抽出時と原本の指紋が一致しません")
    reference = read_json(replay/"verification.json")
    replay_hash = file_hash(obs_path)
    if reference["verified_runs"] != 240 or reference["row_count"] != 429360 or reference["history_sha256"] != replay_hash:
        raise ValueError("観測再生の検証件数または履歴ファイルの指紋が異なります")
    methods = ("entropy4", "random4")
    all_sums, counts, base_ids = {}, {}, set()
    num = 0
    with TemporaryDirectory(dir=out) as folder:
        temp = Path(folder)
        with gzip.open(base_path, "rt", encoding="utf-8", newline="") as a, gzip.open(obs_path, "rt", encoding="utf-8-sig", newline="") as b, gzip.open(temp/output_names[0], "wt", encoding="utf-8", newline="",compresslevel=5) as dest:
            x, y = csv.DictReader(a), csv.DictReader(b)
            extra = ("generation_complete", "population_size", "population_makespan_sum", "population_mean_gap_pct")
            writer = csv.DictWriter(dest, fieldnames=[*x.fieldnames, *extra])
            writer.writeheader()
            for left, right in zip_longest(x, y):
                if not left or not right or any(left[f] != right[f] for f in ("run_id", "generation", "evaluations")):
                    raise ValueError("元ログと観測ログの対応行が一致しません")
                run = left["run_id"]
                gen, opt, amount = int(left["generation"]), int(left["optimum"]), int(right["population_makespan_sum"])
                avg = 100 * (amount - 40 * opt) / (40 * opt)
                is_complete = left["phase"] != "terminal_partial"
                if (int(right["population_size"]) != 40 or bool(int(right["generation_complete"])) != is_complete or
                        not isclose(avg, float(right["population_mean_gap_pct"]), abs_tol=1e-11) or amount < 40 * int(left["best_makespan"])):
                    raise ValueError(f"40個体の平均Gapまたは世代の確定状態が異なります {run} {gen}")
                if is_complete:
                    key = (left["problem"], left["method"])
                    if key not in all_sums:
                        all_sums[key] = np.zeros((1788, 3)); counts[key] = np.zeros(1788,dtype=int)
                    all_sums[key][gen] += [float(left["best_gap_pct"]),float(left["population_h"]),avg]
                    counts[key][gen] += 1
                writer.writerow({**left, **{f:right[f] for f in extra}})
                base_ids.add(run)
                num += 1
        if len(base_ids) != 240 or num != 429360 or len(all_sums) != 16 or not all(np.all(c==15) for c in counts.values()):
            raise ValueError("8問×15seed×2方式の世代履歴が揃っていません")
        names = sorted({k[0] for k in all_sums})
        means = {k:v/15 for k,v in all_sums.items()}
        for m in methods:
            means["ALL",m] = np.mean([means[n,m] for n in names],axis=0)
        seen = set()
        with gzip.open(data/"generation_means.csv.gz", "rt",encoding="utf-8-sig",newline="") as fid:
            for r in csv.DictReader(fid):
                name,m,g = r["problem"],r["method"],int(r["completed_generations"])
                if (name,m,g) in seen:
                    raise ValueError("図用集約に重複があります")
                seen.add((name,m,g))
                gap,h,_ = means[name,m][g]
                if not isclose(gap,float(r["mean_best_gap_pct"]),abs_tol=1e-10) or not isclose(h,float(r["mean_population_h"]),abs_tol=1e-10):
                    raise ValueError("独立に集約した曲線と図の値が一致しません")
        if len(seen) != len(means)*1788:
            raise ValueError("図用集約の行数が不正です")
        headers = ("scope","problem","method","completed_generations","mean_best_gap_pct","mean_population_h","mean_population_gap_pct")
        with gzip.open(temp/output_names[1], "wt",encoding="utf-8",newline="") as all_file, (temp/output_names[2]).open("x",encoding="utf-8-sig",newline="") as short_file:
            all_w,short_w = csv.writer(all_file),csv.writer(short_file)
            all_w.writerow(headers); short_w.writerow(headers)
            for n in ("ALL", *names):
                for m in methods:
                    for g, vals in enumerate(means[n,m]):
                        row = ("overall" if n=="ALL" else "problem",n,m,g,*vals)
                        all_w.writerow(row)
                        if g in CHECKPOINTS:
                            short_w.writerow(row)
        write_json(temp/output_names[3],{"matched_history_rows":num,"unique_runs":len(base_ids),"matched_full_figure_points":len(seen),
                   "checks":"試行ID・ログ世代・総評価数・完了状態・整数からの平均Gap・既存図の全点を照合",
                   "base_sha256":main_hash,"population_replay_sha256":replay_hash,
                   "replay_verification_sha256":file_hash(replay/"verification.json"),
                   "combined_sha256":file_hash(temp/output_names[0]),"elapsed_seconds":perf_counter()-started})
        for name in output_names:
            os.link(temp/name,out/name)
    return num


if __name__=="__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DAY/"generation_trajectories", help="抽出履歴・平均曲線の場所")
    parser.add_argument("--replay", type=Path, default=DAY/"generation_population_replay", help="集団平均の観測再生の場所")
    parser.add_argument("--output", type=Path, default=DAY/"generation_trajectories", help="新規の結合ファイルの保存先")
    args=parser.parse_args()
    try:
        print(f"{join(args.data,args.replay,args.output):,}行を結合・検算しました")
    except (ValueError, KeyError, OSError) as e:
        raise SystemExit("世代履歴の結合に失敗しました。"+format_error(e))
