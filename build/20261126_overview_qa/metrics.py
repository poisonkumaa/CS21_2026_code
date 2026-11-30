"""Independently derive reference quantities from the original paired trials."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

QA = Path(__file__).resolve().parent
ROOT = QA.parents[1]
DATA = ROOT / "results" / "research_records"

def rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))

def equal_problem_means(items, key, col):
    groups = defaultdict(list)
    for item in items:
        groups[item[key]].append(float(item[col]))
    return mean(mean(vs) for vs in groups.values())

base = rows(DATA / "2026-11-26/sa_100k_comparison/runs.csv")
assert len(base) == 600
variants = {row["variant"] for row in base}
assert len(variants) == 5
for row in base:
    optimum = int(row["optimum"])
    assert abs(float(row["gap"]) - 100 * (int(row["makespan"])-optimum)/optimum) < 1e-8
    assert int(row["ga_evaluations"]) + int(row["sa_evaluations"]) == int(row["evaluations"]) == 100001

scores = {}
instances = sorted({row["problem"] for row in base})
for variant in sorted(variants):
    selected = [r for r in base if r["variant"] == variant]
    assert Counter(r["problem"] for r in selected) == {p:15 for p in instances}
    scores[variant] = round(equal_problem_means(selected,"problem","gap"),3)
pairs = rows(DATA / "2026-11-25/all_pairs_extension/pairs.csv")
cohorts = {}
for cohort in ["old5","new15","combined"]:
    selected = [r for r in pairs if cohort == "combined" or r["cohort"] == cohort]
    assert selected
    wins = Counter("H" if int(r["makespan_h"])<int(r["makespan_random"]) else
                   "random" if int(r["makespan_h"])>int(r["makespan_random"]) else "tie" for r in selected)
    cohorts[cohort] = {"pairs":len(selected), "diff_pp":round(equal_problem_means(selected,"instance","gap_diff"),3),
                       "wins":dict(wins), "higher_timeaveraged_H":sum(float(r["mean_h_diff"])>0 for r in selected)}
thresholds = {}
for row in rows(DATA / "2026-11-25/generation_trajectories/checkpoints.csv"):
    if row["scope"] == "overall" and row["completed_generations"] in ("0","1","16","1787"):
        thresholds.setdefault(row["completed_generations"],{})[row["method"]] = [
            round(float(row["mean_best_gap_pct"]),3),round(float(row["mean_population_h"]),5)]
result = {"100k_gap_pct_from_600_runs":scores,"cohorts":cohorts,"generation_curves":thresholds}
(QA/"oracle.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(result,ensure_ascii=False))
