"""保存集団更新の人工順位・実行ログ・旧版との回帰を照合する。"""

from bisect import bisect_left
from collections import Counter
from datetime import datetime
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import json
import subprocess
import sys

from audit_pool_boundaries import entropy, order_features, require
from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_instance, read_json, resolve_path, success_errors, write_json
from research_records import JST


def rank_example(size, selected_only):
    """帯内の全選択分岐を列挙。各順位は別の候補を表す。"""
    counts = Counter()
    subsets = set()

    def walk(chosen, pending):
        if len(chosen) == 8:
            require(len(set(chosen)) == 8 and chosen[0] == 1, "人工例の個数または最良解保護が不正です")
            counts[max(chosen)] += 1
            subsets.add(tuple(sorted(chosen)))
            return
        width = min(4, len(pending) - (8 - len(chosen)) + 1)
        for member in pending[:width]:
            rest = [x for x in pending if x != member] if selected_only else pending[width:]
            walk(chosen + [member], rest)

    walk([1], list(range(2, size + 1)))
    return {"candidates": size, "rule": "v2" if selected_only else "v1", "branches": sum(counts.values()),
            "distinct_archives": len(subsets), "worst_rank_frequencies": dict(sorted(counts.items())),
            "worst_retained_branches": counts[size]}


def score_map(entries):
    return {tuple(x["chromosome"]): x["makespan"] for x in entries}


