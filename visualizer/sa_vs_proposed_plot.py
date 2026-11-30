"""単独SAと全対H選抜＋周期SAの問題別成績を、同一seedの対応で描く。"""
from __future__ import annotations

import math

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator

if __package__:
    from .plots import STYLE
else:
    from plots import STYLE


SA = "#287048"
PROPOSED = "#1764A0"
INK = "#19333b"
MUTED = "#465960"
GRID = "#dee5e7"


def plot_comparison(folder, records):
    """最後のALL行は8問を等重みで平均した値。差は単独SAから提案手法を引く。"""
    if not records or records[-1]["problem"] != "ALL":
        raise ValueError("比較図の末尾には、全問題の平均を指定してください。")
    problems = records[:-1]
    wins = sum(row["sa_gap"] < row["h_gap"] for row in problems)
    settings = {**STYLE, "font.size": 12, "axes.spines.left": False, "svg.hashsalt": "jssp-sa-vs-proposed"}
    with plt.rc_context(settings):
        figure = plt.figure(figsize=(14, 8))
        try:
            panels = figure.add_gridspec(1, 3, left=.155, right=.981, bottom=.18, top=.725,
                                         width_ratios=(2.15, 1.45, .87), wspace=.13)
            score, diff, record = [figure.add_subplot(panel) for panel in panels]
            y_top = len(records) - 1
            figure.text(.045, .937, f"単独SAの平均Gapは{len(problems)}問中{wins}問で提案手法を下回った",
                        size=24, weight="bold", color=INK)
            figure.text(.046, .883, "各問15 seed・初期化を含む100,001評価　｜　最終時点までに得た最良メイクスパンを比較",
                        size=14, color=MUTED)
            legend = [Line2D([], [], ls="none", marker="o", markersize=8, color=SA, label="単独SA"),
                      Line2D([], [], ls="none", marker="D", markersize=8, color=PROPOSED,
                             label="提案手法（全対H選抜＋周期SA）")]
            figure.legend(handles=legend, loc="upper left", bbox_to_anchor=(.043,.854), ncol=2,
                          handlelength=1.1, columnspacing=1.6, borderaxespad=0, fontsize=13)

            for ax in (score, diff, record):
                ax.set_ylim(-.6, y_top+.58)
                ax.set_yticks([])
                ax.axhspan(-.49, .49, color="#eaf0f2", zorder=0)
            for ax in (score, diff):
                ax.grid(axis="x", color=GRID, linewidth=.8)
                ax.tick_params(axis="x", labelsize=11, color=GRID)
                ax.spines["bottom"].set_color(GRID)
            for ax, label in ((score,"最終平均Gap"),(diff,"対応差の95%区間"),(record,"seedごとの勝敗")):
                ax.set_title(label, loc="left", fontsize=15, color=INK, weight="bold", pad=8)
            score.set_xlabel("公開最適値からの超過率（%）　小さいほど良い", fontsize=12, labelpad=9)
            right = max(max(row["sa_gap"], row["h_gap"]) for row in records)
            score.set_xlim(-right * .13, right * 1.2)
            score.xaxis.set_major_locator(MaxNLocator(nbins=6, integer=True))
            low = min(row["ci_low"] for row in records)
            high = max(row["ci_high"] for row in records)
            diff.set_xlim(min(-1, math.floor(low-.2)), max(1, math.ceil(high+.2)))
            diff.xaxis.set_major_locator(MaxNLocator(nbins=6, integer=True))
            diff.axvline(0, color="#5c7179", linewidth=1.5, zorder=1)
            diff.set_xlabel("単独SA − 提案手法（ポイント）", fontsize=12, labelpad=9)
            record.set_axis_off()
            record.set_xlim(0, 1)
            centers = (.15, .53, .86)
            for x, label, col in zip(centers, ("SA勝", "引分", "提案勝"), (SA, MUTED, PROPOSED)):
                record.text(x, 0, label, transform=record.transAxes, va="top", ha="center", color=col, fontsize=11)

            for index, row in enumerate(records):
                y = y_top-index
                overall = row["problem"] == "ALL"
                weight = "bold" if overall else "normal"
                label = f'{len(problems)}問平均' if overall else row["problem"]
                score.text(-.025, y, label, transform=score.get_yaxis_transform(), va="center",
                           ha="right", color=INK, fontsize=13, weight=weight)
                if not overall:
                    score.text(-.3, y, row["difficulty"], transform=score.get_yaxis_transform(),
                               va="center", ha="left", color=MUTED, fontsize=11)
                sa, h = row["sa_gap"], row["h_gap"]
                score.plot([sa, h],[y,y], color="#a8b8bc", linewidth=2, zorder=2)
                for val, color, shape, side in ((sa, SA, "o", -1), (h, PROPOSED, "D", 1)):
                    score.plot(val, y, marker=shape, ms=7.5, color=color, zorder=3)
                    score.annotate(f"{val:.2f}", (val,y), xytext=(side*6, 0), textcoords="offset points",
                                   va="center", ha="left" if side > 0 else "right", fontsize=11,
                                   weight=weight, color=color)
                a, b, mean = row["ci_low"], row["ci_high"], row["diff"]
                diff.plot([a,b],[y,y], color=MUTED, lw=1.6, zorder=2)
                diff.plot([a,b],[y,y], ls="none", marker="|", markersize=8, color=MUTED)
                diff.plot(mean, y, ls="none", marker="s", ms=6, color=INK)
                for x, key, col in zip(centers, ("sa_wins","ties","h_wins"), (SA, MUTED, PROPOSED)):
                    record.text(x, y, str(row[key]), va="center", ha="center", size=13, color=col, weight=weight)
            figure.text(.045,.057, "右の区間は、各問題内で対応するseedを20,000回復元抽出して計算。差が負なら単独SAのGapが小さい。",
                        size=11.2, color=MUTED)
            figure.text(.045,.024, "勝敗は同一問題・同一seedの最良メイクスパンで判定。8問平均の行は120組の勝敗を示す。",
                        size=11.2, color=MUTED)
            figure.savefig(folder / "sa_vs_proposed.png", dpi=170)
            figure.savefig(folder / "sa_vs_proposed.svg", metadata={"Date": None})
        finally:
            plt.close(figure)
