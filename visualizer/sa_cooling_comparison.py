"""単独SAの全体冷却・再加熱と、検証用問題での時間予算を比較する。"""

from __future__ import annotations

from collections import Counter
from itertools import combinations, product
from math import isclose
from pathlib import Path
from statistics import mean
import sys
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from common import file_hash, read_json, success_errors, write_json
from report_records import dated_report
if __package__:
    from .plots import STYLE
    from .sa_only_comparison import DIFFICULTIES, LABELS, table, win_tie_loss
else:
    from plots import STYLE
    from sa_only_comparison import DIFFICULTIES, LABELS, table, win_tie_loss
import matplotlib.pyplot as plt

OUT = ROOT / "visualizer/output/sa_cooling_comparison"
SEEDS = range(20)
TIMES = (0.25, 0.5, 1.0)
TIMED = tuple(f"{seconds:g}s" for seconds in TIMES)
FIXED = ("reheat", "continuous")
MOVES = ("continuous", "100000moves", "1000000moves")
EVALUATIONS = {"reheat": 30000, "continuous": 30000, "100000moves": 100001, "1000000moves": 1000001}
MILESTONES = (10000, 30000, 100000, 250000, 500000, 750000, 900000, 950000, 990000, 1000000)
LABEL = {"reheat": "200回ごとに再加熱", "continuous": "全体で冷却",
         **{key: f"{seconds:g}秒" for key, seconds in zip(TIMED, TIMES)}}
MOVE_LABEL = {key: f"{EVALUATIONS[key] - 1:,}回" for key in MOVES}
GROUPS = (*DIFFICULTIES, "all")


