"""周期SA付きGAの11月25日追試から初期・各完了世代・終了時を抽出する。"""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import io
from itertools import product
import json
from math import isclose, isfinite
import os
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, chromosome_errors, file_hash, read_instance, read_json, success_errors, write_json
from analyze_elite_selection import population_h

SOURCE = ROOT / "results/research_records/2026-11-25/all_pairs_extension"
OUTPUT = SOURCE.parent / "generation_trajectories"
METHODS = ("entropy4", "random4")
SEEDS = list(range(2026113000, 2026113015))
FIELDS = ("problem", "seed", "method", "run_id", "optimum", "phase", "generation",
          "completed_generations", "evaluations", "ga_evaluations", "sa_evaluations",
          "best_makespan", "best_gap_pct", "population_h", "entropy_before_sa", "sa_applied",
          "elapsed_seconds")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def trace(writer, row, raw, optimum, archived):
    run_id = row["run_id"]
    method = row["variant"]
    problem = Path(row["instance"]).stem
    seed = row["seed"]
    history, events = raw["history"], raw["sa_events"]
    best = raw["best_improvements"]
    ticks = [v["evaluations"] for v in best]
    makespans = [v["makespan"] for v in best]
    result, budget = raw["result"], raw["budget"]
    cfg = raw["config"]
    require((cfg["population_size"], cfg["elite_count"], cfg["sa_interval"], cfg["sa_iterations"],
             cfg["sa_target_count"], cfg["log_interval"], cfg["max_evaluations"], cfg["time_limit_seconds"])
            == (40, 4, 10, 200, 1, 1, 100001, 0), f"集団サイズ・SA・記録条件が異なります {run_id}")
    require(result["generations"] == 1787 and result["termination_reason"] == "evaluation_limit"
            and (budget["evaluations"], budget["ga_evaluations"], budget["sa_evaluations"], budget["sa_calls"])
            == (100001, 64401, 35600, 178) and len(history) == 1789 and len(events) == 178
            and len(ticks) > 0 and ticks[0] == 1 and ticks[-1] <= budget["evaluations"]
            and all(x < y for x, y in zip(ticks, ticks[1:]))
            and all(x > y for x, y in zip(makespans, makespans[1:])),
            f"終了条件・評価予算・世代または最良値履歴に不一致があります {run_id}")
    prefix = (problem, seed, method, run_id, optimum)
    phases = Counter()
    last_time = -1
    for gen, obs in enumerate(history):
        partial = gen == result["generations"] + 1
        phase = "terminal_partial" if partial else "post_generation" if gen else "initial"
        phases[phase] += 1
        complete = min(gen, result["generations"])
        evals, sa = obs["evaluations"], obs["sa_evaluations"]
        ga = evals - sa
        cost = obs["best_makespan"]
        post = obs["entropy_after_sa"]
        pre = obs["entropy_before_sa"]
        event_ran = gen > 0 and not partial and gen % cfg["sa_interval"] == 0
        elapsed = obs["elapsed_seconds"]
        # 世代末で通常の子を36個、終了時の未採用世代では29個だけ評価した。
        expected_ga = cfg["population_size"] + complete * (cfg["population_size"] - cfg["elite_count"])
        if partial:
            expected_ga += 29
        expected_sa = (complete // cfg["sa_interval"]) * cfg["sa_iterations"]
        require(obs["generation"] == gen and obs["generation_complete"] == (not partial)
                and obs["sa_applied"] == event_ran and (ga, sa) == (expected_ga, expected_sa)
                and cost == makespans[bisect_right(ticks, evals) - 1] and cost >= optimum
                and 0 <= pre <= 1 and 0 <= post <= 1
                and last_time <= elapsed <= budget["elapsed_seconds"],
                f"累積予算・スコア・H・観測時点に不一致があります {run_id} 世代{gen}")
        if event_ran:
            ev = events[gen // cfg["sa_interval"] - 1]
            # 1回のSA開始と終了を最良値のイベントログにも照合する。
            begin = ev["evaluations_before"]
            require(ev["generation"] == gen and ev["neighbor_evaluations"] == cfg["sa_iterations"]
                    and ev["evaluations_after"] == evals and begin == evals - cfg["sa_iterations"]
                    and ev["sa_evaluations_after"] == sa and ev["sa_evaluations_before"] == sa - cfg["sa_iterations"]
                    and ev["global_best_after"] == cost
                    and ev["global_best_before"] == makespans[bisect_right(ticks, begin) - 1]
                    and ev["entropy_before_sa"] == pre and not ev["interrupted"],
                    f"SA事象と世代末の記録が一致しません {run_id} 世代{gen}")
        else:
            require(pre == post, f"SA未実行なのにHの前後が異なります {run_id} 世代{gen}")
        if partial:
            require(post == history[-2]["entropy_after_sa"] and not obs["generation_complete"]
                    and (evals, ga, sa) == (100001, 64401, 35600),
                    f"未採用の終了世代が直前の40個体と一致しません {run_id}")
        gap = 100 * (cost - optimum) / optimum
        writer.writerow((*prefix, phase, gen, complete, evals, ga, sa, cost, gap, post, pre, int(event_ran), elapsed))
        last_time = elapsed
    suffix = "h" if method == "entropy4" else "random"
    weighted_h, final_h, _ = population_h(history, False)
    require(archived["run_"+suffix] == run_id and int(archived["optimum"]) == optimum
            and result["makespan"] == cost == int(archived["makespan_"+suffix])
            and isclose(gap, float(archived["gap_"+suffix]), rel_tol=0, abs_tol=1e-12)
            and isclose(weighted_h, float(archived["mean_h_"+suffix]), rel_tol=0, abs_tol=1e-12)
            and isclose(budget["elapsed_seconds"], float(archived["seconds_"+suffix]), rel_tol=0, abs_tol=1e-10),
            f"11月25日の問題・seed別集計と一致しません {run_id}")
    return phases, {"gap_pct": gap, "mean_h": weighted_h, "final_h": final_h}, int(cost < history[-2]["best_makespan"])


def extract(source, out):
    started = perf_counter()
    manifest, summary = read_json(source/"manifest.json"), read_json(source/"summary.json")
    previous = read_json(source/"analysis.json")
    with (source/"pairs.csv").open(encoding="utf-8-sig", newline="") as f:
        archive = {(r["instance"], int(r["seed"])):r for r in csv.DictReader(f) if r["cohort"] == "new15"}
    names = [Path(n).stem for n in manifest["experiment"]["instances"]]
    expected = set(product(names, SEEDS, METHODS))
    trials = manifest["trial_plan"]
    keys = [(Path(t["instance"]).stem, t["seed"], t["variant"]) for t in trials]
    require(len(names) == 8 and len(trials) == 240 and len(archive) == 120 and
            len(set(t["run_id"] for t in trials)) == 240 and set(keys) == expected and
            manifest["experiment"]["seeds"] == SEEDS and summary["successful_runs"] == 240
            and summary["failed_runs"] == 0, "8問×15 seed×2方式の全試行を確認できません")
    artifacts = [manifest["executable"], manifest["experiment_file"], manifest["references_file"],
                 manifest["difficulty_catalog_file"], *manifest["configs"], *manifest["instances"]]
    for a in artifacts:
        require(file_hash(Path(a["path"])) == a["sha256"], f"入力または実行ファイルが原本と異なります {a['path']}")
    hashes = {a["path"]: a["sha256"] for a in artifacts}
    configs = {a["path"]: read_json(Path(a["path"])) for a in manifest["configs"]}
    instances = {a["path"]: read_instance(Path(a["path"])) for a in manifest["instances"]}
    out.mkdir(parents=True, exist_ok=True)
    outputs = ("base_history.csv.gz", "base_verification.json")
    require(not any((out/n).exists() for n in outputs), "既存の履歴または検証ファイルがあります。新規の保存先を指定してください")
    phases, terminal_changes = Counter(), Counter()
    endpoints = defaultdict(list)
    provenances = []
    with TemporaryDirectory(dir=out) as temporary:
        stage = Path(temporary)
        with (stage/outputs[0]).open("xb") as file, gzip.GzipFile(filename="", mode="wb", fileobj=file,
                compresslevel=5, mtime=0) as zipped, io.TextIOWrapper(zipped, encoding="utf-8", newline="") as text:
            writer = csv.writer(text, lineterminator="\n")
            writer.writerow(FIELDS)
            for item, (name, seed, method) in zip(trials, keys):
                rid = item["run_id"]
                record = read_json(source/(rid+".json"))
                meta = record["run_metadata"]
                raw_path = source/"raw"/(rid+".json")
                raw_bytes = raw_path.read_bytes()
                raw_sha = sha256(raw_bytes).hexdigest()
                raw = json.loads(raw_bytes)
                cfg = configs[item["config"]]
                optimum = manifest["references"][name]
                require(all(record.get(k) == v for k, v in raw.items()) and raw_sha == meta["raw_sha256"]
                        and record["run_id"] == rid and raw["status"] == "ok" and record["execution"]["returncode"] == 0
                        and raw["seed"] == seed == meta["requested_seed"] and Path(meta["instance_path"]).stem == name
                        and meta["variant"] == method and raw["method"] == cfg["method"] == "ga_periodic_sa"
                        and all(raw["config"].get(k) == v for k, v in cfg.items())
                        and meta["config_sha256"] == hashes[item["config"]] and meta["instance_sha256"] == hashes[item["instance"]]
                        and meta["binary_sha256"] == manifest["executable"]["sha256"]
                        and meta["experiment_sha256"] == manifest["experiment_file"]["sha256"]
                        and optimum["kind"] == "optimal" and optimum["lower_bound"] == optimum["upper_bound"] == optimum["value"],
                        f"原本・ハッシュ・試行の対応が一致しません {rid}")
                instance = instances[item["instance"]]
                errs = success_errors(record, instance, expected_seed=seed, expected_method="ga_periodic_sa")
                require(not errs and not chromosome_errors(record, instance), f"工程表または染色体を照合できません {rid}")
                counts, metrics, improved = trace(writer, item, raw, optimum["value"], archive[name, seed])
                phases.update(counts)
                terminal_changes[method] += improved
                endpoints[method].append(metrics)
                provenances.append({"run_id": rid, "problem": name, "seed": seed, "method": method,
                                    "raw_sha256": raw_sha, "raw_file": "raw/"+rid+".json"})
        average = {}
        for method, scored in endpoints.items():
            average[method] = {metric: mean(s[metric] for s in scored) for metric in scored[0]}
            logged = previous["cohorts"]["new15"]["overall"]["methods"][method]
            require(all(isfinite(val) and isclose(val, logged[k], rel_tol=0, abs_tol=1e-12)
                        for k, val in average[method].items()), "15 seedの手法別原集計と一致しません")
        require(phases == {"initial": 240, "post_generation": 240*1787, "terminal_partial": 240},
                "出力行数と完了・終了フラグが不整合です")
        verify = {"source": source.relative_to(ROOT).as_posix() if source.is_relative_to(ROOT) else str(source),
                  "manifest_sha256": file_hash(source/"manifest.json"), "reference_pairs_sha256": file_hash(source/"pairs.csv"),
                  "prior_analysis_sha256": file_hash(source/"analysis.json"), "solver_sha256": manifest["executable"]["sha256"],
                  "script_sha256": file_hash(Path(__file__)), "verified_runs": 240, "matched_pairs": 120,
                  "source_sha256_verified": True, "original_schedule_and_chromosome_verified": True,
                  "sa_events_crosschecked": 178*240, "row_counts": dict(phases), "total_rows": sum(phases.values()),
                  "last_partial_child_evaluations": 29, "last_complete_evaluations": 99972,
                  "terminal_evaluations": 100001, "improved_best_in_partial_by_method": dict(terminal_changes),
                  "means_matching_nov25_cohort": average, "history_sha256": file_hash(stage/outputs[0]),
                  "run_fingerprints": provenances, "extraction_seconds": perf_counter()-started}
        write_json(stage/outputs[1],verify)
        for name in outputs:
            os.link(stage/name, out/name)
    return verify


def main():
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=SOURCE,help="11月25日の全対H追試の原記録")
    parser.add_argument("--output",type=Path,default=OUTPUT,help="新規の抽出ファイルを作るフォルダ")
    args = parser.parse_args()
    try:
        v = extract(args.source.resolve(), args.output.resolve())
        print(f"原本{v['verified_runs']}試行・{v['total_rows']:,}行を照合して抽出しました。{args.output}")
    except (KeyError, OSError, ValueError, TypeError) as exc:
        print("世代履歴の抽出に失敗しました。"+format_error(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
