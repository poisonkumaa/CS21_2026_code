"""単独SA追加前後で、既存方式の非計時出力を保存結果と照合する。"""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READ = lambda path: json.loads(path.read_text(encoding="utf-8"))
HASH = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
LEGACY = (
    ("ga", "difficulty_balanced_evaluations", "ga.json"),
    ("periodic", "difficulty_balanced_evaluations", "periodic_sa.json"),
    ("entropy_035", "sa_trigger_evaluations", "entropy_sa.json"),
    ("entropy_0025", "sa_threshold_0025_original", "entropy_sa.json"),
)
NAMES = {"dmu14": "toy", "abz7": "easy", "ta34js": "medium", "dmu43": "hard"}
SEEDS = (0,)
CLOCKS = {"elapsed_seconds", "ga_seconds", "sa_seconds", "process_seconds",
          "duration_seconds", "elapsed_seconds_before", "elapsed_seconds_after"}


def keep_nontiming(value):
    if isinstance(value, dict):
        return {k: keep_nontiming(v) for k, v in value.items() if k not in CLOCKS}
    if isinstance(value, list):
        return [keep_nontiming(v) for v in value]
    return value


def main():
    build = ROOT / "build"
    exe = build / "jssp.exe"
    solver_hash = HASH(exe)
    assert solver_hash == READ(build / "jssp.build.json")["binary_sha256"]
    details = []
    for label, dirname, cfgname in LEGACY:
        folder = ROOT / "results" / dirname
        manifest = READ(folder / "manifest.json")
        old_hash = manifest["executable"]["sha256"]
        input_hash = {i["path"]: i["sha256"] for i in manifest["instances"]}
        config_hash = {c["path"]: c["sha256"] for c in manifest["configs"]}
        rows = []
        for t in manifest["trial_plan"]:
            inp, cfg, seed = Path(t["instance"]), Path(t["config"]), t["seed"]
            if inp.stem not in NAMES or cfg.name != cfgname or seed not in SEEDS:
                continue
            assert manifest["difficulty_catalog"]["instances"][inp.stem]["difficulty"] == NAMES[inp.stem]
            old = READ(folder / (t["run_id"] + ".json"))
            assert HASH(inp) == old["run_metadata"]["instance_sha256"] == input_hash[str(inp)]
            assert HASH(cfg) == old["run_metadata"]["config_sha256"] == config_hash[str(cfg)]
            assert old["run_metadata"]["binary_sha256"] == old_hash
            fresh = subprocess.run([str(exe), "--instance", str(inp), "--config", str(cfg),
                                    "--seed", str(seed)], stdout=subprocess.PIPE, check=True)
            new = json.loads(fresh.stdout.decode("utf-8"))
            fields = ["status", "result", "chromosome", "schedule", "history", "budget", "config", "instance",
                      "seed", "method", "environment", "schema_version", "entropy_definition"]
            if "sa_events" in old:
                fields.extend(["sa_events", "diagnostics"])
            assert new["budget"]["evaluations"] == old["budget"]["evaluations"] == 30000
            assert new["status"] == old["status"] == "ok" and old["validation"]["valid"]
            for key in fields:
                assert keep_nontiming(old[key]) == keep_nontiming(new[key]), (label, inp.stem, seed, key)
            rows.append({"instance": inp.stem, "difficulty": NAMES[inp.stem], "seed": seed,
                         "result_file": t["run_id"], "makespan": new["result"]["makespan"],
                         "evaluations": new["budget"]["evaluations"], "checked_fields": fields})
        assert {(r["instance"], r["seed"]) for r in rows} == {(n,s) for n in NAMES for s in SEEDS}
        print(label, len(rows), "matched", flush=True)
        details.append({"method": label, "archive": dirname, "source_binary": old_hash, "checks": rows})
    out = build / "sa_cooling_legacy_audit.json"
    out.write_text(json.dumps({"current_binary": solver_hash, "methods": details},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
