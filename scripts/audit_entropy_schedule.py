"""H選抜の時間配分の短試行と100万評価の計測原本を独立に照合する。"""
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime
from itertools import product
from math import isclose
from pathlib import Path
import json
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from audit_archive_update_v2 import regression_evidence, score_map
from audit_pool_boundaries import entropy, order_features, require
from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, read_json, write_json, resolve_path, file_hash, read_instance, success_errors
from research_records import JST


BASE = ROOT / "results/research_records/2026-11-24"
OLD = BASE / "long_sa_v2_1m"
FT06 = ROOT / "benchmarks-main/jobshop/instances/text/FisherThompson1963/ft06.txt"
POLICIES = {"a_always_h": "always_entropy", "b_quality": "always_quality",
            "c_half": "constant_half", "d_linear": "linear_decay"}


def check_rounds(run, policy, totals):
    pool = run["elite_pool"]
    rows = pool["rounds"]
    cfg = run["config"]
    init, budget = pool["initial_evaluations"], cfg["max_evaluations"]
    require(len(rows) == 1 + pool["rounds_completed"] and rows[0]["evaluations"] == init,
            "完了巡数・初期化の記録が合いません。")
    require(rows[0]["selected_policy"] == "initial_entropy" and rows[0]["policy_progress"] == 0
            and rows[0]["policy_draw"] is None and rows[0]["p_entropy"] is None,
            "初期化のH選抜に更新用の方針が混入しました。")
    draws = []
    random_band = cfg["archive_selection"] == "band_random"
    for number, (previous, row) in enumerate(zip(rows, rows[1:]), 1):
        e = row["evaluations"]
        u = (e - init) / (budget - init)
        p = {"always_entropy": 1, "always_quality": 0, "constant_half": .5, "linear_decay": 1-u}[policy]
        require(previous["evaluations"] < e < budget and row["round"] == number
                and isclose(row["policy_progress"], u, abs_tol=1e-14)
                and isclose(row.get("p_band", row["p_entropy"]), p, abs_tol=1e-14)
                and isclose(row["p_entropy"], 0 if random_band else p, abs_tol=1e-14), "評価回数から計算した帯選抜確率が合いません。")
        draw = row["policy_draw"]
        require(draw is not None and 0 <= draw < 1, "抽選値が範囲外です。")
        band = draw < p
        which_band = "random" if random_band else "entropy"
        require(row["selected_policy"] == (which_band if band else "quality"), "抽選と選抜の記録が合いません。")
        draws.append(draw)
        opportunity = row["candidate_count"] > cfg["archive_size"]
        require(row["selection_opportunity"] == opportunity, "選択余地の記録が候補数と合いません。")
        old_w, w = previous["archive_worst"], row["archive_worst"]
        better, equal = row["better_than_prior_worst"], row["equal_to_prior_worst"]
        require(row["prior_worst"] == old_w and w <= old_w
                and better + equal == row["candidate_count"]
                and (row["retained_equal_to_prior_worst"] > 0) == (w == old_w), "旧最悪値・品質ゲートの記録が不正です。")
        require(row["archive_mean"] >= row["quality_top_mean"] and (band and opportunity or
                isclose(row["archive_mean"], row["quality_top_mean"], abs_tol=1e-12)), "品質最上位集合の平均が矛盾しています。")
        if not band and row["archive_size"] == previous["archive_size"]:
            require(row["archive_mean"] <= previous["archive_mean"] and (w < old_w) == (better >= cfg["archive_size"]),
                    "品質選抜後の平均または最悪値が上位候補と整合しません。")
        totals["updates"] += 1
        totals["opportunities"] += opportunity
        totals[which_band + "_draws"] += band
        totals["quality_draws"] += not band
    return draws


