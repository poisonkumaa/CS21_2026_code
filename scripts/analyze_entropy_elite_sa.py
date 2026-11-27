"""継続するSA系統と保存集団の主実験を、対応の取れた全試行から集計する。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from itertools import product
import csv
import json
from math import ceil
from pathlib import Path
from statistics import mean, median, stdev
import sys

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_instance, read_json, resolve_path, success_errors, write_json
from research_records import JST, reserve_dated_directory

ENTROPY, RANDOM, MULTI, SINGLE = METHODS = (
    "elite_sa_entropy", "elite_sa_random", "elite_multistart_continuous", "single_sa")
LABELS = {ENTROPY: "更新時エントロピー", RANDOM: "更新時ランダム",
          MULTI: "継続多始点SA", SINGLE: "単独SA"}
TRACE_METRICS = ("gap", "archive_best_gap", "archive_mean_gap", "archive_worst_gap",
                 "archive_h", "current_h", "unique_orders", "archive_size")
STAGES = ("pilot", "main", "time")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def variant(cfg):
    method = cfg["method"]
    if method == "sa":
        return SINGLE
    if method == "elite_multistart_sa":
        return MULTI
    if method == "elite_pool_sa":
        mode = cfg["archive_selection"]
        if mode in ("band_entropy", "band_random"):
            return ENTROPY if mode == "band_entropy" else RANDOM
    raise ValueError(f"今回の実験計画にない探索設定です。{cfg}")


def gap(value, reference):
    return (value - reference) * 100.0 / reference


def distribution(values):
    return {"mean": mean(values), "median": median(values), "sd_sample": stdev(values) if len(values) > 1 else None,
            "best": min(values), "worst": max(values)}


def counts(differences):
    return [sum(x < 0 for x in differences), sum(x == 0 for x in differences), sum(x > 0 for x in differences)]


def archive_observation(r, reference):
    return (gap(r["archive_best"], reference), gap(r["archive_mean"], reference),
            gap(r["archive_worst"], reference), r["archive_h"], r["current_h"],
            r["unique_orders"], r["archive_size"])


class Trajectories:
    """全問題のseed数が等しい固定評価実験で、観測値の変化量を実評価番号ごとに合計する。"""

    def __init__(self):
        self.delta = {m: {k: defaultdict(float) for k in TRACE_METRICS} for m in METHODS}
        self.start = {}

    def add(self, method, key, pairs):
        old = 0.0
        start = None
        changes = self.delta[method][key]
        for tick, value in pairs:
            if start is None:
                start = tick
                changes[tick] += value
            elif value != old:
                changes[tick] += value - old
            old = value
        if start is not None:
            first = self.start.setdefault((method, key), start)
            check(first == start, "曲線を平均する試行の最初の観測評価数が一致しません。")

    def means(self, n, limit):
        curves = {}
        for m in METHODS:
            curves[m] = {}
            for key, changes in self.delta[m].items():
                if not changes:
                    continue
                total = 0.0
                points = []
                for e, delta in sorted(changes.items()):
                    total += delta
                    points.append([e, total / n])
                if points[-1][0] < limit:
                    points.append([limit, points[-1][1]])
                curves[m][key] = points
        return curves


def reduce_pool(raw, method, reference, curves):
    pool = raw["elite_pool"]
    cfg, b = raw["config"], raw["budget"]
    rounds, chunks = pool["rounds"], pool["chunks"]
    initial, fresh, neighbors = (pool[k] for k in (
        "initial_candidate_evaluations", "child_evaluations", "sa_neighbor_evaluations"))
    check(initial + fresh + neighbors == b["evaluations"] and initial + fresh == b["ga_evaluations"]
          and neighbors == b["sa_evaluations"], "初期・子・近傍の評価内訳を照合できません。")
    by_chain = {}
    for c in chunks:
        id_ = c["chain_id"]
        chain = by_chain.setdefault(id_, {
            "chain_id": id_, "parent_ids": c["parent_ids"], "neighbors": 0, "accepted": 0,
            "worse": 0, "improvements": 0, "start_makespan": c["best_before"], "best_makespan": c["best_before"]})
        n = c["n_after"] - c["n_before"]
        check(n > 0 and chain["neighbors"] == c["n_before"]
              and 0 <= c["worsening_accepted"] <= c["accepted"] <= n
              and 0 <= c["best_improvements"] <= n
              and chain["best_makespan"] == c["best_before"] and c["best_after"] <= c["best_before"],
              f"系統{id_}の区間ログの継続性・受理数が一致しません。")
        chain["neighbors"] += n
        chain["accepted"] += c["accepted"]
        chain["worse"] += c["worsening_accepted"]
        chain["improvements"] += c["best_improvements"]
        chain["best_makespan"] = c["best_after"]
    # 最後の子の初回評価の直後でも総予算に達し得る。近傍0回のこの系統も一覧に残す。
    for child in pool["children"]:
        chain = by_chain.setdefault(child["chain_id"],{
            "chain_id": child["chain_id"], "parent_ids": child["parent_ids"], "neighbors": 0, "accepted": 0,
            "worse": 0, "improvements": 0, "start_makespan": child["makespan"], "best_makespan": child["makespan"]})
        check(chain["start_makespan"] == child["makespan"] and chain["parent_ids"] == child["parent_ids"],
              "子の初期状態とSA系統の記録が一致しません。")
    check(sum(c["neighbors"] for c in by_chain.values()) == neighbors, "SA区間の近傍回数合計が予算と一致しません。")
    is_update = method in (ENTROPY, RANDOM)
    updates = rounds[1:] if is_update else []
    evaluations = [r["evaluations"] for r in rounds]
    check(all(0 <= r["archive_h"] <= 1 and 0 <= r["current_h"] <= 1
              and 1 <= r["unique_orders"] <= r["archive_size"] <= cfg["archive_size"]
              and r["archive_best"] <= r["archive_mean"] <= r["archive_worst"] for r in rounds),
          "保存集団のH・品質・サイズの関係が不正です。")
    check(all(x < y for x, y in zip(evaluations, evaluations[1:]))
          and (not rounds or (rounds[0]["round"] == 0 and evaluations[-1] <= b["evaluations"]
                              and len(rounds) == pool["rounds_completed"] + 1)),
          "保存集団の初期化または一巡完了時の評価番号が不正です。")
    if not is_update and rounds:
        check(all(archive_observation(r, reference)[:4] == archive_observation(rounds[0], reference)[:4]
                  and r["unique_orders"] == rounds[0]["unique_orders"] for r in rounds)
              and fresh == pool["replacements"] == 0, "多始点参照の保存集団または系統数が変わりました。")
    for r in updates:
        check(0 <= r["gate_rejected"] <= r["proposals"]
              and 0 <= r["new_admitted"] <= r["new_eligible"] <= r["proposals"] - r["gate_rejected"],
              "品質ゲート・新規採用数が提案数と整合しません。")
    init = pool["initial_state"]
    if init:
        check(rounds and init["evaluations"] == pool["initial_evaluations"] == rounds[0]["evaluations"]
              and pool["initial_evaluations"] == cfg["initial_candidates"] * (1 + cfg["sa_chunk_evaluations"]),
              "完了した初期化の評価回数が計画と一致しません。")
    if curves is not None and rounds:
        observations = [archive_observation(r, reference) for r in rounds]
        for index, k in enumerate(TRACE_METRICS[1:]):
            curves.add(method, k, zip(evaluations, (row[index] for row in observations)))
    area_h = None
    if rounds and b["evaluations"] > evaluations[0]:
        widths = [stop - start for start, stop in zip(evaluations, [*evaluations[1:], b["evaluations"]])]
        area_h = sum(r["archive_h"] * width for r, width in zip(rounds, widths)) / sum(widths)
    return {
        "initial_fingerprint": init["fingerprint"] if init else None, "initial_evaluations": pool["initial_evaluations"],
        "initial_candidates": initial, "children": fresh, "neighbors": neighbors, "rounds": pool["rounds_completed"],
        "replacements": pool["replacements"], "mean_archive_h": area_h,
        "final_archive_h": rounds[-1]["archive_h"] if rounds else None,
        "final_current_h": rounds[-1]["current_h"] if rounds else None,
        "final_unique_orders": rounds[-1]["unique_orders"] if rounds else None,
        "accepted": sum(x["accepted"] for x in by_chain.values()),
        "worse": sum(x["worse"] for x in by_chain.values()),
        "chain_improvements": sum(x["improvements"] for x in by_chain.values()),
        "proposals": sum(r["proposals"] for r in updates), "gate_rejected": sum(r["gate_rejected"] for r in updates),
        "duplicates": sum(r["duplicates"] for r in updates), "new_eligible": sum(r["new_eligible"] for r in updates),
        "new_admitted": sum(r["new_admitted"] for r in updates),
        "initial_selection_seconds": rounds[0]["selection_seconds"] if rounds else 0.0,
        "update_selection_seconds": sum(r["selection_seconds"] for r in updates),
    }, list(by_chain.values())


def reduce_single(raw):
    events = raw["sa_events"]
    check(len(events) == 1, "単独SAが1本の探索として完了していません。")
    ev = events[0]
    n, b = ev["neighbor_evaluations"], raw["budget"]
    check(n + 1 == b["evaluations"], "単独SAの初期解1回と近傍回数の和が一致しません。")
    c = {"chain_id": 0, "parent_ids": [], "neighbors": n, "accepted": ev["accepted_moves"],
         "worse": ev["accepted_worsening_moves"], "improvements": ev["local_best_improvements"],
         "start_makespan": ev["individual_makespan_before"], "best_makespan": raw["result"]["makespan"]}
    fields = dict.fromkeys(("initial_fingerprint", "final_archive_h", "mean_archive_h", "final_current_h",
                            "final_unique_orders", "rounds", "proposals", "gate_rejected", "duplicates",
                            "new_eligible", "new_admitted", "initial_selection_seconds", "update_selection_seconds"))
    fields.update(initial_evaluations=1, initial_candidates=1, children=0, neighbors=n, replacements=0,
                  accepted=c["accepted"], worse=c["worse"], chain_improvements=c["improvements"])
    return fields, [c]


def analyze_phase(folder, stage):
    folder = resolve_path(folder)
    manifest, summary = (read_json(folder / f) for f in ("manifest.json", "summary.json"))
    metadata = manifest["experiment"]
    time_mode = stage == "time"
    names = [Path(path).stem for path in metadata["instances"]]
    seeds = metadata["seeds"]
    check(len(names) == len(set(names)) and len(seeds) == len(set(seeds)), "実験計画に重複があります。")
    expect = 4 * len(names) * len(seeds)
    check(expect == manifest["run_count"] == summary["successful_runs"]
          and summary["failed_runs"] == 0 and (not time_mode or manifest["workers"] == 1),
          f"{stage}の全試行の正常終了または並列条件を確認できません。{folder}")
    configs, ids, h_configs = {}, {}, {}
    for path, item in zip(map(resolve_path, metadata["configs"]), manifest["configs"], strict=True):
        cfg = read_json(path)
        key = variant(cfg)
        check(key not in configs and file_hash(path) == item["sha256"], f"設定ハッシュ・識別子に不整合があります。{path}")
        configs[key] = cfg
        ids[item["path"]] = key
        h_configs[key] = item["sha256"]
    check(set(configs) == set(METHODS), "4方式の設定が揃っていません。")
    check({k: v for k,v in configs[ENTROPY].items() if k != "archive_selection"}
          == {k: v for k,v in configs[RANDOM].items() if k != "archive_selection"},
          "主比較で集団更新規則以外の指定値が異なります。")
    limits = {(cfg["max_evaluations"], cfg.get("time_limit_seconds", 0)) for cfg in configs.values()}
    check(len(limits) == 1, "予算の設定値が方式間で異なります。")
    limit, seconds = limits.pop()
    check((limit == 0 and seconds > 0) if time_mode else (limit > 0 and seconds == 0),
          "固定評価・固定時間の指定が予算と一致しません。")
    input_data, problems = {}, {}
    catalog = (manifest.get("difficulty_catalog") or {}).get("instances", {})
    for p, item in zip(map(resolve_path, metadata["instances"]), manifest["instances"], strict=True):
        h = file_hash(p)
        check(item["sha256"] == h, f"入力問題が計測時から変わりました。{p}")
        input_data[p.stem] = read_instance(p)
        ref = manifest["references"][p.stem]
        check(ref["kind"] == "optimal" and ref["lower_bound"] == ref["value"] == ref["upper_bound"],
              f"{p.stem}の証明済み参照値を上下界と照合できません。")
        problems[p.stem] = {"reference": ref["value"], "reference_kind": ref["kind"],
                            "difficulty": catalog.get(p.stem, {}).get("difficulty"), "sha256": h}
    reference_info = manifest["references_file"]
    check(file_hash(resolve_path(metadata["references"])) == reference_info["sha256"],
          "参照値ファイルのハッシュが計測時と一致しません。")
    curves = Trajectories() if stage == "main" else None
    records, chain_rows, seen = [], [], set()
    for t in manifest["trial_plan"]:
        method, instance, seed = ids[t["config"]], Path(t["instance"]).stem, t["seed"]
        key, run_id = (instance, seed, method), t["run_id"]
        check(key not in seen, f"{run_id}は重複した試行です。")
        seen.add(key)
        # 検証済みの試行を1本ずつ扱う。全工程表や区間を一度にメモリへ載せない。
        with (folder / (run_id + ".json")).open(encoding="utf-8") as handle:
            raw = json.load(handle)
        cfg, meta, b, result = raw["config"], raw["run_metadata"], raw["budget"], raw["result"]
        errors = success_errors(raw, input_data[instance], expected_seed=seed, expected_method=configs[method]["method"])
        check(not errors and raw["validation"].get("independent_schedule_check") and raw["validation"]["valid"]
              and raw["run_id"] == run_id and raw["execution"]["returncode"] == 0 and variant(cfg) == method,
              f"{run_id}の実行可能性または方式を確認できません。{'、'.join(errors)}")
        check(meta["binary_sha256"] == manifest["executable"]["sha256"]
              and meta["config_sha256"] == h_configs[method] and meta["instance_sha256"] == problems[instance]["sha256"]
              and meta["experiment_sha256"] == manifest["experiment_file"]["sha256"]
              and all(cfg.get(k) == v for k, v in configs[method].items()),
              f"{run_id}の設定または出所ハッシュが一致しません。")
        check(result["termination_reason"] == ("time_limit" if time_mode else "evaluation_limit")
              and (time_mode or b["evaluations"] == limit), f"{run_id}の停止理由・件数が条件と異なります。")
        improvements, best = raw["best_improvements"], result["makespan"]
        opt = problems[instance]["reference"]
        check(improvements and improvements[0]["evaluations"] == 1 and improvements[-1]["makespan"] == best
              and best >= opt and improvements[-1]["evaluations"] <= b["evaluations"]
              and all(x["evaluations"] < y["evaluations"] and x["makespan"] > y["makespan"]
                      for x,y in zip(improvements, improvements[1:])),
              f"{run_id}の厳密改善履歴を最終解と照合できません。")
        if curves is not None:
            curves.add(method, "gap", ((r["evaluations"], gap(r["makespan"], opt)) for r in improvements))
        try:
            detail, chains = (reduce_single(raw) if method == SINGLE else reduce_pool(raw, method, opt, curves))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{run_id}の区間・集団ログを照合できません。{exc}") from exc
        identity = {"stage": stage, "instance": instance, "seed": seed, "variant": method, "run_id": run_id}
        chain_rows.extend({**identity, **c} for c in chains)
        records.append({**identity, "makespan": best, "gap": gap(best, opt), "evaluations": b["evaluations"],
                        "search_seconds": b["elapsed_seconds"], "process_seconds": raw["execution"]["solver_process_elapsed_seconds"],
                        "termination_reason": result["termination_reason"], "global_improvements": len(improvements)-1,
                        **detail})
    check(seen == set(product(names, seeds, METHODS)), "問題・seed・方式の対応が実験計画と一致しません。")
    lookup = {(r["instance"], r["seed"], r["variant"]): r for r in records}
    pairs, cells = [], []
    matched_init = 0
    for name in names:
        for seed in seeds:
            related = [lookup[name, seed, m] for m in METHODS]
            fingerprints = {r["initial_fingerprint"] for r in related[:3]}
            check(len(fingerprints - {None}) <= 1 and (time_mode or None not in fingerprints),
                  f"新規3方式の初期状態が異なります。{name}, seed {seed}")
            matched_init += int(None not in fingerprints)
            e, r, *_ = related
            pairs.append({"stage": stage, "instance": name, "seed": seed, "entropy_makespan": e["makespan"],
                          "random_makespan": r["makespan"], "difference_makespan": e["makespan"] - r["makespan"],
                          "difference_gap": e["gap"] - r["gap"],
                          "difference_archive_h": (e["mean_archive_h"] - r["mean_archive_h"]
                                                   if None not in (e["mean_archive_h"], r["mean_archive_h"]) else None)})
        for m in METHODS:
            runs = [lookup[name, seed, m] for seed in seeds]
            cells.append({"stage": stage, "instance": name, "variant": m, "n": len(runs),
                          **{key + "_" + stat: v for key in ("makespan", "gap", "evaluations", "search_seconds")
                             for stat, v in distribution([r[key] for r in runs]).items()}})
    all_gaps = {m: mean(c["gap_mean"] for c in cells if c["variant"] == m) for m in METHODS}
    contrasts = {}
    for other in (RANDOM, MULTI, SINGLE):
        pd = {n: [lookup[n,s,ENTROPY]["gap"] - lookup[n,s,other]["gap"] for s in seeds] for n in names}
        contrasts[other] = {
            "mean_difference": mean(mean(x) for x in pd.values()),
            "problem_counts": counts([mean(x) for x in pd.values()]),
            "counts": counts([delta for x in pd.values() for delta in x]),
            "instances": {n: {"mean": mean(x), "median": median(x), "counts": counts(x)} for n,x in pd.items()}}
    h_by_problem = {}
    for name in names:
        diffs = [r["difference_archive_h"] for r in pairs if r["instance"] == name and r["difference_archive_h"] is not None]
        if diffs:
            # H差は1e-12以内を同値に分類。表示する差の平均は丸め前の値を使う。
            h_by_problem[name] = {"mean_difference": mean(diffs), "n": len(diffs),
                                  "higher_equal_lower": counts([0 if abs(x) <= 1e-12 else -x for x in diffs])}
    h_means = [p["mean_difference"] for p in h_by_problem.values()]
    h_contrast = {"instances": h_by_problem, "problem_higher_equal_lower":
                  counts([0 if abs(x) <= 1e-12 else -x for x in h_means])}
    summary_methods = {}
    for m in METHODS:
        group = [r for r in records if r["variant"] == m]
        fields = ("search_seconds", "process_seconds", "evaluations", "initial_evaluations", "neighbors", "replacements",
                  "worse", "chain_improvements", "accepted", "proposals", "gate_rejected", "duplicates", "new_eligible", "new_admitted",
                  "initial_selection_seconds", "update_selection_seconds", "rounds", "mean_archive_h", "final_archive_h",
                  "final_current_h", "final_unique_orders")
        summary_methods[m] = {}
        for field in fields:
            values = [r[field] for r in group if r[field] is not None]
            summary_methods[m][field] = mean(values) if values else None
        proposals = sum(r["proposals"] or 0 for r in group)
        eligible = sum(r["new_eligible"] or 0 for r in group)
        admitted = sum(r["new_admitted"] or 0 for r in group)
        summary_methods[m]["admission_per_proposal"] = admitted/proposals if proposals else None
        summary_methods[m]["admission_per_eligible"] = admitted/eligible if eligible else None
        summary_methods[m]["gate_rejection_rate"] = sum(r["gate_rejected"] or 0 for r in group)/proposals if proposals else None
        summary_methods[m]["gap"] = all_gaps[m]
    data = {"stage": stage, "source": str(folder), "manifest_sha256": file_hash(folder/"manifest.json"),
            "executable": manifest["executable"]["path"], "experiment_file": manifest["experiment_file"]["path"],
            "binary_sha256": manifest["executable"]["sha256"], "config_sha256": h_configs,
            "references": reference_info, "experiment_sha256": manifest["experiment_file"]["sha256"],
            "workers": manifest["workers"], "seeds": seeds, "instances": problems, "conditions": configs,
            "workers_timing": summary["timing"], "order_seed": manifest["trial_order_seed"], "runs": len(records),
            "initial_states_matched": matched_init, "matched_pairs": len(pairs), "summaries": summary_methods,
            "contrasts": contrasts, "archive_h_contrast": h_contrast, "problem_summary": cells,
            "curves": curves.means(len(pairs), limit) if curves else {}}
    return data, records, pairs, chain_rows


def write_csv(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def pilot_limit(phase):
    return max(0.5, ceil(max(row["search_seconds_median"] for row in phase["problem_summary"]) * 2) / 2)


def main(argv=None):
    parser = JapaneseArgumentParser(description="継続SAの4方式比較を照合し、日付付きの数表・図・日本語レポートを保存します。")
    parser.add_argument("--pilot", required=True, help="開発用実験の結果フォルダ")
    parser.add_argument("--main", help="固定評価本実験の結果フォルダ")
    parser.add_argument("--time", help="逐次の固定時間実験の結果フォルダ")
    parser.add_argument("--check-pilot", action="store_true", help="開発用試行の動作・時間だけを検証します")
    args = parser.parse_args(argv)
    if not args.check_pilot and (not args.main or not args.time):
        parser.error("全結果の集計には --main と --time が必要です")
    try:
        start = datetime.now(JST)
        phases, records, pairs, chains = {}, [], [], []
        for stage in (("pilot",) if args.check_pilot else STAGES):
            print(f"{stage} の結果を照合しています。", flush=True)
            phase, phase_records, phase_pairs, phase_chains = analyze_phase(getattr(args,stage), stage)
            phases[stage] = phase
            records.extend(phase_records)
            pairs.extend(phase_pairs)
            chains.extend(phase_chains)
        budget = pilot_limit(phases["pilot"])
        if args.check_pilot:
            print(f"開発用{len(records)}試行を照合しました。共通初期状態の照合は{phases['pilot']['initial_states_matched']}組。"
                  f"計画の規則による固定時間は{budget:g}秒です。")
            return 0
        p, m, t = (phases[k] for k in STAGES)
        check(len({phase["binary_sha256"] for phase in phases.values()}) == 1, "三つの実験のビルドが一致しません。")
        check(set(p["instances"]) == set(t["instances"]) <= set(m["instances"])
              and set(t["seeds"]) == set(m["seeds"][:len(t["seeds"])])
              and not set(m["seeds"]) & set(p["seeds"]), "開発・本・時間の問題とseedが計画に対応していません。")
        check(all(cfg["time_limit_seconds"] == budget for cfg in t["conditions"].values()),
              "固定時間条件が開発用計時に基づく設定と異なります。")
        check([p["runs"], m["runs"], t["runs"]] == [60, 960, 60]
              and all(cfg["max_evaluations"] == 100_000 for phase in (p,m) for cfg in phase["conditions"].values()),
              "60 / 960 / 60件・固定100,000評価の事前計画と異なります。")
        sys.path.insert(0,str(ROOT))
        from visualizer.entropy_elite_sa_report import publish
        out = reserve_dated_directory(ROOT/"results/research_records","entropy_elite_sa_analysis",when=start)
        write_csv(out/"trials.csv", records)
        write_csv(out/"paired_differences.csv", pairs)
        write_csv(out/"chains.csv", chains)
        write_csv(out/"problem_summary.csv", [r for phase in phases.values() for r in phase["problem_summary"]])
        data = {"created_jst": datetime.now(JST).isoformat(), "analysis_seconds": (datetime.now(JST)-start).total_seconds(),
                "analysis_sha256": file_hash(Path(__file__)), "time_limit_seconds": budget, "phases": phases}
        write_json(out/"analysis.json",data)
        page = publish(data,out)
        print(f"集計を保存しました。{out}\n可視化・レポートを保存しました。{page}")
        return 0
    except (OSError, KeyError, TypeError, ValueError, IndexError) as exc:
        print(f"実験の集計に失敗しました。{format_error(exc)}",file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