def load_archive(directory, conditions):
    path = ROOT / "results" / directory
    manifest, summary = [read_json(path / name) for name in ("manifest.json", "summary.json")]
    expected_count = 12 * len(SEEDS) * len(conditions)
    if (manifest["run_count"] != expected_count or len(manifest["trial_plan"]) != expected_count
            or summary["successful_runs"] != expected_count or summary["total_runs"] != expected_count
            or summary["failed_runs"] != 0 or sorted(manifest["experiment"]["seeds"]) != list(SEEDS)):
        raise ValueError(f"{directory} で計画した全試行の成功を確認できません")
    inputs = {r["path"]: r["sha256"] for r in manifest["instances"]}
    configs = {r["path"]: r["sha256"] for r in manifest["configs"]}
    catalog = manifest["difficulty_catalog"]["instances"]
    instances, snapshots, results = {}, {}, {key: {} for key in conditions}
    binary = manifest["executable"]["sha256"]
    for trial in manifest["trial_plan"]:
        record = read_json(path / (trial["run_id"] + ".json"))
        name = Path(trial["instance"].replace("\\", "/")).stem
        seed = trial["seed"]
        cfg, budget, metadata = record["config"], record["budget"], record["run_metadata"]
        errors = success_errors(record, expected_seed=seed, expected_method="sa")
        datum = catalog[name]
        ref = manifest["references"][name]
        hashes = {"binary_sha256": binary, "experiment_sha256": manifest["experiment_file"]["sha256"],
                  "instance_sha256": inputs[trial["instance"]], "config_sha256": configs[trial["config"]]}
        if (errors or record["run_id"] != trial["run_id"] or record["instance"]["name"] != name
                or cfg["method"] != "sa" or metadata["requested_method"] != "sa"
                or metadata["instance_name"] != name or metadata["requested_seed"] != seed
                or metadata["config_path"] != trial["config"]
                or any(metadata[k] != value for k, value in hashes.items())
                or record["execution"]["returncode"] != 0
                or record["validation"].get("independent_schedule_check") is not True
                or datum["sha256"] != hashes["instance_sha256"] or ref["kind"] != "optimal"
                or ref["lower_bound"] != ref["value"] or ref["upper_bound"] != ref["value"]):
            raise ValueError(f"{directory}/{trial['run_id']} の問題・参照値・設定・解の記録が不一致です。" + "、".join(errors))

        schedule = record["diagnostics"].get("cooling_schedule")
        limit, count, elapsed = cfg["time_limit_seconds"], budget["evaluations"], budget["elapsed_seconds"]
        if limit:
            condition = f"{limit:g}s"
        elif cfg["max_evaluations"] == 30000:
            condition = "reheat" if conditions == ("reheat",) else "continuous"
        else:
            condition = f"{cfg['max_evaluations'] - 1}moves"
        if (condition not in results or cfg["sa_initial_temperature"] != 10 or cfg["sa_min_temperature"] != 0.01
                or cfg["stop_at_lower_bound"] is not False):
            raise ValueError(f"{directory}/{trial['run_id']} の温度または時間制限が実験計画と異なります")
        reason = record["result"]["termination_reason"]
        fixed = cfg["max_evaluations"] == count == EVALUATIONS.get(condition) and limit == 0 and reason == "evaluation_limit"
        timed = cfg["max_evaluations"] == 0 and limit in TIMES and elapsed >= limit and reason == "time_limit"
        events = record["sa_events"]
        if condition == "reheat":
            valid_schedule = (schedule is None and budget["sa_calls"] == len(events) == 150
                              and cfg["sa_iterations"] == 200 and cfg["sa_cooling"] == 0.98)
        else:
            valid_schedule = (schedule == "geometric_budget" and budget["sa_calls"] == len(events) == 1
                              and record["result"]["generations"] == count - 1)
            if valid_schedule:
                first, last = events[0]["initial_temperature"], events[0]["final_temperature"]
                temps = [h["sa_temperature"] for h in record["history"] if h["generation"] > 0]
                valid_schedule = (0.01 - 1e-12 <= last <= first <= 10 + 1e-12 and temps
                                  and all(a >= b for a, b in zip(temps, temps[1:]))
                                  and isclose(temps[-1], last)
                                  and (timed or (isclose(first, 10) and isclose(last, 0.01))))
        if (not valid_schedule or not (timed if condition in TIMED else fixed)
                or budget["ga_evaluations"] != 0 or budget["sa_initial_evaluations"] != 1
                or budget["sa_evaluations"] != count or sum(e["neighbor_evaluations"] for e in events) != count - 1):
            raise ValueError(f"{directory}/{trial['run_id']} の冷却方式・探索終了条件・評価数が一致しません")
        snapshot = {"config_sha256": hashes["config_sha256"], "config": cfg}
        if snapshots.setdefault(condition, snapshot) != snapshot or (name, seed) in results[condition]:
            raise ValueError(f"{directory} に同じ予算で複数の設定、または重複した問題・seedがあります")
        instances[name] = {"difficulty": datum["difficulty"], "optimum": ref["value"],
                           "instance_sha256": hashes["instance_sha256"]}
        results[condition][name, seed] = {"makespan": record["result"]["makespan"], "evaluations": count,
                                           "elapsed_seconds": elapsed}
        if condition == "1000000moves":
            best = {h["generation"]: h["best_makespan"] for h in record["history"] if h["generation"] in MILESTONES}
            if (set(best) != set(MILESTONES) or best[MILESTONES[-1]] != record["result"]["makespan"]
                    or any(best[a] < best[b] for a, b in zip(MILESTONES, MILESTONES[1:]))):
                raise ValueError(f"{directory}/{trial['run_id']} の100万回探索の最良値履歴が不完全です")
            results[condition][name, seed]["checkpoint_makespans"] = best

    expected = set(product(instances, SEEDS))
    if (Counter(d["difficulty"] for d in instances.values()) != {key: 3 for key in DIFFICULTIES}
            or any(set(scores) != expected for scores in results.values())):
        raise ValueError(f"{directory} に難易度ごと3問・各20 seedの対応試行が揃っていません")
    source = {"directory": directory, "manifest_sha256": file_hash(path / "manifest.json"),
              "binary_sha256": binary, "configurations": snapshots,
              "reference_sha256": manifest["references_file"]["sha256"],
              "catalog_sha256": manifest["difficulty_catalog_file"]["sha256"]}
    return instances, results, source


