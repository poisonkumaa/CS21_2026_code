"""評価予算を増やした単独SA・保存集団型GA＋SAの対応比較を可視化する。"""

from bisect import bisect_right
from collections import defaultdict
from itertools import product
from pathlib import Path
from statistics import mean, median, stdev
import json
from math import isfinite
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from analyze_entropy_elite_sa import check, counts, gap, write_csv
from cli_ja import JapaneseArgumentParser, format_error
from common import file_hash, read_instance, read_json, resolve_path, success_errors, write_json
from report_records import dated_report
from visualizer.entropy_elite_sa_report import Report, save_figure
from visualizer.plots import plt, STYLE


SA, H, R = METHODS = ("single_sa", "v2_entropy", "v2_random")
LABEL = {SA: "単独SA", H: "GA＋SA・H選抜", R: "GA＋SA・ランダム選抜"}
COLOR = {SA: "#513d83", H: "#00766b", R: "#bd6027"}
LINE = {SA: "-", H: "--", R: "-."}
CONTRASTS = ((H, SA), (R, SA), (H, R))


def at(points, x):
    """厳密な更新列を右連続の階段関数として参照する。"""
    i = bisect_right(points, x, key=lambda point: point[0]) - 1
    check(i >= 0, "最初の観測より前の解は推定できません。")
    return points[i][1]


def average_curve(traces, start, end):
    """全試行の観測がある範囲で、実際の改善時点ごとに平均を更新する。"""
    check(start <= end, "全試行に共通する観測区間を取得できません。")
    changes = defaultdict(float)
    value = mean(at(points, start) for points in traces)
    for points in traces:
        previous = at(points, start)
        for x, y in points:
            if start < x <= end:
                changes[x] += (y - previous) / len(traces)
                previous = y
    curve = [(start, value)]
    for x, change in sorted(changes.items()):
        if change:
            value += change
            curve.append((x, value))
    if curve[-1][0] < end:
        curve.append((end, value))
    return curve


def avg(rows, key):
    return mean(row[key] for row in rows)


def prepare(cells, names, seeds, budgets, traces):
    groups, summaries, pairs, pair_stats = {}, [], [], []
    for budget, method in product(budgets, METHODS):
        group = [cells[budget, method, n, s] for n, s in product(names, seeds)]
        groups[budget, method] = group
        for n in (*names, "ALL"):
            rows = [row for row in group if n == "ALL" or row["instance"] == n]
            gs = [r["gap_pct"] for r in rows]
            summaries.append(
                dict(
                    budget=budget,
                    method=method,
                    instance=n,
                    n=len(rows),
                    gap_mean=mean(gs),
                    gap_median=median(gs),
                    gap_sd=stdev(gs),
                    makespan_mean=avg(rows, "makespan") if n != "ALL" else None,
                    search_mean_s=avg(rows, "search_s"),
                    search_median_s=median(r["search_s"] for r in rows),
                    process_mean_s=avg(rows, "process_s"),
                    optimal_hits=sum(r["gap_pct"] == 0 for r in rows),
                    late_improved=sum(r["tail_gain_pp"] > 0 for r in rows),
                    tail_gain_mean_pp=avg(rows, "tail_gain_pp"),
                    mean_last_fraction=avg(rows, "last_improvement_fraction"),
                )
            )
    for budget, (method, baseline) in product(budgets, CONTRASTS):
        rr = []
        for name, seed in product(names, seeds):
            a, b = [cells[budget, m, name, seed] for m in (method, baseline)]
            rr.append(
                dict(
                    budget=budget,
                    method=method,
                    baseline=baseline,
                    instance=name,
                    seed=seed,
                    makespan=a["makespan"],
                    baseline_makespan=b["makespan"],
                    gap_delta_pp=a["gap_pct"] - b["gap_pct"],
                    search_delta_s=a["search_s"] - b["search_s"],
                )
            )
        pairs.extend(rr)
        for name in (*names, "ALL"):
            diff = [r["gap_delta_pp"] for r in rr if name == "ALL" or r["instance"] == name]
            wins, ties, losses = counts(diff)
            pair_stats.append(
                dict(
                    budget=budget,
                    method=method,
                    baseline=baseline,
                    instance=name,
                    n=len(diff),
                    mean=mean(diff),
                    median=median(diff),
                    sd=stdev(diff),
                    wins=wins,
                    ties=ties,
                    losses=losses,
                )
            )
    longest = max(budgets)
    clock_floor = max(value["seconds"][0][0] for key, value in traces.items() if key[0] == longest)
    clock_cap = min(row["search_s"] for m in METHODS for row in groups[longest, m])
    curves = {}
    for method in METHODS:
        runs = [traces[longest, method, n, s] for n, s in product(names, seeds)]
        curves[method] = dict(
            evaluations=average_curve([r["evaluations"] for r in runs], 1, longest),
            seconds=average_curve([r["seconds"] for r in runs], clock_floor, clock_cap),
        )
    return summaries, pairs, pair_stats, curves


