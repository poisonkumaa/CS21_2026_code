"""10万近傍を通して冷却した単独SAと世代交代型GA＋SAの最良Gapを比較する。"""
from __future__ import annotations

from bisect import bisect_right
import csv
from hashlib import sha256
from itertools import product
import json
import math
import os
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from common import file_hash, read_json, write_json
from nov25_generation_evaluation_budget import TICKS

GA = ROOT / "results/research_records/2026-11-25/all_pairs_extension"
SA = ROOT / "results/research_records/2026-11-26/standalone_sa_100k"
DATA = ROOT / "results/research_records/2026-11-26/sa_100k_figures"
FIG = ROOT / "visualizer/output/sa_100k_comparison/2026-11-26"
BUDGETS = (1, *TICKS)
METHODS = ("sa", "entropy4", "random4")
LABELS = ("単独SA", "GA＋SA・全対H選抜", "GA＋SA・同帯ランダム")
COLORS = ("#287048", "#1764A0", "#626A72")
MARKERS = ("D", "o", "s")
STYLES = ("-", "-", (0, (4, 2.4)))


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def read_curves(ga, sa):
    design = read_json(ga / "manifest.json")
    names = [Path(n).stem for n in design["experiment"]["instances"]]
    seeds = design["experiment"]["seeds"]
    levels = {n:design["difficulty_catalog"]["instances"][n]["difficulty"] for n in names}
    ensure(len(set(names)) == 8 and len(set(seeds)) == 15, "比較計画の8問・15 seedを確認できません。")
    curves, sources = {}, {}
    for source, variants in ((ga, METHODS[1:]), (sa, METHODS[:1])):
        manifest = read_json(source / "manifest.json")
        ensure(manifest["executable"]["sha256"] == design["executable"]["sha256"]
               and manifest["instances"] == design["instances"]
               and manifest["references"] == design["references"]
               and manifest["experiment"]["seeds"] == seeds, f"両実験の問題・seed・ソルバー・最適値が異なります。{source}")
        check_count = len(names)*len(seeds)*len(variants)
        ensure(manifest["run_count"] == len(manifest["trial_plan"]) == check_count, "マニフェストの試行数が一致しません。")
        for trial in manifest["trial_plan"]:
            name = Path(trial["instance"]).stem
            seed, variant, run = trial["seed"], trial["variant"], trial["run_id"]
            key = (name, seed, variant)
            ensure(name in names and seed in seeds and variant in variants and key not in curves,
                   f"試行に欠落または重複があります。{key}")
            ref = manifest["references"][name]
            optimum = ref["value"]
            record = json.loads((source/f"{run}.json").read_bytes())
            data = (source/"raw"/f"{run}.json").read_bytes()
            ensure(sha256(data).hexdigest() == record["run_metadata"]["raw_sha256"], f"原本の指紋が一致しません。{run}")
            raw = json.loads(data)
            expected_budget = (0, 100001, 1) if variant == "sa" else (64401, 35600, 178)
            budget = raw["budget"]
            ensure(ref["lower_bound"] == ref["upper_bound"] == optimum and raw["status"] == "ok"
                   and raw["instance"]["name"] == name and raw["seed"] == seed
                   and raw["result"]["termination_reason"] == "evaluation_limit"
                   and budget["evaluations"] == 100001 and tuple(budget[k] for k in
                       ("ga_evaluations","sa_evaluations","sa_calls")) == expected_budget,
                   f"対応関係または評価予算の不一致です。{key}")
            updates = raw["best_improvements"]
            ticks = [u["evaluations"] for u in updates]
            scores = [u["makespan"] for u in updates]
            ensure(ticks[0] == 1 and ticks[-1] <= BUDGETS[-1]
                   and all(a < b for a,b in zip(ticks,ticks[1:]))
                   and all(a > b for a,b in zip(scores,scores[1:]))
                   and scores[-1] == raw["result"]["makespan"] == record["result"]["makespan"]
                   and scores[-1] >= optimum and updates == record["best_improvements"],
                   f"最良解の更新履歴や最終値の不整合があります。{key}")
            curves[key] = [100*(scores[bisect_right(ticks, ev)-1]-optimum)/optimum for ev in BUDGETS]
        sources[source.name] = {"checked_runs": check_count, "manifest_sha256":file_hash(source/"manifest.json")}
    ensure(set(curves) == set(product(names,seeds,METHODS)), "8問×15 seed×3方式の組が揃いません。")
    aggregate = {}
    for n,m in product(names,METHODS):
        aggregate[n,m] = [mean(values) for values in zip(*(curves[n,s,m] for s in seeds))]
    for m in METHODS:
        aggregate["ALL",m] = [mean(values) for values in zip(*(aggregate[n,m] for n in names))]
    return names, levels, aggregate, sources


