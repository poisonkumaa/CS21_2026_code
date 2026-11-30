"""Independent full-run audit; reads frozen manifests, never rewrites results."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import statistics
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
ENTROPY = "ga_entropy_sa"
STAGNATION = "ga_stagnation_sa"
CLOCK_FIELDS = {
    "elapsed_seconds", "ga_seconds", "sa_seconds", "process_seconds",
    "elapsed_seconds_before", "elapsed_seconds_after", "duration_seconds",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def without_clocks(value):
    if isinstance(value, dict):
        return {k: without_clocks(v) for k, v in value.items() if k not in CLOCK_FIELDS}
    if isinstance(value, list):
        return [without_clocks(v) for v in value]
    return value


def identity(record):
    return record["instance"]["name"], record["seed"], record["method"]


def load_runs(directory):
    manifest = read(directory / "manifest.json")
    paths = sorted(directory.glob("run_*.json"))
    if len(paths) != manifest["run_count"]:
        raise RuntimeError(f"Incomplete experiment: {directory.name}: {len(paths)}/{manifest['run_count']}")
    plans = {entry["run_id"]: entry for entry in manifest["trial_plan"]}
    assert len(plans) == len(paths)
    inputs = {entry["path"]: entry["sha256"] for entry in manifest["instances"]}
    configs = {entry["path"]: entry["sha256"] for entry in manifest["configs"]}
    runs = {}
    for path in paths:
        r = read(path)
        assert r["status"] == "ok" and r["result"]["valid"] is True, path
        assert r["validation"]["valid"] is True, path
        assert r["validation"]["independent_schedule_check"] is True, path
        assert not r["validation"]["errors"], path
        assert r["execution"]["returncode"] == 0, path
        p, meta = plans[r["run_id"]], r["run_metadata"]
        assert r["run_id"] == path.stem, path
        assert p["seed"] == r["seed"] == meta["requested_seed"], path
        assert p["instance"] == meta["instance_path"] == r["instance"]["path"], path
        assert p["config"] == meta["config_path"], path
        assert inputs[p["instance"]] == meta["instance_sha256"], path
        assert configs[p["config"]] == meta["config_sha256"], path
        assert meta["binary_sha256"] == manifest["executable"]["sha256"], path
        assert r["method"] == meta["requested_method"] == r["config"]["method"], path
        assert r["instance"]["name"] == meta["instance_name"] == Path(p["instance"]).stem, path
        assert r["result"]["termination_reason"] == "evaluation_limit", path
        assert r["budget"]["evaluations"] == r["config"]["max_evaluations"] == 30000, path
        assert r["config"]["time_limit_seconds"] == 0, path
        key = identity(r)
        assert key not in runs, (path, "duplicate", key)
        runs[key] = r
    return manifest, runs


def state(record):
    return without_clocks({key: record[key] for key in
                           ("result", "budget", "history", "chromosome", "schedule")})


def check_events(record):
    events, budget = record["sa_events"], record["budget"]
    counts = record["diagnostics"]["trigger_counts"]
    assert len(events) == budget["sa_calls"]
    assert sum(e["neighbor_evaluations"] for e in events) == budget["sa_evaluations"]
    assert len({e["generation"] for e in events}) == counts["started_decisions"]
    previous_sa = 0
    for index, e in enumerate(events, 1):
        assert e["call_index"] == index
        assert e["sa_evaluations_before"] == previous_sa
        previous_sa = e["sa_evaluations_after"]
        assert e["neighbor_evaluations"] == e["evaluations_after"] - e["evaluations_before"]
        assert e["neighbor_evaluations"] == e["sa_evaluations_after"] - e["sa_evaluations_before"]
        assert e["accepted_moves"] == sum(e[k] for k in
              ("accepted_improving_moves", "accepted_equal_moves", "accepted_worsening_moves"))
        assert 0 <= e["local_best_improvements"] <= e["accepted_improving_moves"] <= e["accepted_moves"] <= e["neighbor_evaluations"]
        assert e["individual_makespan_after"] <= min(e["individual_makespan_before"], e["current_makespan_after"])
        assert e["global_best_after"] == min(e["global_best_before"], e["individual_makespan_after"])
        assert abs(e["duration_seconds"] - (e["elapsed_seconds_after"] - e["elapsed_seconds_before"])) < 1e-8
    assert abs(sum(e["duration_seconds"] for e in events) - budget["sa_seconds"]) < 1e-8
    expected = counts["stagnation_interval_eligible"]
    if record["method"] == ENTROPY:
        expected -= counts["entropy_blocked_eligible"] + counts["entropy_unobserved_eligible"]
    assert counts["selected_decisions"] == expected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", default="results/sa_trigger_evaluations")
    parser.add_argument("--old", default="results/difficulty_balanced_evaluations")
    parser.add_argument("--output", default="build/sa_trigger_independent_audit.json")
    args = parser.parse_args()
    new_dir, old_dir = ROOT / args.new, ROOT / args.old
    new_manifest, new = load_runs(new_dir)
    old_manifest, old = load_runs(old_dir)
    new_keys = sorted((n, s) for n, s, m in new if m == ENTROPY)
    assert len(new_keys) == 240
    assert set(new) == {(n, s, m) for n, s in new_keys for m in (ENTROPY, STAGNATION)}
    assert {s for _, s in new_keys} == set(range(20))
    assert len({n for n, _ in new_keys}) == 12
    old_mismatches, pair_mismatches = [], []
    old_checks, pair_checks = Counter(), Counter()
    methods = {m: {"trigger_counts": Counter(), "events": Counter()} for m in (ENTROPY, STAGNATION)}
    instance_gaps = defaultdict(lambda: defaultdict(list))
    instance_stats = defaultdict(lambda: defaultdict(list))
    for name, seed in new_keys:
        a, b, prior = new[name, seed, ENTROPY], new[name, seed, STAGNATION], old[name, seed, ENTROPY]
        checks = {"input_hash": a["run_metadata"]["instance_sha256"] == prior["run_metadata"]["instance_sha256"],
                  "config_hash": a["run_metadata"]["config_sha256"] == prior["run_metadata"]["config_sha256"],
                  "config": a["config"] == prior["config"],
                  "instance": a["instance"] == prior["instance"],
                  "status_and_schema": (a["status"], a["schema_version"]) == (prior["status"], prior["schema_version"])}
        checks.update({key: state(a)[key] == state(prior)[key] for key in state(a)})
        for k, equal in checks.items(): old_checks[k] += int(equal)
        if not all(checks.values()): old_mismatches.append({"instance": name, "seed": seed, "fields": [k for k,v in checks.items() if not v]})
        config_a, config_b = dict(a["config"]), dict(b["config"])
        config_a.pop("method"); config_b.pop("method")
        checks = {"input_hash": a["run_metadata"]["instance_sha256"] == b["run_metadata"]["instance_sha256"],
                  "config_except_method": config_a == config_b,
                  "trigger_counts": a["diagnostics"]["trigger_counts"] == b["diagnostics"]["trigger_counts"],
                  "event_sequence": [(e["generation"], e["target_index"]) for e in a["sa_events"]] == [(e["generation"], e["target_index"]) for e in b["sa_events"]],
                  "all_non_time_events": without_clocks(a["sa_events"]) == without_clocks(b["sa_events"])}
        checks.update({key: state(a)[key] == state(b)[key] for key in state(a)})
        for k, equal in checks.items(): pair_checks[k] += int(equal)
        if not all(checks.values()): pair_mismatches.append({"instance": name, "seed": seed, "fields": [k for k,v in checks.items() if not v]})
        for record in (a, b):
            check_events(record)
            method = record["method"]
            reference = new_manifest["references"][name]
            assert reference == old_manifest["references"][name]
            assert reference["kind"] == "optimal" and reference["value"] == reference["lower_bound"] == reference["upper_bound"]
            catalog = new_manifest["difficulty_catalog"]["instances"][name]
            assert catalog["sha256"] == record["run_metadata"]["instance_sha256"]
            assert (catalog["jobs"], catalog["machines"]) == (record["instance"]["jobs"], record["instance"]["machines"])
            counts = record["diagnostics"]["trigger_counts"]
            methods[method]["trigger_counts"].update(counts)
            events = methods[method]["events"]
            events["runs"] += 1
            events["calls"] += len(record["sa_events"])
            events["runs_with_entropy_blocking"] += int(counts["entropy_blocked_eligible"] > 0)
            events["runs_with_unobserved_H"] += int(counts["total_decisions"] != counts["entropy_observed"])
            for event in record["sa_events"]:
                events["individual_improved_calls"] += int(event["individual_makespan_after"] < event["individual_makespan_before"])
                events["global_improved_calls"] += int(event["global_best_after"] < event["global_best_before"])
                events["interrupted_calls"] += int(event["interrupted"])
                events["zero_evaluation_calls"] += int(event["neighbor_evaluations"] == 0)
                events["individual_total_improvement"] += event["individual_makespan_before"] - event["individual_makespan_after"]
                events["global_total_improvement"] += event["global_best_before"] - event["global_best_after"]
                for key in ("neighbor_evaluations", "accepted_moves", "accepted_improving_moves", "accepted_equal_moves", "accepted_worsening_moves", "local_best_improvements"):
                    events[key] += event[key]
            value = record["result"]["makespan"]
            instance_gaps[name][method].append(100 * (value - reference["value"]) / reference["value"])
            instance_stats[name][method].append(value)
    instances = [{"instance": name, "difficulty": new_manifest["difficulty_catalog"]["instances"][name]["difficulty"],
                  "methods": {m: {"n":len(instance_gaps[name][m]), "mean_gap_percent":statistics.mean(instance_gaps[name][m]),
                                    "mean_makespan":statistics.mean(instance_stats[name][m]), "best_makespan":min(instance_stats[name][m])}
                              for m in (ENTROPY, STAGNATION)}} for name in sorted(instance_gaps)]
    categories = {difficulty: {m: statistics.mean(row["methods"][m]["mean_gap_percent"] for row in instances if row["difficulty"] == difficulty)
                              for m in (ENTROPY, STAGNATION)} for difficulty in ("toy", "easy", "medium", "hard")}
    category_diagnostics = {}
    for difficulty in categories:
        category_diagnostics[difficulty] = {}
        names = {row["instance"] for row in instances if row["difficulty"] == difficulty}
        assert len(names) == 3
        for method in (ENTROPY, STAGNATION):
            records = [r for (name, seed, m), r in new.items() if name in names and m == method]
            events = [e for r in records for e in r["sa_events"]]
            category_diagnostics[difficulty][method] = {
                "runs":len(records), "sa_calls":len(events),
                "mean_sa_calls":len(events)/len(records),
                "individual_improved_calls":sum(e["individual_makespan_after"] < e["individual_makespan_before"] for e in events),
                "global_improved_calls":sum(e["global_best_after"] < e["global_best_before"] for e in events),
                "sa_evaluations":sum(r["budget"]["sa_evaluations"] for r in records),
                "total_evaluations":sum(r["budget"]["evaluations"] for r in records),
                "entropy_blocked_eligible":sum(r["diagnostics"]["trigger_counts"]["entropy_blocked_eligible"] for r in records),
            }
    output = {"audited_at": datetime.now(timezone.utc).isoformat(), "script_sha256": fingerprint(Path(__file__)),
              "source": {"new_directory":str(new_dir), "old_directory":str(old_dir),
                         "new_manifest_sha256":fingerprint(new_dir/"manifest.json"), "old_manifest_sha256":fingerprint(old_dir/"manifest.json"),
                         "new_binary_sha256":new_manifest["executable"]["sha256"], "old_binary_sha256":old_manifest["executable"]["sha256"]},
              "clock_fields_excluded":sorted(CLOCK_FIELDS), "schedule_start_end_are_compared":True,
              "new_trial_count":len(new), "old_trial_count":len(old), "paired_count":len(new_keys),
              "old_vs_new_entropy_equal_counts":dict(old_checks), "old_vs_new_entropy_mismatches":old_mismatches,
              "entropy_vs_stagnation_equal_counts":dict(pair_checks), "entropy_vs_stagnation_mismatches":pair_mismatches,
              "methods":methods, "categories_mean_gap_percent":categories,
              "category_diagnostics":category_diagnostics, "instances":instances}
    path = ROOT/args.output
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({key:output[key] for key in ("new_trial_count","paired_count","old_vs_new_entropy_equal_counts","old_vs_new_entropy_mismatches","entropy_vs_stagnation_equal_counts","entropy_vs_stagnation_mismatches","methods","categories_mean_gap_percent")}, indent=2))


if __name__ == "__main__":
    main()
