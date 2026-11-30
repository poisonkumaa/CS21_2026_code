"""過去の初回選抜を再生して、選抜前の候補染色体列を2実装間で照合する。"""
import hashlib
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
import subprocess
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "results/research_records/2026-11-24"
PREFIX = SOURCE / "friday_legacy_prefix/202226500775/prefix.json"
SETUP = {
    "D": ("entropy_schedule_1m", "2026-11-24_entropy_schedule",
          "configs/2026-11-24_entropy_schedule/d_linear.json"),
    "R": ("long_sa_v2_1m", "2026-11-24_long_budget",
          "configs/2026-11-24_long_sa_v2/1m/v2_random.json")
}


def read(path):
    return json.loads(path.read_bytes())


def write(path, obj):
    with path.open("x", encoding="utf-8") as target:
        json.dump(obj, target, ensure_ascii=False, separators=(",", ":"))
        target.write("\n")


def main():
    start = perf_counter()
    stamp = datetime.now(timezone(timedelta(hours=9))).strftime("%H%M%S%f")
    output = PREFIX.parent / ("first_candidates_" + stamp)
    output.mkdir(exist_ok=False)
    exe, configs = {}, {}
    for mode, (batch, build, config_path) in SETUP.items():
        exe[mode] = ROOT / "build" / build / "jssp.exe"
        want = read(SOURCE / batch / "manifest.json")["executable"]["sha256"]
        assert hashlib.sha256(exe[mode].read_bytes()).hexdigest() == want
        config = read(ROOT / config_path)
        config.update(max_evaluations=4442, pool_compact_log=False, pool_debug_snapshots=True)
        if mode == "D":
            # The historical D used H for every first sweep; force that recorded choice
            # since shrinking the budget would otherwise change the linear probability.
            config["archive_policy_schedule"] = "always_entropy"
        configs[mode] = output / (mode + ".json")
        write(configs[mode], config)
    audited = []
    for pair in read(PREFIX)["pairs"]:
        modes = {}
        for mode in SETUP:
            raw = read(ROOT / pair["raw_logs"][mode])
            sample = json.loads(subprocess.check_output([
                str(exe[mode]), "--instance", raw["instance"]["path"], "--seed", str(pair["seed"]),
                "--config", str(configs[mode])], cwd=ROOT))
            initial, first = sample["elite_pool"]["rounds"][:2]
            assert [initial["evaluations"], first["evaluations"]] == [4040, 4440]
            expected = pair["checkpoints"][1][mode]
            assert first["archive_mean"] == expected["saved_mean_makespan"]
            assert first["archive_h"] == expected["archive_h"]
            assert first["archive_best"] == expected["global_best_makespan"]
            assert sample["elite_pool"]["initial_state"]["candidate_fingerprint"] == raw["elite_pool"]["initial_state"]["candidate_fingerprint"]
            proposals = first["proposal_details"]
            champion = first["archive"][0]["chromosome"]
            old_archive = [entry["chromosome"] for entry in initial["archive"]]
            passed = [v["chromosome"] for v in proposals if v["eligible"]]
            candidates = list(dict.fromkeys(tuple(c) for c in [champion] + old_archive + passed))
            assert len(candidates) == first["candidate_count"] == expected["candidate_count"]
            modes[mode] = {"first_archive_champion": champion, "initial_archive": old_archive,
                           "proposals": proposals, "ordered_candidates": candidates}
        assert modes["D"] == modes["R"]
        audited.append({"instance": pair["instance"], "seed": pair["seed"], **modes["D"]})
    result = {"elapsed_seconds": perf_counter() - start, "pairs": audited}
    write(output / "all_candidates.json", result)
    print(output)
    print("matched",len(audited), "proposals",sum(len(r["proposals"]) for r in audited),
          "candidate lengths", [len(r["ordered_candidates"]) for r in audited], "seconds",result["elapsed_seconds"])


if __name__ == "__main__":
    main()
