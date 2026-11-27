"""小さな入力で保存選抜・親識別・時間切れを保存済み実行ファイルから独立照合する。"""

from bisect import bisect_left
from collections import Counter
from datetime import datetime
from functools import lru_cache
from itertools import combinations
from math import log2
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import json
import subprocess
import sys

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_instance, read_json, resolve_path, success_errors, write_json
from research_records import JST


def require(ok, message):
    if not ok:
        raise ValueError(message)


def entropy(features):
    def binary(n):
        p = n / len(features)
        return -(p * log2(p) + (1 - p) * log2(1 - p)) if 0 < p < 1 else 0.
    return sum(binary(sum(bit)) for bit in zip(*features)) / len(features[0])


def order_features(instance):
    @lru_cache(maxsize=4096)
    def decode(chromosome):
        jobs, machines = instance["jobs"], instance["machines"]
        next_step, ready = [0] * jobs, [0] * jobs
        lines = [[] for _ in range(machines)]
        for job in chromosome:
            machine, duration = instance["operations"][job][next_step[job]]
            intervals = lines[machine]
            t = ready[job]
            for begin, end, _ in intervals:
                if t + duration <= begin:
                    break
                t = max(t, end)
            intervals.append((t, t + duration, job))
            intervals.sort()
            ready[job] = t + duration
            next_step[job] += 1
        bits = []
        for intervals in lines:
            ranks = {job: i for i, (_, _, job) in enumerate(intervals)}
            bits.extend(ranks[a] < ranks[b] for a, b in combinations(range(jobs), 2))
        return bits
    return decode


def inspect(run, instance, config):
    rows = run["elite_pool"]["rounds"]
    features = order_features(instance)
    counts = Counter()
    examples = {}
    for i, r in enumerate(rows):
        archive = [tuple(x["chromosome"]) for x in r["archive"]]
        require(len(archive) == len(set(archive)) <= config["archive_size"], "保存数または重複除去が不正です")
        if len(archive) < config["archive_size"]:
            counts["under_capacity"] += 1
        if i > 0 and r["gate_rejected"] == r["proposals"] > 0:
            require(all(x["makespan"] > rows[i-1]["archive_worst"] and x["eligible"] is False
                        for x in r["proposal_details"]), "ゲート判定と提案解が不一致です")
            require(set(archive) == {tuple(x["chromosome"]) for x in rows[i-1]["archive"]}
                    and r["new_admitted"] == 0, "全不採用時に旧保存集団が変化しました")
            counts["all_rejected"] += 1
            examples.setdefault("all_rejected", {"round": i, "old_worst": rows[i-1]["archive_worst"],
                                "proposed": [x["makespan"] for x in r["proposal_details"]]})
        current = [features(archive[0])]
        for j, trace in enumerate(r["selection_trace"], start=1):
            band = list(map(tuple, trace["band"]))
            scores = [entropy(current + [features(candidate)]) for candidate in band]
            best = max(scores)
            ties = [k for k, h in enumerate(scores) if best - h <= 1e-12]
            require(band[ties[0]] == tuple(trace["selected"]) == archive[j],
                    "帯内選抜が独立再計算した最大H・同値先頭規則と不一致です")
            current.append(features(archive[j]))
            counts["bands"] += 1
            if len(ties) >= 2:
                counts["tied_maximum"] += 1
                examples.setdefault("tied_maximum", {"round": i, "selected_slot": j, "scores": scores,
                                                      "tied_indices": ties, "selected_index": ties[0]})
            if len(band) < config["archive_band_size"]:
                counts["narrow_band"] += 1
        require(abs(r["archive_h"] - entropy([features(c) for c in archive])) < 1e-12,
                "保存Hと全染色体からの再計算が一致しません")
    ticks = [r["evaluations"] for r in rows]
    for child in run["elite_pool"]["children"]:
        row = rows[bisect_left(ticks, child["evaluations"]) - 1]
        members = {(x["source_id"], x["hash"]): x["chromosome"] for x in row["archive"]}
        pairs = list(zip(child["parent_ids"], child["parent_hashes"]))
        require(len(pairs) == len(set(child["parent_hashes"])) == min(2, len(members))
                and all(pair in members for pair in pairs), "子の実親が一巡開始時の異なる保存染色体と一致しません")
        counts["children_checked"] += 1
        if len(pairs) == 1:
            counts["single_parent"] += 1
        elif pairs[0][0] == pairs[1][0]:
            require(members[pairs[0]] != members[pairs[1]], "同一出所の別親を識別できません")
            counts["same_source_distinct_chromosomes"] += 1
            examples.setdefault("same_source_distinct_chromosomes", {"child_id": child["chain_id"],
                                "round_at_start": row["round"], "parents": pairs})
    return {"counts": dict(counts), "examples": examples, "best": run["result"]["makespan"],
            "rounds": len(rows) - 1, "evaluation_count": run["budget"]["evaluations"]}