def draw(out, budgets, stats, curves, names):
    lookup = {(r["budget"], r["method"], r["instance"]): r for r in stats}
    with plt.rc_context({**STYLE, "font.size": 10, "svg.hashsalt": "jssp-long-sa-comparison"}):
        fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.3), layout="constrained")
        for ax, k, ylabel in zip(axes, ("gap_mean", "search_mean_s"), ("平均最終Gap（%）", "平均探索時間（秒）")):
            for method in METHODS:
                ax.plot(
                    budgets,
                    [lookup[b, method, "ALL"][k] for b in budgets],
                    marker="o",
                    color=COLOR[method],
                    ls=LINE[method],
                    label=LABEL[method],
                )
            ax.set(
                xscale="log",
                xticks=budgets,
                xticklabels=[f"{b//10000:g}万" for b in budgets],
                xlabel="各走行の総評価予算",
                ylabel=ylabel,
            )
            ax.grid(axis="y", alpha=0.22)
            ax.legend(fontsize=8)
        save_figure(fig, out, "budget")
        fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.5), layout="constrained")
        for ax, key, title, xlabel in zip(
            axes,
            ("evaluations", "seconds"),
            ("評価回数に対する改善", "経過時間に対する改善"),
            ("総評価回数（対数目盛）", "各ソルバーの探索秒（対数目盛）"),
        ):
            for method in METHODS:
                x, y = zip(*curves[method][key])
                ax.step(x, y, where="post", color=COLOR[method], ls=LINE[method], label=LABEL[method], lw=1.5)
            ax.set(xscale="log", xlabel=xlabel, ylabel="それまでの平均最良Gap（%）", title=title)
            ax.grid(axis="y", alpha=0.22)
            ax.legend(fontsize=8)
        save_figure(fig, out, "trajectory")
        fig, axes = plt.subplots(1, len(names), figsize=(12.3, 4.3), layout="constrained", squeeze=False)
        for ax, n in zip(axes.flat, names):
            for method in METHODS:
                ax.plot(
                    budgets,
                    [lookup[b, method, n]["gap_mean"] for b in budgets],
                    marker="o",
                    color=COLOR[method],
                    ls=LINE[method],
                    label=LABEL[method],
                )
            ax.set(
                xscale="log",
                xticks=budgets,
                xticklabels=[f"{b//10000:g}万" for b in budgets],
                title=n,
                xlabel="各走行の総評価予算",
                ylabel="平均最終Gap（%）",
            )
            ax.grid(axis="y", alpha=0.22)
        axes.flat[0].legend(fontsize=8)
        save_figure(fig, out, "problems")


DATA_ROOT = ROOT / "results" / "research_records" / "2026-11-24"
NAMES = ("la37", "dmu03", "dmu13")
SEEDS = tuple(range(100, 105))
BUDGETS = (100000, 1000000, 8000000)


