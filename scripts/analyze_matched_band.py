"""同じ巡に品質帯を使うH選抜と無作為選抜の対応比較を検証・集計する。"""
from collections import Counter
from datetime import datetime
from itertools import product
from pathlib import Path
from random import Random
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter
import json
import subprocess

from analyze_entropy_schedule import BOUNDS, quarter
from audit_archive_update_v2 import deterministic, regression_evidence
from audit_entropy_schedule import FT06, check_rounds, check_snapshots
from audit_pool_boundaries import require
from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_instance, read_json, resolve_path, success_errors, write_json
from research_records import JST


CONFIG = ROOT / "configs/2026-11-24_friday_matched_band"
BASE = ROOT / "results/research_records/2026-11-24"
PROBLEMS = ("la37", "dmu03", "dmu13")
OLD_SEEDS = tuple(range(100, 105))
NEW_SEEDS = tuple(range(2026112700, 2026112710))
ARMS = ("d_linear", "r_linear")


def snapshot_check(exe):
    totals = Counter()
    instance = read_instance(FT06)
    with TemporaryDirectory(dir=ROOT / "build") as temporary:
        for seed in (2, 13):
            states, draws = [], []
            for arm in ARMS:
                config = read_json(CONFIG / f"{arm}.json")
                config.update(initial_candidates=12, sa_chunk_evaluations=3, chain_lifetime_evaluations=14,
                              max_evaluations=900, pool_debug_snapshots=True, pool_compact_log=False)
                path = Path(temporary) / f"{arm}_{seed}.json"
                write_json(path, config)
                process = subprocess.run([str(exe), "--instance", str(FT06), "--config", str(path),
                                          "--seed", str(seed)], capture_output=True, timeout=60, check=True)
                record = json.loads(process.stdout)
                require(not success_errors(record, instance, expected_seed=seed, expected_method="elite_pool_sa"),
                        "短試行の最終解・予算が不正です。")
                states.append(record["elite_pool"]["initial_state"])
                draws.append(check_rounds(record, "linear_decay", totals))
                totals.update(check_snapshots(record, instance))
            require(states[0] == states[1] and draws[0] == draws[1], "短試行の初期集団・抽選列が異なります。")
    require(all(totals[key] for key in ("random_bands_checked", "h_bands_checked", "top_k_membership_checked")),
            "短試行で必要な選抜分岐を通過していません。")
    return dict(snapshot_seeds=[2, 13], fixed_budget=900, counts=dict(totals), binary_sha256=file_hash(exe))


def manifest(folder):
    plan = read_json(folder / "manifest.json")
    for item in [*plan["instances"], *plan["configs"], plan["executable"], plan["experiment_file"],
                 plan["references_file"], plan["difficulty_catalog_file"]]:
        require(file_hash(resolve_path(item["path"])) == item["sha256"], f"ファイルのSHA-256が違います。{item['path']}")
    indexed = {}
    for item in plan["trial_plan"]:
        key = (Path(item["instance"]).stem, item["seed"], item["variant"])
        require(key not in indexed, f"計測が重複しています。{key}")
        indexed[key] = item
    return plan, indexed


def load_record(folder, trial, plan, hashes, instance):
    run = read_json(folder / (trial["run_id"] + ".json"))
    meta, cfg, budget = run["run_metadata"], run["config"], run["budget"]
    raw_path = folder / meta["raw_result"]
    require(file_hash(raw_path) == meta["raw_sha256"], f"生ログのSHA-256が一致しません。{raw_path}")
    with raw_path.open(encoding="utf-8") as handle:
        original = json.load(handle)
    require(all(run.get(key) == value for key, value in original.items()), f"生ログと検証済み出力が異なります。{raw_path}")
    require(meta["binary_sha256"] == plan["executable"]["sha256"]
            and meta["config_sha256"] == hashes[trial["config"]]
            and meta["instance_sha256"] == hashes[trial["instance"]]
            and meta["experiment_sha256"] == plan["experiment_file"]["sha256"]
            and meta["variant"] == trial["variant"] and run["run_id"] == trial["run_id"],
            "試行の実行ファイル・条件・問題のハッシュまたは実行IDが不正です。")
    errors = success_errors(run, instance, expected_seed=trial["seed"], expected_method="elite_pool_sa")
    require(not errors and run["execution"]["returncode"] == 0 and run["validation"]["independent_schedule_check"]
            and run["validation"]["independent_chromosome_decode"], "予算または独立復号の検証失敗 " + " / ".join(errors))
    require(cfg["max_evaluations"] == budget["evaluations"] == 1_000_000 and not cfg["stop_at_lower_bound"]
            and cfg["time_limit_seconds"] == 0 and run["result"]["termination_reason"] == "evaluation_limit"
            and run["elite_pool"]["initial_evaluations"] == 4040, "固定予算または停止条件が異なります。")
    return run


