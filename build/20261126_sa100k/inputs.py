"""研究記録からExcel用の整数スコアと総評価回数別の平均を抽出する。"""
from pathlib import Path
import csv
import json
from collections import defaultdict

here=Path(__file__).resolve().parent
root=here.parents[1]
day=root/"results/research_records/2026-11-26"
comp=day/"sa_100k_comparison"
stats=json.loads((comp/"analysis.json").read_bytes())
methods=["sa","entropy4","random4","ga_entropy4","ga_random4"]
with (comp/"paired_blocks.csv").open(encoding="utf-8-sig",newline="") as file:
    raw=[dict(problem=r["problem"],difficulty=r["difficulty"],seed=int(r["seed"]),optimum=int(r["optimum"]),
              scores=[int(r[m+"_makespan"]) for m in methods]) for r in csv.DictReader(file)]
by_eval=defaultdict(dict)
with (day/"sa_100k_figures"/"curve_means.csv").open(encoding="utf-8-sig",newline="") as file:
    for r in csv.DictReader(file):
        if r["scope"]=="overall":
            by_eval[int(r["evaluations"])][r["method"]]=float(r["mean_best_gap_pct"])
curve=[[tick,*[ms[m] for m in methods[:3]]] for tick,ms in sorted(by_eval.items())]
assert curve[-1][0]==100001 and all(abs(v-stats["overall"]["conditions"][m]["gap"])<1e-10 for v,m in zip(curve[-1][1:],methods))
record=dict(names=stats["problems"],observations=raw,curve=curve,contrast=stats["overall"]["contrasts"]["sa_minus_entropy4"],
            conditions=stats["overall"]["conditions"])
(here/"inputs.json").write_text(json.dumps(record,ensure_ascii=False),encoding="utf8")