def check_snapshots(run, instance):
    cfg, pool = run["config"], run["elite_pool"]
    encode = order_features(instance)
    capacity = cfg["archive_size"]
    old = {}
    counts = Counter()
    rows = pool["rounds"]
    for row in rows:
        archive = row["archive"]
        keep = score_map(archive)
        proposals = row["proposal_details"]
        allowed = [entry for entry in proposals if not old or entry["makespan"] <= max(old.values())]
        require(allowed == [entry for entry in proposals if entry["eligible"]], "提案の品質ゲートが合いません。")
        candidates = {**old, **score_map(allowed)}
        genes = list(keep)
        global_best = min(i["makespan"] for i in run["best_improvements"] if i["evaluations"] <= row["evaluations"])
        require(keep[genes[0]] == global_best, "全探索の最良値を保存していません。")
        candidates[genes[0]] = global_best
        require(len(candidates) == row["candidate_count"] and len(keep) == len(archive) == min(capacity, len(candidates))
                and all(candidates.get(g) == cost for g, cost in keep.items()), "保存候補の重複・値が合いません。")
        if row["round"]:
            values = sorted(candidates.values())[:capacity]
            top_mean = sum(values) / len(values)
            require(isclose(row["quality_top_mean"], top_mean, abs_tol=1e-12) and row["archive_mean"] >= top_mean,
                    "品質最上位を選んだ場合の平均が独立計算と一致しません。")
        if len(candidates) <= capacity:
            require(candidates == keep, "容量以下のときに全候補を保持しませんでした。")
        elif row["selected_policy"] == "quality":
            require(sorted(keep.values()) == sorted(candidates.values())[:capacity], "品質巡に上位個体が漏れています。")
            counts["top_k_membership_checked"] += 1
        else:
            picked = [encode(genes[0])]
            pending = set(candidates) - {genes[0]}
            trace = row["selection_trace"]
            require(len(trace) == capacity - 1, "H選抜の帯数が不正です。")
            for slot, step in enumerate(trace, 1):
                band = list(map(tuple, step["band"]))
                chosen = tuple(step["selected"])
                require(len(band) == len(set(band)) == min(cfg["archive_band_size"], len(pending)-capacity+slot+1)
                        and set(band) <= pending and chosen == genes[slot] and chosen in band,
                        "帯の順位・幅または選択結果が不正です。")
                rest = pending - set(band)
                require(not rest or max(candidates[x] for x in band) <= min(candidates[x] for x in rest),
                        "品質順位以外の候補が帯に含まれています。")
                if row["selected_policy"] == "random":
                    require(chosen == band[0], "無作為巡にシャッフルした帯の先頭以外を選びました。")
                    counts["random_bands_checked"] += 1
                else:
                    scores = [entropy(picked + [encode(g)]) for g in band]
                    require(chosen == next(g for g, value in zip(band, scores) if max(scores)-value <= 1e-12),
                            "機械順序から計算したH選抜と一致しません。")
                    counts["h_bands_checked"] += 1
                picked.append(encode(chosen))
                if row["round"]:
                    pending.remove(chosen)
                else:
                    pending.difference_update(band)
        require(isclose(row["archive_h"], entropy([encode(g) for g in genes]), abs_tol=1e-12)
                and isclose(row["current_h"], entropy([encode(tuple(c["current_chromosome"])) for c in row["chains"]]), abs_tol=1e-12),
                "染色体から復号した機械順序Hが記録と一致しません。")
        vals = [c["current"] for c in row["chains"]]
        require(isclose(row["current_mean"], sum(vals) / len(vals)) and row["current_best"] == min(vals)
                and row["current_worst"] == max(vals), "稼働解の品質記録が合いません。")
        old = keep
    chunks = defaultdict(list)
    for c in pool["chunks"]:
        chunks[c["chain_id"]].append(c)
    ticks = [r["evaluations"] for r in rows]
    for ch in pool["children"]:
        past = rows[bisect_left(ticks, ch["evaluations"])-1]
        parents = {(entry["source_id"], entry["hash"]): entry["makespan"] for entry in past["archive"]}
        require(ch["parent_archive_round"] == past["round"] and ch["parent_makespans"] ==
                [parents[k] for k in zip(ch["parent_ids"], ch["parent_hashes"])], "親の取得元または品質が違います。")
        child_chunks = chunks[ch["chain_id"]]
        neighbors = sum(c["n_after"]-c["n_before"] for c in child_chunks)
        best = min([ch["makespan"], *[c["best_after"] for c in child_chunks]])
        require(ch["sa_neighbors"] == neighbors and ch["sa_best_makespan"] == best, "子のSA後bestまたは評価回数が合いません。")
        counts["tracked_children"] += 1
    return counts


