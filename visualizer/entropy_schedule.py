"""4種のエントロピー選抜方針の効果を日本語のHTML・数表・図にする。"""

from itertools import product
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from analyze_entropy_schedule import A, B, C, D, METHODS, SA, RANDOM, PROBLEMS, MEASURES, COUNTS, analyze
from analyze_entropy_elite_sa import write_csv
from cli_ja import JapaneseArgumentParser, format_error
from common import resolve_path, write_json
from report_records import dated_report
from visualizer.entropy_elite_sa_report import Report, save_figure
from visualizer.plots import STYLE, plt


LABEL = {A: "A 常時H", B: "B 常時品質", C: "C 固定50%", D: "D 線形減少", SA: "単独SA", RANDOM: "帯内ランダム"}
STYLES = {A: ("#90497d", ":"), B: ("#234b82", "--"), C: ("#ad5b16", "-."), D: ("#007967", "-")}
TABLES = ("trials", "stats", "pairs", "contrasts", "quartiles", "phases", "children", "families")
DATA = ROOT / "results" / "research_records" / "2026-11-24"


def summaries(data):
    phases, families = [], []
    for m, q in product(METHODS, range(5)):
        obs = [x for x in data["quartiles"] if x["method"] == m and (q == 0 or x["quarter"] == q)]
        phases.append(
            dict(
                method=m,
                quarter=q,
                **{k: mean(x[k] for x in obs) for k in MEASURES},
                **{
                    k: sum(x[k] for x in obs)
                    for k in (*COUNTS, "sacrifice_gap_sum", "candidate_sum", "expected_h_draws", "selection_s")
                },
            )
        )
        kids = [c for c in data["children"] if c["method"] == m and (q == 0 or c["quarter"] == q)]
        full = [x for x in kids if x["complete"]]
        families.append(
            dict(
                method=m,
                quarter=q,
                born=len(kids),
                complete=len(full),
                censored=len(kids) - len(full),
                parent_gap=mean(x["parent_gap"] for x in full),
                birth_gap=mean(x["birth_gap"] for x in full),
                after_gap=mean(x["after_gap"] for x in full),
                beats_parent=sum(x["beats_parent"] for x in full),
                contributing=sum(x["global_updates"] > 0 for x in full),
                global_updates=sum(x["global_updates"] for x in full),
                partial_contributing=sum(x["global_updates"] > 0 for x in kids if not x["complete"]),
            )
        )
    return phases, families


