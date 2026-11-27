"""保存集団の更新方式を比較する3問題の診断。旧pilotとの再現照合も含む。"""

from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
import json

from analyze_entropy_elite_sa import ENTROPY, RANDOM, check, distribution, gap, reduce_pool
from common import file_hash, read_instance, read_json, resolve_path, success_errors

METHODS = ("v1_entropy", "v1_random", "v2_entropy", "v2_random")
LABELS = dict(zip(METHODS, ("v1・H", "v1・ランダム", "v2・H", "v2・ランダム")))
CONTRASTS = ((METHODS[2], METHODS[0]), (METHODS[3], METHODS[1]), (METHODS[2], METHODS[3]))
NAMES = ("la37", "dmu03", "dmu13")
SEEDS = tuple(range(100, 105))
LIMIT = 100000
BAND_RULES = {"band_whole_v1": "v1", "band_selected_only_v2": "v2"}
BAND_SELECTION = {"band_entropy": "entropy", "band_random": "random"}


def method_of(cfg):
    return BAND_RULES[cfg.get("archive_update_rule", "band_whole_v1")] + "_" + BAND_SELECTION[cfg["archive_selection"]]


def historical_files(folder):
    manifest = read_json(folder / "manifest.json")
    files = {}
    for t in manifest["trial_plan"]:
        if t["variant"] in ("elite_sa_entropy", "elite_sa_random"):
            method = "v1_" + t["variant"].removeprefix("elite_sa_")
            files[Path(t["instance"]).stem, t["seed"], method] = folder / (t["run_id"] + ".json")
    check(set(files) == set(product(NAMES, SEEDS, METHODS[:2])), "旧pilotとの対応30組を確認できません。")
    return files


def replay_check(old, raw):
    check(old["run_metadata"]["instance_sha256"] == raw["run_metadata"]["instance_sha256"],
          "旧pilotと入力が異なります。")
    allowed = {"archive_update_rule"}
    check({k:v for k,v in old["config"].items() if k not in allowed}
          == {k:v for k,v in raw["config"].items() if k not in allowed}, "旧pilotと実効設定が異なります。")
    def project(logs, omitted=()):
        return [{k:v for k,v in row.items() if k not in omitted} for row in logs]
    pool, original = raw["elite_pool"], old["elite_pool"]
    check(raw["result"] == old["result"] and pool["initial_state"] == original["initial_state"]
          and raw["schedule"] == old["schedule"] and raw["chromosome"] == old["chromosome"]
          and pool["chunks"] == original["chunks"]
          and project(raw["best_improvements"], {"elapsed_seconds"}) == project(old["best_improvements"], {"elapsed_seconds"})
          and project(pool["children"], {"parent_makespans"}) == original["children"], "旧pilotと解または探索履歴が異なります。")
    check(len(pool["rounds"]) == len(original["rounds"])
          and all(all(new[k] == v for k,v in prev.items() if k not in {"elapsed_seconds", "selection_seconds"})
                  for new, prev in zip(pool["rounds"], original["rounds"])), "旧pilotと保存集団の巡別履歴が異なります。")


def diagnose_rounds(rounds, cfg, identity):
    out, widths = [], Counter()
    improved_at = [rounds[0]["evaluations"]]
    flat = longest = 0
    capacity = cfg["archive_size"]
    for previous, row in zip(rounds, rounds[1:]):
        prior, better, equal, kept, bands = (row[k] for k in (
            "prior_worst", "better_than_prior_worst", "equal_to_prior_worst", "retained_equal_to_prior_worst", "band_widths"))
        n, eligible = row["candidate_count"], row["eligible_proposals"]
        check(eligible == row["proposals"] - row["gate_rejected"]
              and n == previous["archive_size"] + 1 + eligible - row["duplicates"] == better + equal
              and prior == previous["archive_worst"] and row["archive_worst"] <= prior
              and 0 <= kept <= equal and bool(kept) == (prior == row["archive_worst"]), "候補数・旧最悪値の内訳が不整合です。")
        expected_widths = []
        remaining = n - 1
        if n > capacity:
            for slots in range(capacity - 1, 0, -1):
                width = min(cfg["archive_band_size"], remaining - slots + 1)
                expected_widths.append(width)
                remaining -= width if identity["method"].startswith("v1") else 1
        check(bands == expected_widths and row["single_width_count"] == bands.count(1), "ログの帯幅が更新式と異なります。")
        widths.update(bands)
        improved = row["archive_worst"] < prior
        possible = better >= capacity
        check(not improved or possible, "旧最悪値を更新するための候補数が足りません。")
        if improved:
            flat = 0
            improved_at.append(row["evaluations"])
        else:
            flat += 1
            longest = max(longest, flat)
        out.append({**identity, **{k:v for k,v in row.items() if k != "band_widths"},
                    "band_widths": " ".join(map(str,bands)), "improved": int(improved),
                    "possible": int(possible), "possible_retained": int(possible and bool(kept))})
    spans = [b-a for a,b in zip(improved_at, [*improved_at[1:], LIMIT])]
    totals = {k:sum(row[k] for row in out) for k in (
        "candidate_count", "eligible_proposals", "better_than_prior_worst", "equal_to_prior_worst",
        "retained_equal_to_prior_worst", "possible", "possible_retained", "improved")}
    return out, {**totals, **{f"width_{i}":widths[i] for i in range(1, cfg["archive_band_size"]+1)},
                 "slots":sum(widths.values()), "copy_all":sum(not r["band_widths"] for r in out),
                 "longest_flat_rounds":longest, "terminal_flat_rounds":flat,
                 "longest_flat_evals":max(spans), "terminal_flat_evals":spans[-1]}