def replay(first, second):
    require(first["config"] == second["config"] and regression_evidence(first) == regression_evidence(second)
            and deterministic(first["elite_pool"]) == deterministic(second["elite_pool"])
            and deterministic(first["budget"]) == deterministic(second["budget"]),
            "旧Dと再実行Dの初期状態・厳密改善履歴・全巡・子の履歴・最終工程表・乱数軌跡が一致しません。")


def metrics(run, reference):
    pool, result, budget = run["elite_pool"], run["result"], run["budget"]
    totals = Counter()
    draws = check_rounds(run, "linear_decay", totals)
    h_values = [[] for _ in range(4)]
    current_values = [[] for _ in range(4)]
    active_penalties = []
    for row in pool["rounds"][1:]:
        q = quarter(row["evaluations"])
        h_values[q].append(row["archive_h"])
        current_values[q].append(row["current_h"])
        if row["selection_opportunity"] and row["selected_policy"] != "quality":
            active_penalties.append(100 * (row["archive_mean"] - row["quality_top_mean"]) / reference)
    children = pool["children"]
    full = [c for c in children if c["sa_neighbors"] == run["config"]["chain_lifetime_evaluations"]]
    require(active_penalties and full, "帯選抜が可能な巡または2000評価を完走した子がありません。")
    def gap(cost):
        return 100 * (cost - reference) / reference

    events = run["best_improvements"]
    require(events[0]["evaluations"] == 1 and events[-1]["makespan"] == result["makespan"]
            and all(a["evaluations"] < b["evaluations"] and a["makespan"] > b["makespan"]
                    for a,b in zip(events,events[1:])), "厳密改善履歴と最終値が一致しません。")
    return draws, dict(cost=result["makespan"], gap=100 * (result["makespan"] - reference) / reference,
                       seconds=budget["elapsed_seconds"], process_seconds=run["execution"]["solver_process_elapsed_seconds"],
                       h_by_quarter=list(map(mean, h_values)), current_h_by_quarter=list(map(mean, current_values)),
                       active_band=len(active_penalties), penalty_active=mean(active_penalties),
                       full_children=len(full), partial_children=len(children)-len(full),
                       better_parent_gap=mean(gap(min(c["parent_makespans"])) for c in full),
                       child_birth_gap=mean(gap(c["makespan"]) for c in full),
                       child_2000_gap=mean(gap(c["sa_best_makespan"]) for c in full),
                       best_gap_checkpoints=[gap(min(e["makespan"] for e in events if e["evaluations"] <= bound))
                                             for bound in BOUNDS],
                       band_draws=sum(totals[k] for k in ("entropy_draws","random_draws")),
                       quality_draws=totals["quality_draws"], last_best_eval=events[-1]["evaluations"],
                       improvement_count=len(events), raw_sha256=run["run_metadata"]["raw_sha256"], run_id=run["run_id"])


def summarize(rows):
    arms = ("d", "r")
    measures = ("gap", "seconds", "active_band", "better_parent_gap", "child_birth_gap",
                "child_2000_gap", "penalty_active", "full_children", "partial_children")
    keys = ["delta", *(f"{arm}_{measure}" for arm in arms for measure in measures)]
    result = dict(n=len(rows), **{key:mean(r[key] for r in rows) for key in keys})
    result.update(median_delta=median(r["delta"] for r in rows),
                  wins=sum(r["delta"] < 0 for r in rows), ties=sum(r["delta"] == 0 for r in rows),
                  losses=sum(r["delta"] > 0 for r in rows))
    for key in ("h", "current_h"):
        for arm in ("d", "r"):
            attr=f"{arm}_{key}_by_quarter"
            result[attr]=[mean(row[attr][q] for row in rows) for q in range(4)]
        result[f"{key}_delta_by_quarter"]=[mean(row[f"d_{key}_by_quarter"][q]-row[f"r_{key}_by_quarter"][q]
                                                 for row in rows) for q in range(4)]
    for arm in arms:
        attr = f"{arm}_best_gap_checkpoints"
        result[attr] = [mean(row[attr][i] for row in rows) for i in range(len(BOUNDS))]
    return result


def seed_bootstrap(rows):
    by_seed = {}
    for r in rows:
        by_seed.setdefault(r["seed"], []).append(r["delta"])
    means = [mean(values) for _, values in sorted(by_seed.items())]
    rng = Random(2026112744)
    samples = sorted(mean(rng.choices(means, k=len(means))) for _ in range(20000))
    return {"seed_count": len(means), "replicates": len(samples), "resample_seed": 2026112744,
            "percentile_95": [samples[499], samples[19499]]}