def draw(data, out):
    with plt.rc_context({**STYLE, "font.size": 10, "svg.hashsalt": "entropy-schedule-2026-11-24"}):
        fig, axes = plt.subplots(2, 2, figsize=(11.7, 7.5), layout="constrained")
        for ax, (k, title, label) in zip(
            axes.flat,
            (
                ("global_gap", "探索全体の最良値（初期化後）", "問題平均Gap（%）"),
                ("archive_h", "保存集団の機械順序", "H"),
                ("archive_mean_gap", "保存集団の平均makespan", "問題平均Gap（%）"),
                ("archive_worst_gap", "保存集団の最悪makespan", "問題平均Gap（%）"),
            ),
        ):
            for m in METHODS:
                pts = data["curves"][m][k]
                if k == "global_gap":
                    start = 4040
                    prior = next(pt for pt in reversed(pts) if pt[0] <= start)
                    pts = [[start, prior[1]], *[p for p in pts if p[0] > start]]
                x, y = zip(*pts)
                color, line = STYLES[m]
                ax.step([n / 10000 for n in x], y, where="post", label=LABEL[m], color=color, ls=line, lw=1.5)
            ax.set(xlabel="総評価回数（万回）", ylabel=label, title=title)
            ax.grid(axis="y", alpha=0.17)
            ax.legend(fontsize=8, ncols=2)
        save_figure(fig, out, "trajectories")
        fig, axes = plt.subplots(1, 3, sharey=True, figsize=(11.6, 3.9), layout="constrained")
        for ax, b in zip(axes, (C, B, A)):
            for i, n in enumerate(PROBLEMS):
                rr = sorted(
                    (r for r in data["pairs"] if r["baseline"] == b and r["instance"] == n),
                    key=lambda r: r["seed"],
                )
                ax.scatter(
                    [r["gap_delta"] for r in rr],
                    [i + (j - 2) * 0.055 for j in range(5)],
                    color="#609f9c",
                    label="各seed" if i == 0 else None,
                    s=26,
                )
                ax.scatter(
                    mean(r["gap_delta"] for r in rr),
                    i,
                    color="#223341",
                    marker="D",
                    s=54,
                    label="問題平均" if i == 0 else None,
                )
            ax.axvline(0, color="#904574", lw=1)
            ax.grid(axis="x", alpha=0.16)
            ax.set(
                yticks=range(len(PROBLEMS)),
                yticklabels=PROBLEMS,
                title=f"D − {LABEL[b]}",
                xlabel="対応Gap差（ポイント）",
            )
        axes[0].legend(fontsize=8)
        save_figure(fig, out, "pairs")
        fig, axes = plt.subplots(1, 3, figsize=(12.7, 4.1), layout="constrained")
        for m in METHODS:
            groups = [x for x in data["phases"] if x["method"] == m and x["quarter"] > 0]
            color, line = STYLES[m]
            for ax, (num, den, title) in zip(
                axes,
                (
                    ("h_draws", "rounds", "H方針を割り当てた巡／全巡"),
                    ("h_active", "rounds", "H選抜で候補を絞れた巡／全巡"),
                    ("eligible_rounds", "rounds", "候補数が8を超えた巡／全巡"),
                ),
            ):
                ax.plot(
                    range(1, 5),
                    [100 * x[num] / x[den] for x in groups],
                    color=color,
                    ls=line,
                    marker="o",
                    ms=4,
                    label=LABEL[m],
                )
                ax.set(
                    xticks=range(1, 5), xlabel="初期化後の四分位", ylabel="割合（%）", title=title, ylim=(-3, 103)
                )
                ax.grid(axis="y", alpha=0.17)
        axes[0].legend(fontsize=8)
        save_figure(fig, out, "selection")
        fig, axes = plt.subplots(1, 2, figsize=(9.8, 4.2), layout="constrained")
        for m in METHODS:
            seq = [r for r in data["families"] if r["method"] == m and r["quarter"] > 0]
            col, ls = STYLES[m]
            for ax, (key, title) in zip(
                axes, (("parent_gap", "選ばれた2親の良い方"), ("after_gap", "子の2,000近傍後best"))
            ):
                ax.plot(range(1, 5), [r[key] for r in seq], color=col, ls=ls, marker="o", ms=4, label=LABEL[m])
                ax.set(
                    title=title,
                    xticks=range(1, 5),
                    xlabel="子の出生時点（初期化後の四分位）",
                    ylabel="平均Gap（%）",
                )
                ax.grid(axis="y", alpha=0.17)
        axes[0].legend(fontsize=8)
        save_figure(fig, out, "parent_child")


def pct(n, d):
    return f"{100*n/d:.1f}%" if d else "—"


