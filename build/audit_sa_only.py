"""Check each paired observation and compute SA vs each competitor independently."""
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import mean, median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import file_hash, read_instance, read_json, success_errors, write_json

DSETS = {
    "original": {"sa": "sa_only_original", "ga": "difficulty_balanced_evaluations",
                 "periodic": "difficulty_balanced_evaluations", "h035": "sa_trigger_evaluations",
                 "h0025": "sa_threshold_0025_original"},
    "holdout": {"sa": "sa_only_holdout", "ga": "sa_only_controls_holdout",
                "periodic": "sa_only_controls_holdout", "h035": "sa_threshold_035_holdout",
                "h0025": "sa_threshold_0025_holdout"},
}
METHOD = {"sa": "sa", "ga": "ga", "periodic": "ga_periodic_sa", "h035": "ga_entropy_sa",
          "h0025": "ga_entropy_sa"}
SEEDS = range(20)
CATS = ("toy", "easy", "medium", "hard")

@lru_cache(None)
def instance(path):
    return file_hash(path), read_instance(path)

def get(archive, label):
    base = ROOT / "results" / archive
    manifest, summary = read_json(base/"manifest.json"), read_json(base/"summary.json")
    assert summary["total_runs"] == manifest["run_count"] == summary["successful_runs"]
    assert summary["failed_runs"] == 0
    seeds = manifest["experiment"]["seeds"]
    assert set(seeds) == set(SEEDS) and len(seeds) == len(SEEDS)
    inputs = {x["path"]: x["sha256"] for x in manifest["instances"]}
    configs = {x["path"]: x["sha256"] for x in manifest["configs"]}
    byhash = {r["config_sha256"] for r in summary["groups"] if r["method"] == METHOD[label]}
    assert len(byhash) == 1, byhash
    dims, scores = {}, {}
    for spec in manifest["trial_plan"]:
        if configs[spec["config"]] not in byhash:
            continue
        ip = Path(spec["instance"]); name, seed = ip.stem, spec["seed"]
        s = read_json(base / f"{spec['run_id']}.json")
        sha, instance_data = instance(ip)
        info, budget, cfg, expected_ref = s["run_metadata"], s["budget"], s["config"], manifest["references"][name]
        assert info["binary_sha256"] == manifest["executable"]["sha256"]
        assert info["config_sha256"] in byhash and info["config_path"] == spec["config"]
        assert info["instance_sha256"] == inputs[spec["instance"]] == sha
        assert info["requested_seed"] == seed and s["method"] == METHOD[label]
        assert s["execution"]["returncode"] == 0 and s["validation"]["independent_schedule_check"] is True
        assert s["result"]["termination_reason"] == "evaluation_limit" and cfg["time_limit_seconds"] == 0
        assert cfg["max_evaluations"] == budget["evaluations"] == 30000
        assert budget["ga_evaluations"] + budget["sa_evaluations"] == 30000
        assert cfg["sa_iterations"] == 200 and cfg["sa_initial_temperature"] == 10
        assert cfg["sa_cooling"] == .98 and cfg["sa_min_temperature"] == .01
        if label in ("h035", "h0025"):
            assert cfg["entropy_threshold"] == (.35 if label == "h035" else .025)
        assert not success_errors(s, instance_data, expected_method=METHOD[label], expected_seed=seed)
        assert s["history"][-1]["evaluations"] == 30000
        assert expected_ref["lower_bound"] == expected_ref["value"] == expected_ref["upper_bound"]
        assert expected_ref["kind"] == "optimal"
        if label == "sa":
            events = s["sa_events"]
            assert budget["sa_initial_evaluations"] == 1 and budget["ga_evaluations"] == 0
            assert budget["sa_calls"] == len(events) == 150 and s["result"]["generations"] == 149
            assert [e["neighbor_evaluations"] for e in events] == [200]*149 + [199]
            assert events[-1]["interrupted"] and events[-1]["termination_reason"] == "evaluation_limit"
            start = s["history"][0]["best_makespan"]
            for idx, e in enumerate(events):
                assert e["initial_temperature"] == cfg["sa_initial_temperature"]
                assert e["individual_makespan_before"] == start == e["global_best_before"]
                start = e["global_best_after"]
                assert start == e["individual_makespan_after"] <= e["current_makespan_after"]
                assert e["generation"] == idx + 1 and e["evaluations_before"] == 1 + 200*idx
                assert e["entropy_before_sa"] is None
            assert start == s["result"]["makespan"]
        difficulty = manifest["difficulty_catalog"]["instances"][name]["difficulty"]
        dims[name] = (difficulty, sha, expected_ref["value"])
        assert (name,seed) not in scores
        scores[name,seed]=s["result"]["makespan"]
    assert Counter(v[0] for v in dims.values()) == {c:3 for c in CATS}
    assert set(scores) == {(n,s) for n in dims for s in SEEDS}
    return dims,scores

def audit(cohort):
    records, dims = {}, None
    for label, archive in DSETS[cohort].items():
        now, records[label] = get(archive,label)
        assert dims is None or dims == now
        dims=now
    def summarize(names):
        gaps, versus = {}, {}
        for key,v in records.items():
            diffs_by_problem, all_diffs = [], []
            gap_per_problem = []
            for n in names:
                optimum = dims[n][2]
                gap_per_problem.append(mean(100*(v[n,s]-optimum)/optimum for s in SEEDS))
                diffs = [100*(records["sa"][n,s]-v[n,s])/optimum for s in SEEDS]
                all_diffs.extend(diffs)
                diffs_by_problem.append(mean(diffs))
            gaps[key]=mean(gap_per_problem)
            if key != "sa":
                def wins(diffs):
                    return [sum(d<0 for d in diffs), sum(d==0 for d in diffs),sum(d>0 for d in diffs)]
                versus[key]={"delta_gap_pp":mean(diffs_by_problem), "median_delta_pp":median(all_diffs),
                             "wins_ties_losses":wins(all_diffs), "instances_wins_ties_losses":wins(diffs_by_problem)}
        return {"gaps":gaps,"versus":versus}
    return {key:summarize([n for n in dims if key=="all" or dims[n][0]==key]) for key in (*CATS,"all")}

if __name__ == "__main__":
    tag = sys.argv[1]
    result = audit(tag)
    write_json(ROOT/"build"/f"sa_only_audit_{tag}.json",result,overwrite=True)
    print(tag,result)
