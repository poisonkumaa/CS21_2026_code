"""検証用JSSP問題で、GA＋SAと単独SAの予算別成績を比較する。"""

from __future__ import annotations

from collections import Counter
from itertools import combinations, product
from pathlib import Path
from statistics import mean
import sys
import shutil
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from common import file_hash, read_json, success_errors, write_json
from report_records import dated_report, latest_file

if __package__:
    from .plots import STYLE
    from .sa_cooling_comparison import MOVES, SEEDS, TIMES, load_archive as load_sa, summarize
    from .sa_only_comparison import DIFFICULTIES, table
else:
    from plots import STYLE
    from sa_cooling_comparison import MOVES, SEEDS, TIMES, load_archive as load_sa, summarize
    from sa_only_comparison import DIFFICULTIES, table
import matplotlib.pyplot as plt

OUT = ROOT / "visualizer/output/hybrid_budget_comparison"
BUDGETS = {"evaluations": (30000, 100001, 1000001), "time": TIMES}
METHODS = {"periodic": "GA＋定期SA", "h035": "GA＋SA（H ≤ 0.35）",
           "h0025": "GA＋SA（H ≤ 0.025）", "sa": "単独SA（全体冷却）"}
HYBRIDS = ("periodic", "h035", "h0025")
GROUPS = {"all": "全体", **{name: name for name in DIFFICULTIES}}
METRICS = ("ga_evaluations", "sa_evaluations", "sa_calls")


def key(method, budget):
    return f"{method}@{budget}"


def label(mode, budget):
    return f"{budget:,}回" if mode == "evaluations" else f"{budget:g}秒"


