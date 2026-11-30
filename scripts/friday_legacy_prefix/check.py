"""過去の線形Hと帯内ランダムの初交叉前を、生ログと同一バイナリの短い再実行で照合する。"""
import hashlib
import json
import statistics
import subprocess
from datetime import datetime, timezone, timedelta
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
RECORDS = ROOT / "results/research_records/2026-11-24"
BATCHES = {"D": ("entropy_schedule_1m", "d_linear"),
           "R": ("long_sa_v2_1m", "v2_random"),
           "R100k": ("archive_update_v2_diagnostic", "v2_random")}
CHECKS = (4040, 4440, 11640)
EXECUTABLE = ROOT / "build/2026-11-24_long_budget/jssp.exe"


def read(path):
    return json.loads(path.read_bytes())


def write(path, obj):
    with path.open("x", encoding="utf-8") as out:
        json.dump(obj, out, ensure_ascii=False, indent=2)
        out.write("\n")


def improvement_prefix(r, limit):
    return [(e["evaluations"], e["makespan"], e["stage"], e["chain_id"])
            for e in r["best_improvements"] if e["evaluations"] <= limit]


def global_best(r, limit):
    return min(x[1] for x in improvement_prefix(r, limit))


def main():
    timer = perf_counter()
    date = datetime.now(timezone(timedelta(hours=9)))
    output = RECORDS / "friday_legacy_prefix" / date.strftime("%H%M%S%f")
    output.mkdir(parents=True, exist_ok=False)
    (output / "replay").mkdir()
    manifest = {label: read(RECORDS / batch / "manifest.json") for label, (batch, _) in BATCHES.items()}
    sources = {}
    for label, (batch, variant) in BATCHES.items():
        by_pair = {}
        for plan in manifest[label]["trial_plan"]:
            if plan["variant"] == variant:
                key = (Path(plan["instance"]).stem, plan["seed"])
                assert key not in by_pair
                by_pair[key] = RECORDS / batch / "raw" / (plan["run_id"] + ".json")
        sources[label] = by_pair
    keys = set(sources["D"])
    assert len(keys) == 15 and all(set(entries) == keys for entries in sources.values())
    exe_sha = hashlib.sha256(EXECUTABLE.read_bytes()).hexdigest()
    expected_sha = manifest["R"]["executable"]["sha256"]
    assert exe_sha == expected_sha
    config = read(ROOT / "configs/2026-11-24_long_sa_v2/1m/v2_random.json")
    config.update(max_evaluations=11642, pool_compact_log=False)
    config_path = output / "replay/config.json"
    write(config_path, config)
    pairs = []
    for instance, seed in sorted(keys):
        key = instance, seed
        raw = {key_: read(entries[key]) for key_, entries in sources.items()}
        d, r, r100k = (raw[name] for name in ("D", "R", "R100k"))
        replay_path = output / "replay" / f"{instance}_{seed}.json"
        subprocess.run([str(EXECUTABLE), "--instance", r["instance"]["path"], "--seed", str(seed),
                        "--config", str(config_path), "--output", str(replay_path)], check=True,
                       stdout=subprocess.DEVNULL, cwd=ROOT)
        replay = read(replay_path)
        # Strict prefix of existing random control (budget termination cannot affect a completed sweep).
        assert improvement_prefix(r, 99999) == improvement_prefix(r100k, 99999)
        assert improvement_prefix(r, 11640) == improvement_prefix(replay, 11640)
        assert improvement_prefix(d, 11640) == improvement_prefix(r, 11640)
        refs = {m["references"][instance]["value"] for m in manifest.values()}
        assert len(refs) == 1
        ref = refs.pop()
        init = r["elite_pool"]["initial_state"]
        assert all(log["elite_pool"]["initial_state"] == init for log in (d, r100k, replay))
        first_child = [log["elite_pool"]["children"][0]["evaluations"] for log in (d, r100k, replay)]
        assert first_child == [11641]*3
        rounds = {name: {a["evaluations"]: a for a in log["elite_pool"]["rounds"]}
                  for name, log in (("D", d), ("R", r100k), ("replay", replay))}
        assert not r["elite_pool"]["rounds"]
        for e in range(4040, 11641, 400):
            assert rounds["R"][e]["current_h"] == rounds["D"][e]["current_h"]
            for field in ("archive_mean", "archive_h", "archive_best", "archive_worst",
                          "current_h", "candidate_count", "new_eligible", "new_admitted"):
                assert rounds["R"][e][field] == rounds["replay"][e][field]
        shared = ("candidate_count", "proposals", "gate_rejected", "duplicates", "new_eligible",
                  "prior_worst", "better_than_prior_worst", "equal_to_prior_worst")
        assert all(rounds["D"][4440][f] == rounds["R"][4440][f] for f in shared)
        assert all(rounds["D"][4040][f] == rounds["R"][4040][f]
                   for f in ("archive_h", "archive_mean", "archive_best", "archive_worst"))
        details = []
        for e in CHECKS:
            checkpoint = {"evaluations": e, "D_policy": rounds["D"][e]["selected_policy"]}
            for name, log in (("D", d), ("R", r)):
                data = rounds[name][e]
                best = global_best(log, e)
                checkpoint[name] = {"saved_mean_makespan": data["archive_mean"],
                                    "saved_mean_gap": 100 * (data["archive_mean"] - ref) / ref,
                                    "archive_h": data["archive_h"], "global_best_makespan": best,
                                    "global_best_gap": 100 * (best - ref) / ref,
                                    "candidate_count": data["candidate_count"]}
            details.append(checkpoint)
        pairs.append({"instance": instance, "seed": seed, "reference": ref,
                      "raw_logs": {name: entries[key].relative_to(ROOT).as_posix()
                                   for name, entries in sources.items()},
                      "checkpoints": details})
    means = {}
    for i,e in enumerate(CHECKS):
        checkpoints = [pair["checkpoints"][i] for pair in pairs]
        means[e] = {"selected_H": sum(c["D_policy"] == "entropy" for c in checkpoints)}
        for field in ("saved_mean_gap", "archive_h", "global_best_gap"):
            differences = [c["D"][field] - c["R"][field] for c in checkpoints]
            means[e][field] = {"D": statistics.mean(c["D"][field] for c in checkpoints),
                               "R": statistics.mean(c["R"][field] for c in checkpoints),
                               "D_minus_R": statistics.mean(differences),
                               "positive_zero_negative": [
                                   sum(value > 0 for value in differences), sum(value == 0 for value in differences),
                                   sum(value < 0 for value in differences)]}
    result = {"timestamp_jst": date.isoformat(), "seconds": perf_counter()-timer,
              "random_original_binary_sha256": exe_sha, "random_short_replay_budget": 11642,
              "matched_until_before_first_child": 11640, "pairs": pairs, "means": means}
    write(output / "prefix.json", result)
    print(output)
    print(json.dumps(means))
    print("seconds", result["seconds"])


if __name__ == "__main__":
    main()