def run_audit(exe, output):
    timer = perf_counter()
    protocol = ROOT / "configs/2026-11-24_entropy_elite_sa"
    ip = ROOT / "benchmarks-main/jobshop/instances/text/FisherThompson1963/ft06.txt"
    instance = read_instance(ip)
    base = {**read_json(protocol / "short_check.json"), "pool_debug_snapshots": True,
            "initial_candidates": 8, "archive_size": 8, "active_chains": 2, "sa_chunk_evaluations": 3,
            "chain_lifetime_evaluations": 10, "max_evaluations": 650, "mutation_rate": 1.0}
    report = {"recorded_jst": datetime.now(JST).isoformat(), "binary_sha256": file_hash(exe),
              "instance": "ft06", "instance_sha256": file_hash(ip), "fixed_config": base,
              "purpose": "境界を通る開発用入力での実装検証。研究の勝敗集計には加えない。",
              "zero_budget_timeout": [], "archive_trials": []}
    counts = Counter()
    with TemporaryDirectory(dir=ROOT / "build") as folder:
        directory = Path(folder)
        def invoke(i, config, seed):
            file = directory / f"cfg{i}.json"
            write_json(file, config)
            p = subprocess.run([str(exe), "--instance", str(ip), "--config", str(file), "--seed", str(seed)],
                               timeout=30, capture_output=True)
            return p.returncode, json.loads(p.stdout)
        for i, model in enumerate(("elite_pool_sa", "elite_multistart_sa", "sa")):
            source = read_json(protocol / "single_sa.json") if model == "sa" else dict(base, method=model)
            args = dict(source, max_evaluations=0, time_limit_seconds=1e-12)
            rc, data = invoke(i, args, 0)
            require(rc == 3 and data["status"] == "no_solution" and data["result"]["makespan"] is None
                    and data["result"]["valid"] is False and data["result"]["termination_reason"] == "time_limit"
                    and data["budget"]["evaluations"] == 0, "評価前時間切れを成功として扱いました")
            report["zero_budget_timeout"].append({"method": model, "seed": 0, "limit_seconds": 1e-12,
                   "returncode": rc, "status": data["status"], "reason": data["result"]["termination_reason"],
                   "makespan": None, "evaluations": 0, "elapsed_seconds": data["budget"]["elapsed_seconds"]})
        for i, (seed, override) in enumerate([(0, {}), (4, {}), (6, {}), (0, {"initial_candidates": 2}),
                (0, {"archive_size": 1, "active_chains": 1, "initial_candidates": 3})], start=3):
            args = {**base, **override}
            rc, run = invoke(i, args, seed)
            require(rc == 0 and not success_errors(run, instance), "境界試行の最終解を検証できません")
            details = inspect(run, instance, args)
            report["archive_trials"].append({"seed": seed, "overrides": override, **details})
            counts.update(details["counts"])
    required = ("all_rejected", "under_capacity", "tied_maximum", "narrow_band", "single_parent",
                "same_source_distinct_chromosomes")
    require(all(counts[k] > 0 for k in required), "指定の選抜境界が一部未観測です")
    report.update(archive_counts=dict(counts), wall_seconds=perf_counter() - timer)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, report)
    return counts


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description="少数のft06試行で保存選抜と評価前時間切れを独立検査します")
    parser.add_argument("--executable", required=True, help="検証対象のソルバー")
    parser.add_argument("--output", required=True, help="新規の監査JSON保存先")
    args = parser.parse_args()
    try:
        print(dict(run_audit(resolve_path(args.executable), resolve_path(args.output))))
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        print("境界検査に失敗しました：" + format_error(error), file=sys.stderr)
        raise SystemExit(1)