def summarize(instances, results, pairs):
    problem_rows = {}
    for name, info in sorted(instances.items()):
        runs = {k: [v[name, seed] for seed in SEEDS] for k, v in results.items()}
        stats = {}
        for key, values in runs.items():
            stats[key] = {"mean_gap_pct": 100 * (mean(r["makespan"] for r in values) - info["optimum"]) / info["optimum"],
                          "mean_evaluations": mean(r["evaluations"] for r in values),
                          "mean_elapsed_seconds": mean(r["elapsed_seconds"] for r in values)}
        wins = {f"{new}-{old}": win_tie_loss([r["makespan"] for r in runs[new]], [r["makespan"] for r in runs[old]])
                for old, new in pairs}
        problem_rows[name] = {**info, "statistics": stats, "wins_ties_losses": wins, "runs_by_seed_0_to_19": runs}
    groups = {}
    for group in GROUPS:
        selected = [v for v in problem_rows.values() if group == "all" or v["difficulty"] == group]
        stats = {key: {field: mean(v["statistics"][key][field] for v in selected)
                       for field in ("mean_gap_pct", "mean_evaluations", "mean_elapsed_seconds")} for key in results}
        comparisons = {}
        for old, new in pairs:
            key = f"{new}-{old}"
            comparisons[key] = {
                "gap_difference_pp": stats[new]["mean_gap_pct"] - stats[old]["mean_gap_pct"],
                "wins_ties_losses": [sum(v["wins_ties_losses"][key][i] for v in selected) for i in range(3)],
            }
        groups[group] = {"pairs": len(selected) * len(SEEDS), "statistics": stats, "comparisons": comparisons}
    return {"groups": groups, "instances": problem_rows}


def collect():
    fixed, sources = {}, []
    old_binary, new_binary = set(), set()
    cohort_inputs = {}
    for cohort in LABELS:
        before, old, source_old = load_archive(f"sa_only_{cohort}", ("reheat",))
        after, new, source_new = load_archive(f"sa_cooling_{cohort}", ("continuous",))
        if before != after:
            raise ValueError(f"{LABELS[cohort]}で新旧の問題・難易度・公開最適値が異なります")
        fixed[cohort] = summarize(before, old | new, [FIXED])
        if cohort == "holdout":
            holdout_30k = new
        cohort_inputs[cohort] = before
        old_binary.add(source_old["binary_sha256"])
        new_binary.add(source_new["binary_sha256"])
        sources.extend((source_old, source_new))
    time_inputs, runs, source = load_archive("sa_cooling_time_holdout", TIMED)
    new_binary.add(source["binary_sha256"])
    sources.append(source)
    long_inputs, long_runs, source = load_archive("sa_cooling_long_holdout", MOVES[1:])
    sources.append(source)
    new_binary.add(source["binary_sha256"])
    if (time_inputs != cohort_inputs["holdout"] or long_inputs != time_inputs or set(time_inputs) & set(cohort_inputs["original"])
            or len(old_binary) != 1 or len(new_binary) != 1
            or len({(s["reference_sha256"], s["catalog_sha256"]) for s in sources}) != 1):
        raise ValueError("実験間の問題・公開参照値・冷却方式ごとの実行ファイルを照合できません")
    curves = {}
    for group in GROUPS:
        names = [n for n, info in long_inputs.items() if group == "all" or info["difficulty"] == group]
        gaps = {}
        for moves in MILESTONES:
            gaps[moves] = mean(100 * (mean(long_runs[MOVES[-1]][n, seed]["checkpoint_makespans"][moves]
                                          for seed in SEEDS) / long_inputs[n]["optimum"] - 1) for n in names)
        improved = sum(r["checkpoint_makespans"][900000] > r["makespan"]
                       for (n, seed), r in long_runs[MOVES[-1]].items() if n in names)
        curves[group] = {"mean_gap_pct": gaps, "improved_after_900000": improved, "pairs": len(names) * len(SEEDS)}
    return {"sources": sources, "fixed": fixed, "time": summarize(time_inputs, runs, list(combinations(TIMED, 2))),
            "moves": summarize(long_inputs, holdout_30k | long_runs, list(combinations(MOVES, 2))), "million_history": curves}


