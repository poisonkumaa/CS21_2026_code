"""Archive-level checks and paired statistics for the hybrid computational budget study."""
import argparse
import hashlib
from itertools import combinations, product
import json
from math import isclose
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import file_hash, read_instance, success_errors

CATALOG = {
    "toy": ("la37", "ta01js", "ta35js"),
    "easy": ("dmu03", "ta12js", "dmu15"),
    "medium": ("dmu04", "ta11js", "dmu05"),
    "hard": ("swv06", "swv09", "dmu13"),
}
NAMES = {n: k for k, group in CATALOG.items() for n in group}
SEEDS = tuple(range(20))
HYBRIDS = ("periodic", "H.35", "H.025")
METHODS = (*HYBRIDS, "SA")
FIXED = ("30k", "100k+1", "1M+1")
TIMED = ("0.25s", "0.5s", "1s")
BUDGETS = {(30000, 0): FIXED[0], (100001, 0): FIXED[1], (1000001, 0): FIXED[2],
           (0, .25): TIMED[0], (0, .5): TIMED[1], (0, 1): TIMED[2]}
ARCHIVES = {
    "sa_only_controls_holdout": (("periodic",), FIXED[:1]),
    "sa_threshold_035_holdout": (("H.35",), FIXED[:1]),
    "sa_threshold_0025_holdout": (("H.025",), FIXED[:1]),
    "sa_cooling_holdout": (("SA",),FIXED[:1]),
    "sa_cooling_long_holdout": (("SA",),FIXED[1:]),
    "hybrid_budget_evaluations": (HYBRIDS, FIXED[1:]),
    "hybrid_budget_time": (METHODS, TIMED),
}
OUT = ROOT / "build"
OLD_BINARY = "ee0c758c447c6e5ee710a6e02847be4d92bbea2b8ed4cbc9cd698a8cea3338bc"
CURRENT_BINARY = "72f08d98d2f5f00922c764a77a063d362601547f54c8708e00fd0f3204ef0e95"

def read(path):
    return json.loads(path.read_bytes())

def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")

def method(config):
    kind = config["method"]
    if kind == "sa":
        return "SA"
    if kind == "ga_periodic_sa":
        return "periodic"
    if kind == "ga_entropy_sa":
        return {.35:"H.35",.025:"H.025"}[config["entropy_threshold"]]
    return None

def canonical_config(config):
    return {k:v for k,v in config.items() if k not in ("log_interval", "max_evaluations", "time_limit_seconds", "max_generations")}