def analyze(folder, prior):
    plan, trials = manifest(folder)
    before, old = manifest(prior)
    status = read_json(folder/"summary.json")
    seeds = OLD_SEEDS + NEW_SEEDS
    require(status["successful_runs"] == plan["run_count"] == 90 and status["failed_runs"] == 0
            and set(trials) == set(product(PROBLEMS, seeds, ARMS)), "予定した90件がすべて完了していません。")
    require(plan["instances"] == before["instances"] and plan["references"] == before["references"],
            "問題または基準値が旧データと異なります。")
    hashes = [{f["path"]:f["sha256"] for f in m["instances"] + m["configs"]} for m in (plan, before)]
    instances = {Path(f["path"]).stem:read_instance(resolve_path(f["path"])) for f in plan["instances"]}
    pairs, replays = [], []
    for name, seed in product(PROBLEMS, seeds):
        reference = plan["references"][name]
        require(reference["kind"] == "optimal" and reference["lower_bound"] == reference["upper_bound"] == reference["value"],
                "基準値が上下界で確認された最適値ではありません。")
        pair = dict(instance=name, seed=seed, group="new" if seed in NEW_SEEDS else "old", reference=reference["value"])
        records = [load_record(folder, trials[name,seed,arm], plan, hashes[0], instances[name]) for arm in ARMS]
        d, r = records
        require(d["config"]["archive_selection"] == "band_entropy" and r["config"] == {**d["config"],"archive_selection":"band_random"}
                and d["config"]["archive_policy_schedule"] == "linear_decay", "帯内の選抜法以外の設定が異なります。")
        require(d["elite_pool"]["initial_state"] == r["elite_pool"]["initial_state"], "対応する初期状態が異なります。")
        series = []
        for label, run in zip(("d","r"),records):
            draws, values = metrics(run, reference["value"])
            series.append(draws)
            pair.update({f"{label}_{key}":value for key, value in values.items()})
        require(series[0] == series[1] and pair["d_band_draws"] == pair["r_band_draws"], "対応する抽選列が一致しません。")
        pair["delta"]=pair["d_gap"]-pair["r_gap"]
        pairs.append(pair)
        if seed in OLD_SEEDS:
            legacy=load_record(prior,old[name,seed,"d_linear"],before,hashes[1],instances[name])
            replay(d,legacy)
            replays.append(dict(instance=name,seed=seed,old_run_id=legacy["run_id"],new_run_id=d["run_id"],
                                old_raw_sha256=legacy["run_metadata"]["raw_sha256"],new_raw_sha256=pair["d_raw_sha256"],
                                strict_points=pair["d_improvement_count"],rounds=d["elite_pool"]["rounds_completed"]))
    summaries={}
    for group in ("new","old"):
        selected=[row for row in pairs if row["group"] == group]
        summaries[group]={p:summarize([row for row in selected if row["instance"]==p]) for p in PROBLEMS}
        summaries[group]["all"]=summarize(selected)
        summaries[group]["all"]["seed_bootstrap"] = seed_bootstrap(selected)
    return dict(summary=summaries,pairs=pairs, checkpoint_evaluations=BOUNDS,
                legacy_d_replays=replays,verified_trials=len(trials),
                matched_draw_pairs=len(pairs),manifest_sha256=file_hash(folder/"manifest.json"),
                prior_manifest_sha256=file_hash(prior/"manifest.json"))


def main():
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--batch", default=str(BASE/"friday_matched_band_1m"), help="今回の計測フォルダ")
    parser.add_argument("--prior", default=str(BASE/"entropy_schedule_1m"), help="旧Dを含む計測フォルダ")
    parser.add_argument("--snapshots", help="指定した実行ファイルの短試行で全選抜を照合")
    parser.add_argument("--output", required=True, help="検証集計結果の新規JSONファイル")
    args=parser.parse_args()
    start=perf_counter()
    try:
        result = snapshot_check(resolve_path(args.snapshots)) if args.snapshots else analyze(resolve_path(args.batch),resolve_path(args.prior))
        result.update(status="passed", recorded_jst=datetime.now(JST).isoformat(), verification_seconds=perf_counter()-start,
                      script_sha256=file_hash(Path(__file__)))
        path=resolve_path(args.output)
        path.parent.mkdir(parents=True,exist_ok=True)
        write_json(path,result)
        print(f"検証集計が完了しました。{path}")
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"検証集計に失敗しました。{format_error(error)}\n")


if __name__ == "__main__":
    main()
