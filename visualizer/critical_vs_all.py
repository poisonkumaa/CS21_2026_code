"""GAのエリート選抜に使う順序対を変えた実験を描画する。"""
from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
import webbrowser

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EXPERIMENT = "2026-12-08"
SOURCE = ROOT / "results" / "research_records" / EXPERIMENT / "critical_vs_all_analysis"
OUTPUT = HERE / "output" / "critical_vs_all"
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report, latest_file


def relative(path):
    return path.relative_to(ROOT).as_posix()


def plot(folder, summary, pairs):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.lines import Line2D
    if __package__:
        from .plots import STYLE
    else:
        from plots import STYLE

    rows = [r for r in summary if r["cohort"] == "new15"]
    rows = rows[1:] + rows[:1]
    with plt.rc_context({**STYLE, "font.size": 12}):
        fig, (diff, h) = plt.subplots(1, 2, figsize=(13, 7.2), sharey=True,
                                      gridspec_kw={"width_ratios": [1.65, 1]})
        try:
            fig.subplots_adjust(left=.115, right=.975, bottom=.16, top=.77, wspace=.13)
            fig.text(.045, .925, "GAで残す個体を選ぶとき、どの順序対を評価するか", fontsize=22, weight="bold")
            fig.text(.046, .86, "8問 × 15 seed　｜　各試行100,001評価　｜　両方式で同じ周期・回数のSAを使用", fontsize=14)
            full, limited, dark = "#1669a0", "#a94c18", "#203c4c"
            diff.set_title("最終Gapの対応差", loc="left", fontsize=15, weight="bold")
            h.set_title("探索中の集団H（全対で共通に測定）", loc="left", fontsize=15, weight="bold")
            diff.axvline(0, color="#798b91", lw=1)
            for i, row in enumerate(rows):
                problem = row["problem"]
                if problem != "ALL":
                    selected = [p for p in pairs if p["problem"] == problem and p["cohort"] == "new15"]
                    # seed順に等間隔の縦ずれを与え、同点の観測も表示する。
                    for j, pair in enumerate(selected):
                        offset = ((j * 7) % len(selected) - (len(selected)-1)/2) * .027
                        diff.scatter(float(pair["gap_diff_pt"]), i + offset, s=22, color="#99abb2", zorder=2)
                else:
                    for axis in (diff,h):
                        axis.axhspan(i-.44, i+.44, color="#e9f0f3", zorder=0)
                diff.plot([row["ci_low"],row["ci_high"]], [i,i], color=dark, lw=3.1, zorder=3)
                diff.scatter(row["diff"], i, marker="D", color=dark, s=43, zorder=4)
                h.plot([row["limited_h"],row["all_h"]], [i,i], color="#bdc9cd", lw=2.3)
                h.scatter(row["all_h"], i, color=full, s=49, zorder=3)
                h.scatter(row["limited_h"], i, marker="s", color=limited, s=37, zorder=3)
            diff.set_yticks(range(len(rows)), [r["problem"] if r["problem"]!="ALL" else "8問平均" for r in rows])
            diff.set_ylim(len(rows)-.45, -.6)
            for axis in (diff, h):
                axis.grid(axis="x", color="#dfe6e9", lw=.8)
                axis.spines["left"].set_visible(False)
                axis.spines["bottom"].set_color("#bcc9ce")
                axis.tick_params(axis="y", length=0)
            diff.set_xlabel("限定H − 全対H（ポイント）　　負：限定Hが良い ／ 正：全対Hが良い", labelpad=9)
            h.set_xlabel("40個体の機械順序エントロピー", labelpad=9)
            h.set_xlim(0, max(max(r["all_h"], r["limited_h"]) for r in rows)*1.08)
            fig.legend(handles=[Line2D([],[], ls="none",marker="o",color=full,label="全対H選抜"),
                                Line2D([],[], ls="none",marker="s",color=limited,label="限定H選抜")],
                       ncol=2, loc="lower right", bbox_to_anchor=(.972,.008), borderaxespad=0)
            fig.text(.048, .028, "左図：薄い点は各seed、ひし形は平均、横線は対応seedのブートストラップ95%区間。", fontsize=11)
            fig.savefig(folder / "paired_gap.png", dpi=160)
        finally:
            plt.close(fig)


