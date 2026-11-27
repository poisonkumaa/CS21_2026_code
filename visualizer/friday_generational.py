"""世代交代型GA＋SAの再現実験を、問題別の対応差と評価回数別の推移で描く。"""

from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.ticker import MaxNLocator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser
from common import read_json

OLD = ROOT / "results/research_records/2026-11-20/entropy_elite_analysis/analysis.json"
NEW = ROOT / "results/research_records/2026-11-24/friday_generational/analysis.json"
DEST = ROOT / "visualizer/output/friday_generational/2026-11-24"
METHODS = {"entropy4": ("H選択", "#146d79", "-"), "random4": ("帯内無作為", "#a94f25", "--"),
           "fitness4": ("上位4個体", "#62558c", ":")}


def render(data, prior, dest):
    available = {font.name for font in font_manager.fontManager.ttflist}
    for font in ["Yu Gothic", "Meiryo", "Noto Sans CJK JP", "IPAexGothic"]:
        if font in available:
            plt.rcParams["font.family"] = font
            break
    else:
        raise ValueError("図に利用できる日本語フォントが見つかりません")
    if data["provenance"]["old_manifest_sha256"] != prior["source"]["manifest_sha256"]:
        raise ValueError("前回の集計と今回使った条件の参照元が異なります")
    if dest.exists():
        raise ValueError(f"既存の図を保護するため、新しい保存先を指定してください {dest}")
    dest.mkdir(parents=True, exist_ok=False)
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "axes.unicode_minus": False,
                         "font.size": 11, "axes.titlesize": 14})
    new_pts, old_pts, low, high, labels = [], [], [], [], []
    count = len(data["by_problem"])
    seeds = len(data["seeds"])
    repeat = set(data["by_problem"]) == set(prior["instances"])
    average_label = f"{count}問平均"
    entries = list(data["by_problem"].items()) + [(average_label, data["overall"])]
    for name, group in entries:
        item = group["pairs"]["random4"]["gap_pct"]
        new_pts.append(item["difference"])
        if repeat:
            previous = prior["groups"]["all"] if name == average_label else prior["instances"][name]
            old_pts.append(previous["pairs"]["entropy4-random4"]["gap_pct"]["mean_difference"])
        low.append(item["difference"] - item["ci95"][0])
        high.append(item["ci95"][1] - item["difference"])
        labels.append(name if name == average_label else f"{group['difficulty']}   {name}")
    y = list(range(len(entries)))
    fig, ax = plt.subplots(figsize=(8.8, 7.4))
    fig.subplots_adjust(left=.24, right=.96, top=.84, bottom=.16)
    title = "エリート選択を変えたときの最終Gap差" if repeat else "新しい8問でエリート選択を変えたときの最終Gap差"
    fig.text(.04, .95, title, fontsize=19, weight="bold")
    fig.text(.04, .90, "H選択 − 帯内無作為（ポイント）　　左側ほどH選択が良い", fontsize=12)
    ax.axvline(0, c="#555555", lw=1)
    for j in range(count // 4, count + 1, count // 4):
        ax.axhline(j-.5, c="#d9dddf", lw=.8)
    if repeat:
        ax.scatter(old_pts, [i-.13 for i in y], marker="D", facecolor="white", edgecolor="#836a48", s=32,
                   label="11/20  各20 seed", zorder=4)
    ax.errorbar(new_pts, [i+.13 for i in y], xerr=[low, high], fmt="o", color="#146d79",
                ecolor="#6c9c9e", lw=1.6, capsize=3, label=f"11/24  各{seeds} seed（95%区間）", zorder=3)
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.grid(axis="x", alpha=.15)
    ax.legend(loc="upper center", bbox_to_anchor=(.45,-.08), ncol=2, frameon=False, fontsize=10)
    fig.text(.04,.025,f"全試行100,001評価。区間は各問題内で対応付きseedを復元抽出したパーセンタイル。{count}問は固定。",fontsize=9)
    fig.savefig(dest / "paired_gap.png", dpi=170, facecolor="white")
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.8))
    fig.subplots_adjust(left=.075, right=.98, top=.75, bottom=.20, wspace=.28)
    fig.text(.04, .92, "世代交代型GA＋SAの探索推移", fontsize=19, weight="bold")
    fig.text(.04, .825, f"各方式{count}問 × {seeds} seedの平均。立ち上がり後の10,001〜100,001評価を表示。", fontsize=12)
    for ax, key, title, axis in zip(axes, ("mean_gap_curve", "mean_h_curve"),
                                    ("最良解の最適値からの超過率", "集団のジョブ対順序の多様性"),
                                    ("Gap（%）", "集団H（0〜1）")):
        checkpoints = [i for i, value in enumerate(data["checkpoints"]) if value >= 10001]
        for method in data["methods"]:
            label, color, style = METHODS[method]
            values = data["overall"]["methods"][method][key]
            ax.plot([data["checkpoints"][i]/10000 for i in checkpoints], [values[i] for i in checkpoints],
                    label=label, color=color, linestyle=style, lw=2.2)
        ax.set(title=title, xlabel="総評価回数（万回）", ylabel=axis)
        ax.set_xticks([1, 2, 4, 6, 8, 10])
        ax.yaxis.set_major_locator(MaxNLocator(5))
        ax.grid(axis="y", alpha=.18)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False)
    fig.savefig(dest / "search_history.png", dpi=170, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=NEW, help="新しい検証済み集計JSON")
    parser.add_argument("--output-dir", type=Path, default=DEST, help="新規作成する図の保存先")
    args = parser.parse_args()
    try:
        render(read_json(args.analysis), read_json(OLD), args.output_dir)
        print(f"図を保存しました {args.output_dir}")
    except (OSError, ValueError, KeyError) as error:
        print(f"図の作成に失敗しました {error}", file=sys.stderr)
        sys.exit(1)