def inspect(run, config, instance):
    pool, budget = run["elite_pool"], run["budget"]
    require(budget["evaluations"] == budget["ga_evaluations"] + budget["sa_evaluations"]
            == config["max_evaluations"], "総予算と評価内訳が一致しません")
    require(budget["ga_evaluations"] == config["initial_candidates"] + len(pool["children"]), "初期・子評価が一致しません")
    features = order_features(instance)
    rows, chunks = pool["rounds"], pool["chunks"]
    counts = Counter()
    previous_states = {}
    for c in chunks:
        n0, n1 = c["n_before"], c["n_after"]
        require(n1 - n0 == c["evaluations_after"] - c["evaluations_before"] > 0, "SAの区間評価数が不正です")
        counts["neighbor_evaluations"] += n1 - n0
        for n, key in ((n0, "temperature_first"), (n1 - 1, "temperature_last")):
            fraction = n / (config["chain_lifetime_evaluations"] - 1)
            t0, tmin = config["sa_initial_temperature"], config["sa_min_temperature"]
            require(isclose(c[key], t0 * (tmin / t0) ** fraction, rel_tol=1e-12), "区間の温度が不一致です")
        last = previous_states.get(c["chain_id"])
        if last:
            require(all(last[k] == c[k + "_before"] for k in ("current", "best", "n")), "SAの区間接続が不正です")
        previous_states[c["chain_id"]] = c["state_after"]
    require(counts["neighbor_evaluations"] == budget["sa_evaluations"], "SA区間の総評価数が不一致です")

    latest = {}
    cursor = 0
    old = {}
    for i, row in enumerate(rows):
        group = score_map(row["archive"])
        genes = list(group)
        capacity = config["archive_size"]
        require(len(genes) == len(row["archive"]) <= capacity, "保存集団の重複または容量超過です")
        proposals = row["proposal_details"]
        eligible = [p for p in proposals if p["eligible"]]
        require(all(p["eligible"] == (not i or p["makespan"] <= max(old.values())) for p in proposals),
                "品質ゲートに矛盾があります")
        candidates = {genes[0]: group[genes[0]], **old, **score_map(eligible)}
        incoming = set(score_map(eligible)) - old.keys()
        require(row["candidate_count"] == len(candidates) and row["eligible_proposals"] == len(eligible)
                and row["duplicates"] == 1 + len(old) + len(eligible) - len(candidates)
                and row["proposals"] == len(proposals) and row["gate_rejected"] == len(proposals) - len(eligible)
                and row["new_eligible"] == len(incoming) and row["new_admitted"] == len(incoming & group.keys()),
                "候補数・適格数・採用数・重複数が復元結果と一致しません")
        require(group[genes[0]] == min(candidates.values()) == min(e["makespan"] for e in run["best_improvements"]
                if e["evaluations"] <= row["evaluations"]), "最良解を保護できていません")
        require(all(candidates.get(g) == group[g] for g in genes), "保存候補の染色体または評価が不一致です")
        prior = max(old.values()) if i else None
        for field, expected in (
                ("prior_worst", prior),
                ("better_than_prior_worst", sum(v < prior for v in candidates.values()) if i else None),
                ("equal_to_prior_worst", sum(v == prior for v in candidates.values()) if i else None),
                ("retained_equal_to_prior_worst", sum(v == prior for v in group.values()) if i else None)):
            require(row[field] == expected, "旧最悪値に関する集計が不一致です")
        if i and proposals and not eligible:
            require(old == group, "全提案棄却時に保存集団が変わりました")
            counts["all_rejected_rounds"] += 1
        counts["duplicate_entries"] += row["duplicates"]
        widths = [len(s["band"]) for s in row["selection_trace"]]
        require(widths == row["band_widths"] and widths.count(1) == row["single_width_count"], "帯幅記録が不一致です")
        if len(candidates) <= capacity:
            require(not widths and group == candidates, "容量以下の候補を全保存できていません")
            counts["at_or_under_capacity"] += 1
            counts["under_capacity"] += len(candidates) < capacity
        else:
            require(len(widths) == capacity - 1 and len(genes) == capacity, "帯選択回数が不一致です")
        if i and len(candidates) > capacity:
            counts["updates_with_tied_makespans"] += len(set(candidates.values())) < len(candidates)
        pending = set(candidates) - {genes[0]}
        picked = [features(genes[0])]
        for j, step in enumerate(row["selection_trace"], 1):
            band = list(map(tuple, step["band"]))
            members = set(band)
            chosen = tuple(step["selected"])
            require(0 < len(band) == len(members) == min(config["archive_band_size"], len(pending) - capacity + j + 1)
                    and members <= pending and chosen == genes[j] and chosen in members, "帯の構成または削除が不正です")
            require(not (pending - members) or max(candidates[g] for g in members) <= min(
                    candidates[g] for g in pending - members), "帯の候補が残りのmakespan順位を反映していません")
            if not i or config["archive_selection"] == "band_entropy":
                scores = [entropy(picked + [features(g)]) for g in band]
                require(chosen == next(g for g, h in zip(band, scores) if max(scores) - h <= 1e-12),
                        "独立計算した帯内最大Hの選択と不一致です")
                counts["entropy_bands"] += 1
            else:
                require(chosen == band[0], "ランダム帯の選択がシャッフル後の先頭と不一致です")
                counts["random_bands"] += 1
            picked.append(features(chosen))
            if i and config["archive_update_rule"] == "band_selected_only_v2":
                pending.remove(chosen)
            else:
                pending.difference_update(members)
        require(isclose(row["archive_h"], entropy([features(g) for g in genes]), abs_tol=1e-12), "集団Hが不一致です")
        while cursor < len(chunks) and chunks[cursor]["evaluations_after"] <= row["evaluations"]:
            chunk = chunks[cursor]
            latest[chunk["chain_id"]] = chunk["state_after"]
            cursor += 1
        for chain in row["chains"]:
            s = latest[chain["chain_id"]]
            for key in ("current", "best", "current_chromosome", "best_chromosome", "rng_fingerprint", "n"):
                require(chain[key] == s[key], "保存集団更新時にSAの状態が変化しました")
            counts["chain_snapshots"] += 1
        old = group
    ticks = [row["evaluations"] for row in rows]
    for child in pool["children"]:
        parents = rows[bisect_left(ticks, child["evaluations"]) - 1]["archive"]
        scores = {(x["source_id"], x["hash"]): x["makespan"] for x in parents}
        keys = list(zip(child["parent_ids"], child["parent_hashes"]))
        require(child["parent_makespans"] == [scores[k] for k in keys], "親の評価が実親と不一致です")
        counts["parents_checked"] += len(keys)
    return dict(counts)


def deterministic(value):
    if isinstance(value, dict):
        return {k: deterministic(v) for k, v in value.items() if not k.endswith("_seconds")}
    if isinstance(value, list):
        return [deterministic(v) for v in value]
    return value


def regression_evidence(run):
    return deterministic({k: run[k] for k in ("result", "schedule", "chromosome", "best_improvements")})