def report(data, out):
    t = Report("探索の進行とともにエントロピー選抜を減らすGA＋SA")
    stats = data["stats"]
    contrasts = data["contrasts"]
    rows = {x["method"]: x for x in stats if x["instance"] == "ALL"}
    paired = {(x["baseline"], x["instance"]): x for x in contrasts}
    primary = paired[C, "ALL"]
    direction = "小さかった" if primary["mean"] < 0 else "大きかった" if primary["mean"] > 0 else "等しかった"
    t.paragraph(
        f"主比較の線形減少Dの平均最終Gapは{rows[D]['mean']:.4f}%、固定50%のCは{rows[C]['mean']:.4f}%だった。"
        f"Dの対応Gap差は平均{primary['mean']:+.4f}ポイントで、同じ問題・seedではDが"
        f"{primary['wins']}勝{primary['ties']}分{primary['losses']}敗だった。"
    )
    t.paragraph(
        "la37・dmu03・dmu13の各5 seed（100～104）で、初期化込み1,000,000評価を使用した。"
        "全60件が成功し、最終工程表と染色体の独立復号、全体最良の厳密改善履歴を照合した。"
        "15組すべてで4方式の初期状態が一致し、Aは既存の常時Hと全厳密改善の評価番号・値を再現した。"
    )
    t.heading("4方式の比較条件")
    t.table(
        ["方式", "初期化後の1巡でHを使う確率", "残りの巡の選抜"],
        [
            [LABEL[A], "1", "—"],
            [LABEL[B], "0", "品質上位8個"],
            [LABEL[C], "0.5", "品質上位8個"],
            [LABEL[D], "1 − u", "品質上位8個"],
        ],
    )
    t.paragraph(
        "初期候補40個を各100近傍で育成し、4,040評価で全方式共通のH選抜を行う。uは初期化後に使った評価数を995,960で割った値。"
        "稼働SAは4本で、各100近傍ずつ進み、寿命2,000近傍で親を選んで交代する。各系統を10から0.01まで冷却した。"
        "更新は旧集団・品質ゲートを通った候補・全体最良の和集合を染色体で重複除去した上で行う。全方式が全体最良を保護する。"
        "H方針は上限幅4の帯で1個ずつ追加後のHを最大にし、品質方針は小さいmakespanから選ぶ。"
    )
    t.paragraph(
        "3問題の公開最適makespanはla37が1,397、dmu03が2,731、dmu13が3,681。"
        "Gapは最適値に対する超過率で、小さいほど良い。各問題の5 seedを平均してから3問題を等重みで平均した。"
    )
    t.heading("最終スコアと対応差")
    t.table(
        ["方式", "最終平均Gap（%）", "la37", "dmu03", "dmu13", "探索秒／試行"],
        [
            [
                LABEL[m],
                f"{rows[m]['mean']:.4f}",
                *[
                    f"{next(x['mean'] for x in stats if x['method']==m and x['instance']==n):.4f}"
                    for n in PROBLEMS
                ],
                f"{rows[m]['seconds_mean']:.3f}",
            ]
            for m in METHODS
        ],
    )
    t.table(
        ["Dの比較相手", "対象", "平均Gap差（pt）", "中央値", "標本SD", "Dの勝／分／敗"],
        [
            [
                LABEL[b],
                n,
                f"{r['mean']:+.4f}",
                f"{r['median']:+.4f}",
                f"{r['sd_sample']:.4f}",
                f"{r['wins']}／{r['ties']}／{r['losses']}",
            ]
            for b in (C, B, A)
            for n in ("ALL", *PROBLEMS)
            for r in [paired[b, n]]
        ],
    )
    t.paragraph(
        "差は線形減少Dから比較相手を引いたもの。負の値がDの改善方向。勝敗は対応する整数makespanを比較した。"
        "15組は開発に用いた3問題と各5 seedである。SDは記述統計で、独立な15問題に基づく信頼区間とは解釈しない。"
    )
    t.figure("pairs", "各問題の5組での対応差とその平均。左側ほどDの最終解が良い。")
    t.heading("集団の多様性・品質と探索全体の最良値")
    phases = data["phases"]
    t.table(
        ["方式", "区間", "保存H", "稼働H", "保存平均Gap", "保存最悪Gap", "稼働平均Gap"],
        [
            [
                LABEL[r["method"]],
                ("全期間" if not r["quarter"] else f"第{r['quarter']}四分位"),
                f"{r['archive_h']:.5f}",
                f"{r['current_h']:.5f}",
                f"{r['archive_mean_gap']:.3f}",
                f"{r['archive_worst_gap']:.3f}",
                f"{r['current_mean_gap']:.3f}",
            ]
            for r in phases
        ],
    )
    t.paragraph(
        "初期化完了から終了までを4等分した。Hと保存・稼働集団の指標は、巡終了時の観測を次の巡まで保持した階段関数の評価区間平均。"
        "稼働中の4本は巡の途中でも遷移する。最良値には厳密な改善時点の実測値を使用した。"
    )
    t.figure("trajectories", "同じ評価番号で15試行を平均した最良Gapと保存集団の推移。")
    t.heading("Hの割当と実際に選択できた巡")
    t.table(
        [
            "方式",
            "区間",
            "全巡",
            "H割当",
            "H有効／H割当",
            "品質有効／品質割当",
            "W改善／可能",
            "Hで上位8個より平均品質を譲った巡",
        ],
        [
            [
                LABEL[r["method"]],
                ("全期間" if not r["quarter"] else r["quarter"]),
                r["rounds"],
                pct(r["h_draws"], r["rounds"]),
                f"{r['h_active']:,}／{r['h_draws']:,}",
                f"{r['q_active']:,}／{r['q_draws']:,}",
                f"{r['w_improved']:,}／{r['w_possible']:,}",
                f"{r['sacrificed']:,}",
            ]
            for r in phases
        ],
    )
    t.paragraph(
        "H有効・品質有効は、その方針を割り当てた巡で異なる候補が容量8を超えた件数。方針間で採用個体が異なったかは"
        "この件数では判定できない。「品質を譲った巡」は、同じ候補の上位8個の平均makespanより実際に選んだ8個の平均が大きかった巡。"
        "W改善可能は旧最悪値Wを厳密に下回る異なる候補が8個以上そろった巡。品質方針を割り当てたすべての改善可能巡でWが低下した。"
        "選抜はその後の品質ゲートと候補集合に影響するため、CとDの実効H選抜の回数は異なり得る。"
    )
    t.figure("selection", "方針の割当、Hを割り当てて候補を絞れた巡、方針を問わず候補を絞れた巡の各割合。")
    t.heading("実際の親、子、SA後の寄与")
    t.table(
        [
            "方式",
            "出生",
            "寿命完了",
            "打切り",
            "良い親Gap",
            "子の出生Gap",
            "SA後best Gap",
            "親を超えた子",
            "全体最良を更新した子",
        ],
        [
            [
                LABEL[r["method"]],
                r["born"],
                r["complete"],
                r["censored"],
                f"{r['parent_gap']:.4f}",
                f"{r['birth_gap']:.4f}",
                f"{r['after_gap']:.4f}",
                f"{r['beats_parent']}／{r['complete']}",
                f"{r['contributing']}／{r['complete']}",
            ]
            for r in data["families"]
            if r["quarter"] == 0
        ],
    )
    t.paragraph(
        "親は実際に選ばれた2個体のうちmakespanの良い方。品質比較と寄与の分母は2,000近傍を完了した子。"
        "全体最良への寄与は、出生またはその後のSAで、その子の系統IDが厳密な最良値更新に記録された場合。"
        "子のCSVには出生四分位、親2個の値、親を参照した最後の巡とその方針、途中終了個体も収録した。"
        "親集団はそれ以前の更新から累積しているため、子の成果を直前の1回の抽選だけに帰属させることはできない。"
    )
    t.figure("parent_child", "寿命を完了した子を出生四分位で分け、選択した良い親とSA後の子の平均Gapを示す。")
    t.heading("既存100万評価の参照成績")
    t.table(
        ["参照方式", "平均Gap（%）", "Dの平均差（pt）", "Dの勝／分／敗"],
        [
            [
                LABEL[m],
                f"{rows[m]['mean']:.4f}",
                f"{paired[m,'ALL']['mean']:+.4f}",
                "／".join(str(paired[m, "ALL"][k]) for k in ("wins", "ties", "losses")),
            ]
            for m in (SA, RANDOM)
        ],
    )
    t.paragraph(
        "参照は同じ問題・seedで前回測った各15件。単独SAは100万評価全体で冷却し、帯内ランダムはv2方式で初期化後に帯内から一様に選ぶ。"
        "以前の試行は最大8並列の軽量ログで、本実験と異なる条件で計時した。参照試行は上表の探索秒の比較から除いた。"
    )
    t.heading("解釈と計算時間")
    b = paired[B, "ALL"]
    t.paragraph(
        f"Dの最終平均GapはCより{abs(primary['mean']):.4f}ポイント{direction}。"
        f"Bに対する差は{b['mean']:+.4f}ポイント（{b['wins']}勝{b['ties']}分{b['losses']}敗）だった。"
    )
    if primary["mean"] < 0 and b["mean"] < 0:
        t.paragraph(
            "この標本では前半にHを多く割り当てる方針が、一定頻度と常時品質の両方に対し平均改善方向だった。"
            "未使用seedで再現性を確認する必要がある。"
        )
    elif b["mean"] >= 0:
        t.paragraph(
            "この標本では前半にHを多く配分することが、最初から品質上位を残す方針より平均的に良い最終解を生んだとはいえない。"
        )
    else:
        t.paragraph(
            "この標本では品質選抜にHを加える方針が改善方向だったが、線形減少の時期配分に一定50%を上回る平均的な利点は現れなかった。"
        )
    t.paragraph(
        "操作した量は保存集団更新時にH方針を使う確率。観測Hの単調低下は条件に含めていない。"
        "この3問題・5 seed・100万評価での対応比較から、800万評価時の性能や未知問題への一般化、局所最適からの脱出は判定できない。"
    )
    timing = data["timing"]
    t.paragraph(
        f"新規60件の実経過は{timing['batch_wall_seconds']:.2f}秒、最大{timing['workers']}並列。"
        f"試行順シャッフルseedは{data['order']}。探索秒は各試行のソルバー内の実経過。全体実経過には起動、保存、検証、集計も含む。"
    )
    t.links(
        [
            ("試行と参照方式", "trials.csv"),
            ("問題別分布", "stats.csv"),
            ("全対応差", "pairs.csv"),
            ("対応差の分布", "contrasts.csv"),
            ("試行×四分位", "quartiles.csv"),
            ("方式別四分位", "phases.csv"),
            ("親子の全個票", "children.csv"),
            ("親子の四分位別集計", "families.csv"),
            ("曲線と原本のSHA-256", "analysis.json"),
        ]
    )
    t.save(out / "index")


def main(argv=None):
    p = JapaneseArgumentParser(description=__doc__)
    p.add_argument("--input", default=DATA / "entropy_schedule_1m", help="新規60試行の保存先")
    p.add_argument("--reference", default=DATA / "long_sa_v2_1m", help="既存100万評価の対照を保存したフォルダ")
    p.add_argument(
        "--output", default=ROOT / "visualizer" / "output" / "entropy_schedule", help="日付版を追加する保存先"
    )
    args = p.parse_args(argv)
    try:
        data = analyze(args.input, args.reference)
        data["phases"], data["families"] = summaries(data)
        with dated_report(resolve_path(args.output), "entropy_schedule", first_export=False) as (stage, target):
            for name in TABLES:
                write_csv(stage / (name + ".csv"), data[name])
            write_json(stage / "analysis.json", {k: v for k, v in data.items() if k not in TABLES})
            draw(data, stage)
            report(data, stage)
        print(f"エントロピー選抜方針の比較を保存しました。{target/'index.html'}")
        return 0
    except (ValueError, OSError, KeyError, TypeError) as e:
        print("選抜方針の可視化に失敗しました。" + format_error(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
