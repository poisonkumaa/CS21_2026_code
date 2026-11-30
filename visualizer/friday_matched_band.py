"""同期した帯内選抜の新規seedで、多様性と親子の品質への影響を図にする。"""
from itertools import product
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

from cli_ja import JapaneseArgumentParser, format_error
from common import read_json, resolve_path
from report_records import dated_report
from visualizer.entropy_elite_sa_report import save_figure
from visualizer.plots import STYLE, plt

DEFAULT_DATA = ROOT / "docs/research_records/2026-11-24/friday_matched_band/analysis.json"
DEFAULT_OUTPUT = ROOT / "visualizer/output/friday_matched_band"


def render(data, output):
    rows = [row for row in data["pairs"] if row["group"] == "new"]
    expected = set(product(("la37", "dmu03", "dmu13"), range(2026112700, 2026112710)))
    if (data["status"] != "passed" or len(rows) != len(expected)
            or {(row["instance"], row["seed"]) for row in rows} != expected
            or any(row["d_full_children"] != 492 or row["r_full_children"] != 492 for row in rows)):
        raise ValueError("検証済みの新規30対と、各方式でSAを完走した492個の子が必要です。")
    h_metrics = (("h", "保存集団（8解）", "#146278", "o", "-"),
                 ("current_h", "稼働SA（4解）", "#64429A", "s", "--"))
    keys = ("better_parent_gap", "child_birth_gap", "child_2000_gap")
    gaps = [mean(r[f"d_{key}"] - r[f"r_{key}"] for r in rows) for key in keys]

    with plt.rc_context({**STYLE, "font.size": 12, "axes.labelsize": 12, "axes.titlesize": 15,
                         "svg.hashsalt": "friday-matched-band-2026-11-24"}):
        fig, (left, right) = plt.subplots(1, 2, figsize=(12.8, 5.9))
        fig.subplots_adjust(left=.088, right=.965, top=.72, bottom=.23, wspace=.50)
        fig.text(.045, .94, "帯内の選抜を変えたときの多様性と親子の品質", fontsize=22,
                 fontweight="bold", color="#182c37")
        fig.text(.046, .86, "3問題 × 新規10 seed・100万評価　｜　各点・棒は同じ問題・seedにおける「H選抜 − 無作為選抜」の平均",
                 fontsize=12, color="#40525c")
        left.set_title("保存集団・稼働SAのエントロピー", loc="left", pad=19, fontweight="bold")
        for key, label, color, marker, line in h_metrics:
            values = [mean(r[f"d_{key}_by_quarter"][i] - r[f"r_{key}_by_quarter"][i] for r in rows)
                      for i in range(4)]
            left.plot(range(4), values, label=label, color=color, marker=marker, linestyle=line, lw=2.4, ms=7)
            for x, y in enumerate(values):
                left.annotate(f"{y:+.3f}", (x, y), xytext=(0, 8), textcoords="offset points",
                              ha="center", fontsize=9.7, color=color)
        left.set_xticks(range(4), ("0–25%", "25–50%", "50–75%", "75–100%"))
        left.set_xlim(-.26, 3.26)
        left.set_ylim(0, .125)
        left.set_yticks([0, .03, .06, .09, .12])
        left.set_ylabel("機械順序エントロピー H の差")
        left.set_xlabel("初期化後の評価予算の進捗")
        left.legend(loc="upper right", fontsize=10, handlelength=2, borderaxespad=.1)
        left.grid(axis="y", color="#ced6d9", lw=.8)
        right.set_title("親・子の最適値超過率", loc="left", pad=19, fontweight="bold")
        labels = ("良い方の親", "出生直後の子", "SA後の子")
        right.barh(range(3), gaps, color="#ac561b", height=.47)
        right.set_yticks(range(3), labels)
        right.invert_yaxis()
        for idx, value in enumerate(gaps):
            right.annotate(f"{value:+.2f}", (value, idx), xytext=(6, 0), textcoords="offset points",
                           va="center", color="#813c12", fontweight="bold", fontsize=12)
        right.set_xlim(0, 3.05)
        right.set_xticks([0, .5, 1, 1.5, 2, 2.5, 3])
        right.set_xlabel("最適値超過率の差（ポイント）")
        right.grid(axis="x", color="#ced6d9", lw=.8)
        for ax in (left, right):
            ax.spines["bottom"].set_color("#87949a")
            ax.spines["left"].set_color("#87949a")
            ax.tick_params(color="#87949a")
        fig.text(.046, .075, "左の正値はH選抜の方が多様。右の正値はH選抜の方が品質が低い。", fontsize=11, color="#324750")
        fig.text(.046, .025, "親・子は各試行でSAを2000近傍評価した492個の子について平均。予算の末尾で打ち切られた4個を除いた。", fontsize=10, color="#4f6068")
        with dated_report(output, "matched_band", first_export=False) as (staging, published):
            save_figure(fig, staging, "diversity_parent_child")
    return published / "diversity_parent_child.png"


def main(argv=None):
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--analysis", default=str(DEFAULT_DATA), help="検証済み集計JSON")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="日付別の図を保存するフォルダ")
    args = parser.parse_args(argv)
    try:
        target = render(read_json(resolve_path(args.analysis)), resolve_path(args.output))
        print(f"図を保存しました。{target}")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"図を作成できませんでした。{format_error(error)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
