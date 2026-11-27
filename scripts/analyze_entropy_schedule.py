"""初期化後のH選抜確率を変えた4方式の原本を1試行ずつ分析する。"""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import product
from math import isclose
from pathlib import Path
from statistics import mean

from analyze_entropy_elite_sa import check, counts, distribution, gap
from audit_sa_v2_long import PROBLEMS, SEEDS, verify_folder
from common import file_hash, read_instance, read_json, resolve_path, success_errors

POLICIES = {
    "a_always_h": "always_entropy",
    "b_quality": "always_quality",
    "c_half": "constant_half",
    "d_linear": "linear_decay",
}
A, B, C, D = METHODS = tuple(POLICIES)
SA, RANDOM = "single_sa", "v2_random"
CONTRASTS = ((D, C), (D, B), (D, A), (D, SA), (D, RANDOM))
LIMIT, INITIAL = 1_000_000, 4040
BOUNDS = [INITIAL + i * (LIMIT - INITIAL) // 4 for i in range(5)]
MEASURES = ("archive_h", "current_h", "archive_mean_gap", "archive_worst_gap", "current_mean_gap", "orders")
COUNTS = (
    "rounds",
    "h_draws",
    "q_draws",
    "eligible_rounds",
    "h_active",
    "q_active",
    "w_possible",
    "w_improved",
    "h_w_possible",
    "h_w_improved",
    "q_w_possible",
    "q_w_improved",
    "sacrificed",
    "new_eligible",
    "new_admitted",
)


def quarter(e):
    """更新時刻と出生時刻を左開右閉の4区間に分類する。"""
    return max(0, min(3, bisect_left(BOUNDS, e) - 1))


def reduce_rounds(raw, key, opt, curves):
    rounds = raw["elite_pool"]["rounds"]
    check(
        rounds[0]["evaluations"] == INITIAL
        and rounds[0]["selected_policy"] == "initial_entropy"
        and len(rounds) == raw["elite_pool"]["rounds_completed"] + 1,
        "初期化または更新巡数が一致しません。",
    )
    boxes = [
        {
            **dict.fromkeys(COUNTS, 0),
            **dict.fromkeys(MEASURES, 0.0),
            "expected_h_draws": 0.0,
            "sacrifice_gap_sum": 0.0,
            "candidate_sum": 0,
            "selection_s": 0.0,
        }
        for _ in range(4)
    ]
    for i, r in enumerate(rounds):
        e = r["evaluations"]
        values = (
            r["archive_h"],
            r["current_h"],
            gap(r["archive_mean"], opt),
            gap(r["archive_worst"], opt),
            gap(r["current_mean"], opt),
            r["unique_orders"],
        )
        check(
            0 <= values[0] <= 1 and 0 <= values[1] <= 1 and r["archive_mean"] <= r["archive_worst"],
            "集団のHまたは品質が不整合です。",
        )
        for k, v in zip(MEASURES, values):
            curves[k][e] += v
        curves["num_runs"][e] += 1
        end = rounds[i + 1]["evaluations"] if i + 1 < len(rounds) else LIMIT
        check(e <= end <= LIMIT, "巡の評価番号が不正です。")
        for q in range(bisect_right(BOUNDS[1:-1], e), quarter(end) + 1):
            width = min(end, BOUNDS[q + 1]) - max(e, BOUNDS[q])
            for k, v in zip(MEASURES, values):
                boxes[q][k] += v * width
        if i == 0:
            continue
        u = (e - INITIAL) / (LIMIT - INITIAL)
        m = key["method"]
        expected = {A: 1.0, B: 0.0, C: 0.5, D: 1.0 - u}[m]
        p, policy = r["p_entropy"], r["selected_policy"]
        h = policy == "entropy"
        active = r["candidate_count"] > r["archive_size"]
        possible = r["better_than_prior_worst"] >= r["archive_size"]
        improved = r["archive_worst"] < r["prior_worst"]
        penalty = r["archive_mean"] - r["quality_top_mean"]
        check(
            r["round"] == i
            and policy in ("entropy", "quality")
            and isclose(expected, p, abs_tol=1e-12)
            and isclose(r["policy_progress"], u, abs_tol=1e-12)
            and r["selection_opportunity"] == active
            and r["archive_worst"] <= r["prior_worst"] == rounds[i - 1]["archive_worst"]
            and penalty >= 0
            and (not improved or possible)
            and (h or penalty == 0 and (not possible or improved)),
            "方針、候補の品質、厳密な最悪値改善の関係が不整合です。",
        )
        if m in (C, D):
            check(h == (r["policy_draw"] < p), "方針抽選とH選抜確率が対応しません。")
        else:
            check(h == (m == A), "固定条件の選抜方針が異なります。")
        b = boxes[quarter(e)]
        b["rounds"] += 1
        b["expected_h_draws"] += p
        b["candidate_sum"] += r["candidate_count"]
        b["selection_s"] += r["selection_seconds"]
        for k in ("new_eligible", "new_admitted"):
            b[k] += r[k]
        b["eligible_rounds"] += active
        b["w_possible"] += possible
        b["w_improved"] += improved
        b["sacrificed"] += penalty > 0
        b["sacrifice_gap_sum"] += 100 * penalty / opt
        prefix = "h" if h else "q"
        b[prefix + "_draws"] += 1
        b[prefix + "_active"] += active
        b[prefix + "_w_possible"] += possible
        b[prefix + "_w_improved"] += improved
    for q, b in enumerate(boxes):
        for k in MEASURES:
            b[k] /= BOUNDS[q + 1] - BOUNDS[q]
        b.update(key, quarter=q + 1, start=BOUNDS[q], end=BOUNDS[q + 1])
    return boxes


def reduce_children(raw, key, opt):
    pool = raw["elite_pool"]
    improvements = Counter(p["chain_id"] for p in raw["best_improvements"])
    rows = []
    for c in pool["children"]:
        parents = c["parent_makespans"]
        n, birth, best = c["sa_neighbors"], c["makespan"], c["sa_best_makespan"]
        prior = pool["rounds"][c["parent_archive_round"]]
        check(
            len(parents) == 2 and prior["evaluations"] < c["evaluations"] and 0 <= n <= 2000 and best <= birth,
            "親・子・SA後の値または履歴が不正です。",
        )
        rows.append(
            dict(
                **key,
                chain=c["chain_id"],
                birth_eval=c["evaluations"],
                quarter=quarter(c["evaluations"]) + 1,
                preceding_round=prior["round"],
                preceding_policy=prior["selected_policy"],
                preceding_choice=prior["selection_opportunity"],
                parent1=parents[0],
                parent2=parents[1],
                birth=birth,
                best_after_sa=best,
                neighbors=n,
                complete=n == 2000,
                parent_gap=gap(min(parents), opt),
                birth_gap=gap(birth, opt),
                after_gap=gap(best, opt),
                beats_parent=best < min(parents),
                global_updates=improvements[c["chain_id"]],
            )
        )
    check(len(rows) == pool["child_evaluations"] == len({r["chain"] for r in rows}), "出生個体数が合いません。")
    return rows


def comparisons(cells):
    stats, pairs, contrasts = [], [], []
    for m in (*METHODS, SA, RANDOM):
        for name in (*PROBLEMS, "ALL"):
            group = [r for (arm, n, _), r in cells.items() if arm == m and (name == "ALL" or n == name)]
            stats.append(
                dict(
                    method=m,
                    instance=name,
                    n=len(group),
                    **distribution([r["gap"] for r in group]),
                    makespan_mean=mean(r["makespan"] for r in group),
                    seconds_mean=mean(r["search_s"] for r in group),
                )
            )
    for m, b in CONTRASTS:
        group = []
        for n, s in product(PROBLEMS, SEEDS):
            v, r = cells[m, n, s], cells[b, n, s]
            group.append(
                dict(
                    method=m,
                    baseline=b,
                    instance=n,
                    seed=s,
                    makespan=v["makespan"],
                    baseline_makespan=r["makespan"],
                    difference=v["makespan"] - r["makespan"],
                    gap_delta=v["gap"] - r["gap"],
                )
            )
        pairs.extend(group)
        for name in (*PROBLEMS, "ALL"):
            sample = [r for r in group if name == "ALL" or r["instance"] == name]
            wins, ties, losses = counts([v["difference"] for v in sample])
            contrasts.append(
                dict(
                    method=m,
                    baseline=b,
                    instance=name,
                    wins=wins,
                    ties=ties,
                    losses=losses,
                    **distribution([r["gap_delta"] for r in sample]),
                )
            )
    return stats, pairs, contrasts


def analyze(folder, prior):
    folder, prior = resolve_path(folder), resolve_path(prior)
    old = {(r["method"], r["problem"], r["seed"]): r for r in verify_folder(prior)}
    manifest = read_json(folder / "manifest.json")
    summary = read_json(folder / "summary.json")
    check(
        manifest["run_count"] == summary["successful_runs"] == 60 and summary["failed_runs"] == 0,
        "60件の正常終了した試行が必要です。",
    )
    inputs = {f["path"]: read_instance(resolve_path(f["path"])) for f in manifest["instances"]}
    files = {f["path"]: f["sha256"] for f in manifest["instances"] + manifest["configs"]}
    for path, digest in files.items():
        check(file_hash(resolve_path(path)) == digest, "計測設定または入力データのSHA-256が一致しません。")
    states, cells, refs = {}, {}, {}
    quartiles, children = [], []
    aggregates = {m: {k: defaultdict(float) for k in (*MEASURES, "num_runs")} for m in METHODS}
    deltas = {m: defaultdict(float) for m in METHODS}
    for planned in manifest["trial_plan"]:
        m, n, s = planned["variant"], Path(planned["instance"]).stem, planned["seed"]
        key = dict(method=m, instance=n, seed=s)
        raw = read_json(folder / (planned["run_id"] + ".json"))
        meta, cfg, budget = raw["run_metadata"], raw["config"], raw["budget"]
        ref = manifest["references"][n]
        opt = ref["value"]
        errors = success_errors(raw, inputs[planned["instance"]], expected_seed=s, expected_method="elite_pool_sa")
        check(
            not errors
            and (m, n, s) not in cells
            and m in POLICIES
            and cfg["archive_policy_schedule"] == POLICIES[m]
            and cfg["archive_update_rule"] == "band_selected_only_v2"
            and cfg["time_limit_seconds"] == 0
            and budget["evaluations"] == cfg["max_evaluations"] == LIMIT
            and raw["result"]["termination_reason"] == "evaluation_limit"
            and not cfg["stop_at_lower_bound"]
            and raw["validation"]["independent_schedule_check"]
            and raw["validation"]["independent_chromosome_decode"]
            and raw["execution"]["returncode"] == 0
            and planned["run_id"] == raw["run_id"]
            and meta["variant"] == m,
            f"{planned['run_id']} の試行条件・予算・最終工程表が一致しません。",
        )
        check(
            files[planned["config"]] == meta["config_sha256"]
            and files[planned["instance"]] == meta["instance_sha256"]
            and file_hash(folder / meta["raw_result"]) == meta["raw_sha256"]
            and meta["binary_sha256"] == manifest["executable"]["sha256"]
            and meta["experiment_sha256"] == manifest["experiment_file"]["sha256"]
            and ref["kind"] == "optimal"
            and ref["lower_bound"] == ref["upper_bound"] == opt,
            "計画と原本ファイル・参照値を照合できません。",
        )
        original = old["v2_entropy", n, s]
        init = raw["elite_pool"]["initial_state"]
        check(
            init == states.setdefault((n, s), init)
            and original["initial_state"] == init["fingerprint"]
            and original["reference"] == opt
            and meta["instance_sha256"] == original["input_sha256"],
            "4方式と該当する以前のv2の初期状態が一致しません。",
        )
        quartiles.extend(reduce_rounds(raw, key, opt, aggregates[m]))
        children.extend(reduce_children(raw, key, opt))
        hist = [(p["evaluations"], p["makespan"]) for p in raw["best_improvements"]]
        best = raw["result"]["makespan"]
        check(
            hist[0][0] == 1
            and hist[-1][1] == best >= opt
            and all(p[0] < q[0] and p[1] > q[1] for p, q in zip(hist, hist[1:])),
            "最良値履歴が不正です。",
        )
        if m == A:
            check(
                hist == original["strict_improvements"] and best == original["makespan"],
                "固定Hの最良値履歴を再現できません。",
            )
        previous = 0.0
        for e, v in hist:
            value = gap(v, opt)
            deltas[m][e] += value - previous
            previous = value
        cells[m, n, s] = dict(
            **key,
            source="new",
            optimum=opt,
            makespan=best,
            gap=gap(best, opt),
            search_s=budget["elapsed_seconds"],
            process_s=raw["execution"]["solver_process_elapsed_seconds"],
            evaluations=LIMIT,
            run_id=raw["run_id"],
            raw_sha256=meta["raw_sha256"],
        )
        refs[n] = opt
    check(set(cells) == set(product(METHODS, PROBLEMS, SEEDS)), "4方式・3問題・5seedの組が揃いません。")
    for (m, n, s), r in old.items():
        if m in (SA, RANDOM):
            check(r["budget"] == LIMIT and r["reference"] == refs[n], "参照方式の予算または最適値が異なります。")
            cells[m, n, s] = dict(
                method=m,
                instance=n,
                seed=s,
                source="previous",
                optimum=refs[n],
                makespan=r["makespan"],
                gap=r["gap_pct"],
                search_s=r["search_seconds"],
                process_s=None,
                evaluations=LIMIT,
                run_id=Path(r["run"]).stem,
                raw_sha256=r["raw_sha256"],
            )
    curves = {}
    for m in METHODS:
        check(
            all(v == 15 for v in aggregates[m].pop("num_runs").values()),
            "保存集団の更新評価番号を揃えられません。",
        )
        curves[m] = {k: [[e, v / 15] for e, v in sorted(bucket.items())] for k, bucket in aggregates[m].items()}
        total = 0.0
        points = []
        for e, diff in sorted(deltas[m].items()):
            total += diff / 15
            points.append([e, total])
        curves[m]["global_gap"] = points
        for pts in curves[m].values():
            if pts[-1][0] < LIMIT:
                pts.append([LIMIT, pts[-1][1]])
    stats, pairs, contrasts = comparisons(cells)
    return dict(
        trials=list(cells.values()),
        stats=stats,
        pairs=pairs,
        contrasts=contrasts,
        quartiles=quartiles,
        children=children,
        curves=curves,
        refs=refs,
        timing=summary["timing"],
        order=manifest["trial_order_seed"],
        manifest_sha256=file_hash(folder / "manifest.json"),
        reference_manifest_sha256=file_hash(prior / "manifest.json"),
        binary_sha256=manifest["executable"]["sha256"],
    )