def read_trial(path, planned, method, budget, reference, instance, hashes):
    with path.open(encoding="utf-8-sig") as stream:
        raw = json.load(stream)
    solver_method = "sa" if method == SA else "elite_pool_sa"
    errors = success_errors(raw, instance, expected_seed=planned["seed"], expected_method=solver_method)
    check(not errors, f"{path.name} の工程表を独立検証できません。{'、'.join(errors)}")
    meta, cfg = raw["run_metadata"], raw["config"]
    val, usage = raw["validation"], raw["budget"]
    check(
        raw["run_id"] == planned["run_id"]
        and meta["variant"] == method
        and val["independent_chromosome_decode"]
        and val["independent_schedule_check"]
        and val["valid"]
        and raw["execution"]["returncode"] == 0
        and all(meta[key] == v for key, v in hashes.items()),
        f"{path.name} の初期設定・ハッシュ・実行・検証記録が一致しません。",
    )
    check(
        usage["evaluations"] == cfg["max_evaluations"] == budget
        and cfg["time_limit_seconds"] == 0
        and not cfg["stop_at_lower_bound"]
        and raw["result"]["termination_reason"] == "evaluation_limit"
        and usage["ga_evaluations"] + usage["sa_evaluations"] == budget
        and cfg["log_best_improvements"],
        "各試行の停止条件・探索予算・内訳を確認できません。",
    )
    init = None
    if method == SA:
        check(
            cfg["sa_initial_temperature"] == 10
            and cfg["sa_min_temperature"] == 0.01
            and cfg.get("sa_cooling_evaluations", 0) == 0
            and usage["sa_calls"] == 1
            and cfg["log_improvement_details"],
            "全予算で冷却する単独SAの設定を確認できません。",
        )
    else:
        check(
            cfg["archive_update_rule"] == "band_selected_only_v2"
            and cfg["archive_selection"] == {H: "band_entropy", R: "band_random"}[method]
            and cfg["initial_archive_selection"] == "band_entropy"
            and cfg["sa_initial_temperature"] == 10
            and cfg["sa_min_temperature"] == 0.01
            and cfg["active_chains"] == 4
            and cfg["archive_size"] == 8
            and cfg["initial_candidates"] == 40
            and cfg["sa_chunk_evaluations"] == 100
            and cfg["chain_lifetime_evaluations"] == 2000
            and cfg["archive_band_size"] == 4
            and cfg["crossover_rate"] == 1
            and cfg["mutation_rate"] == 0.2,
            "v2の選抜・探索条件を照合できません。",
        )
        init = raw["elite_pool"]["initial_state"]
        check(init["evaluations"] == 4040, "v2の初期評価費用が一致しません。")
    updates = raw["best_improvements"]
    best = raw["result"]["makespan"]
    seconds = usage["elapsed_seconds"]
    check(
        updates
        and updates[0]["evaluations"] == 1
        and updates[-1]["makespan"] == best >= reference
        and all(
            1 <= p["evaluations"] <= budget
            and isfinite(p["elapsed_seconds"])
            and 0 <= p["elapsed_seconds"] <= seconds
            for p in updates
        )
        and all(
            x["makespan"] > y["makespan"]
            and x["evaluations"] < y["evaluations"]
            and x["elapsed_seconds"] <= y["elapsed_seconds"]
            for x, y in zip(updates, updates[1:])
        ),
        "最良値・評価番号・計測時刻の履歴が不整合です。",
    )
    cuts = [(p["evaluations"], gap(p["makespan"], reference)) for p in updates]
    wall = [(p["elapsed_seconds"], gap(p["makespan"], reference)) for p in updates]
    final = gap(best, reference)
    after = [p for p in updates if p["evaluations"] > 9 * budget // 10]
    row = dict(
        budget=budget,
        method=method,
        instance=instance["name"],
        seed=raw["seed"],
        reference=reference,
        makespan=best,
        gap_pct=final,
        search_s=seconds,
        process_s=raw["execution"]["solver_process_elapsed_seconds"],
        ga_evaluations=usage["ga_evaluations"],
        sa_evaluations=usage["sa_evaluations"],
        last_improvement_evaluation=updates[-1]["evaluations"],
        last_improvement_seconds=updates[-1]["elapsed_seconds"],
        last_improvement_fraction=updates[-1]["evaluations"] / budget,
        tail_strict_updates=len(after),
        tail_gain_pp=at(cuts, 9 * budget // 10) - final,
        source=path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path),
        raw_sha256=meta["raw_sha256"],
    )
    return (
        row,
        dict(
            evaluations=cuts,
            seconds=wall,
            improves=[(p["makespan"], p["evaluations"], p["elapsed_seconds"]) for p in updates],
        ),
        init,
    )


def read_source(folder, budget, wanted, cells, traces, initial, refs):
    folder = resolve_path(folder)
    manifest, summary = [read_json(folder / f) for f in ("manifest.json", "summary.json")]
    check(
        manifest["run_count"] == summary["successful_runs"] and summary["failed_runs"] == 0,
        f"{folder.name} に失敗または未完了の試行があります。",
    )
    instances, configs = {}, {}
    for item in manifest["configs"]:
        p = resolve_path(item["path"])
        if p.stem in wanted:
            check(file_hash(p) == item["sha256"], "計測時と実験設定のSHA-256が異なります。")
            configs[p.stem] = item["sha256"]
    for item in manifest["instances"]:
        p = resolve_path(item["path"])
        check(file_hash(p) == item["sha256"], "計測時と問題ファイルのSHA-256が異なります。")
        ref = manifest["references"][p.stem]
        check(
            ref["kind"] == "optimal" and ref["value"] == ref["lower_bound"] == ref["upper_bound"],
            "参照値が公開最適値であることを確認できません。",
        )
        info = dict(
            reference=ref["value"],
            difficulty=manifest["difficulty_catalog"]["instances"][p.stem]["difficulty"],
            sha256=item["sha256"],
        )
        check(refs.setdefault(p.stem, info) == info, "予算によって問題・参照値が異なります。")
        instances[p.stem] = read_instance(p)
    check(set(instances) == set(NAMES) and set(configs) == set(wanted), "計画と問題・設定が異なります。")
    used = 0
    for t in manifest["trial_plan"]:
        method = t["variant"]
        if method not in wanted:
            continue
        name = Path(t["instance"]).stem
        key = budget, method, name, t["seed"]
        check(key not in cells, "試行条件の重複を検出しました。")
        expected = dict(
            instance_sha256=refs[name]["sha256"],
            config_sha256=configs[method],
            binary_sha256=manifest["executable"]["sha256"],
            experiment_sha256=manifest["experiment_file"]["sha256"],
        )
        row, trace, init = read_trial(
            folder / (t["run_id"] + ".json"), t, method, budget, refs[name]["reference"], instances[name], expected
        )
        cells[key], traces[key] = row, trace
        if init is not None:
            check(
                initial.setdefault((name, t["seed"]), init) == init,
                "v2同士または予算をまたぐ初期状態に差があります。",
            )
        used += 1
    check(used == len(NAMES) * len(SEEDS) * len(wanted), "予算と方式の試行数が一致しません。")
    return dict(
        source=str(folder),
        manifest_sha256=file_hash(folder / "manifest.json"),
        budget=budget,
        methods=list(wanted),
        used=used,
        workers=manifest["workers"],
        batch_total=manifest["run_count"],
        batch_s=summary["timing"]["batch_wall_seconds"],
        binary_sha256=manifest["executable"]["sha256"],
        order_seed=manifest["trial_order_seed"],
    )


def checkpoints(cells, traces):
    result = []
    for method, name, seed in product(METHODS, NAMES, SEEDS):
        trace = traces[BUDGETS[-1], method, name, seed]
        row = cells[BUDGETS[-1], method, name, seed]
        for n in (100000, 1000000, 4000000, 6000000, 7200000, 8000000):
            result.append(
                dict(
                    method=method,
                    instance=name,
                    seed=seed,
                    axis="evaluations",
                    point=n,
                    gap_pct=at(trace["evaluations"], n),
                )
            )
        for t in (10, 30, 60):
            common = all(
                cells[BUDGETS[-1], m, i, s]["search_s"] >= t and traces[BUDGETS[-1], m, i, s]["seconds"][0][0] <= t
                for m, i, s in product(METHODS, NAMES, SEEDS)
            )
            if common:
                result.append(
                    dict(
                        method=method,
                        instance=name,
                        seed=seed,
                        axis="seconds",
                        point=t,
                        gap_pct=at(trace["seconds"], t),
                    )
                )
    return result


def first_target_hits(cells, traces):
    rows = []
    for method, name, seed in product(METHODS, NAMES, SEEDS):
        target = cells[1000000, SA, name, seed]["makespan"]
        improvements = traces[8000000, method, name, seed]["improves"]
        hit = next((p for p in improvements if p[0] <= target), None)
        rows.append(
            dict(
                method=method,
                instance=name,
                seed=seed,
                target_makespan=target,
                reached=hit is not None,
                first_evaluation=hit[1] if hit else None,
                first_seconds=hit[2] if hit else None,
                first_makespan=hit[0] if hit else None,
            )
        )
    return rows


def add_tail_plot(out, curves):
    with plt.rc_context({**STYLE, "font.size": 10, "svg.hashsalt": "jssp-long-sa-tail"}):
        fig, ax = plt.subplots(figsize=(8, 4.15), layout="constrained")
        start, stop = 1000000, BUDGETS[-1]
        for method in METHODS:
            full = curves[method]["evaluations"]
            selected = [(start, at(full, start)), *((x, y) for x, y in full if x > start)]
            x, y = zip(*selected)
            ax.step(
                [v / 10000 for v in x], y, where="post", color=COLOR[method], ls=LINE[method], label=LABEL[method]
            )
        ax.axvspan(720, 800, color="#808890", alpha=0.14, label="終盤10%")
        ax.set(
            xlim=(start / 10000, stop / 10000),
            xlabel="800万評価走行の経過評価数（万回）",
            ylabel="それまでの平均最良Gap（%）",
        )
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.22)
        save_figure(fig, out, "tail")