def short_audit(exe, old_exe):
    cfg = read_json(ROOT / "configs/2026-11-24_archive_update_v2/v2_entropy.json")
    cfg.update(initial_candidates=12, active_chains=4, sa_chunk_evaluations=3, chain_lifetime_evaluations=14,
               max_evaluations=900, pool_debug_snapshots=True)
    instance = read_instance(FT06)
    counts, cases = Counter(), []
    with TemporaryDirectory(dir=ROOT/"build") as tmp:
        temp = Path(tmp)
        def execute(binary, options, seed):
            inp = temp/"config.json"
            write_json(inp, options, overwrite=True)
            pr = subprocess.run([str(binary), "--instance", str(FT06), "--config", str(inp), "--seed", str(seed)],
                                capture_output=True, check=True, timeout=60)
            run = json.loads(pr.stdout)
            require(not success_errors(run, instance, expected_seed=seed, expected_method="elite_pool_sa"),
                    "短試行の最終工程表または予算が独立検証を通過しません。")
            return run
        for seed in (2, 13):
            legacy = execute(old_exe, cfg, seed)
            state = legacy["elite_pool"]["initial_state"]
            draws = {}
            for label, policy in POLICIES.items():
                sample = execute(exe, {**cfg, "archive_policy_schedule": policy}, seed)
                p = sample["elite_pool"]
                require(p["initial_state"] == state, "方針の変更で初期状態が変わりました。")
                first_child = p["children"][0]["evaluations"]
                before = lambda pool: [c for c in pool["chunks"] if c["evaluations_after"] < first_child]
                require(before(p) == before(legacy["elite_pool"]), "初回の親利用より前にSA軌跡が変わりました。")
                if policy == "always_entropy":
                    require(regression_evidence(sample) == regression_evidence(legacy)
                            and p["chunks"] == legacy["elite_pool"]["chunks"], "常時Hが旧ソルバーの軌跡を再現しません。")
                local = check_snapshots(sample, instance)
                draws[policy] = check_rounds(sample, policy, local)
                counts.update(local)
                cases.append(dict(seed=seed, variant=label, makespan=sample["result"]["makespan"],
                                  initial_fingerprint=state["fingerprint"], counts=dict(local)))
            require(all(x == draws["constant_half"] for x in draws.values()), "方針間で巡の共通抽選列が一致しません。")
    require(all(counts[k] > 0 for k in ("h_bands_checked", "top_k_membership_checked", "tracked_children")),
            "短試行で確認すべき分岐が通過しませんでした。")
    return dict(stage="ft06", cases=cases, counts=dict(counts), seed_count=2, old_binary_sha256=file_hash(old_exe),
                binary_sha256=file_hash(exe), ft06_sha256=file_hash(FT06), settings=cfg)