def load_mixed(directory, mode, methods, budgets):
    path = ROOT / "results" / directory
    manifest, summary = (read_json(path / name) for name in ("manifest.json", "summary.json"))
    planned = len(manifest["trial_plan"])
    if not (manifest["run_count"] == summary["successful_runs"] == summary["total_runs"] == planned
            and summary["failed_runs"] == 0 and sorted(manifest["experiment"]["seeds"]) == list(SEEDS)):
        raise ValueError(f"{directory} で全試行の正常終了を確認できません")
    if mode == "time" and manifest["workers"] != 1:
        raise ValueError(f"{directory} の時間測定は逐次実行で行ってください")
    inputs = {row["path"]: row["sha256"] for row in manifest["instances"]}
    configs = {row["path"]: row["sha256"] for row in manifest["configs"]}
    families = {row["config_sha256"]: row["method"] for row in summary["groups"]}
    snapshots, instances = {}, {}
    source = {"directory": directory, "manifest_sha256": file_hash(path / "manifest.json"),
              "binary_sha256": manifest["executable"]["sha256"], "workers": manifest.get("workers"),
              "reference_sha256": manifest["references_file"]["sha256"],
              "catalog_sha256": manifest["difficulty_catalog_file"]["sha256"], "configurations": snapshots}
    records = {key(m, b): {} for m in methods for b in budgets}
    for trial in manifest["trial_plan"]:
        config_hash = configs[trial["config"]]
        family = families[config_hash]
        if family in ("ga", "ga_stagnation_sa"):  # 初期の対照実験では同じ計画に含まれる。
            continue
        run_id = trial["run_id"]
        run = read_json(path / (run_id + ".json"))
        cfg, used = run["config"], run["budget"]
        if family == "ga_entropy_sa":
            method = {0.35: "h035", 0.025: "h0025"}.get(cfg["entropy_threshold"])
        else:
            method = {"ga_periodic_sa": "periodic", "sa": "sa"}.get(family)
        budget = cfg["max_evaluations"] if mode == "evaluations" else cfg["time_limit_seconds"]
        cell = key(method, budget)
        if cell not in records:
            raise ValueError(f"{directory}/{run_id} に比較計画と異なる設定があります")
        name = Path(trial["instance"].replace("\\", "/")).stem
        seed = trial["seed"]
        info, ref = manifest["difficulty_catalog"]["instances"][name], manifest["references"][name]
        meta = run["run_metadata"]
        expected = {"requested_method": family, "requested_seed": seed, "instance_name": name,
                    "instance_sha256": inputs[trial["instance"]], "binary_sha256": source["binary_sha256"],
                    "experiment_sha256": manifest["experiment_file"]["sha256"],
                    "config_path": trial["config"], "config_sha256": config_hash}
        errors = success_errors(run, expected_seed=seed, expected_method=family)
        if (errors or run["run_id"] != run_id or run["execution"]["returncode"] != 0
                or any(meta.get(k) != v for k, v in expected.items())
                or run["validation"]["independent_schedule_check"] is not True
                or run["validation"]["valid"] is not True or run["instance"]["name"] != name
                or cfg["method"] != family or cfg["stop_at_lower_bound"] is not False
                or not (ref["kind"] == "optimal" and ref["lower_bound"] == ref["value"] == ref["upper_bound"])
                or ref["value"] > run["result"]["makespan"] or info["sha256"] != expected["instance_sha256"]):
            raise ValueError(f"{directory}/{run_id} の入力・解・最適値を照合できません。" + "、".join(errors))
        fixed = (cfg["time_limit_seconds"] == 0 and used["evaluations"] == budget
                 and run["result"]["termination_reason"] == "evaluation_limit")
        timed = (cfg["max_evaluations"] == 0 and used["elapsed_seconds"] >= budget
                 and run["result"]["termination_reason"] == "time_limit")
        events = run["sa_events"]
        pure = method == "sa"
        if (not (fixed if mode == "evaluations" else timed)
                or used["evaluations"] != used["ga_evaluations"] + used["sa_evaluations"]
                or used["sa_calls"] != len(events)
                or used["sa_evaluations"] != int(pure) + sum(e["neighbor_evaluations"] for e in events)):
            raise ValueError(f"{directory}/{run_id} の予算と評価数の内訳が一致しません")
        if pure:
            if (run["diagnostics"].get("cooling_schedule") != "geometric_budget" or used["sa_calls"] != 1
                    or used["ga_evaluations"] != 0 or used["sa_initial_evaluations"] != 1
                    or cfg["sa_initial_temperature"] != 10 or cfg["sa_min_temperature"] != 0.01):
                raise ValueError(f"{directory}/{run_id} の単独SAが全体冷却の設定と異なります")
        else:
            required = {"population_size": 40, "elite_count": 2, "tournament_size": 3,
                        "crossover_rate": 0.9, "mutation_rate": 0.2, "sa_interval": 10, "sa_iterations": 200,
                        "sa_initial_temperature": 10, "sa_min_temperature": 0.01, "sa_cooling": 0.98,
                        "sa_target_count": 1, "stagnation_generations": 10}
            if any(cfg[k] != v for k, v in required.items()):
                raise ValueError(f"{directory}/{run_id} のGA＋SAの探索条件が異なります")
        snapshot = {"config_sha256": config_hash, "config": cfg}
        if snapshots.setdefault(cell, snapshot) != snapshot or (name, seed) in records[cell]:
            raise ValueError(f"{directory}/{cell} に設定の混在または試行の重複があります")
        instances[name] = {"difficulty": info["difficulty"], "optimum": ref["value"],
                           "instance_sha256": expected["instance_sha256"]}
        records[cell][name, seed] = {"makespan": run["result"]["makespan"],
                                     **{k: used[k] for k in ("evaluations", "elapsed_seconds", *METRICS)}}
    grid = set(product(instances, SEEDS))
    if (Counter(i["difficulty"] for i in instances.values()) != {d: 3 for d in DIFFICULTIES}
            or any(set(r) != grid for r in records.values())):
        raise ValueError(f"{directory} に難易度ごと3問・各20 seedの対応試行が揃っていません")
    return instances, records, source


