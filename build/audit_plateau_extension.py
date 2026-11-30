"""保存した改善イベントから停止判定と手法別スコアを再計算する独立照合。"""
import json
import sys
from bisect import bisect_right
from collections import Counter
from itertools import combinations, product
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import file_hash, read_instance, success_errors

DATA = ROOT / "results/plateau_extension"
OLD = ROOT / "results/hybrid_budget_evaluations"
MIN, PATIENCE, CAP = 8_000_001, 2_000_000, 32_000_001
METHODS = ("sa", "ga", "periodic", "h035", "h0025")
HYBRIDS = METHODS[2:]
SEEDS = range(3)
COHORT = {"toy": ("la37", "ta01js", "ta35js"), "easy": ("dmu03", "ta12js", "dmu15"),
          "medium": ("dmu04", "ta11js", "dmu05"), "hard": ("swv06", "swv09", "dmu13")}
NAMES = {n: dif for dif, names in COHORT.items() for n in names}


def load(p):
    return json.loads(p.read_bytes())


def method(c):
    family = c["method"]
    return {"ga_entropy_sa": {0.35: "h035", 0.025: "h0025"}.get(c["entropy_threshold"]),
            "ga_periodic_sa": "periodic", "sa": "sa", "ga": "ga"}[family]


def metadata(manifest, trial, record, config_hash, instance_hash):
    m = record["run_metadata"]
    assert record["run_id"] == trial["run_id"] and record["seed"] == m["requested_seed"] == trial["seed"]
    assert record["instance"]["name"] == m["instance_name"] == Path(trial["instance"]).stem
    assert record["method"] == m["requested_method"] == record["config"]["method"]
    assert m["binary_sha256"] == manifest["executable"]["sha256"]
    assert m["experiment_sha256"] == manifest["experiment_file"]["sha256"]
    assert m["config_sha256"] == config_hash and m["instance_sha256"] == instance_hash
    assert m["config_path"] == trial["config"] and m["instance_path"] == trial["instance"]
    assert record["validation"]["valid"] and record["validation"]["independent_schedule_check"]
    assert record["status"] == "ok" and record["execution"]["returncode"] == 0


def snapshots(m):
    for key in ("experiment_file", "difficulty_catalog_file", "references_file"):
        artifact = m[key]
        assert file_hash(Path(artifact["path"])) == artifact["sha256"]
    instances = {}
    for artifact in m["instances"]:
        p = Path(artifact["path"])
        info = read_instance(p)
        cat = m["difficulty_catalog"]["instances"][p.stem]
        ref = m["references"][p.stem]
        assert file_hash(p) == artifact["sha256"] == cat["sha256"]
        assert ref["kind"] == "optimal" and ref["lower_bound"] == ref["upper_bound"] == ref["value"]
        assert cat["difficulty"] == NAMES[p.stem] and ref["value"] == cat["lower_bound"] == cat["upper_bound"]
        instances[str(p)] = (artifact["sha256"], ref["value"], info)
    configs = {}
    for artifact in m["configs"]:
        p = Path(artifact["path"])
        assert file_hash(p) == artifact["sha256"]
        configs[str(p)] = (artifact["sha256"], load(p))
    return instances, configs


def old_trajectories():
    m = load(OLD / "manifest.json")
    instances, configs = snapshots(m)
    result = {}
    for t in m["trial_plan"]:
        sha, c = configs[t["config"]]
        if c["max_evaluations"] != 1_000_001 or t["seed"] not in SEEDS:
            continue
        run = load(OLD / (t["run_id"] + ".json"))
        instance_hash, _, info = instances[t["instance"]]
        metadata(m, t, run, sha, instance_hash)
        assert not success_errors(run, info, expected_seed=t["seed"], expected_method=c["method"])
        assert run["result"]["termination_reason"] == "evaluation_limit"
        assert run["budget"]["evaluations"] == run["history"][-1]["evaluations"] == 1_000_001
        assert run["history"][-1]["best_makespan"] == run["result"]["makespan"]
        result[info["name"], t["seed"], method(c)] = [(h["evaluations"], h["best_makespan"]) for h in run["history"]]
    assert set(result) == set(product(NAMES, SEEDS, HYBRIDS))
    return result


