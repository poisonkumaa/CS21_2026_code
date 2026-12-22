"""12月17日の最良更新ログから、集団サイズごとの到達速度を比較する。"""
from __future__ import annotations

import base64
import csv
from itertools import product
from pathlib import Path
import sys
import webbrowser

import numpy as np
from matplotlib.ticker import FuncFormatter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from dec17_figures import DIR, INK, dated_report, plt, read
from cli_ja import JapaneseArgumentParser

OUTPUT = HERE / "output" / "population_convergence"
LIMIT = 100001
PROBLEMS = ("la23", "dmu08", "ta20js", "ta22js")
SEEDS = range(2026121700, 2026121705)
SIZES = (20, 40, 80, 160, 320)
GROUPS = {
    "H": "GA＋周期SA・全対H選抜",
    "R": "GA＋周期SA・同帯ランダム選抜",
    "GA-H": "GAのみ・全対H選抜",
    "GA-R": "GAのみ・同帯ランダム選抜",
}
PALETTE = {20: "#8b5c38", 40: "#9566ad", 80: "#008271", 160: "#1459ab", 320: "#db5525"}
TARGETS = (10, 8, 6, 5)


def sizes_for(group):
    return SIZES[:-1] if group.startswith("GA-") else SIZES


def load_trials():
    variants = {
        group + (str(size) if size != 40 else ""): (group, size)
        for group in GROUPS for size in sizes_for(group)
    }
    source = read(DIR / "analysis_screen/analysis.json")
    summary = {r["name"]: r for r in source["rows"] if r["problem"] == "ALL"}
    trials = {key: {} for key in variants.values()}
    binary = None
    for batch in ("first", "extend"):
        folder = DIR / batch
        plan = read(folder / "manifest.json")
        if binary is not None and binary != plan["executable"]:
            raise ValueError("試行間で実行ファイルが異なります。")
        binary = plan["executable"]
        for task in plan["tasks"]:
            name = task["name"]
            if name not in variants:
                continue
            sample = trials[variants[name]]
            problem = task["problem"]
            key = (problem, task["seed"])
            config = plan["configs"][name]
            if config != source["configs"][name] or config["budget"] != LIMIT or config["cp"]:
                raise ValueError(f"{name} の実験条件を確認してください。")
            run = read(folder / (task["id"] + ".json"))
            if key in sample or not run["ok"] or any(run[k] != v for k, v in task.items()):
                raise ValueError(f"{name} の試行が重複しているか、実行計画と一致しません。")
            info = plan["inputs"][problem]
            optimum = info["lower_bound"]
            updates = np.array([r[:2] for r in run["updates"]], dtype=np.int64)
            x, scores = updates.T
            if (info["upper_bound"] != optimum or run["evaluations"] != LIMIT
                    or x[0] != 1 or x[-1] > LIMIT or scores[-1] != run["score"]
                    or np.any(np.diff(x) <= 0) or np.any(np.diff(scores) >= 0)):
                raise ValueError(f"{name} の最良更新履歴が不正です。")
            sample[key] = (x, 100 * (scores - optimum) / optimum)

    results = {}
    for name, group_size in variants.items():
        sample = trials[group_size]
        if set(sample) != set(product(PROBLEMS, SEEDS)):
            raise ValueError(f"{name} の4問×5 seedが揃っていません。")
        # 各試行の更新点の和集合で階段関数を正確に復元する。
        ticks = np.unique(np.concatenate([x for x, _ in sample.values()] + [[LIMIT]]))
        curves = np.array([
            gaps[np.searchsorted(x, ticks, side="right") - 1]
            for _, (x, gaps) in sorted(sample.items())
        ]).reshape(len(PROBLEMS), len(SEEDS), -1)
        average = curves.mean(axis=1).mean(axis=0)
        if not np.isclose(average[-1], summary[name]["gap"], atol=1e-10, rtol=0):
            raise ValueError(f"{name} の終点が既存の集計と一致しません。")
        results[group_size] = ticks, average, curves
    return results


def at(series, evaluation):
    ticks, average, _ = series
    return average[np.searchsorted(ticks, evaluation, side="right") - 1]


def first_hit(series, target):
    ticks, average, _ = series
    hit = np.flatnonzero(average <= target)
    return int(ticks[hit[0]]) if hit.size else None


def interval(results):
    differences = results["H", 320][2][:, :, -1] - results["H", 160][2][:, :, -1]
    rng = np.random.default_rng(1217)
    bootstrap = np.mean([rng.choice(row, (20000, len(row))).mean(axis=1)
                         for row in differences], axis=0)
    return np.quantile(bootstrap, [.025, .975])