def summarize_budgets(mode, instances, records):
    budgets = BUDGETS[mode]
    pairs = [(key(m, a), key(m, b)) for m in METHODS for a, b in combinations(budgets, 2)]
    pairs += [(key("sa", b), key(m, b)) for b in budgets for m in HYBRIDS]
    report = summarize(instances, records, pairs)
    for group, row in report["groups"].items():
        names = [n for n, info in instances.items() if group == "all" or info["difficulty"] == group]
        for cell, stats in row["statistics"].items():
            for metric in METRICS:
                stats["mean_" + metric] = mean(mean(records[cell][n, s][metric] for s in SEEDS) for n in names)
    return report


def collect():
    instances, sources = {}, []
    records = {mode: {} for mode in BUDGETS}

    def include(mode, data, runs, source):
        if (instances and instances != data) or records[mode].keys() & runs.keys():
            raise ValueError("実験間で対象問題・公開最適値が異なるか、条件が重複しています")
        instances.update(data)
        records[mode].update(runs)
        sources.append(source)

    for directory, method in (("sa_only_controls_holdout", "periodic"), ("sa_threshold_035_holdout", "h035"),
                              ("sa_threshold_0025_holdout", "h0025")):
        include("evaluations", *load_mixed(directory, "evaluations", (method,), (30000,)))
    include("evaluations", *load_mixed("hybrid_budget_evaluations", "evaluations", HYBRIDS,
                                       BUDGETS["evaluations"][1:]))
    for directory, conditions, budgets in (("sa_cooling_holdout", MOVES[:1], (30000,)),
                                          ("sa_cooling_long_holdout", MOVES[1:], BUDGETS["evaluations"][1:])):
        data, pure, source = load_sa(directory, conditions)
        converted = {}
        for condition, b in zip(conditions, budgets):
            converted[key("sa", b)] = {
                trial: {"makespan": r["makespan"], "elapsed_seconds": r["elapsed_seconds"],
                        "evaluations": r["evaluations"], "ga_evaluations": 0, "sa_evaluations": r["evaluations"],
                        "sa_calls": 1} for trial, r in pure[condition].items()}
        include("evaluations", data, converted, source)
    include("time", *load_mixed("hybrid_budget_time", "time", METHODS, TIMES))
    if len({(s["reference_sha256"], s["catalog_sha256"]) for s in sources}) != 1:
        raise ValueError("実験間の公開参照値・難易度カタログの版が一致しません")
    return {"sources": sources, "seeds": list(SEEDS), "budgets": BUDGETS,
            **{mode: summarize_budgets(mode, instances, runs) for mode, runs in records.items()}}