def read_experiment(m, previous, *, complete=True):
    info, cfgs = snapshots(m)
    rows = {}
    for t in m["trial_plan"]:
        if not complete and not (DATA/(t["run_id"]+".json")).exists():
            continue
        sha, params = cfgs[t["config"]]
        instance_sha, opt, instance = info[t["instance"]]
        run = load(DATA / (t["run_id"] + ".json"))
        c, b, res = run["config"], run["budget"], run["result"]
        metadata(m, t, run, sha, instance_sha)
        assert not success_errors(run, instance, expected_seed=t["seed"], expected_method=c["method"])
        assert all(c[k] == v for k, v in params.items())
        assert c["log_best_improvements"] is True and not c["stop_at_lower_bound"] and c["time_limit_seconds"] == 0
        assert (c["plateau_min_evaluations"], c["plateau_patience_evaluations"], c["max_evaluations"]) == (MIN,PATIENCE,CAP)
        variant = method(c)
        key = (instance["name"],t["seed"],variant)
        events = run["best_improvements"]
        ev = [p["evaluations"] for p in events]
        scores = [p["makespan"] for p in events]
        total, final = b["evaluations"], res["makespan"]
        assert MIN <= total <= CAP and total == b["ga_evaluations"] + b["sa_evaluations"]
        assert ev[0] == 1 and ev[-1] <= total and scores[-1] == final >= opt
        assert all(type(n) is int and n >= 1 for n in ev + scores)
        assert all(x < y for x,y in zip(ev,ev[1:]))
        assert all(x > y for x,y in zip(scores,scores[1:]))
        # At exactly the threshold a fresh improvement can reset the clock.
        assert all(y <= max(MIN,x+PATIENCE) for x,y in zip(ev,ev[1:])), key
        earliest = max(MIN,ev[-1]+PATIENCE)
        assert total == min(earliest,CAP), (key,earliest,total)
        assert res["termination_reason"] == ("plateau" if earliest <= CAP else "evaluation_limit")
        assert run["history"][-1]["evaluations"] == total
        score_at = lambda q: scores[bisect_right(ev,q)-1]
        assert all(h["best_makespan"] == score_at(h["evaluations"]) for h in run["history"])
        archived_lengths = 0
        if variant in HYBRIDS:
            old = previous[key]
            assert all(s == score_at(n) for n,s in old), (key, "旧版の探索履歴と不一致")
            archived_lengths = len(old)
        if variant == "sa":
            assert c["sa_cooling_evaluations"] == MIN and b["sa_initial_evaluations"] == 1
            assert b["ga_evaluations"] == 0 and b["sa_calls"] == 1
            assert run["sa_events"][0]["final_temperature"] == c["sa_min_temperature"] == 0.01
        elif variant == "ga":
            assert b["sa_evaluations"] == b["sa_calls"] == 0
        else:
            assert b["sa_calls"] == len(run["sa_events"]) and b["sa_evaluations"] == sum(e["neighbor_evaluations"] for e in run["sa_events"])
        waits = [b-a-1 for a,b in zip(ev,ev[1:])]
        long_waits = [k for k, w in enumerate(waits) if w >= PATIENCE]
        rows[key] = {"name":key[0], "seed":key[1], "method":key[2], "opt":opt,
                     "at_1M":score_at(1_000_001), "at_8M":score_at(MIN), "final":final,
                     "total":total,"last":ev[-1], "reason":res["termination_reason"], "n_updates":len(events)-1,
                     "max_resumed_plateau":max(waits,default=0), "resumed_plateaus":len(long_waits),
                     "resumed_intervals":[[ev[k],ev[k+1],scores[k],scores[k+1]] for k in long_waits],
                     "old_history_checked":archived_lengths}
    if complete:
        assert set(rows) == set(product(NAMES,SEEDS,METHODS)) and len(rows) == 180
    return rows


