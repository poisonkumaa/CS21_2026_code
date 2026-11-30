"""40個体の機械順序エントロピーを、工程表2個体間の不一致に換算して可視化する。"""
from __future__ import annotations

import csv
import gzip
import json
import math
from pathlib import Path
import sys
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "visualizer"
OUTPUT = HERE / "output" / "entropy_scale"
GEN = ROOT / "results/research_records/2026-11-25/generation_trajectories"
REPLAY = ROOT / "results/research_records/2026-11-30/entropy_scale_replay/runs.csv"
METHODS = ("entropy4", "random4")
LABELS = ("全対H選抜", "同順位帯ランダム")
BLUE, GRAY = "#1764A0", "#636d76"
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report, latest_file


def relative(path):
    return path.relative_to(ROOT).as_posix()


def analyze():
    import numpy as np

    findings = json.loads((GEN / "curve_findings.json").read_text(encoding="utf-8-sig"))
    names, seeds = findings["problems"], findings["seeds"]
    last = findings["last_complete_generation"]
    population = 40
    k = np.arange(population // 2 + 1)
    p = k / population
    bits = np.zeros(len(k))
    bits[1:] = -p[1:] * np.log2(p[1:]) - (1 - p[1:]) * np.log2(1 - p[1:])
    disagree = k * (population - k) / math.comb(population, 2)
    feature_counts = {}
    for name in names:
        instance = json.loads((ROOT / f"benchmarks-main/jobshop/instances/json/{name}.json").read_text(encoding="utf-8-sig"))
        feature_counts[name] = instance["machines"] * math.comb(instance["jobs"], 2)
    grouped = {}
    with REPLAY.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            name, seed, method = row["problem"], int(row["seed"]), row["method"]
            key = (name, seed, method)
            if key in grouped or name not in names or seed not in seeds or method not in METHODS or int(row["generation"]) != last:
                raise ValueError(f"観測の問題・seed・方式・世代が不正です：{key}")
            counts = np.array([int(row[f"minority_{i}"]) for i in k])
            if np.any(counts < 0) or counts.sum() != feature_counts[name] or int(row["features"]) != counts.sum():
                raise ValueError(f"機械・ジョブ対の総数が一致しません：{key}")
            dist = counts / counts.sum()
            h = float(dist @ bits)
            prob = float(dist @ disagree)
            if abs(h - float(row["entropy"])) > 1e-9 or abs(prob - float(row["disagreement"])) > 1e-9:
                raise ValueError(f"Hまたは不一致率を票数から再現できません：{key}")
            grouped[key] = (h, prob * 1000, prob * counts.sum(), (1 - dist[0]) * 100,
                            dist[0] * 100, dist[1] * 100, dist[2:6].sum() * 100, dist[6:].sum() * 100)
    if len(grouped) != len(names) * len(seeds) * len(METHODS):
        raise ValueError("全8問・15 seed・2方式の観測が揃っていません。")
    metrics = ("h", "per_1000", "pairs_per_schedule", "variable_pct", "unanimous_pct", "minority_1_pct", "minority_2_5_pct", "minority_6_20_pct")
    values = np.array([[[grouped[name, seed, m] for m in METHODS] for seed in seeds] for name in names])
    rows = {}
    for name, mean in [("ALL", values.mean(axis=1).mean(axis=0)), *zip(names, values.mean(axis=1))]:
        rows[name] = {m: dict(zip(metrics, mean[i].tolist())) for i, m in enumerate(METHODS)}
        ck = findings["groups"][name]["checkpoints"][-1]
        if any(abs(rows[name][m]["h"] - ck[m]["mean_population_h"]) > 1e-9 for m in METHODS):
            raise ValueError(f"旧記録と再生集団の最終世代Hが一致しません：{name}")
    # 各問題内で、同じseedの2方式の差をひとまとまりにして再標本化する。
    diffs = values[:, :, 0, 1] - values[:, :, 1, 1]
    rng = np.random.default_rng(20261130)
    reps = np.zeros(20000)
    for row in diffs:
        reps += rng.choice(row, (len(reps), len(seeds)), replace=True).mean(axis=1) / len(names)

    late = {m: [] for m in METHODS}
    with gzip.open(GEN / "generation_means.csv.gz", "rt", encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if row["scope"] == "overall" and 894 <= int(row["completed_generations"]) <= last:
                late[row["method"]].append(float(row["mean_population_h"]))
    return dict(names=names, seeds=seeds, generation=last, features=feature_counts, rows=rows,
                n_runs=len(grouped), initial_h=findings["groups"]["ALL"]["checkpoints"][0]["entropy4"]["mean_population_h"],
                late_range={m: [min(v), max(v)] for m,v in late.items()},
                diff_per_1000_ci95=np.quantile(reps, [.025, .975]).tolist(),
                positive_pairs=int(np.sum(diffs > 0)), negative_pairs=int(np.sum(diffs < 0)))


def plot_observations(out, data):
    import matplotlib
    matplotlib.use("Agg")
    import numpy as np
    from matplotlib import pyplot as plt, font_manager
    from matplotlib.lines import Line2D

    fonts = {f.name for f in font_manager.fontManager.ttflist}
    font = next((f for f in ("BIZ UDPGothic", "Yu Gothic", "Meiryo", "Noto Sans CJK JP") if f in fonts), "sans-serif")
    style = {"font.family": font, "axes.unicode_minus":False, "svg.hashsalt":"20261130-entropy-scale",
             "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False, "font.size":12}
    rows = data["rows"]
    order = ["ALL", *data["names"]]
    with plt.rc_context(style):
        fig, axes = plt.subplots(1, 2, figsize=(12.6, 6.8), sharey=True)
        fig.subplots_adjust(left=.115, right=.965, bottom=.17, top=.79, wspace=.17)
        a,b = (rows["ALL"][m] for m in METHODS)
        fig.text(.035,.956, f'2個体の順序が異なるのは、1,000対あたり {a["per_1000"]:.1f} 対と {b["per_1000"]:.1f} 対',
                 fontsize=20, weight="bold", color="#172e3a")
        fig.text(.036,.900, "完了第1,787世代　｜　8問 × 15 seed、各試行の40個体を比較", fontsize=13)
        fig.legend(handles=[Line2D([],[],color=BLUE,marker="o",linestyle="None",markersize=9,label=LABELS[0]),
                            Line2D([],[],color=GRAY,marker="D",linestyle="None",markersize=7,label=LABELS[1])],
                   loc="upper right", bbox_to_anchor=(.979,.922), frameon=False, ncol=2, columnspacing=1.0)
        positions = np.arange(len(order))[::-1]
        labels = ["8問平均", *data["names"]]
        axes[0].set_yticks(positions, labels)
        for ax, key, title, unit, fmt in zip(axes, ("h","per_1000"),
                ("集団内の順序エントロピー", "異なる2個体の順序不一致"),
                ("H（ビット／機械・ジョブ対）","順序が異なる対の数（1,000対あたり）"), (".4f",".1f")):
            ax.set_title(title, fontsize=15, loc="left", pad=10, weight="bold")
            ax.set_xlabel(unit, labelpad=8)
            ax.axhspan(7.54,8.44,color="#e7f0f4",zorder=0)
            upper = max(rows[n][m][key] for n in order for m in METHODS)
            ax.set_xlim(0, upper * 1.22)
            ax.set_ylim(-.58,8.47)
            ax.tick_params(axis="y", length=0)
            ax.grid(axis="x",color="#dde3e5", lw=.8)
            for y,name in zip(positions,order):
                h,r = (rows[name][m][key] for m in METHODS)
                ax.plot([r,h],[y,y],color="#a7b6bc",lw=1.6,zorder=2)
                for x,color,mark in ((r,GRAY,"D"),(h,BLUE,"o")):
                    ax.plot(x,y,marker=mark,ms=7,color=color,zorder=3)
                if name=="ALL":
                    ax.annotate(format(r,fmt),(r,y),xytext=(-7,0),textcoords="offset points",ha="right",va="center",color=GRAY,weight="bold")
                    ax.annotate(format(h,fmt),(h,y),xytext=(7,0),textcoords="offset points",ha="left",va="center",color=BLUE,weight="bold")
        fig.text(.035,.043,"各機械で2つのジョブのどちらが先かを比較。各試行で異なる2個体の780通りを数え、問題内の15 seed、次に8問を等重みで平均。",fontsize=10.5)
        for ext in ("png","svg"):
            fig.savefig(out/f"entropy_scale_observed.{ext}", dpi=175, metadata={"Date":None} if ext=="svg" else {})
        plt.close(fig)


def render_section(ui, folder=None):
    if folder is None:
        metrics = latest_file(OUTPUT, "entropy_scale", "metrics.json")
        if not metrics.is_file():
            return ""
        folder = metrics.parent
    d = ui.json(relative(folder/"metrics.json"))
    rows = d["rows"]
    h,r = (rows["ALL"][m] for m in METHODS)
    example = rows["ta20js"]
    low,high = d["diff_per_1000_ci95"]
    verification = ui.json(relative(REPLAY.with_name("verification.json")))
    table = []
    for n in d["names"]:
        a,b = (rows[n][m] for m in METHODS)
        table.append((n, f'{d["features"][n]:,}', f'{a["h"]:.5f}', f'{b["h"]:.5f}', f'{a["per_1000"]:.2f}', f'{b["per_1000"]:.2f}', f'{a["pairs_per_schedule"]:.1f}', f'{b["pairs_per_schedule"]:.1f}'))
    bins = []
    for name, key in (("40 対 0（全員一致）","unanimous_pct"),("39 対 1","minority_1_pct"),
                      ("少数側が2～5個体","minority_2_5_pct"),("少数側が6～20個体","minority_6_20_pct")):
        bins.append((name,f'{h[key]:.2f}%',f'{r[key]:.2f}%'))
    hl,rl = (d["late_range"][m] for m in METHODS)
    return f"""<section id="entropy-scale"><h2>H＝0.0449は、工程表でどれくらいの違いか</h2>
<p>同じ試行の40個体から異なる2個体を選び、ある機械でジョブAとBの処理順が入れ替わっているかを数えた。
第1,787世代の<strong>1,000個の機械・ジョブ対あたりの平均不一致数は、全対H選抜で{h['per_1000']:.2f}対、同順位帯ランダムで{r['per_1000']:.2f}対</strong>だった。
差は{h['per_1000']-r['per_1000']:+.2f}対（対応差の95%区間 {low:+.2f} ～ {high:+.2f}対）。</p>
{ui.figure("第1,787世代の実測。左は集団のH、右は2個体間の処理順序の不一致。いずれも各問題は15 seedの平均。",relative(folder/"entropy_scale_observed.png"))}
<p>全対H選抜のHは{h['h']:.5f}、ランダムは{r['h']:.5f}（{h['h']/r['h']:.2f}倍）。
40個体が全員同じ順序だった機械・ジョブ対はそれぞれ{h['unanimous_pct']:.1f}%、{r['unanimous_pct']:.1f}%で、どちらの集団も大半の処理順序を共有していた。
例えばta20jsでは、15機械 × 190ジョブ対＝2,850対のうち、2個体間で異なったのは平均{example['entropy4']['pairs_per_schedule']:.1f}対と{example['random4']['pairs_per_schedule']:.1f}対だった。</p>
<p>0.0449は最終完了世代の値。初期集団のHは両方式とも{d['initial_h']:.4f}で、第894～1,787世代の8問平均はH選抜が{hl[0]:.4f}～{hl[1]:.4f}、ランダムが{rl[0]:.4f}～{rl[1]:.4f}の範囲で推移した。</p>
<h3>1対のHは、40個体の多数派と少数派の人数で決まる</h3>
<p>全員がA→Bならその対は0ビット。A→BとB→Aが20個体ずつなら1ビット。実験のHは全機械・全ジョブ対の平均なので、同じHでもどの対が何個体に分かれたかには複数の可能性がある。下図の範囲は40個体の票数から導いた理論上の上下限。</p>
{ui.figure("1つの機械・ジョブ対の投票例と、平均Hだけから計算できる順序不一致率の範囲。",relative(folder/"entropy_scale_examples.png"))}
<details><summary>実測した40個体の票の割れ方と8問別の値</summary>
{ui.table(("1対の票数内訳","全対H選抜","同順位帯ランダム"),bins)}
{ui.table(("問題","対の総数","H選抜 H","ランダム H","H選抜 対/千","ランダム 対/千","H選抜 不一致対数","ランダム 不一致対数"),table)}
</details><details><summary>数え方・元の試行との照合・95%区間</summary>
<p>1対で少数側が k 個体のとき、異なる順序を持つ2個体の組は k(40−k) 通り。これを全組数780で割ると、その対の不一致率になる。各機械上の全ジョブ対について率を平均した。
Hは同じ票から p=k/40 として −p log₂ p − (1−p) log₂(1−p) を平均した。1,000対あたりの数は問題規模の異なる8問を比べるための換算値。</p>
<p>既存の240試行を同じ条件で再生し、最後まで完了した第1,787世代の集団40個体を数えた。8並列での再生・照合には{verification["wall_seconds"]:.1f}秒かかった。7観測世代で票数から求めたHと元ログを照合した。各問題の15 seedを平均し、次に8問を等重みで平均した。95%区間は8問を固定し、各問題で対応するseedを復元抽出した20,000回のパーセンタイル区間。元の240試行への観測追加である。</p></details>
<p class="links">{ui.download("方式別・問題別の実測値（CSV）",relative(folder/"comparison.csv"))}
{ui.download("全240試行の票数と不一致率（CSV）",relative(REPLAY))}</p>
{ui.links([("元の世代別集計",relative(GEN/"curve_findings.json")),("票数の照合・計算時間",relative(REPLAY.with_name("verification.json"))),("7観測世代の票数",relative(REPLAY.with_name("checkpoints.csv")))])}</section>"""


def main(argv=None):
    parser = JapaneseArgumentParser(description="再生した40個体の順序から、Hと2個体間の不一致を図にします。")
    parser.add_argument("--open",action="store_true",help="作成した図の解説をブラウザーで開く")
    args = parser.parse_args(argv)
    if __package__:
        from . import research_overview as overview
        from .entropy_scale_examples import plot_examples
    else:
        import research_overview as overview
        from entropy_scale_examples import plot_examples
    try:
        d = analyze()
        with dated_report(OUTPUT, "entropy_scale", first_export=False) as (out,target):
            (out/"metrics.json").write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8")
            with (out/"comparison.csv").open("w",encoding="utf-8-sig",newline="") as stream:
                writer=csv.writer(stream)
                writer.writerow(["problem","method","features",*d["rows"]["ALL"]["entropy4"].keys()])
                for name, methods in d["rows"].items():
                    for method, metrics in methods.items():
                        writer.writerow([name,method,d["features"].get(name,""),*metrics.values()])
            plot_observations(out,d)
            plot_examples(out, *(d["rows"]["ALL"][m]["h"] for m in METHODS))
            body = render_section(overview.Report(),out)
            css = (HERE/"research_overview.css").read_text(encoding="utf-8")
            page = ('<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<title>H＝0.0449の読み方｜JSSP実験</title><style>'+css+'</style></head><body>'
                    '<main class="wrap">'+body+'</main></body></html>')
            (out/"index.html").write_text(overview.for_directory(page,target),encoding="utf-8")
        overview.publish()
        print(f"順序の違いを示す図と解説：{target / 'index.html'}")
        if args.open:
            webbrowser.open((target/"index.html").as_uri())
    except (ValueError,OSError,KeyError) as error:
        print(f"エントロピーの図を作成できませんでした：{format_error(error)}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())