def build_report(out, stats, pair_stats, samples, hits, cells, refs, sources):
    report = Report("長時間探索で単独SAとGA＋SAの性能差はどう変わるか")
    sums = {(r["budget"], r["method"], r["instance"]): r for r in stats}
    pairs = {(r["budget"], r["method"], r["baseline"], r["instance"]): r for r in pair_stats}
    f = lambda x: f"{x:.4f}"
    short, long = BUDGETS[0], BUDGETS[-1]
    for m in (H, R):
        d0 = pairs[short, m, SA, "ALL"]["mean"]
        d = pairs[long, m, SA, "ALL"]
        suffix = "小さい" if d["mean"] < 0 else "大きい" if d["mean"] > 0 else "同じ"
        report.paragraph(
            f"{LABEL[m]}と単独SAの平均最終Gap差（GA＋SAから単独SAを引く）は"
            f"10万評価の{d0:+.4f}から800万評価の{d['mean']:+.4f}ポイントへ変わった。"
            f"800万評価の{LABEL[m]}の平均Gapは単独SAと比べて{suffix}。"
            f"同じ問題とseedの15組では{d['wins']}勝{d['ties']}分{d['losses']}敗だった。"
        )
        if d0 > 0 and d["mean"] < 0:
            finding = "平均の順位が逆転した。"
        elif d0 > 0 and d["mean"] >= 0:
            movement = "縮まった" if d["mean"] < d0 else "広がった" if d["mean"] > d0 else "変わらなかった"
            finding = f"単独SAとの平均最終Gapの差は{movement}。"
        else:
            finding = ""
        if finding:
            report.paragraph(f"{LABEL[m]}については、{finding}")
    report.paragraph(
        "既存の予備実験に使用した3問題とseed 100～104を固定した。Gapは公開最適makespanに対する"
        "最良makespanの超過率で、小さいほど良い。各問題で5 seedの平均を取り、3問題を等重みで平均した。"
        "各予算で同じ15組を用いた対応比較である。各予算は別々に実行し、問題とseedを共有するため135件を独立標本としては扱わない。"
    )
    report.table(
        ["問題", "難易度", "公開最適makespan"], [[n, refs[n]["difficulty"], refs[n]["reference"]] for n in NAMES]
    )
    report.heading("各評価予算を独立に最後まで走らせた成績")
    report.table(
        [
            "予算（万）",
            "方式",
            "平均最終Gap（%）",
            "中央値（%）",
            "最適値到達／15",
            "平均探索秒",
            "中央値探索秒",
            "平均プロセス秒",
        ],
        [
            [
                b // 10000,
                LABEL[m],
                f(r["gap_mean"]),
                f(r["gap_median"]),
                r["optimal_hits"],
                f'{r["search_mean_s"]:.3f}',
                f'{r["search_median_s"]:.3f}',
                f'{r["process_mean_s"]:.3f}',
            ]
            for b, m in product(BUDGETS, METHODS)
            for r in [sums[b, m, "ALL"]]
        ],
    )
    report.figure("budget", "各点はその予算で終了した15試行の平均。線は予算間の対応を表す。")
    report.table(
        ["予算（万）", "方式 − 基準", "平均差（ポイント）", "中央値", "標本標準偏差", "勝／分／敗"],
        [
            [
                b // 10000,
                LABEL[m] + " − " + LABEL[base],
                f'{r["mean"]:+.4f}',
                f'{r["median"]:+.4f}',
                f(r["sd"]),
                f'{r["wins"]}／{r["ties"]}／{r["losses"]}',
            ]
            for b, (m, base) in product(BUDGETS, CONTRASTS)
            for r in [pairs[b, m, base, "ALL"]]
        ],
    )
    report.paragraph(
        "対応差は同じ問題・seedで左の方式から右の方式を引いた値で、負なら左が良い。"
        "ばらつきは観測した15組の記述量で、未知の問題に対する信頼区間を表さない。"
    )
    report.table(
        ["予算の延長", "方式", "平均Gap改善幅（ポイント）", "同じ条件で改善／同値／悪化"],
        [
            [
                f"{a//10000}万→{b//10000}万",
                LABEL[m],
                f(mean(-x for x in diffs)),
                "／".join(map(str, counts(diffs))),
            ]
            for a, b in zip(BUDGETS, BUDGETS[1:])
            for m in METHODS
            for diffs in [
                [cells[b, m, n, s]["gap_pct"] - cells[a, m, n, s]["gap_pct"] for n, s in product(NAMES, SEEDS)]
            ]
        ],
    )
    report.paragraph(
        "改善幅は短い予算の最終Gapから長い予算の最終Gapを引いた値。GA＋SAは系統の冷却長が固定される。"
        "単独SAは予算に応じて冷却長が変わるため、別の予算で同じseedを用いても探索の前半から経路が変わり得る。"
    )
    report.heading("問題ごとの結果")
    report.table(
        [
            "問題",
            "予算（万）",
            *[LABEL[m] + " 平均Gap（%）" for m in METHODS],
            "H選抜対SA 勝／分／敗",
            "ランダム選抜対SA 勝／分／敗",
        ],
        [
            [
                n,
                b // 10000,
                *[f(sums[b, m, n]["gap_mean"]) for m in METHODS],
                *[f'{p["wins"]}／{p["ties"]}／{p["losses"]}' for p in [pairs[b, H, SA, n], pairs[b, R, SA, n]]],
            ]
            for n, b in product(NAMES, BUDGETS)
        ],
    )
    report.figure(
        "problems",
        "各問題で同じ5 seedを使った独立完走の平均Gap。CSVには中央値・標準偏差・全組のmakespanも収録した。",
    )
    report.heading("800万評価走行の途中経過と終盤の改善")
    metrics = defaultdict(list)
    for row in samples:
        metrics[row["axis"], row["point"], row["method"]].append(row["gap_pct"])
    eval_points = sorted({r["point"] for r in samples if r["axis"] == "evaluations"})
    headers = [
        "観測時点",
        *[LABEL[m] + " 平均Gap（%）" for m in METHODS],
        "H選抜 − SA（ポイント）",
        "ランダム選抜 − SA（ポイント）",
    ]

    def sample_table(axis, points, unit):
        rows = []
        for x in points:
            scores = [mean(metrics[axis, x, m]) for m in METHODS]
            title = f"{x//10000}万評価" if unit == "評価" else f"{x}秒"
            rows.append([title, *map(f, scores), f"{scores[1]-scores[0]:+.4f}", f"{scores[2]-scores[0]:+.4f}"])
        report.table(headers, rows)

    sample_table("evaluations", eval_points, "評価")
    report.paragraph(
        "単独SAは総評価予算に合わせて全区間で10から0.01まで幾何冷却する。"
        f"予算100万で完走したSAの平均Gapは{f(sums[1000000,SA,'ALL']['gap_mean'])}%、"
        f"800万評価を予定したSAの途中100万での平均Gapは{f(mean(metrics['evaluations',1000000,SA]))}%だった。"
        "同じ評価番号でも温度とその後に残る予算が異なる。GA＋SAは各系統で2,000近傍の冷却を繰り返す。"
    )
    report.figure("tail", "800万評価走行の100万評価以降を線形軸で拡大。灰色の領域が最後の80万評価。")
    report.table(
        [
            "方式",
            "終盤に厳密改善した試行／15",
            "終盤の厳密改善総数",
            "終盤の平均Gap改善幅（ポイント）",
            "最終改善の評価番号（中央値）",
        ],
        [
            [
                LABEL[m],
                sums[long, m, "ALL"]["late_improved"],
                sum(r["tail_strict_updates"] for r in group),
                f(sums[long, m, "ALL"]["tail_gain_mean_pp"]),
                f'{median(r["last_improvement_evaluation"] for r in group):,.0f}',
            ]
            for m in METHODS
            for group in [[cells[long, m, n, s] for n, s in product(NAMES, SEEDS)]]
        ],
    )
    report.paragraph(
        "終盤は7,200,000評価直後から8,000,000評価の終了までと事前に定めた。改善幅は720万時点のGapから最終Gapを引いた値。"
        "厳密改善0件はその区間でそれまでの最良makespanを更新しなかったことを意味する。"
        "未到達の最適値への収束や局所解への到達を、この観測窓だけで判定できない。"
    )
    report.heading("100万評価で完走した単独SAの解にいつ追いついたか")
    report.paragraph(
        "同じ問題・seedの100万評価で完走した単独SAの最終makespanを目標値に定め、"
        "800万評価の各走行で初めて同値以下になった評価番号を取った。"
        "到達評価数の中央値は800万評価までに到達した組だけの値で、未到達組は件数に示す。"
        "この補助集計は、800万評価で完走した単独SAを超えたかとは別の問いである。"
    )
    target_rows = []
    for n, m in product(("ALL", *NAMES), METHODS):
        subset = [r for r in hits if r["method"] == m and (n == "ALL" or r["instance"] == n)]
        found = [r["first_evaluation"] for r in subset if r["reached"]]
        target_rows.append(
            [
                "全体" if n == "ALL" else n,
                LABEL[m],
                f"{len(found)}/{len(subset)}",
                len(subset) - len(found),
                f"{median(found):,.1f}" if found else "—",
            ]
        )
    report.table(
        ["対象", "方式", "800万以内の到達数", "未到達数", "初到達評価数の中央値（到達組のみ）"], target_rows
    )
    report.heading("経過時間で見た試行と実行条件")
    time_points = sorted({r["point"] for r in samples if r["axis"] == "seconds"})
    if time_points:
        sample_table("seconds", time_points, "秒")
    report.paragraph(
        "10・30・60秒のうち、800万評価の全45試行が共通して実際に探索していた時点のみ集計した。"
        "厳密な最良値改善の時刻を保存し、次の改善までは直前の値を維持した。"
        "時間軸の図は全45件の最初の解がそろった時刻から最短の試行の終了時刻までを示す。"
        "温度は800万評価用であり、秒数に合わせて冷却する固定時間実験とは条件が異なる。"
    )
    report.figure(
        "trajectory",
        "800万評価の同じ45走行の最良値を、評価回数と探索秒の2軸で表示。全問題・seedの厳密改善点を使った階段関数。",
    )
    report.table(
        ["区分", "対象予算", "採用した試行", "元バッチの全試行", "同時ワーカー数", "元バッチ実経過（秒）"],
        [
            [
                source["source"].replace(chr(92), "/").split("/")[-1],
                f'{source["budget"]//10000}万',
                source["used"],
                source["batch_total"],
                source["workers"],
                f'{source["batch_s"]:.2f}',
            ]
            for source in sources
        ],
    )
    report.paragraph(
        "10万評価は先行計測から同じ問題・seedの単独SA15件と修正版GA＋SA30件を再利用した。"
        "表の10万評価のバッチ時間には同時に測定した他方式を含む。100万・800万評価は新規に各45試行を実行した。"
        "探索秒はソルバー内部の探索時間、プロセス秒は起動・出力処理を含む外部経過時間、バッチ実経過は並行計測・検証・集計を含む。"
        "10万評価と長予算では並列数・ログ量が異なるため、秒数の伸び率には環境差が混じる。"
    )
    report.paragraph(
        "GA＋SAは共通に40候補を各100近傍で育成し、初期化4,040評価も予算に含む。"
        "機械順序エントロピーで8個を初期保存し、4本のSAを100近傍ずつ進める。"
        "各系統は2,000近傍で交叉・突然変異した子に交代する。v2の更新では帯から選んだ1個だけを除外する。"
        "H選抜は帯内で保存集団のHが最大になる候補を選び、ランダム選抜は帯から一様に選ぶ。"
        "単独SAは単一の初期解から継続する。比較結果は初期解数・冷却・再出発を含む各方式全体の性能である。"
        "今回の3問題とseedは以前の診断で使用済みである。"
    )
    report.heading("数値を確認する")
    report.links(
        [
            ("全試行と元ファイル", "trials.csv"),
            ("予算・問題別統計", "summary.csv"),
            ("試行別対応差", "pairs.csv"),
            ("対応差の分布", "pair_summary.csv"),
            ("800万評価走行の観測点", "checkpoints.csv"),
            ("単独SAの100万評価解への初到達", "target_hits.csv"),
            ("階段図の座標と元データのハッシュ", "analysis.json"),
        ]
    )
    report.save(out / "index")


