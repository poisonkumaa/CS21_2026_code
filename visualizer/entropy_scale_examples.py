"""集団40個体の順序票と、平均Hが与える不一致率の範囲を描く。"""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

if __package__:
    from .plots import STYLE
else:
    from plots import STYLE


SIZE = 40
STEM = "entropy_scale_examples"


def binary_entropy(k):
    """k個体が少数側の順序を支持する、1機械・1ジョブ対のエントロピー。"""
    if k == 0:
        return 0.0
    p = k / SIZE
    return -p * math.log2(p) - (1 - p) * math.log2(1 - p)


def disagreement_bounds(mean_h):
    """40個体から2個体を非復元抽出したときの平均不一致確率の下界・上界。"""
    if not 0 <= mean_h <= 1:
        raise ValueError("集団Hは0から1の範囲で指定してください。")
    ratios = []
    for k in range(1, SIZE // 2 + 1):
        mismatch = 2 * k * (SIZE - k) / (SIZE * (SIZE - 1))
        ratios.append(mismatch / binary_entropy(k))
    # 全員一致の対は不一致率とHの両方に0を寄与する。
    return mean_h * min(ratios), mean_h * max(ratios)


def plot_examples(output_dir, h, r):
    """第1,787世代の2方式のHを入力し、説明用のPNG・SVGを生成する。"""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    bounds = [disagreement_bounds(value) for value in (h, r)]
    first_color, second_color = "#137064", "#C15D20"
    ink, muted, grid = "#1B313B", "#41565E", "#D3DDDF"
    with plt.rc_context({**STYLE, "svg.fonttype": "path", "svg.hashsalt": STEM,
                         "axes.unicode_minus": False, "figure.facecolor": "white"}):
        fig = plt.figure(figsize=(12, 7.3))
        try:
            fig.text(.055, .939, "順序について40個体の意見が分かれると、Hはどのくらい増えるか",
                     fontsize=21, weight="bold", color=ink)
            fig.text(.055, .873, "1つの機械・1組のジョブ（AとB）を例にとる。1つの印が1個体を表す。",
                     fontsize=13, color=muted)
            legend = [Line2D([], [], ls="none", marker=marker, color=color, markersize=8, label=label)
                      for marker, color, label in (("o", first_color, "Aを先に処理"),
                                                   ("D", second_color, "Bを先に処理"))]
            fig.legend(handles=legend, loc="upper left", bbox_to_anchor=(.052, .856),
                       frameon=False, ncol=2, borderaxespad=0, handlelength=1, fontsize=12)
            for i, minority in enumerate((0, 1, 20)):
                ax = fig.add_axes((.052 + .316*i, .554, .275, .198))
                ax.set(xlim=(-.7, 9.7), ylim=(-.7, 3.7), aspect="equal")
                ax.set_axis_off()
                for j in range(SIZE):
                    ax.scatter(j % 10, 3 - j // 10, s=65 if j < SIZE - minority else 56,
                               c=first_color if j < SIZE - minority else second_color,
                               marker="o" if j < SIZE - minority else "D", linewidths=0)
                ax.set_title(f"{SIZE - minority} 対 {minority}", fontsize=16, weight="bold", color=ink, pad=3)
                ax.text(.5, -.12, f"この対の H = {binary_entropy(minority):.3f}",
                        transform=ax.transAxes, ha="center", va="top", fontsize=13, color=ink)
            fig.add_artist(Line2D([.055, .954], [.49, .49], transform=fig.transFigure, color=grid))
            fig.text(.055, .431, "平均Hから求まる、2個体の順序不一致率の範囲",
                     fontsize=19, weight="bold", color=ink)
            fig.text(.055, .382, "第1,787世代（8問 × 15 seed）。同じ集団から異なる2個体を等確率で選ぶ。",
                     fontsize=13, color=muted)
            ax = fig.add_axes((.254, .172, .659, .168))
            xmax = max(.5, math.ceil(100 * max(end for _, end in bounds) / .5) * .5)
            ax.set(xlim=(0, xmax), ylim=(-.48, 1.55))
            ax.set_yticks([])
            ax.tick_params(axis="x", colors=muted, length=3, labelsize=12)
            ax.set_xlabel("1つの機械・ジョブ対で順序が異なる確率（%）", fontsize=12)
            ax.spines[["top", "left", "right"]].set_visible(False)
            ax.spines["bottom"].set_color(grid)
            ax.grid(axis="x", color=grid, linewidth=.7)
            ax.set_axisbelow(True)
            for y, label, original, (low, high), color in zip(
                (1, 0), ("全対H選抜", "同順位帯ランダム"), (h, r), bounds, ("#1764A0", "#59666E")
            ):
                ax.text(-.035, y, f"{label}\nH = {original:.5f}", ha="right", va="center",
                        transform=ax.get_yaxis_transform(), fontsize=12, color=color, linespacing=1.15)
                left, right = low * 100, high * 100
                ax.plot([left, right], [y, y], color=color, lw=5, solid_capstyle="butt")
                ax.plot([left, right], [y, y], "|", color=color, ms=12, mew=2)
                ax.text((left + right) / 2, y + .13, f"約 {left:.2f} ～ {right:.2f}%",
                        ha="center", va="bottom", fontsize=13, color=color, weight="bold")
            fig.text(.055, .035, "線分は40票の分かれ方から数学的に求めた上下限。実際の不一致率は票数の内訳で決まる。",
                     fontsize=11, color=muted)
            fig.savefig(output_dir / f"{STEM}.png", dpi=160, facecolor="white")
            fig.savefig(output_dir / f"{STEM}.svg", metadata={"Date": None}, facecolor="white")
        finally:
            plt.close(fig)