def verify_batch(folder):
    planned = read_json(folder/"manifest.json")
    prior = read_json(OLD/"manifest.json")
    summary = read_json(folder/"summary.json")
    require((planned["run_count"], summary["successful_runs"], summary["failed_runs"]) == (60, 60, 0),
            "全60試行の完走を確認できません。")
    for manifest in (prior, planned):
        for item in [*manifest["instances"], *manifest["configs"], manifest["executable"],
                     manifest["experiment_file"], manifest["references_file"], manifest["difficulty_catalog_file"]]:
            require(file_hash(resolve_path(item["path"])) == item["sha256"], f"計測時とファイルのSHA-256が違います。{item['path']}")
    for key in ("instances", "references", "difficulty_catalog_file"):
        require(planned[key] == prior[key], f"既存100万の入力・参照値と異なります。{key}")
    inputs = {i["path"]: read_instance(resolve_path(i["path"])) for i in planned["instances"]}
    expected = set(product(("la37", "dmu03", "dmu13"), range(100, 105), POLICIES))
    hashes = {item["path"]: item["sha256"] for item in planned["configs"] + planned["instances"]}
    old_trials = {(Path(t["instance"]).stem,t["seed"]): t for t in prior["trial_plan"] if t["variant"] == "v2_entropy"}
    seen, init, draws, costs = set(), {}, {}, {}
    by_policy = {p:Counter() for p in POLICIES.values()}
    entries, replay = [], []

    def load_record(base, trial):
        data = read_json(base/(trial["run_id"] + ".json"))
        path = base/data["run_metadata"]["raw_result"]
        require(file_hash(path) == data["run_metadata"]["raw_sha256"], f"実体のハッシュが一致しません。{path}")
        raw = read_json(path)
        require(all(data.get(k) == value for k, value in raw.items()), f"生出力とランナー検証済み出力が違います。{path}")
        return data

    for trial in planned["trial_plan"]:
        label, seed, name = trial["variant"], trial["seed"], Path(trial["instance"]).stem
        key = name, seed, label
        require(key in expected and key not in seen, "試行の重複または未指定条件です。")
        seen.add(key)
        data = load_record(folder, trial)
        metadata, cfg, pool = data["run_metadata"], data["config"], data["elite_pool"]
        policy = POLICIES[label]
        require(metadata["binary_sha256"] == planned["executable"]["sha256"]
                and metadata["config_sha256"] == hashes[trial["config"]]
                and metadata["instance_sha256"] == hashes[trial["instance"]]
                and metadata["experiment_sha256"] == planned["experiment_file"]["sha256"]
                and metadata["variant"] == label and data["run_id"] == trial["run_id"]
                and cfg["archive_policy_schedule"] == policy, "計測の出所・方針が一致しません。")
        declared = read_json(resolve_path(trial["config"]))
        require(all(cfg.get(k) == v for k, v in declared.items()), "計測時の実効設定が一致しません。")
        errors = success_errors(data, inputs[trial["instance"]], expected_seed=seed, expected_method="elite_pool_sa")
        require(not errors and data["validation"]["independent_chromosome_decode"]
                and data["validation"]["independent_schedule_check"] and data["execution"]["returncode"] == 0,
                "独立した染色体復号・工程表の検証に失敗しました。" + " / ".join(errors))
        require(data["budget"]["evaluations"] == cfg["max_evaluations"] == 1000000
                and data["result"]["termination_reason"] == "evaluation_limit" and pool["initial_evaluations"] == 4040,
                "100万固定予算または初期評価数が異なります。")
        effective = {k:v for k,v in cfg.items() if k != "archive_policy_schedule"}
        if not entries:
            common = effective
        require(effective == common, "方針以外の設定差があります。")
        state = pool["initial_state"]["fingerprint"]
        require(init.setdefault((name, seed), state) == state, "方針間で初期状態が異なります。")
        uniform = check_rounds(data, policy, by_policy[policy])
        require(draws.setdefault((name, seed), uniform) == uniform, "巡ごとの共通一様乱数が一致しません。")
        cost = data["result"]["makespan"]
        opt = planned["references"][name]["value"]
        require(planned["references"][name]["kind"] == "optimal" and cost >= opt, "参照最適値と合いません。")
        costs[key] = cost
        events = data["best_improvements"]
        require(events[0]["evaluations"] == 1 and events[-1]["makespan"] == cost
                and all(a["evaluations"] < b["evaluations"] and a["makespan"] > b["makespan"]
                        for a,b in zip(events,events[1:])), "最良値の厳密改善列が不正です。")
        if label == "a_always_h":
            old = load_record(OLD, old_trials[name,seed])
            require(old["config"] == effective and regression_evidence(data) == regression_evidence(old)
                    and old["elite_pool"]["initial_state"] == pool["initial_state"]
                    and all(pool[k] == old["elite_pool"][k] for k in ("chunk_totals","rounds_completed","replacements")),
                    "常時H再計測の初期状態・全厳密改善・最終工程表またはSA累計が旧方式と一致しません。")
            replay.append(dict(instance=name, seed=seed, old_run_id=old["run_id"], new_run_id=trial["run_id"],
                               makespan=cost, strict_points=len(events), old_raw_sha256=old["run_metadata"]["raw_sha256"]))
        entries.append(dict(instance=name, seed=seed, variant=label, run_id=trial["run_id"], makespan=cost,
                            raw_sha256=metadata["raw_sha256"], strict_points=len(events), initial_fingerprint=state))
    require(seen == expected and len(replay) == 15, "60試行または旧常時Hの15軌跡が揃いません。")
    diffs = {}
    for other in ("c_half", "b_quality", "a_always_h"):
        values = [costs[p,s,"d_linear"]-costs[p,s,other] for p,s in old_trials]
        diffs[other] = {"D_wins_ties_losses": [sum(v<0 for v in values), sum(v==0 for v in values), sum(v>0 for v in values)]}
    return dict(stage="100万評価原本照合", verified_trials=len(seen), initial_state_groups=len(init),
                shared_draw_groups=len(draws), counts=by_policy, always_h_regression=replay,
                contrasts=diffs, manifest_sha256=file_hash(folder/"manifest.json"),
                prior_manifest_sha256=file_hash(OLD/"manifest.json"), entries=entries)


def main():
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--batch", help="60試行の計測フォルダ。省略時はft06の動作検査を行います。")
    parser.add_argument("--executable", default="build/2026-11-24_entropy_schedule/jssp.exe")
    parser.add_argument("--old-executable", default="build/2026-11-24_long_budget/jssp.exe")
    parser.add_argument("--output", required=True, help="新規結果JSONの保存先")
    opt = parser.parse_args()
    start = perf_counter()
    try:
        result = (verify_batch(resolve_path(opt.batch)) if opt.batch
                  else short_audit(resolve_path(opt.executable), resolve_path(opt.old_executable)))
        result.update(status="passed", recorded_jst=datetime.now(JST).isoformat(),
                      verification_seconds=perf_counter()-start, script_sha256=file_hash(Path(__file__)))
        path = resolve_path(opt.output)
        path.parent.mkdir(parents=True,exist_ok=True)
        write_json(path, result)
        print(f"照合に成功しました。{path}")
    except (ValueError, KeyError, OSError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"照合に失敗しました。{format_error(error)}\n")


if __name__ == "__main__":
    main()