def analyze(folder, previous):
    folder, previous = resolve_path(folder), resolve_path(previous)
    old_files = historical_files(previous)
    manifest, summary = (read_json(folder / f) for f in ("manifest.json", "summary.json"))
    check(manifest["run_count"] == summary["successful_runs"] == 60 and summary["failed_runs"] == 0
          and manifest["workers"] == 1, "60件の正常終了と逐次実行を確認できません。")
    problems, inputs, configs = {}, {}, {}
    for item in manifest["instances"]:
        p = resolve_path(item["path"])
        opt = manifest["references"][p.stem]
        check(file_hash(p) == item["sha256"] and opt["kind"] == "optimal"
              and opt["value"] == opt["lower_bound"] == opt["upper_bound"], "入力・既知最適値を照合できません。")
        inputs[p.stem] = read_instance(p)
        problems[p.stem] = dict(reference=opt["value"], sha256=item["sha256"],
                                difficulty=manifest["difficulty_catalog"]["instances"][p.stem]["difficulty"])
    for item in manifest["configs"]:
        p = resolve_path(item["path"])
        cfg = read_json(p)
        check(file_hash(p) == item["sha256"], "計測時と設定ファイルが異なります。")
        configs[method_of(cfg)] = (cfg, item["sha256"])
    check(set(configs) == set(METHODS) and set(inputs) == set(NAMES), "方式または対象問題が診断計画と違います。")
    init_states, cells = {}, {}
    records, children, all_rounds = [], [], []
    deltas = defaultdict(lambda:defaultdict(float))

    def trace(method, key, points):
        previous = 0.0
        for tick, v in points:
            if v != previous or tick not in deltas[method,key]:
                deltas[method,key][tick] += v - previous
            previous = v

    for trial in manifest["trial_plan"]:
        method, seed, name = trial["variant"], trial["seed"], Path(trial["instance"]).stem
        path = folder / (trial["run_id"] + ".json")
        with path.open(encoding="utf-8") as f:
            raw = json.load(f)
        cfg, meta, budget = raw["config"], raw["run_metadata"], raw["budget"]
        check(method_of(cfg) == method and method in configs and raw["run_id"] == trial["run_id"]
              and all(cfg.get(k) == v for k,v in configs[method][0].items())
              and meta["config_sha256"] == configs[method][1] and meta["binary_sha256"] == manifest["executable"]["sha256"]
              and meta["instance_sha256"] == problems[name]["sha256"]
              and meta["experiment_sha256"] == manifest["experiment_file"]["sha256"], f"{path.name}の方式・ハッシュが不整合です。")
        errors = success_errors(raw, inputs[name], expected_seed=seed, expected_method="elite_pool_sa")
        check(not errors and raw["validation"]["valid"] and raw["validation"]["independent_schedule_check"]
              and raw["execution"]["returncode"] == 0 and budget["evaluations"] == LIMIT
              and raw["result"]["termination_reason"] == "evaluation_limit", f"{path.name}の実行条件または工程表が不正です。{'、'.join(errors)}")
        check(cfg["max_evaluations"] == LIMIT and cfg["time_limit_seconds"] == 0 and not cfg["stop_at_lower_bound"],
              "停止条件が診断計画と異なります。")
        comparable = {k:v for k,v in cfg.items() if k not in {"archive_update_rule","archive_selection"}}
        if not records:
            common_config = comparable
        check(common_config == comparable, "二つの更新設定以外に実効設定の差があります。")
        pool, opt = raw["elite_pool"], problems[name]["reference"]
        init = pool["initial_state"]
        check(init == init_states.setdefault((name, seed), init), "対応4方式の初期状態が一致しません。")
        if method.startswith("v1"):
            with old_files[name,seed,method].open(encoding="utf-8") as f:
                replay_check(json.load(f), raw)
        identity = dict(method=method, instance=name, seed=seed, run_id=trial["run_id"])
        best = raw["result"]["makespan"]
        improvements = raw["best_improvements"]
        check(improvements[0]["evaluations"] == 1 and improvements[-1]["makespan"] == best >= opt
              and all(a["evaluations"] < b["evaluations"] and a["makespan"] > b["makespan"] for a,b in zip(improvements,improvements[1:])),
              "全体最良値の履歴が不整合です。")
        trace(method, "global_gap", ((p["evaluations"],gap(p["makespan"],opt)) for p in improvements))
        rounds = pool["rounds"]
        for key in ("archive_best", "archive_mean", "archive_worst", "archive_h", "current_h", "unique_orders"):
            quality = key in ("archive_best", "archive_mean", "archive_worst")
            trace(method, key, ((r["evaluations"],gap(r[key],opt) if quality else r[key]) for r in rounds))
        details, chains = reduce_pool(raw, ENTROPY if method.endswith("entropy") else RANDOM, opt, None)
        updates, diag = diagnose_rounds(rounds, cfg, identity)
        all_rounds.extend(updates)
        by_id = {c["chain_id"]:c for c in chains}
        for c in pool["children"]:
            chain = by_id[c["chain_id"]]
            parents = c["parent_makespans"]
            check(len(parents) == len(c["parent_ids"]) == 2, "親のスコアと個体識別子を照合できません。")
            p, birth, after = min(parents), c["makespan"], chain["best_makespan"]
            children.append({**identity, "chain_id":c["chain_id"], "birth_eval":c["evaluations"],
                             "parent1":parents[0], "parent2":parents[1], "better_parent":p, "birth":birth,
                             "best_after_sa":after, "birth_gap":gap(birth,opt), "best_parent_gap":gap(p,opt),
                             "after_gap":gap(after,opt), "neighbors":chain["neighbors"],
                             "full_period":int(chain["neighbors"] == cfg["chain_lifetime_evaluations"])})
        record = {**identity, "reference":opt, "makespan":best, "gap":gap(best,opt), "evaluations":budget["evaluations"],
                  "search_seconds":budget["elapsed_seconds"], "process_seconds":raw["execution"]["solver_process_elapsed_seconds"],
                  "last_global_eval":improvements[-1]["evaluations"], **details, **diag}
        for key in ("archive_mean", "archive_worst", "archive_best"):
            for label,r in (("initial",rounds[0]), ("final",rounds[-1])):
                record[f"{label}_{key}_gap"] = gap(r[key],opt)
        check((name,seed,method) not in cells, "試行条件が重複しています。")
        cells[name,seed,method] = record
        records.append(record)
    check(set(cells) == set(product(NAMES,SEEDS,METHODS)), "全試行の対応が揃っていません。")
    curves = {m:{} for m in METHODS}
    for (m,key), diffs in deltas.items():
        acc = 0.
        points = []
        for tick, delta in sorted(diffs.items()):
            acc += delta
            if not points or delta:
                points.append([tick,acc/(len(NAMES)*len(SEEDS))])
        if points[-1][0] < LIMIT:
            points.append([LIMIT,points[-1][1]])
        curves[m][key] = points
    pairs = []
    for (m,ref),name,seed in product(CONTRASTS,NAMES,SEEDS):
        a,b = cells[name,seed,m],cells[name,seed,ref]
        pairs.append(dict(method=m, baseline=ref, instance=name, seed=seed, makespan=a["makespan"], baseline_makespan=b["makespan"],
                          makespan_diff=a["makespan"]-b["makespan"], gap_diff=a["gap"]-b["gap"],
                          h_diff=a["mean_archive_h"]-b["mean_archive_h"], seconds_diff=a["search_seconds"]-b["search_seconds"]))
    stats = []
    for name,m in product(NAMES,METHODS):
        obs = [cells[name,seed,m] for seed in SEEDS]
        stats.append({"instance":name,"method":m,"n":len(obs),
                      **{f"{k}_{stat}":v for k in ("gap","makespan","mean_archive_h","search_seconds")
                         for stat,v in distribution([r[k] for r in obs]).items()}})
    return dict(problems=problems, records=records, rounds=all_rounds, children=children, curves=curves, pairs=pairs, stats=stats,
                settings=common_config, binary_sha256=manifest["executable"]["sha256"], order_seed=manifest["trial_order_seed"])

