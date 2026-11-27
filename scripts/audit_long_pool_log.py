"""長予算の軽量ログを既存の10万評価の生ログに突き合わせる。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import time

from cli_ja import JapaneseArgumentParser
from common import ROOT, file_hash, read_instance, read_json, resolve_path, success_errors, write_json


def check(ok, message):
    if not ok:
        raise ValueError(message)


def audit(executable):
    prior = ROOT / "results/research_records/2026-11-24/archive_update_v2_diagnostic"
    manifest = read_json(prior / "manifest.json")
    trials = [t for t in manifest["trial_plan"] if Path(t["instance"]).stem == "la37"
              and t["seed"] == 100 and t["variant"] in ("v2_entropy", "v2_random")]
    check(len(trials) == 2, "照合する既存の2試行がありません。")
    observations = []
    start = time.perf_counter()
    with TemporaryDirectory(dir=ROOT / "build") as temp:
        temp = Path(temp)
        for trial in trials:
            label = trial["variant"]
            old_path = prior / "raw" / (trial["run_id"] + ".json")
            original = read_json(old_path)
            cfg = read_json(Path(trial["config"]))
            cfg["pool_compact_log"] = True
            config_path = temp / (label + "_config.json")
            write_json(config_path, cfg)
            output_path = temp / (label + "_out.json")
            instance = Path(trial["instance"])
            subprocess.run([str(executable), "--config", str(config_path), "--instance", str(instance),
                            "--seed", str(trial["seed"]), "--output", str(output_path)], check=True)
            compact = read_json(output_path)
            check(not success_errors(compact, read_instance(instance)), "軽量ログで最終工程表または予算が不正です。")
            check(all(compact[k] == original[k] for k in ("result", "schedule", "chromosome")),
                  "通常ログと最終解が一致しません。")
            def best_sequence(data):
                return [(p["evaluations"], p["makespan"], p["stage"], p["chain_id"]) for p in data["best_improvements"]]
            check(best_sequence(compact) == best_sequence(original), "軽量ログで最良値の改善履歴が変化しました。")
            old_pool, pool = original["elite_pool"], compact["elite_pool"]
            check(all(pool[k] == old_pool[k] for k in ("initial_state", "initial_candidate_evaluations",
                      "initial_evaluations", "child_evaluations", "sa_neighbor_evaluations", "rounds_completed", "replacements")),
                  "初期状態、巡数または評価内訳が一致しません。")
            chunks = old_pool["chunks"]
            totals = {"chunks":len(chunks), "neighbors":sum(c["n_after"] - c["n_before"] for c in chunks)}
            for k in ("accepted", "improving_accepted", "worsening_accepted", "best_improvements"):
                totals[k] = sum(c[k] for c in chunks)
            check(totals == pool["chunk_totals"], "SAの区間別記録と軽量集約値が一致しません。")
            check(all(not pool[k] for k in ("chunks", "children", "rounds")), "軽量ログに大きな履歴が残っています。")
            pool["chunk_totals"]["neighbors"] += 1
            check(bool(success_errors(compact)), "区間評価数の不一致を検出できません。")
            observations.append({"instance":instance.stem, "seed":trial["seed"], "variant":label,
                                 "matched_evaluations":compact["budget"]["evaluations"],
                                 "improvement_events":len(compact["best_improvements"]), "makespan":compact["result"]["makespan"],
                                 "initial_fingerprint":pool["initial_state"]["fingerprint"], "matched_chunk_totals":totals,
                                 "full_log_bytes":old_path.stat().st_size, "compact_log_bytes":output_path.stat().st_size,
                                 "full_log_sha256":file_hash(old_path), "compact_log_sha256":file_hash(output_path)})
    return {"status":"passed", "scope":"10万評価の固定予算で初期状態、評価別最良値、SA件数と最終工程表を再照合",
            "original_binary_sha256":manifest["executable"]["sha256"], "binary_sha256":file_hash(executable),
            "wall_seconds":time.perf_counter() - start, "trials":observations}


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        data = audit(resolve_path(args.executable))
        write_json(resolve_path(args.output), data)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as e:
        parser.exit(1, f"軽量ログの照合に失敗しました。{e}\n")
    print("長予算用の軽量ログが、再実行した既存2試行と一致しました。")