def draw(names, levels, curves, folder):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt, font_manager
    from matplotlib.lines import Line2D
    from matplotlib.ticker import MultipleLocator
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    selected = next((f for f in ("BIZ UDPGothic", "Yu Gothic", "Meiryo", "Noto Sans CJK JP") if f in fonts), "sans-serif")
    setting = {"font.family":selected, "axes.unicode_minus":False, "svg.fonttype":"path",
               "svg.hashsalt":"2026-11-26-sa100k", "axes.spines.right":False,
               "axes.spines.top":False, "xtick.labelsize":12, "ytick.labelsize":12}
    def save(fig, stem):
        fig.savefig(folder/(stem+".png"), dpi=175)
        fig.savefig(folder/(stem+".svg"), metadata={"Date":None})
        plt.close(fig)

    with plt.rc_context(setting):
        order = ["ALL", *names]
        figure = plt.figure(figsize=(12.8,7.2))
        grid = figure.add_gridspec(1,2,width_ratios=(1.87,1),left=.128,right=.986,bottom=.16,top=.775,wspace=.045)
        points = figure.add_subplot(grid[0,0])
        numbers = figure.add_subplot(grid[0,1],sharey=points)
        figure.text(.045,.94,"10万評価で得た最良解",fontsize=24,fontweight="bold",ha="left")
        figure.text(.045,.885,"既知最適値からの平均Gap（%）。各問題15 seed、8問平均は各問題を等重みに集計。",fontsize=13,ha="left")
        labels = ["8問平均",*(n+"  "+levels[n] for n in names)]
        points.set_yticks(range(len(order)),labels)
        points.set_ylim(len(order)-.5,-.55)
        points.axhspan(-.46,.45,color="#F0F4F5",zorder=0)
        numbers.axhspan(-.46,.45,color="#F0F4F5",zorder=0)
        points.get_yticklabels()[0].set_weight("bold")
        maximum = max(curves[n,m][-1] for n,m in product(order,METHODS))
        points.set_xlim(-.25, math.ceil(maximum/2)*2 + .4)
        points.xaxis.set_major_locator(MultipleLocator(2))
        points.grid(axis="x",color="#DBE2E7",lw=.8)
        points.set_axisbelow(True)
        for i,n in enumerate(order):
            for j,(m,col,mark) in enumerate(zip(METHODS,COLORS,MARKERS)):
                gap=curves[n,m][-1]
                points.scatter(gap,i+(j-1)*.17,s=51,marker=mark,c=col,edgecolors="white",linewidth=.5,zorder=2)
                numbers.text(j,i,f"{gap:.3f}",color=col,weight="bold" if i==0 else "normal",ha="center",va="center",fontsize=13)
        handles=[Line2D([],[],ls="none",marker=mark,color=col,markersize=7,label=label)
                 for mark,col,label in zip(MARKERS,COLORS,LABELS)]
        figure.legend(handles=handles,loc="upper left",bbox_to_anchor=(.037,.856),ncol=3,
                      frameon=False,handlelength=1,columnspacing=1.3,fontsize=12)
        points.tick_params(axis="y",length=0)
        points.set_xlabel("最良Gap（%、小さいほど良い）",fontsize=13)
        points.spines["left"].set_visible(False)
        numbers.set_xlim(-.5,2.51)
        numbers.set_xticks([]); numbers.tick_params(axis="y",left=False,labelleft=False)
        for spine in numbers.spines.values(): spine.set_visible(False)
        for i,(label,col) in enumerate(zip(("単独SA","全対H","ランダム"),COLORS)):
            numbers.text(i,1.018,label,transform=numbers.get_xaxis_transform(),color=col,ha="center",va="bottom",weight="bold",fontsize=13)
        figure.text(.045,.042,"終了時は初期化を含め100,001評価。単独SAは初期解1評価＋近傍100,000評価で1回の冷却を完了。",fontsize=11,color="#45545A")
        save(figure,"endpoint_by_problem")

        figure,axes=plt.subplots(1,2,figsize=(12.8,7.2),width_ratios=(1.74,1))
        figure.subplots_adjust(left=.079,right=.977,bottom=.19,top=.73,wspace=.16)
        figure.text(.047,.943,"評価回数と最良解の推移",fontsize=24,fontweight="bold",ha="left")
        figure.text(.047,.886,"同じ8問・各15 seed。各予算までに更新された最良Gapを、問題内で平均してから8問で平均した。",fontsize=13,ha="left")
        for ax,xmax,title in zip(axes,(100001,10001),("全期間","序盤1万評価を拡大")):
            displayed=[i for i,e in enumerate(BUDGETS) if 40 <= e <= xmax]
            xs=[BUDGETS[i]/10000 for i in displayed]
            for m,label,c,line in zip(METHODS,LABELS,COLORS,STYLES):
                ys=[curves["ALL",m][i] for i in displayed]
                ax.plot(xs,ys,lw=2.6,color=c,ls=line,label=label)
            ax.set_xlim(0,xmax/10000+.008*(xmax/10000))
            ax.set_xticks((0,2,4,6,8,10) if xmax==100001 else (0,.25,.5,.75,1))
            ax.set_title(title,pad=12,fontsize=17,weight="bold")
            ax.set_xlabel("総評価回数（万回）",fontsize=13)
            ax.grid(axis="y",color="#DBE2E7",lw=.8)
        fullmax=max(curves["ALL",m][1] for m in METHODS)
        lower=min(curves["ALL",m][-1] for m in METHODS)
        for ax in axes:
            ax.set_ylim(math.floor(lower/5)*5,math.ceil(fullmax/5)*5)
            ax.yaxis.set_major_locator(MultipleLocator(5))
        axes[0].set_ylabel("最良Gap（%）",fontsize=14)
        figure.legend(*axes[0].get_legend_handles_labels(),loc="upper left",bbox_to_anchor=(.037,.85),
                      ncol=3,frameon=False,fontsize=13,handlelength=2.5,columnspacing=1.8)
        figure.text(.047,.057,"図はGAの初期40個体を評価し終えた40評価から表示。単独SAも同じ評価番号の最良解を使用。",fontsize=11,color="#45545A")
        save(figure,"evaluation_trajectory")