def charts(report, out):
    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True, layout="constrained")
        for axis, (cohort, results) in zip(axes, report["fixed"].items()):
            for key, offset, color in zip(FIXED, [-.19, .19], ["#778da0", "#126759"]):
                heights = [results["groups"][group]["statistics"][key]["mean_gap_pct"] for group in GROUPS]
                axis.bar([x + offset for x in range(len(GROUPS))], heights, width=.36, label=LABEL[key], color=color)
            axis.set_xticks(range(len(GROUPS)), [*DIFFICULTIES, "全体"])
            axis.set_title(LABELS[cohort])
            axis.grid(axis="y", alpha=.2)
            axis.legend()
        axes[0].set_ylabel("平均Gap（%）")
        fig.suptitle("30,000評価での単独SAの比較")
        for extension in ("png", "svg"):
            fig.savefig(out / f"fixed_budget.{extension}", dpi=160)
        plt.close(fig)

        fig, axes = plt.subplots(1, 2, figsize=(11, 5), layout="constrained")
        for group, color in zip(GROUPS, ["#496da0", "#6d8529", "#a66329", "#915774", "#202d36"]):
            row = report["time"]["groups"][group]
            for ax, field in zip(axes, ("mean_gap_pct", "mean_evaluations")):
                values = [row["statistics"][key][field] for key in TIMED]
                ax.plot(TIMES, values, marker="o", color=color, linewidth=2.8 if group == "all" else 1.6,
                        label="全体" if group == "all" else group)
        for ax, ylabel in zip(axes, ["平均Gap（%）", "平均評価回数"]):
            ax.set_xticks(TIMES, [f"{x:g}" for x in TIMES])
            ax.set_xlabel("探索時間の上限（秒）")
            ax.set_ylabel(ylabel)
            ax.set_ylim(bottom=0)
            ax.grid(alpha=.2)
        axes[1].legend()
        fig.suptitle("検証用12問題で探索時間を延長した結果")
        for extension in ("png", "svg"):
            fig.savefig(out / f"time_budget.{extension}", dpi=160)
        plt.close(fig)

        fig, (ax, hist) = plt.subplots(1, 2, figsize=(11.5, 4.8), layout="constrained")
        ticks = [EVALUATIONS[k] - 1 for k in MOVES]
        for group, color in zip(GROUPS, ["#496da0", "#6d8529", "#a66329", "#915774", "#202d36"]):
            label = "全体" if group == "all" else group
            stats = report["moves"]["groups"][group]["statistics"]
            ax.plot(ticks, [stats[k]["mean_gap_pct"] for k in MOVES], color=color, marker="o", label=label)
            gaps = report["million_history"][group]["mean_gap_pct"]
            hist.plot([i / 10000 for i in MILESTONES], [gaps[i] for i in MILESTONES],
                      color=color, marker=".", label=label)
        ax.set_title("異なる予算での最終解")
        ax.set_xscale("log")
        ax.set_xticks(ticks, ["29,999", "100,000", "1,000,000"])
        ax.set_xlabel("近傍評価回数（対数軸）")
        hist.set_title("同じ100万回の探索における最良解")
        hist.set_xlabel("その時点までの近傍評価回数（万回）")
        hist.axvline(90, color="#666", lw=.8, linestyle="--")
        hist.legend(fontsize=9)
        for axis in (ax, hist):
            axis.set_ylabel("平均Gap（%）")
            axis.set_ylim(bottom=0)
            axis.grid(alpha=.2)
        fig.suptitle("検証用12問題で近傍評価の上限を延長した結果")
        for extension in ("png", "svg"):
            fig.savefig(out / f"move_budget.{extension}", dpi=160)
        plt.close(fig)