def rank(rows, metric):
    ranks = sorted(set(r[metric] for r in rows))
    return [[r["method"] for r in rows if r[metric] == value] for value in ranks]


def measure(group):
    return {"runs":len(group), "at_8M_gap":mean(100*(r["at_8M"]-r["opt"])/r["opt"] for r in group),
            "final_gap":mean(100*(r["final"]-r["opt"])/r["opt"] for r in group),
            "optimal_8M":sum(r["at_8M"]==r["opt"] for r in group),
            "optimal_final":sum(r["final"]==r["opt"] for r in group),
            "improved_after_8M":sum(r["final"]<r["at_8M"] for r in group),
            "max_resumed_stagnation":max(r["max_resumed_plateau"] for r in group),
            "resumed_after_2M_runs":sum(r["resumed_plateaus"]>0 for r in group),
            "resumed_after_2M_events":sum(r["resumed_plateaus"] for r in group),
            "stops":dict(Counter(r["reason"] for r in group)),
            "mean_evaluations":mean(r["total"] for r in group),"median_evaluations":median(r["total"] for r in group),
            "max_evaluations":max(r["total"] for r in group),
            "mean_last_improvement":mean(r["last"] for r in group)}


def report(rows):
    metrics = {key:{m:measure([r for (n,s,v),r in rows.items() if v==m and
                              (key=="all" or NAMES[n]==key or key==n)])
                    for m in METHODS} for key in ["all",*COHORT,*NAMES]}
    ranks = []
    pairs = {}
    for n,s in product(NAMES,SEEDS):
        cell = [rows[n,s,m] for m in METHODS]
        ranks.append({"name":n,"seed":s,"at_8M":rank(cell,"at_8M"),"final":rank(cell,"final")})
    for a,b in combinations(METHODS,2):
        for metric in ("at_8M","final"):
            pairs[f"{a}/{b}/{metric}"] = dict(Counter("win" if rows[n,s,a][metric] < rows[n,s,b][metric]
                                                      else "tie" if rows[n,s,a][metric] == rows[n,s,b][metric] else "loss"
                                                      for n,s in product(NAMES,SEEDS)))
    problem_ranks = []
    for name in NAMES:
        methods = [{"method":m, **{k:sum(rows[name,s,m][k] for s in SEEDS) for k in ("at_8M","final")}}
                   for m in METHODS]
        problem_ranks.append({"name":name, **{k:rank(methods,k) for k in ("at_8M","final")}})
    winners = {sample:{point:{m:sum(m in r[point][0] for r in objects) for m in METHODS}
                       for point in ("at_8M","final")}
               for sample,objects in [("problem_seed",ranks),("problem_mean",problem_ranks)]}
    return {"metrics":metrics,"seed_ranks":ranks,"problem_ranks":problem_ranks,
            "top_including_ties":winners,"pairs":pairs,"trials":list(rows.values()),
            "archived_trajectories_verified":sum(r["old_history_checked"]>0 for r in rows.values()),
            "archived_observations_verified":sum(r["old_history_checked"] for r in rows.values())}


if __name__ == "__main__":
    p = DATA / "manifest.json"
    m = load(p)
    assert m["run_count"] == len(m["trial_plan"]) == 180 and len(list(DATA.glob("run_*.json"))) == 180
    s = load(DATA / "summary.json")
    assert (s["total_runs"],s["successful_runs"],s["failed_runs"]) == (180,180,0)
    assert file_hash(Path(m["executable"]["path"])) == m["executable"]["sha256"]
    out = report(read_experiment(m,old_trajectories()))
    (ROOT/"build/plateau_independent_audit.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(out["metrics"]["all"],indent=2))
