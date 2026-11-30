"""第1,787世代の実際の工程表を、共通の時間軸とジョブ色で比較する。"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.collections import PatchCollection
from matplotlib.patches import Patch, Rectangle
from matplotlib.ticker import MaxNLocator

if __package__:
    from .plots import STYLE
else:
    from plots import STYLE


INK = "#17323b"
MUTED = "#425963"
COLORS = ("#15679b", "#ab4b0c")
NEUTRAL = "#d2dadc"
METHODS = {"entropy4": "全対H選抜", "random4": "同順位帯ランダム"}
LETTERS = ("A", "B")


def _ordered_operations(pair):
    """選んだ機械の2工程を実際の開始順に並べ、両個体で逆転したことを確認する。"""
    rows = []
    for person in pair["individuals"]:
        ops = [op for op in person["operations"] if op["machine"] == pair["machine"] and op["job"] in pair["jobs"]]
        if len(ops) != 2:
            raise ValueError("注目する機械に、指定した2ジョブの工程が揃っていません。")
        rows.append(sorted(ops, key=lambda op: op["start"]))
    if [op["job"] for op in rows[0]] != [op["job"] for op in reversed(rows[1])]:
        raise ValueError("指定した機械で2ジョブの先行順序が逆転していません。")
    return rows


def _job(op):
    return f'J{op["job"] + 1}'


def _legend(fig, order, x, y):
    handles = [Patch(facecolor=color, label=_job(op)) for op, color in zip(order, COLORS)]
    handles.append(Patch(facecolor=NEUTRAL, label="その他のジョブ"))
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(x, y), frameon=False, ncol=3,
               borderaxespad=0, handlelength=1.05, handleheight=.85, fontsize=11)


def _save(fig, folder, stem):
    try:
        fig.savefig(folder / f"{stem}.png", dpi=170, facecolor="white")
        fig.savefig(folder / f"{stem}.svg", metadata={"Date": None}, facecolor="white")
    finally:
        plt.close(fig)


def _full(folder, example, pair):
    rows = _ordered_operations(pair)
    colors = {op["job"]: color for op, color in zip(rows[0], COLORS)}
    machine = pair["machine"]
    machines = example["machines"]
    finish = max(person["makespan"] for person in pair["individuals"])
    fig, axes = plt.subplots(2, 1, sharex=True, figsize=(12.8, 10))
    fig.subplots_adjust(left=.087, right=.976, top=.817, bottom=.087, hspace=.23)
    fig.text(.043, .951, f'{example["problem"]} の2個体を全{machines}機械で比較する', fontsize=21, color=INK, weight="bold")
    fig.text(.045, .911, f'全対H選抜　｜　第{example["generation"]:,}世代　｜　seed {example["seed"]}　｜　'
             f'順序が異なるジョブ対 {pair["differences"]:,} / {pair["total_pairs"]:,}', color=MUTED, fontsize=12)
    _legend(fig, rows[0], .045, .885)
    for i, (person, ax) in enumerate(zip(pair["individuals"], axes)):
        ax.axhspan(machine - .48, machine + .48, color="#e2f1f3", zorder=-1)
        rectangles, fills = [], []
        for op in person["operations"]:
            rectangles.append(Rectangle((op["start"], op["machine"] - .355), op["end"] - op["start"], .71))
            fills.append(colors.get(op["job"], NEUTRAL))
        ax.add_collection(PatchCollection(rectangles, facecolors=fills, edgecolors="white", linewidths=.38, zorder=2))
        ax.axvline(person["makespan"], color="#53666e", lw=1, ls=(0, (3, 3)), zorder=3)
        ax.set_title(f'個体{LETTERS[i]}（集団内 {person["id"] + 1} 番）　メイクスパン {person["makespan"]:,}',
                     loc="left", pad=8, fontsize=13, color=INK, fontweight="bold")
        ax.set_xlim(0, finish * 1.01)
        ax.set_ylim(machines - .48, -.52)
        ax.set_yticks(range(machines), [f"M{x+1}" for x in range(machines)])
        ax.tick_params(axis="y", labelsize=9, length=0, pad=4)
        ax.get_yticklabels()[machine].set_color("#00645d")
        ax.get_yticklabels()[machine].set_weight("bold")
        ax.spines["left"].set_visible(False)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=11, integer=True))
        ax.grid(axis="x", color="#e1e6e7", linewidth=.6)
    axes[-1].set_xlabel("時刻（問題の処理時間単位）", fontsize=11)
    fig.text(.045, .024, f'棒の長さは処理時間、空白は機械の待ち時間。薄緑の行（M{machine+1}）で2ジョブの処理順が逆転した。', fontsize=10.8, color=MUTED)
    _save(fig, folder, "entropy4_full")


def _detail(folder, example, method, pair):
    rows = _ordered_operations(pair)
    colors = {op["job"]: color for op, color in zip(rows[0], COLORS)}
    machine = pair["machine"]
    first = min(op["start"] for row in rows for op in row)
    last = max(op["end"] for row in rows for op in row)
    pad = max(2, int((last - first) * .15))
    max_end = max(person["makespan"] for person in pair["individuals"])
    left, right = max(0, first - pad), min(max_end, last + pad)
    fig, ax = plt.subplots(figsize=(12, 5.8))
    fig.subplots_adjust(left=.19, right=.965, top=.68, bottom=.325)
    j1, j2 = (_job(op) for op in rows[0])
    fig.text(.045, .93, f'機械 M{machine+1} では {j1} と {j2} の順序が逆転した',
             fontsize=21, color=INK, weight="bold")
    fig.text(.047, .86, f'{example["problem"]}　｜　{METHODS[method]}　｜　第{example["generation"]:,}世代　｜　seed {example["seed"]}',
             fontsize=12, color=MUTED)
    _legend(fig, rows[0], .047, .814)
    for i, (person, row) in enumerate(zip(pair["individuals"], rows)):
        y = 1 - i
        timeline = sorted((op for op in person["operations"] if op["machine"] == machine), key=lambda op: op["start"])
        for op in timeline:
            if op["end"] <= left or op["start"] >= right:
                continue
            color = colors.get(op["job"], NEUTRAL)
            width = op["end"] - op["start"]
            ax.barh(y, width, left=op["start"], height=.51, color=color, edgecolor="white", linewidth=.8, zorder=3)
            if op["job"] in colors and width / (right - left) >= .055:
                ax.text((op["start"] + op["end"]) / 2, y, _job(op), ha="center", va="center", color="white",
                        fontsize=11, weight="bold", zorder=4)
        fig.text(.048, .156 - .055 * i,
                 f'個体{LETTERS[i]}　　 {_job(row[0])}  {row[0]["start"]:,} ～ {row[0]["end"]:,}　　　 '
                 f'{_job(row[1])}  {row[1]["start"]:,} ～ {row[1]["end"]:,}', fontsize=11.6, color=INK)
    labels = [f'個体{letter}（{person["id"]+1}番）\n{_job(row[0])} → {_job(row[1])}'
              for letter, person, row in zip(LETTERS, pair["individuals"], rows)]
    ax.set_yticks([1, 0], labels)
    ax.tick_params(axis="y", length=0, pad=12, labelsize=12)
    ax.set_ylim(-.52, 1.52)
    ax.set_xlim(left, right)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=8, integer=True))
    ax.grid(axis="x", color="#dce3e5", lw=.8)
    ax.spines["left"].set_visible(False)
    ax.set_xlabel("時刻（問題の処理時間単位）", labelpad=6, fontsize=11)
    fig.text(.047, .036,
             f'機械 M{machine + 1} では {pair["machine_differences"]} 対、全{example["machines"]}機械では '
             f'{pair["total_pairs"]:,} 対中 {pair["differences"]:,} 対の順序が異なった。図の2ジョブがそのうちの1対。', color=MUTED, fontsize=10.3)
    _save(fig, folder, f"{method}_detail")


def plot_example(folder, example):
    """出力先に全体図1枚・拡大図2枚をそれぞれPNGとSVGで保存する。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with plt.rc_context({**STYLE, "axes.unicode_minus": False, "svg.fonttype": "path", "svg.hashsalt": "jssp-gantt-example"}):
        _full(folder, example, example["methods"]["entropy4"])
        for method in METHODS:
            _detail(folder, example, method, example["methods"][method])