def draw(ax, results, group, sizes, left, right, xticks, bounds, width=2):
    for size in sizes:
        series = results[group, size]
        x, y, _ = series
        section = (x > left) & (x <= right)
        ax.step(np.r_[left, x[section], right] / 10000,
                np.r_[at(series, left), y[section], at(series, right)],
                where="post", color=PALETTE[size], lw=width, label=f"N = {size}")
    ax.set_xlim(left / 10000, right / 10000)
    ax.set_xticks(xticks)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}"))
    ax.set_ylim(*bounds)
    ax.tick_params(axis="both", length=0, pad=6, labelsize=10)
    ax.grid(True, color="#dce5eb", lw=.8)
    ax.set_axisbelow(True)


def main_plot(results, folder):
    fig = plt.figure(figsize=(14.5, 8))
    grid = fig.add_gridspec(2, 2, width_ratios=[2.05, 1], left=.075, right=.968,
                            top=.774, bottom=.164, hspace=.51, wspace=.26)
    main = fig.add_subplot(grid[:, 0])
    early = fig.add_subplot(grid[0, 1])
    late = fig.add_subplot(grid[1, 1])
    fig.text(.045, .921, "集団サイズ別の収束曲線", size=24, weight="bold", color=INK)
    fig.text(.046, .864, "GA＋周期SA・全対H選抜　｜　4問 × 各5 seed の平均　｜　最良Gapが小さいほど良い", size=13)
    draw(main, results, "H", SIZES, 1000, LIMIT, [.1, 2, 4, 6, 8, 10], (4, 20))
    main.set_ylabel("その時点までの最良Gap（%）", labelpad=10)
    main.set_xlabel("総評価回数（万回）", labelpad=7)
    main.legend(loc="upper right", ncol=1, fontsize=11, handlelength=2.6)
    main.set_title("1,000評価から終了まで", fontsize=13, pad=10)
    draw(early, results, "H", SIZES, 1000, 20000, [.1, .5, 1, 1.5, 2], (7.5, 20), 1.65)
    early.set_title("序盤　1,000～20,000評価", fontsize=12, pad=9)
    early.set_yticks([8, 12, 16, 20])
    draw(late, results, "H", [160, 320], 70000, LIMIT, [7, 8, 9, 10], (4.52, 5.62), 2.1)
    late.set_title("終盤　N = 160 と 320 を拡大", fontsize=12, pad=9)
    late.set_yticks([4.6, 4.9, 5.2, 5.5])
    for ax in (early, late):
        ax.set_ylabel("最良Gap（%）", fontsize=10)
        ax.set_xlabel("総評価回数（万回）", fontsize=10, labelpad=3)
    for n, offset in ((160, 10), (320, -12)):
        final = at(results["H", n], LIMIT)
        late.annotate(f"{final:.3f}%", (10, final), xytext=(-3, offset), textcoords="offset points",
                      ha="right", color=PALETTE[n], weight="bold", fontsize=10)
    fig.text(.046, .043, "la23・dmu08・ta20js・ta22js　／　seed 2026121700～2026121704　／　初期化込み100,001評価。各試行の最良更新時点で集計。", size=10)
    fig.savefig(folder / "convergence.png", dpi=175)
    plt.close(fig)


def comparison_plot(results, folder):
    fig, axes = plt.subplots(2, 2, figsize=(14, 9), sharex=True, sharey=True)
    fig.subplots_adjust(left=.075, right=.97, top=.817, bottom=.125, hspace=.26, wspace=.11)
    for i, (ax, group) in enumerate(zip(axes.flat, GROUPS)):
        draw(ax, results, group, sizes_for(group), 1000, LIMIT, [.1, 2, 4, 6, 8, 10], (4, 20), 1.85)
        ax.set_title(GROUPS[group], size=13, pad=9)
        if i % 2 == 0:
            ax.set_ylabel("最良Gap（%）")
        if i >= 2:
            ax.set_xlabel("総評価回数（万回）")
    fig.text(.045, .928, "SAの有無・選抜方法ごとの収束曲線", size=22, weight="bold")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="upper left",
               bbox_to_anchor=(.039, .915), ncol=5, fontsize=11)
    fig.text(.046, .026, "開発4問 × 5 seed（2026121700～04）　｜　各100,001評価のうち1,000評価以降を表示。GAのみのN = 320は未測定。", size=10)
    fig.savefig(folder / "comparison.png", dpi=160)
    plt.close(fig)