def chart(mode, groups, path):
    colors = ("#00759a", "#ad5422", "#19815f", "#64529b")
    marks = ("o", "s", "^", "D")
    budgets = BUDGETS[mode]
    with plt.rc_context(STYLE):
        fig = plt.figure(figsize=(11.5, 5.2), layout="constrained")
        grid = fig.add_gridspec(2, 3, width_ratios=(1.4, 1, 1))
        axes = [fig.add_subplot(grid[:, 0]), *(fig.add_subplot(grid[i // 2, 1 + i % 2]) for i in range(4))]
        for ax, (group, title) in zip(axes, GROUPS.items()):
            stats = groups[group]["statistics"]
            for (m, name), color, marker in zip(METHODS.items(), colors, marks):
                ax.plot(budgets, [stats[key(m, b)]["mean_gap_pct"] for b in budgets], label=name,
                        color=color, marker=marker, markersize=5, linestyle="--" if m == "sa" else "-")
            ax.set(xscale="log", title=title, ylim=(0, None))
            ax.set_xticks(budgets, [f"{b:,}" if mode == "evaluations" else f"{b:g}" for b in budgets])
            ax.minorticks_off()
            ax.tick_params(axis="x", labelsize=8)
            ax.grid(axis="y", alpha=0.23)
        axes[0].legend(loc="lower left", fontsize=8)
        fig.supylabel("公開最適値からの平均Gap（%）")
        fig.supxlabel("総評価回数（回・対数目盛）" if mode == "evaluations" else "制限時間（秒・対数目盛）")
        for ext in ("svg", "png"):
            fig.savefig(path / f"{mode}.{ext}", dpi=160)
        plt.close(fig)


def section(mode, report):
    budgets, groups = BUDGETS[mode], report["groups"]
    title = "総評価回数を増やしたとき" if mode == "evaluations" else "制限時間を延ばしたとき"
    gap_rows, extension_rows, sa_rows, allocation = [], [], [], []
    for group, title_group in GROUPS.items():
        stats, comparisons = groups[group]["statistics"], groups[group]["comparisons"]
        for b in budgets:
            gap_rows.append([title_group, label(mode, b), *[f"{stats[key(m, b)]['mean_gap_pct']:.3f}" for m in METHODS]])
        if group != "all":
            continue
        for m, method in METHODS.items():
            for a, b in combinations(budgets, 2):
                pair = comparisons[f"{key(m, b)}-{key(m, a)}"]
                improved = sum(p["statistics"][key(m, b)]["mean_gap_pct"] < p["statistics"][key(m, a)]["mean_gap_pct"]
                               for p in report["instances"].values())
                extension_rows.append([method, f"{label(mode, a)} → {label(mode, b)}",
                                       f"{pair['gap_difference_pp']:+.3f}", f"{improved} / 12", *pair["wins_ties_losses"]])
            for b in budgets:
                s = stats[key(m, b)]
                allocation.append([method, label(mode, b), f"{s['mean_ga_evaluations']:,.1f}",
                                   f"{s['mean_sa_evaluations']:,.1f}", f"{s['mean_sa_calls']:,.2f}",
                                   f"{s['mean_elapsed_seconds']:.4f}"])
                if m != "sa":
                    pair = comparisons[f"{key(m, b)}-{key('sa', b)}"]
                    sa_rows.append([method, label(mode, b), f"{pair['gap_difference_pp']:+.3f}", *pair["wins_ties_losses"]])
    overall = groups["all"]["statistics"]
    short, long = budgets[0], budgets[-1]
    change = {m: overall[key(m, long)]["mean_gap_pct"] - overall[key(m, short)]["mean_gap_pct"] for m in HYBRIDS}
    top_score = min(overall[key(m, long)]["mean_gap_pct"] for m in METHODS)
    leaders = [m for m in METHODS if overall[key(m, long)]["mean_gap_pct"] == top_score]
    finding = (f"{label(mode, short)}から{label(mode, long)}に延ばすと、GA＋SAの3手法中"
               f"{sum(d < 0 for d in change.values())}手法で平均Gapが下がりました。"
               f"{label(mode, long)}での最小の平均Gapは{'・'.join(METHODS[m] for m in leaders)}の{top_score:.3f}%です。")
    return (f'<section><h2>{title}</h2><p>{finding}</p><figure><img src="{mode}.svg" alt="予算に対する全体・難易度別の平均Gap">'
            f'<figcaption><a href="{mode}.png" download>PNG</a> ・ <a href="{mode}.svg" download>SVG</a>'
            '　図の縦軸は各パネルで異なります。</figcaption></figure><h3>平均Gap（%）</h3>'
            + table(["難易度", "予算", *METHODS.values()], gap_rows)
            + '<h3>同じ手法で予算を増やしたときの改善</h3><p>差は長い予算の平均Gapから短い予算の平均Gapを引いた値です。'
            '勝ちは、長い予算で最終makespanが小さくなった問題・seedの組数です。</p>'
            + table(["手法", "予算", "差（ポイント）", "平均Gapが改善した問題数", "勝", "同点", "負"], extension_rows)
            + '<h3>同じ予算での単独SAとの比較</h3><p>差はGA＋SAの平均Gapから単独SAの平均Gapを引いた値です。'
            '勝ちはGA＋SAの最終makespanが小さい組数です。</p>'
            + table(["手法", "予算", "差（ポイント）", "勝", "同点", "負"], sa_rows)
            + '<details><summary>1試行あたりの評価配分とSA発動回数</summary>'
            + table(["手法", "予算", "GA評価回数", "SA評価回数", "SA発動回数", "実測秒"], allocation)
            + '</details></section>')


def render_html(report, include_plateau=False):
    problems = report["evaluations"]["instances"]
    cohorts = [[difficulty, *[f"{name}（{row['optimum']:,}）" for name, row in problems.items()
                             if row["difficulty"] == difficulty]] for difficulty in DIFFICULTIES]
    css = """*{box-sizing:border-box}body{margin:auto;max-width:1160px;padding:22px clamp(12px,4vw,42px);
    color:#182d3a;font:16px/1.65 system-ui, sans-serif}h1,h2,h3{line-height:1.35}h2{margin-top:2em;
    border-bottom:2px solid #a8c3cb;padding-bottom:.35em}h3{margin-top:1.4em}figure{margin:1em 0}
    img{display:block;width:100%;height:auto}.scroll{overflow-x:auto}table{border-collapse:collapse;
    width:100%;font-variant-numeric:tabular-nums;font-size:.91em}th,td{white-space:nowrap;
    text-align:right;border-bottom:1px solid #d4dfe5;padding:.35em .6em}th{background:#e9f2f4}
    tr>:first-child{text-align:left}tr:hover{background:#f7fafb}a{color:#00637e}details{margin:1.4em 0}
    summary{cursor:pointer;font-weight:600}figcaption{font-size:.88em;color:#425b66}"""
    return (f'<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>GA＋SAの探索予算と成績</title><style>{css}</style><main><h1>GA＋SAの探索予算と成績</h1>'
            '<p>検証用12問題（toy、easy、medium、hard各3問）を各20 seedで測定しました。'
            'Gapは「(最終makespan − 公開最適値) ÷ 公開最適値 × 100」で、小さいほど良い成績です。'
            '問題ごとに20 seedのGapを平均し、各問題を等しい重みで集計しました。</p>'
            '<p>定期SAは10世代ごとに発動します。エントロピー方式は、最良値の更新が10世代以上なく、'
            '前回の発動から10世代以上経過し、集団のエントロピーHが閾値以下のときに発動します。'
            'どちらも1回の発動につき最大200回の近傍探索を行います。単独SAは試行全体で温度を下げます。</p>'
            '<p>総評価回数には初期解の評価も含めます。時間制限の実験では4手法を混ぜて逐次実行しました。</p>'
            + '<details><summary>ベンチマーク問題と公開最適値</summary>'
            + table(["難易度", "問題（最適値）", "問題（最適値）", "問題（最適値）"], cohorts) + '</details>'
            + ('<p><a href="plateau/index.html">同じ試行を800万評価以降まで追った最良スコアと停滞を見る</a></p>'
               if include_plateau else "")
            + "".join(section(mode, report[mode]) for mode in BUDGETS)
            + '<p><a href="comparison.json" download>問題・seed別の成績、難易度別の対戦結果、入力記録（JSON）</a></p>'
            '</main></html>')


def main(argv=None):
    parser = JapaneseArgumentParser(description="GA＋SAと単独SAの探索予算別の成績を比較します。")
    parser.add_argument("--open", action="store_true", help="生成後にブラウザで開きます")
    args = parser.parse_args(argv)
    try:
        report = collect()
        with dated_report(OUT, "hybrid-budget") as (staging, published):
            for mode in BUDGETS:
                chart(mode, report[mode]["groups"], staging)
            write_json(staging / "comparison.json", report)
            # 関連ページも図・データとともに同梱し、日時の異なる版への参照を避ける。
            plateau = latest_file(OUT.parent / "plateau_comparison", "plateau", "index.html").parent
            assets = ["index.html", "extension.json", "archive.json",
                      *(f"{name}.{ext}" for name in ("extension", "archive", "difficulty") for ext in ("png", "svg"))]
            include_plateau = all((plateau / name).is_file() for name in assets)
            if include_plateau:
                related = staging / "plateau"
                related.mkdir()
                for name in assets:
                    shutil.copyfile(plateau / name, related / name)
            (staging / "index.html").write_text(render_html(report, include_plateau), encoding="utf-8")
        print(f"探索予算別の比較を保存しました。{published / 'index.html'}")
        if args.open:
            webbrowser.open((published / "index.html").as_uri())
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"探索予算の比較に失敗しました。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