def audit(old_exe, new_exe, output):
    start = perf_counter()
    examples = [rank_example(12, False), rank_example(12, True), rank_example(9, True)]
    tied_worst = {"candidate_makespans": list(range(1, 12)) + [11], "rule": "v2",
                  "branches": examples[1]["branches"],
                  "worst_value_retained_branches": sum(n for rank, n in examples[1]["worst_rank_frequencies"].items()
                                                       if rank >= 11)}
    require(examples[0]["worst_retained_branches"] == examples[0]["branches"]
            and examples[1]["worst_retained_branches"] == 0
            and 0 < examples[2]["worst_retained_branches"] < examples[2]["branches"]
            and 0 < tied_worst["worst_value_retained_branches"] < tied_worst["branches"], "人工順位例が一致しません")
    builds = [read_json(exe.with_suffix(".build.json")) for exe in (old_exe, new_exe)]
    require(all(builds[0][k] == builds[1][k] for k in ("compiler", "flags", "mode")), "旧版とのビルド条件が異なります")
    ip = ROOT / "benchmarks-main/jobshop/instances/text/FisherThompson1963/ft06.txt"
    instance = read_instance(ip)
    base = dict(read_json(ROOT / "configs/2026-11-24_entropy_elite_sa/short_check.json"), archive_size=8,
                active_chains=4, sa_chunk_evaluations=3, chain_lifetime_evaluations=10, max_evaluations=650,
                mutation_rate=1.0, pool_debug_snapshots=True)
    report = {"recorded_jst": datetime.now(JST).isoformat(), "purpose": "人工例とft06短試行による更新規則の監査",
              "old_binary_sha256": file_hash(old_exe), "new_binary_sha256": file_hash(new_exe),
              "instance": "ft06", "instance_sha256": file_hash(ip), "script_sha256": file_hash(Path(__file__)),
              "compiler_version": builds[0]["compiler"]["version"], "flags": builds[0]["flags"],
              "base_config": base, "synthetic_rank_examples": examples, "tied_worst_example": tied_worst, "short_cases": []}
    totals = Counter()
    with TemporaryDirectory(dir=ROOT / "build") as tmp:
        def invoke(exe, args, seed):
            config_file = Path(tmp) / "config.json"
            config_file.write_text(json.dumps(args), encoding="utf-8")
            t = perf_counter()
            proc = subprocess.run([str(exe), "--instance", str(ip), "--config", str(config_file), "--seed", str(seed)],
                                  capture_output=True, timeout=40)
            require(proc.returncode == 0, "ソルバーが正常終了しませんでした " + proc.stderr.decode("utf-8", "replace"))
            raw = json.loads(proc.stdout)
            errors = success_errors(raw, instance, expected_seed=seed, expected_method="elite_pool_sa")
            require(not errors, "最終解の検査に失敗しました " + " / ".join(errors))
            return raw, perf_counter() - t

        for initial, seed in ((12, 0), (2, 4)):
            reference_state = None
            initial_trajectory = None
            for mode in ("band_entropy", "band_random"):
                config = dict(base, initial_candidates=initial, archive_selection=mode)
                legacy, elapsed = invoke(old_exe, config, seed)
                record = {"initial_candidates": initial, "seed": seed, "selection": mode, "old_wall_seconds": elapsed,
                          "old_v1_best": legacy["result"]["makespan"], "runs": []}
                for rule in ("band_whole_v1", "band_selected_only_v2"):
                    settings = dict(config, archive_update_rule=rule)
                    run, elapsed = invoke(new_exe, settings, seed)
                    state = run["elite_pool"]["initial_state"]
                    if reference_state is None:
                        reference_state = state
                    require(state == reference_state == legacy["elite_pool"]["initial_state"], "初期状態が一致しません")
                    first_child = run["elite_pool"]["children"][0]["evaluations"]
                    first_chunks = [c for c in run["elite_pool"]["chunks"] if c["evaluations_after"] < first_child]
                    if initial_trajectory is None:
                        initial_trajectory = first_chunks
                    require(first_chunks == initial_trajectory, "初回再出発より前のSA軌跡が条件間で異なります")
                    stats = inspect(run, settings, instance)
                    totals.update(stats)
                    if rule == "band_whole_v1":
                        require(regression_evidence(run) == regression_evidence(legacy), "旧v1の最良値履歴または最終解が変化しました")
                        require(run["elite_pool"]["chunks"] == legacy["elite_pool"]["chunks"], "旧v1のSA履歴が変化しました")
                    record["runs"].append({"rule": rule, "best": run["result"]["makespan"], "wall_seconds": elapsed,
                                           "evaluations": run["budget"]["evaluations"], "initial_fingerprint": state["fingerprint"],
                                           "rounds": len(run["elite_pool"]["rounds"]),
                                           "identical_chunks_before_first_child": len(first_chunks), "counts": stats})
                record["v1_regression_match"] = True
                report["short_cases"].append(record)
    require(all(totals[k] for k in ("all_rejected_rounds", "under_capacity", "duplicate_entries", "random_bands",
                "entropy_bands", "parents_checked", "chain_snapshots", "updates_with_tied_makespans")),
            "境界検査の一部が未通過です")
    report.update(status="passed", counts=dict(totals), wall_seconds=perf_counter() - start)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, report)
    return report


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--old-executable", required=True)
    parser.add_argument("--new-executable", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        report = audit(resolve_path(args.old_executable), resolve_path(args.new_executable), resolve_path(args.output))
        print("検査完了", report["counts"])
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        print("更新規則の検査に失敗しました " + format_error(error), file=sys.stderr)
        raise SystemExit(1)