def render_section(ui, folder=None):
    image = (folder / "paired_gap.png" if folder else latest_file(OUTPUT,"critical_vs_all","paired_gap.png"))
    if not image.is_file():
        return ""
    data = json.loads((SOURCE / "analysis.json").read_bytes())
    cohorts = {"new15":"今回の15 seed", "old5":"先行5 seed", "pooled20":"合わせて20 seed"}
    rows = data["summary"]
    primary = next(r for r in rows if r["problem"]=="ALL" and r["cohort"]=="new15")
    comparisons = []
    problems = []
    for row in rows:
        values = (f'{row["all_gap"]:.3f}', f'{row["limited_gap"]:.3f}', f'{row["diff"]:+.3f}',
                  f'[{row["ci_low"]:+.3f}, {row["ci_high"]:+.3f}]',
                  f'{row["all_wins"]} ／ {row["ties"]} ／ {row["limited_wins"]}')
        if row["problem"] == "ALL":
            comparisons.append((cohorts[row["cohort"]], row["n"], *values))
        elif row["cohort"] == "new15":
            problems.append((row["problem"], *values, f'{row["all_h"]:.5f}', f'{row["limited_h"]:.5f}'))
    headers = ("全対H Gap（%）", "限定H Gap（%）", "限定 − 全対（pt）", "平均差の95%区間（pt）", "全対勝／分／限定勝")
    ref = "configs/2026-12-08_critical_vs_all/protocol.md"
    manifest = "results/research_records/2026-12-08/critical_vs_all/manifest.json"
    return f"""<section id="critical-vs-all"><h2>GAの全対H選抜とクリティカル限定H選抜</h2>
<p><strong>今回の8問・各15 seedでは、全対Hを使うと平均最終Gapが{primary["diff"]:.3f}ポイント小さくなった。</strong>
全対Hが良かったのは問題平均で{primary["problems_all"]}問、限定Hが良かったのは{primary["problems_limited"]}問。
ta18jsでは全対Hの利点が大きく、la29では限定Hの平均Gapが小さかった。</p>
<p>どちらも40個体のGAで世代最良の1個体を残す。さらに2～5位、6～9位、10～13位から、既に選んだ個体に加えたときに順序エントロピーが最も大きくなる候補を1個体ずつ選ぶ。
全対Hは各機械上のすべてのジョブ対を評価する。限定Hは世代最良の工程表から、少なくとも1本のクリティカルパス上で同じ機械上の前後に隣接する対を取り出し、その対の順序を候補間で比較する。対象の対が空なら全対を使う。</p>
{ui.figure("左は同じ問題・seedでの最終Gapの差。右は両方式の40個体を同じ全対Hで測った探索中の平均。", relative(image))}
<h3>問題別の最終結果</h3><p>Gapは公開最適値からのメイクスパンの超過率。小さいほど良い。8問平均は各問題を等しく重み付けした。</p>
{ui.table(("問題",*headers,"集団H（全対選抜）","集団H（限定選抜）"),problems)}
<h3>先行5 seedとの照合</h3>
{ui.table(("対象","対応組",*headers), comparisons)}
<p>8問を固定し、各問内で同一seedの2方式を組にして復元抽出した。平均差の95%区間は20,000回のパーセンタイル区間。
問題別区間は多重比較未調整。先行5 seedと今回の15 seedは重複せず、20 seed欄は両方を合わせた参考値。</p>
<p>共通尺度で測った探索中の平均集団Hは全対H選抜 {primary["all_h"]:.5f}、限定H選抜 {primary["limited_h"]:.5f}。
各完了世代のSA反映後の40個体について、10,001評価から100,001評価に達するまで、各集団が保持された評価数で重み付けした。
現在の最長経路以外にある順序の違いも選抜に使うことで、集団全体に異なる順序が残りやすかったと解釈できる。局所解からの脱出回数は今回測定していない。</p>
<p>すべての試行でGAが64,401評価、SAが35,600評価（10世代ごとに200評価、計178回）。平均探索時間は全対H {primary["all_seconds"]:.3f}秒、限定H {primary["limited_seconds"]:.3f}秒。
6並列のバッチ全体は{data["timing"]["new15"]:.2f}秒。今回は評価数固定の比較。全対Hの120再実行は時間・実行環境を除く生ログが過去の記録と一致し、独立な標本には重ねて数えていない。</p>
<p class="links">{ui.download("問題・seed別の全160対応組（CSV）",relative(SOURCE/"paired.csv"))}
{ui.download("期間別・問題別の集計（CSV）",relative(SOURCE/"summary.csv"))}</p>
{ui.links([("事前の比較条件",ref),("実行一覧と設定",manifest),("全対Hの再実行対応表",relative(SOURCE/"reproduction.csv"))])}</section>"""


def main(argv=None):
    parser = JapaneseArgumentParser(description="全対Hとクリティカル限定Hの選抜結果を描画します。")
    parser.add_argument("--open", action="store_true", help="比較結果をブラウザーで開く")
    args = parser.parse_args(argv)
    if __package__:
        from . import research_overview as overview
    else:
        import research_overview as overview
    try:
        summary = json.loads((SOURCE/"analysis.json").read_bytes())["summary"]
        with (SOURCE/"paired.csv").open(encoding="utf-8-sig", newline="") as stream:
            pairs = list(csv.DictReader(stream))
        with dated_report(OUTPUT, "critical_vs_all", first_export=False) as (stage,target):
            plot(stage,summary,pairs)
            css = (HERE/"research_overview.css").read_text(encoding="utf-8")
            js = (HERE/"research_overview.js").read_text(encoding="utf-8")
            content = render_section(overview.Report(), stage)
            page = ('<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                    '<title>GAの全対H選抜とクリティカル限定H選抜</title><style>'+css+'</style></head><body>'
                    '<main class="wrap">'+content+'</main>'+overview.ZOOM_DIALOG+'<script>'+js+'</script></body></html>')
            (stage/"index.html").write_text(overview.for_directory(page,target),encoding="utf-8")
        overview.publish()
        print(f"全対Hと限定Hの比較：{target / 'index.html'}")
        if args.open:
            webbrowser.open((target/"index.html").as_uri())
    except (OSError, ValueError, KeyError) as error:
        print("全対Hと限定Hの比較図を生成できませんでした。" + format_error(error), file=sys.stderr)
        return 1
    return 0
