"""元の停止までの完全な改善列と、その後の追加探索を照合する。"""
import json
from bisect import bisect_right
from itertools import product
from pathlib import Path
from statistics import mean

from audit_plateau_extension import ROOT, METHODS, load, method, snapshots, metadata, success_errors, file_hash

EXPERIMENTS = ("plateau_extension", "plateau_confirmation")
FLOORS = (8_000_001, 10_000_001)
PATIENCES = (2_000_000, 4_000_000)
CAPS = (32_000_001, 64_000_001)
NAMES = ("la37","dmu03","dmu04","swv06")
BASELINE = 2_000_000
CONSTRAINTS = {"max_evaluations","plateau_min_evaluations","plateau_patience_evaluations"}


def data(directory, floor, patience, cap):
    path = ROOT / "results" / directory
    man = load(path / "manifest.json")
    instances,configs = snapshots(man)
    assert file_hash(Path(man["executable"]["path"])) == man["executable"]["sha256"]
    summary = load(path/"summary.json")
    assert man["run_count"] == len(man["trial_plan"]) == summary["total_runs"] == summary["successful_runs"]
    assert summary["failed_runs"] == 0
    rows = {}
    for t in man["trial_plan"]:
        name = Path(t["instance"]).stem
        if name not in NAMES or t["seed"] != 0:
            assert directory==EXPERIMENTS[0]
            continue
        req_sha, requested = configs[t["config"]]
        data_sha,opt,instance = instances[t["instance"]]
        d = load(path/(t["run_id"]+".json"))
        c,b,res = d["config"],d["budget"],d["result"]
        metadata(man,t,d,req_sha,data_sha)
        assert not success_errors(d,instance,expected_seed=0,expected_method=c["method"])
        assert all(c[k]==v for k,v in requested.items())
        assert (c["max_evaluations"],c["plateau_min_evaluations"],c["plateau_patience_evaluations"]) == (cap,floor,patience)
        assert c["time_limit_seconds"] == 0 and c["log_best_improvements"] and not c["stop_at_lower_bound"]
        key = (name,method(c))
        if key[1] == "sa":
            assert c["sa_cooling_evaluations"] == 8_000_001 and d["sa_events"][0]["final_temperature"] == 0.01
        trace = [(u["evaluations"],u["makespan"]) for u in d["best_improvements"]]
        ev, scores = zip(*trace)
        n, score = b["evaluations"],res["makespan"]
        assert ev[0]==1 and ev[-1]<=n and scores[-1]==score>=opt
        assert all(isinstance(i,int) and isinstance(q,int) for i,q in trace)
        assert all(a<b and x>y for (a,x),(b,y) in zip(trace,trace[1:]))
        assert all(b <= max(floor,a+patience) for a,b in zip(ev,ev[1:]))
        assert n==min(max(floor,ev[-1]+patience),cap)
        assert res["termination_reason"]==("plateau" if ev[-1]+patience<=cap else "evaluation_limit")
        assert d["history"][-1]["evaluations"]==n and n==b["ga_evaluations"]+b["sa_evaluations"]
        assert all(h["best_makespan"]==scores[bisect_right(ev,h["evaluations"])-1] for h in d["history"])
        assert key not in rows
        rows[key] = {"config":c,"trace":trace,"total":n,"final":score,"opt":opt,"input":data_sha,"reason":res["termination_reason"]}
    assert set(rows)==set(product(NAMES,METHODS)) and len(rows)==20
    return rows,man["executable"]["sha256"]


def compare():
    a,b = [data(directory,floor,pat,cap) for directory,floor,pat,cap in zip(EXPERIMENTS,FLOORS,PATIENCES,CAPS)]
    old,binary = a
    new,binary2 = b
    assert binary==binary2
    rows=[]
    for name,m in product(NAMES,METHODS):
        first,second=old[name,m],new[name,m]
        old_n,new_n=first["total"],second["total"]
        assert first["opt"]==second["opt"] and first["input"]==second["input"]
        assert {k:v for k,v in first["config"].items() if k not in CONSTRAINTS} == {
            k:v for k,v in second["config"].items() if k not in CONSTRAINTS}
        opt=first["opt"]
        prefix=[p for p in second["trace"] if p[0]<=old_n]
        assert prefix==first["trace"] and new_n-old_n >= BASELINE
        tail=[p for p in second["trace"] if p[0]>old_n]
        two_m=[p for p in tail if p[0]<=old_n+BASELINE]
        old_score=first["final"]
        extra_score=two_m[-1][1] if two_m else old_score
        new_score=second["final"]
        rows.append({"instance":name,"seed":0,"method":m,"optimum":opt,
                     "old_total":old_n,"new_total":new_n,"extra":new_n-old_n,
                     "old_score":old_score,"next_2M_score":extra_score,"final_score":new_score,
                     "max_improvement":old_score-new_score,"reason":second["reason"],
                     "improvement_gap_pp":100*(old_score-new_score)/opt,
                     "first_post_old":tail[0] if tail else None,"prefix_events":len(prefix),
                     "all_post_old":tail})
    by_method={}
    for m in METHODS:
        sel=[r for r in rows if r["method"]==m]
        by_method[m]={"runs":len(sel),"improved_within_2M":sum(r["next_2M_score"]<r["old_score"] for r in sel),
                      "improved_by_new_stop":sum(r["final_score"]<r["old_score"] for r in sel),
                      "improvement_events":sum(len(r["all_post_old"]) for r in sel),
                      "mean_old_gap":mean(100*(r["old_score"]-r["optimum"])/r["optimum"] for r in sel),
                      "mean_new_gap":mean(100*(r["final_score"]-r["optimum"])/r["optimum"] for r in sel)}
    return {"by_method":by_method,"runs":rows,"min_extra":min(r["extra"] for r in rows),
            "max_extra":max(r["extra"] for r in rows),"prefix_events":sum(r["prefix_events"] for r in rows)}


if __name__ == "__main__":
    result=compare()
    (ROOT/"build/plateau_confirmation_independent_audit.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="runs"},indent=2))
    for r in result["runs"]:
        if r["all_post_old"]:
            print(r["instance"],r["method"],r["old_total"],r["old_score"],r["first_post_old"],r["new_total"],r["final_score"],r["all_post_old"])