def audit(folder):
    variants, caps = ARCHIVES[folder]
    base = ROOT / "results" / folder
    mpath = base / "manifest.json"
    m = read(mpath)
    summary = read(base / "summary.json")
    assert len(list(base.glob("run_*.json"))) == len(m["trial_plan"]) == m["run_count"] == summary["total_runs"] == summary["successful_runs"]
    assert summary["failed_runs"] == 0 and set(m["experiment"]["seeds"]) == set(SEEDS)
    binary_sha = m["executable"]["sha256"]
    expected_bin = OLD_BINARY if folder in tuple(ARCHIVES)[:3] else CURRENT_BINARY
    assert binary_sha == expected_bin
    assert read(base/"environment.json")["build_metadata"]["binary_sha256"] == binary_sha
    for key in ("references_file","experiment_file","difficulty_catalog_file"):
        item = m[key]
        assert file_hash(Path(item["path"])) == item["sha256"]
    inputs = {}
    for entry in m["instances"]:
        name = Path(entry["path"]).stem
        inputs[entry["path"]] = (entry["sha256"], read_instance(Path(entry["path"])))
        dif = m["difficulty_catalog"]["instances"][name]
        assert file_hash(Path(entry["path"])) == entry["sha256"] == dif["sha256"]
        assert NAMES[name] == dif["difficulty"]
    assert set(NAMES) == {Path(x).stem for x in inputs}
    configs = {}
    for entry in m["configs"]:
        p = Path(entry["path"])
        assert entry["sha256"] == file_hash(p)
        configs[str(p)] = (entry["sha256"],read(p))
    rows = []
    canonical = {}
    for trial in m["trial_plan"]:
        sha, rawcfg = configs[trial["config"]]
        variant = method(rawcfg)
        if variant not in variants:
            continue
        rec = read(base / (trial["run_id"]+".json"))
        b,c,events,h = rec["budget"],rec["config"],rec["sa_events"],rec["history"]
        left,right = c["max_evaluations"],c["time_limit_seconds"]
        label = BUDGETS[left,right]
        assert label in caps and method(c) == variant
        assert all(c[k] == v for k,v in rawcfg.items()) and c["stop_at_lower_bound"] is False
        canonical.setdefault(variant,canonical_config(c))
        assert canonical[variant] == canonical_config(c)
        input_sha, instance = inputs[trial["instance"]]
        name,seed = instance["name"],trial["seed"]
        ref = m["references"][name]
        opt = ref["value"]
        assert ref["kind"] == "optimal" and opt == ref["lower_bound"] == ref["upper_bound"]
        cat = m["difficulty_catalog"]["instances"][name]
        assert cat["lower_bound"] == cat["upper_bound"] == opt
        meta = rec["run_metadata"]
        assert meta["instance_sha256"]==input_sha and meta["config_sha256"]==sha
        assert meta["binary_sha256"]==binary_sha and meta["experiment_sha256"]==m["experiment_file"]["sha256"]
        assert rec["run_id"] == trial["run_id"] and meta["requested_seed"]==seed and meta["requested_method"] == c["method"]
        assert meta["instance_name"] == name and rec["validation"]["valid"] and rec["validation"]["independent_schedule_check"] and rec["execution"]["returncode"]==0
        errs = success_errors(rec,instance, expected_seed=seed,expected_method=c["method"])
        assert not errs,(trial,errs)
        score = rec["result"]["makespan"]
        total,ga,sa,calls = [b[k] for k in ("evaluations","ga_evaluations","sa_evaluations","sa_calls")]
        assert total == ga+sa and score >= opt and score == h[-1]["best_makespan"]
        assert h[-1]["evaluations"] == total and h[-1]["sa_evaluations"] == sa
        assert all(x["best_makespan"] >= y["best_makespan"] and x["evaluations"] <= y["evaluations"] for x,y in zip(h,h[1:]))
        assert calls == len(events) and sum(e["neighbor_evaluations"] for e in events) + b.get("sa_initial_evaluations",0) == sa
        assert all(e["evaluations_after"] - e["evaluations_before"] == e["neighbor_evaluations"] for e in events)
        term = rec["result"]["termination_reason"]
        if left:
            assert term=="evaluation_limit" and left == total
        else:
            assert term=="time_limit" and b["elapsed_seconds"] >= right and m.get("workers",1) == 1
        if variant=="SA":
            assert calls==1 and ga==0 and sa==total and b["sa_initial_evaluations"]==1
            assert rec["diagnostics"]["cooling_schedule"] == "geometric_budget"
        else:
            counts=rec["diagnostics"]["trigger_counts"]
            assert counts["started_decisions"] == calls <= counts["selected_decisions"] <= counts["total_decisions"]
            assert h[0]["evaluations"]==c["population_size"]==40
            assert all(e["initial_temperature"]==10 and e["neighbor_evaluations"]<=c["sa_iterations"]==200 for e in events)
            assert all(e["interval_condition_met"] and e["generations_since_last_sa"]>=c["sa_interval"]==10 for e in events)
            if variant=="periodic":
                assert all(e["generation"] % c["sa_interval"] == 0 for e in events)
            else:
                assert counts["selected_decisions"] == counts["stagnation_interval_eligible"] - counts["entropy_blocked_eligible"] - counts["entropy_unobserved_eligible"]
                assert all(e["entropy_condition_met"] and e["stagnation_condition_met"] and
                           e["stagnation"]>=c["stagnation_generations"] and e["entropy_before_sa"]<=c["entropy_threshold"] for e in events)
        checkpoint = next((r for r in h if r["evaluations"] >= 900000), None) if label == FIXED[-1] else None
        if label == FIXED[-1]:
            assert checkpoint is not None and score <= checkpoint["best_makespan"]
        rows.append({"variant":variant,"budget":label,"name":name,"seed":seed,"opt":opt,"score":score,
                     "ga":ga,"sa":sa,"evals":total,"calls":calls,"seconds":b["elapsed_seconds"],
                     "eligible":counts["stagnation_interval_eligible"] if variant!="SA" else None,
                     "blocked":counts["entropy_blocked_eligible"] if variant!="SA" else None,
                     "unobserved":counts["entropy_unobserved_eligible"] if variant!="SA" else None,
                     "checkpoint_evals": checkpoint["evaluations"] if checkpoint else None,
                     "checkpoint_best": checkpoint["best_makespan"] if checkpoint else None,
                     "initial":h[0]["best_makespan"],"input_sha":input_sha})
    keys={(r["variant"],r["budget"],r["name"],r["seed"]) for r in rows}
    assert len(keys) == len(rows) and keys==set(product(variants,caps,NAMES,SEEDS))
    result={"sha":file_hash(mpath),"binary_sha":binary_sha,"canonical":canonical,"rows":rows}
    save(OUT / ("hc_" + folder + ".json"),result)
    print(folder, len(rows), "verified",flush=True)