def main(argv=None):
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--pilot", default=DATA_ROOT / "elite_sa_pilot", help="10万評価の単独SAを含む旧pilot")
    parser.add_argument("--v2", default=DATA_ROOT / "archive_update_v2_diagnostic", help="10万評価のv2診断")
    parser.add_argument("--one-million", default=DATA_ROOT / "long_sa_v2_1m", help="100万評価の新規結果")
    parser.add_argument("--eight-million", default=DATA_ROOT / "long_sa_v2_8m", help="800万評価の新規結果")
    parser.add_argument(
        "--output", default=ROOT / "visualizer" / "output" / "long_sa_v2", help="日付版を追加する図表の保存先"
    )
    args = parser.parse_args(argv)
    try:
        return render(args)
    except (KeyError, TypeError, OSError, ValueError) as error:
        print(f"長時間性能比較の出力に失敗しました。{format_error(error)}", file=sys.stderr)
        return 1


def render(args):
    cells, traces, initial, refs = {}, {}, {}, {}
    sources = []
    for folder, budget, methods in (
        (args.pilot, BUDGETS[0], (SA,)),
        (args.v2, BUDGETS[0], (H, R)),
        (args.one_million, BUDGETS[1], METHODS),
        (args.eight_million, BUDGETS[2], METHODS),
    ):
        sources.append(read_source(folder, budget, methods, cells, traces, initial, refs))
    check(set(cells) == set(product(BUDGETS, METHODS, NAMES, SEEDS)), "3予算・3方式の全対応組を確認できません。")
    stats, pairs, pair_stats, curves = prepare(cells, NAMES, SEEDS, BUDGETS, traces)
    samples = checkpoints(cells, traces)
    hits = first_target_hits(cells, traces)
    with dated_report(resolve_path(args.output), "long_sa_v2", first_export=False) as (stage, target):
        for name, rows in (
            ("trials", list(cells.values())),
            ("summary", stats),
            ("pairs", pairs),
            ("pair_summary", pair_stats),
            ("checkpoints", samples),
            ("target_hits", hits),
        ):
            write_csv(stage / (name + ".csv"), rows)
        write_json(
            stage / "analysis.json",
            dict(sources=sources, problems=refs, mean_curves=curves, visualizer_sha256=file_hash(Path(__file__))),
        )
        draw(stage, BUDGETS, stats, curves, NAMES)
        add_tail_plot(stage, curves)
        build_report(stage, stats, pair_stats, samples, hits, cells, refs, sources)
    print(f"比較結果を保存しました。{target/'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