def generate(ga, sa, data, figures):
    start=perf_counter()
    outputs=((data,("curve_means.csv","figure_checks.json")),
             (figures,("endpoint_by_problem.png","endpoint_by_problem.svg","evaluation_trajectory.png","evaluation_trajectory.svg")))
    for loc, files in outputs:
        loc.mkdir(parents=True,exist_ok=True)
        ensure(not any((loc/n).exists() for n in files), f"既存ファイルを保護するため新しい保存先を指定してください。{loc}")
    names,levels,curves,sources=read_curves(ga,sa)
    with TemporaryDirectory(dir=data) as d, TemporaryDirectory(dir=figures) as f:
        dpath,fpath=Path(d),Path(f)
        csv_path=dpath/"curve_means.csv"
        with csv_path.open("x",encoding="utf-8-sig",newline="") as dest:
            writer=csv.writer(dest)
            writer.writerow(("scope","problem","difficulty","method","evaluations","n_problems","seeds_per_problem","mean_best_gap_pct"))
            for name,m in product(("ALL",*names),METHODS):
                writer.writerows(("overall" if name=="ALL" else "problem",name,levels.get(name,""),m,t,
                                  8 if name=="ALL" else 1,15,gap) for t,gap in zip(BUDGETS,curves[name,m]))
        draw(names,levels,curves,fpath)
        checks={"verified_runs": 360, "paired_blocks":120, "source_manifests": sources, "checkpoints":list(BUDGETS),
                "series_rule":"公開最適値からの最良Gap。指定評価番号以下の最後の改善イベントを使用。問題内15 seed平均・8問等重み。",
                "plotted_from_evaluation":40,"end_mean_gap_pct":{m:curves["ALL",m][-1] for m in METHODS},
                "plot_csv_sha256":file_hash(csv_path),"figure_sha256":{p.name:file_hash(p) for p in fpath.iterdir()},
                "script_sha256":file_hash(Path(__file__)),"elapsed_seconds":perf_counter()-start}
        write_json(dpath/"figure_checks.json",checks)
        for (loc, files), stage in zip(outputs,(dpath,fpath)):
            for name in files: os.link(stage/name,loc/name)


def main(argv=None):
    parser=JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--ga",type=Path,default=GA,help="周期SA付きGAの試行フォルダ")
    parser.add_argument("--sa",type=Path,default=SA,help="単独SAの試行フォルダ")
    parser.add_argument("--data",type=Path,default=DATA,help="新規の数表保存先")
    parser.add_argument("--figures",type=Path,default=FIG,help="新規の図の保存先")
    args=parser.parse_args(argv)
    try:
        generate(args.ga,args.sa,args.data,args.figures)
    except (OSError,ValueError,KeyError) as error:
        print("単独SA比較図の作成に失敗しました。"+format_error(error),file=sys.stderr)
        return 1
    print(f"単独SA比較の数表と図を作成しました。{args.figures}")
    return 0


if __name__=="__main__":
    sys.exit(main())