def wtl(values):
    return [sum(x<0 for x in values),sum(x==0 for x in values),sum(x>0 for x in values)]

def outcomes(rows):
    result = {"gap":mean(100*(r["score"]-r["opt"])/r["opt"] for r in rows),
            "optimum_hits":sum(r["score"]==r["opt"] for r in rows),
            "problems_with_optimum":sorted({r["name"] for r in rows if r["score"]==r["opt"]}),
            **{k:mean(r[k] for r in rows) for k in ("evals","ga","sa","calls","seconds")},
            "runs":len(rows)}
    result["sa_fraction"] = sum(r["sa"] for r in rows)/sum(r["evals"] for r in rows)
    result["calls_sum"] = sum(r["calls"] for r in rows)
    if rows[0].get("eligible") is not None:
        result["eligible_sum"] = sum(r["eligible"] for r in rows)
        result["blocked_sum"] = sum(r["blocked"] for r in rows)
        result["unobserved_sum"] = sum(r["unobserved"] for r in rows)
    if rows[0]["budget"] == FIXED[-1]:
        result["improved_past_approximately_900000"] = sum(r["score"] < r["checkpoint_best"] for r in rows)
        result["checkpoint_min_evals"] = min(r["checkpoint_evals"] for r in rows)
        result["checkpoint_max_evals"] = max(r["checkpoint_evals"] for r in rows)
        result["checkpoint_gap"] = mean(100*(r["checkpoint_best"]-r["opt"])/r["opt"] for r in rows)
        result["checkpoint_problems_with_gain"] = len({r["name"] for r in rows if r["score"] < r["checkpoint_best"]})
    return result

def compare(a,b,names):
    d={(name,s):a[name,s]["score"]-b[name,s]["score"] for name,s in product(names,SEEDS)}
    pp=mean(100*v/a[k]["opt"] for k,v in d.items())
    by_problem={name:sum(d[name,s] for s in SEEDS) for name in names}
    return {"score_wtl":wtl(d.values()),"problem_wtl":wtl(by_problem.values()),"delta_gap_pp":pp,
            "problem_delta_gap_pp":{n:100*v/len(SEEDS)/a[n,SEEDS[0]]["opt"] for n,v in by_problem.items()}}

def aggregate(folders):
    arr={}
    match={}
    canonical={}
    start={}
    for name in folders:
        data=read(OUT/("hc_"+name+".json"))
        assert file_hash(ROOT/"results"/name/"manifest.json") == data["sha"]
        for k,v in data["canonical"].items():
            assert canonical.setdefault(k,v)==v
        for r in data["rows"]:
            v,b,n,s=(r[k] for k in ("variant","budget","name","seed"))
            assert match.setdefault(n,(r["opt"],r["input_sha"])) == (r["opt"],r["input_sha"])
            assert start.setdefault((v=="SA",n,s),r["initial"])==r["initial"]
            a=arr.setdefault((v,b),{})
            assert (n,s) not in a
            a[n,s]=r
    result={}
    for group,names in {"all":list(NAMES),**CATALOG}.items():
        metrics={}
        pairs={}
        for key,grid in arr.items():
            metrics["/".join(key)]=outcomes([grid[n,s] for n,s in product(names,SEEDS)])
        for v in METHODS:
            for series in (FIXED,TIMED):
                for low,high in combinations(series,2):
                    if (v,low) in arr and (v,high) in arr:
                        pairs[f"{v} {high}-{low}"]=compare(arr[v,high],arr[v,low],names)
        for b in FIXED+TIMED:
            for i,j in combinations(METHODS,2):
                if (i,b) in arr and (j,b) in arr:
                    pairs[f"{b} {i}-{j}"]=compare(arr[i,b],arr[j,b],names)
        result[group]={"metrics":metrics,"pairs":pairs}
    out=OUT/"hybrid_budget_independent_statistics.json"
    save(out,{"archives":folders,"groups":result})
    for k,v in result["all"]["metrics"].items():
        print(k, "Gap",round(v["gap"],6),"hits",v["optimum_hits"],"SA",round(v["sa"],1),"calls",round(v["calls"],1))
    for k,v in result["all"]["pairs"].items():
        print(k, round(v["delta_gap_pp"],6),v["score_wtl"],v["problem_wtl"])

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("archives",nargs="+",choices=ARCHIVES)
    parser.add_argument("--aggregate",action="store_true")
    args=parser.parse_args()
    if args.aggregate:
        aggregate(args.archives)
    else:
        for name in args.archives:
            audit(name)