def publish(results, folder):
    rows = []
    with (folder / "curves.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["方式", "集団サイズ", "評価回数", "平均最良Gap（%）", *PROBLEMS])
        for (group, n), (ticks, average, curves) in results.items():
            for x, value, *individual in zip(ticks, average, *curves.mean(axis=1)):
                writer.writerow([GROUPS[group], n, x, value, *individual])
            if group == "H":
                series = results[group, n]
                hits = [first_hit(series, t) for t in TARGETS]
                last_quarter = np.searchsorted(ticks, 75000, side="right") - 1
                improved = np.sum(curves[:, :, last_quarter] > curves[:, :, -1])
                cells = [str(n), *(f"{x:,}" if x else "未到達" for x in hits),
                         f"{average[-1]:.3f}%", f"{improved}/20"]
                rows.append("<tr>" + "".join(f"<td>{v}</td>" for v in cells) + "</tr>")

    def image(name, alt):
        payload = base64.b64encode((folder / name).read_bytes()).decode()
        return f'<img src="data:image/png;base64,{payload}" alt="{alt}">'

    low, high = interval(results)
    delta = at(results["H", 320], LIMIT) - at(results["H", 160], LIMIT)
    csv_data = base64.b64encode((folder / "curves.csv").read_bytes()).decode()
    page = f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>集団サイズ別の収束曲線｜JSSP</title>
<style>
body{{max-width:1200px;margin:auto;padding:2vw 4vw;color:#183648;font:16px/1.8 Meiryo,sans-serif}}
h1{{font-size:clamp(22px,3vw,32px)}}h2{{font-size:21px;margin-top:2em}}
img{{width:100%;height:auto}}div{{overflow:auto}}table{{border-collapse:collapse;width:100%;white-space:nowrap}}
td,th{{padding:8px 12px;text-align:right;border-bottom:1px solid #dbe4ec}}th{{background:#eef5f7}}
a{{color:#125f92}}p{{max-width:85ch}}
</style>
<h1>目標のGapに最も早く到達した集団サイズは？</h1>
<p>GA＋周期SAで全対H選抜を使った場合、平均Gapが10%以下になったのは集団80が最初でした。
8%、6%、5%には集団160が最初に到達しました。終了時の平均Gapは集団320が最小でした。</p>
{image("convergence.png", "集団サイズ20、40、80、160、320の平均最良Gapと序盤・終盤の拡大図")}
<h2>平均最良Gapが目標以下になった最初の総評価回数</h2>
<div><table><thead><tr><th>集団サイズ</th><th>10%以下</th><th>8%以下</th><th>6%以下</th><th>5%以下</th>
<th>最終Gap</th><th>終盤も更新</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p>各試行の最良メイクスパンの公開最適値からの超過率を求め、同じ総評価回数で各問の5 seedを平均し、4問を等重みで集計しました。
表はその平均曲線の初回到達点です。終盤も更新した試行は75,000評価時から終了までに最良値を下げたものです。
集団320では半数の試行で終盤も更新があり、探索の収束を確認するにはより長い観測が必要です。</p>
<p>最終Gapの対応差（320 − 160）は{delta:+.3f}ポイント。
4問を固定し、各問題内で対応seedを復元抽出した95%区間は［{low:+.3f}, {high:+.3f}］ポイントです。
20,000反復、乱数種1217のパーセンタイル区間で、0を含みます。</p>
<h2>SAとエリート選抜を変えた場合</h2>
{image("comparison.png", "全対Hと同帯ランダム、周期SAありとGAのみの4条件")}
<p>12月17日の予備実験で、通常の交換・挿入近傍、保存4個体、順位帯幅4、トーナメント3、交叉率0.9、変異率0.2を使用。
GA＋周期SAでは子360評価ごとに完成した次世代で200近傍を探索し、SA配分は約35.5～35.6%です。
集団40では10世代周期がこの配分に一致します。集団サイズによって保存率と世代数も変わります。</p>
<p><a href="data:text/csv;base64,{csv_data}" download="population_curves.csv">全18条件の曲線データを保存（CSV）</a></p>
<p>CSVは1評価目から各更新点と終点を収録。問題名の列は各問題の平均最良Gap（%）。更新のない評価では直前値を保持します。</p></html>"""
    (folder / "index.html").write_text(page, encoding="utf-8")


def main(argv=None):
    parser = JapaneseArgumentParser(description="集団サイズごとの最良Gapの推移を描きます。")
    parser.add_argument("--open", action="store_true", help="作成した図と到達回数表をブラウザーで開く")
    args = parser.parse_args(argv)
    try:
        results = load_trials()
        with dated_report(OUTPUT, "convergence", first_export=False) as (stage, target):
            main_plot(results, stage)
            comparison_plot(results, stage)
            publish(results, stage)
        print(f"集団サイズ別の収束曲線を保存しました。{target / 'index.html'}")
        if args.open:
            webbrowser.open((target / "index.html").as_uri())
    except (OSError, ValueError, KeyError) as error:
        print(f"収束曲線を作成できませんでした。{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