def render_html(report):
    def figure(key, title):
        return (f'<figure><img src="{key}.png" alt="{title}"><figcaption>'
                f'<a href="{key}.png" download>PNG</a> ・ <a href="{key}.svg" download>SVG</a></figcaption></figure>')

    def budget_tables(data, keys, labels, budget_label):
        rows, pairs, problems = [], [], []
        for group, row in data["groups"].items():
            label = "全体" if group == "all" else group
            for key, stats in row["statistics"].items():
                rows.append([label, labels[key], f"{stats['mean_gap_pct']:.3f}", f"{stats['mean_evaluations']:,.1f}",
                             f"{stats['mean_elapsed_seconds']:.6f}"])
            for short, long in combinations(keys, 2):
                cmp = row["comparisons"][f"{long}-{short}"]
                pairs.append([label, f"{labels[short]} → {labels[long]}", row["pairs"],
                              f"{cmp['gap_difference_pp']:+.3f}", "／".join(map(str, cmp["wins_ties_losses"]))])
        for name, problem in data["instances"].items():
            problems.append([name, problem["difficulty"], problem["optimum"],
                             *[f"{problem['statistics'][k]['mean_gap_pct']:.3f}" for k in keys]])
        return (table(["難易度", budget_label, "平均Gap（%）", "平均評価回数", "平均実測秒"], rows)
                + "<h3>同じ問題・seedで予算を延長したときの差</h3>"
                + table(["難易度", "予算", "対応組", "長 − 短のGap差（ポイント）", "長い予算の勝／同点／負"], pairs)
                + "<details><summary>問題別の平均Gap（%）</summary>"
                + table(["問題", "難易度", "公開最適値", *[labels[k] for k in keys]], problems) + "</details>")

    fixed_sections = []
    for cohort, data in report["fixed"].items():
        rows = []
        for group, row in data["groups"].items():
            stats, diff = row["statistics"], row["comparisons"]["continuous-reheat"]
            rows.append(["全体" if group == "all" else group, row["pairs"],
                         *[f"{stats[k]['mean_gap_pct']:.3f}" for k in FIXED],
                         f"{diff['gap_difference_pp']:+.3f}", "／".join(map(str, diff["wins_ties_losses"]))])
        fixed_sections.append(f'<h3>{LABELS[cohort]}</h3>' + table(
            ["難易度", "対応組", "再加熱 Gap（%）", "全体冷却 Gap（%）", "全体冷却 − 再加熱（ポイント）", "全体冷却の勝／同点／負"], rows))
    late_rows = []
    for group, curve in report["million_history"].items():
        gaps = curve["mean_gap_pct"]
        late_rows.append(["全体" if group == "all" else group, f"{gaps[900000]:.4f}", f"{gaps[1000000]:.4f}",
                          f"{gaps[1000000] - gaps[900000]:+.4f}", f"{curve['improved_after_900000']} / {curve['pairs']}"])
    fixed_all = report["fixed"]["holdout"]["groups"]["all"]["statistics"]
    move_all = report["moves"]["groups"]["all"]["statistics"]
    time_all = report["time"]["groups"]["all"]["statistics"]
    final_window = report["million_history"]["all"]
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>単独SAの冷却方式と探索時間</title><style>
body{{background:#f4f6f8;color:#183243;font:16px/1.6 system-ui,sans-serif;margin:0}}
main{{max-width:1100px;margin:auto;padding:clamp(12px,3vw,36px)}}section{{padding:clamp(14px,3vw,28px);margin:20px 0;background:white;border-radius:10px}}
figure{{margin:14px 0}}img{{display:block;width:100%;height:auto}}a{{color:#0a567c}}.scroll{{overflow:auto}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}th,td{{text-align:right;white-space:nowrap;padding:7px 10px;border-bottom:1px solid #dce4e8}}
th:first-child,td:first-child{{text-align:left}}th{{background:#f0f5f5}}summary{{cursor:pointer}}
</style></head><body><main><h1>単独SAの冷却方式と探索時間</h1>
<section><h2>検証用12問題の結果</h2>
<p>30,000評価での平均Gapは再加熱で <b>{fixed_all['reheat']['mean_gap_pct']:.3f}%</b>、全体冷却で
<b>{fixed_all['continuous']['mean_gap_pct']:.3f}%</b> でした。全体冷却で近傍評価を10万回から100万回に増やすと、
平均Gapは <b>{move_all[MOVES[1]]['mean_gap_pct']:.3f}% → {move_all[MOVES[2]]['mean_gap_pct']:.3f}%</b>。
100万回試行の最後の10万回で <b>{final_window['improved_after_900000']}／{final_window['pairs']}試行</b> の最良解が更新されました。</p>
<p>探索時間の上限を0.25秒から1秒に延ばした場合の平均Gapは
<b>{time_all[TIMED[0]]['mean_gap_pct']:.3f}% → {time_all[TIMED[-1]]['mean_gap_pct']:.3f}%</b> でした。</p></section>
<p>新方式は1つの現在解を引き継ぎ、評価数または経過時間の進捗に応じて温度を10から0.01まで幾何的に下げます。
Gapは最終makespanが公開最適値を上回った割合で、小さいほど良い値です。各問題で20 seedを平均し、問題に等しい重みを与えました。</p>
<section><h2>30,000評価での新旧比較</h2><p>両方式ともランダムな初期解に1評価、交換・挿入近傍に29,999評価を使いました。
旧方式は各200回で保存最良解から再加熱します。新方式は最後の近傍まで1回の冷却を続けます。</p>
{figure("fixed_budget", "元の12問題・検証用12問題での固定評価予算の平均Gap")}{''.join(fixed_sections)}</section>
<section><h2>検証用12問題で近傍評価回数を延長</h2><p>29,999回、10万回、100万回は別々に冷却を完了する試行です。
各条件で初期解の評価に別途1回を使い、総評価数は順に30,000、100,001、1,000,001です。
この固定回数実験は複数の試行を並行して測定しました。平均実測秒には同時実行時の負荷も含まれます。</p>
{figure("move_budget", "近傍評価予算別の最終Gapと同じ100万回探索内の経過")}
{budget_tables(report["moves"], MOVES, MOVE_LABEL, "近傍評価の上限")}
<h3>100万回試行内の最後の10万回</h3><p>同じ試行の90万回時点と終了時点の保存最良値を比べています。</p>
{table(["難易度", "90万回時点のGap（%）", "100万回時点のGap（%）", "差（ポイント）", "改善した試行／全試行"], late_rows)}</section>
<section><h2>検証用12問題での時間延長</h2><p>全体冷却で0.25、0.5、1秒の試行を混ぜ、1試行ずつ順番に実行しました。各設定で冷却曲線も変化します。
実測秒はソルバー内部の探索時間で、評価回数には初期解を含みます。</p>{figure("time_budget", "制限時間に対する平均Gapと評価回数")}
{budget_tables(report["time"], TIMED, LABEL, "制限時間")}</section>
<a href="comparison.json" download>全問題・seed別の測定値と入力記録（JSON）</a></main></body></html>"""


def main(argv=None):
    parser = JapaneseArgumentParser(description="単独SAの冷却方式と探索時間を比較します。")
    parser.add_argument("--open", action="store_true", help="生成後にブラウザで開きます")
    args = parser.parse_args(argv)
    try:
        report = collect()
        with dated_report(OUT, "sa-cooling") as (staging, published):
            charts(report, staging)
            write_json(staging / "comparison.json", report)
            (staging / "index.html").write_text(render_html(report), encoding="utf-8")
        print(f"単独SAの冷却方式と探索時間の比較を保存しました。{published / 'index.html'}")
        if args.open:
            webbrowser.open((published / "index.html").as_uri())
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"冷却方式の比較に失敗しました。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
