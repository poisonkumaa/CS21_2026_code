"""4条件の評価番号付き最良更新ログから、評価予算をそろえた補足図を作図する。"""
from __future__ import annotations

from bisect import bisect_right
import csv
from hashlib import sha256
from itertools import product
import json
from math import isclose
import os
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_json, write_json

DATE = "2026-11-25"
BASE = ROOT / "results/research_records" / DATE
DATA = BASE / "generation_trajectories"
FIG = ROOT / "visualizer/output/generation_trajectories" / DATE
METHODS = ("ga_entropy4","ga_random4","entropy4","random4")
TICKS = (40,100,200,500,*range(1001,100002,1000))


def check(condition, text):
    if not condition:
        raise ValueError(text)


def curve_data():
    factorial = read_json(BASE / "ga_sa_factorial/analysis.json")
    names, seeds = factorial["problems"], factorial["seeds"]
    with (BASE / "ga_sa_factorial/paired_blocks.csv").open(encoding="utf-8-sig", newline="") as f:
        outcomes = {(row["problem"],int(row["seed"])):row for row in csv.DictReader(f)}
    expected_pairs = set(product(names,seeds))
    check(len(names)==8 and len(seeds)==15 and set(outcomes)==expected_pairs,
          "4条件の8問題×15 seedの対応表を確認できません")
    seen = set()
    curves = {}
    hashes = {}
    budgets = {}
    for name, methods in (("ga_only_factorial", METHODS[:2]), ("all_pairs_extension", METHODS[2:])):
        directory = BASE / name
        manifest_file = directory / "manifest.json"
        manifest = read_json(manifest_file)
        check(manifest["run_count"]==240 and len(manifest["trial_plan"])==240, f"試行計画数の不一致 {name}")
        hashes[name]={"manifest_sha256":file_hash(manifest_file), "checked_raw_outputs":0}
        for trial in manifest["trial_plan"]:
            problem,seed,method = Path(trial["instance"]).stem, trial["seed"], trial["variant"]
            rid=trial["run_id"]
            key=(problem,seed,method)
            check(key not in seen and (problem,seed) in expected_pairs and method in methods, f"重複または予期しない条件 {rid}")
            seen.add(key)
            record=read_json(directory/(rid+".json"))
            original=(directory/"raw"/(rid+".json")).read_bytes()
            check(sha256(original).hexdigest()==record["run_metadata"]["raw_sha256"], f"原出力のSHA-256不一致 {name}/{rid}")
            raw=json.loads(original)
            ref=manifest["references"][problem]
            end=outcomes[problem,seed]
            check(ref["value"]==ref["lower_bound"]==ref["upper_bound"]==int(end["optimum"]) and ref["kind"]=="optimal"
                  and raw["instance"]["name"]==problem and raw["seed"]==seed and record["run_metadata"]["variant"]==method
                  and raw["status"]=="ok" and raw["result"]["termination_reason"]=="evaluation_limit"
                  and raw["result"]["makespan"]==int(end[method]) and raw["budget"]["evaluations"]==100001,
                  f"原出力の試行・終点が4条件比較と一致しません {name}/{rid}")
            expected=(100001,0,0) if method.startswith("ga_") else (64401,35600,178)
            actual=tuple(raw["budget"][k] for k in ("ga_evaluations","sa_evaluations","sa_calls"))
            check(actual==expected, f"GA・SAの配分が計画と異なります {rid}")
            budgets[method]=actual
            improvements=raw["best_improvements"]
            ev=[v["evaluations"] for v in improvements]
            ms=[v["makespan"] for v in improvements]
            check(ev[0]==1 and ev[-1]<=TICKS[-1] and all(a<b for a,b in zip(ev,ev[1:]))
                  and all(a>b for a,b in zip(ms,ms[1:])) and ms[-1]==int(end[method])
                  and improvements==record["best_improvements"], f"最良更新ログが不正です {name}/{rid}")
            curves[key]=[100*(ms[bisect_right(ev,t)-1]-ref["value"])/ref["value"] for t in TICKS]
            hashes[name]["checked_raw_outputs"]+=1
    check(seen==set(product(names,seeds,METHODS)), "対応する原ログが不足しています")
    metrics = {}
    for name in names:
        for method in METHODS:
            metrics[name,method]=[mean(c) for c in zip(*(curves[name,s,method] for s in seeds))]
            val=factorial["by_problem"][name]["conditions"][method]["gap"]
            check(isclose(metrics[name,method][-1], val, rel_tol=0, abs_tol=1e-12), f"問題別の最終Gapが前回と異なります {name}/{method}")
    for method in METHODS:
        metrics["overall",method]=[mean(c) for c in zip(*(metrics[n,method] for n in names))]
        val=factorial["overall"]["conditions"][method]["gap"]
        check(isclose(metrics["overall",method][-1],val,rel_tol=0,abs_tol=1e-12),f"総合平均Gapが前回と異なります {method}")
    for n,s in expected_pairs:
        check(len({curves[n,s,m][0] for m in METHODS})==1, f"同一seedの初期集団の最良値が異なります {n}/{s}")
    return names, metrics, budgets, hashes


def draw(metrics, stage):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib import font_manager
    from matplotlib.ticker import MultipleLocator
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    selected = next((x for x in ("BIZ UDPGothic","Yu Gothic","Meiryo","Noto Sans CJK JP") if x in fonts), "sans-serif")
    with plt.rc_context({"font.family": selected, "axes.unicode_minus": False, "svg.fonttype":"path",
                         "svg.hashsalt":"nov25-evaluation-budget", "xtick.labelsize":11, "ytick.labelsize":11}):
        fig, axes = plt.subplots(1, 2, figsize=(12, 6.1), sharey=True)
        fig.subplots_adjust(left=.072,right=.98,top=.78,bottom=.26,wspace=.10)
        x=[v/10000 for v in TICKS]
        fig.suptitle("同じ総評価回数で比べた最良解の推移",fontsize=20,x=.07,ha="left",y=.967,fontweight="bold")
        fig.text(.072,.855,"8問 × 各15 seed。各時点までの最良Gapを、問題内で平均してから8問を等重みにして集計。",
                 ha="left",fontsize=12)
        for j,(ax,group) in enumerate(zip(axes,(METHODS[:2],METHODS[2:]))):
            ax.set_title(("GAのみ","GA＋周期SA")[j],fontsize=15,weight="bold",pad=8)
            for method,color,style,label in zip(group,("#1764A0","#626A72"),("-","--"),("全対H選抜","同順位帯ランダム")):
                ys=metrics["overall",method]
                # 各点は更新ログを評価番号で参照した値。線は表示用に測定点を結ぶ。
                ax.plot(x,ys,color=color,ls=style,lw=2.4,label=label)
                ax.plot(x[-1],ys[-1],marker="o" if style=="-" else "s",ms=4.5,color=color,clip_on=False)
            ax.set_xlim(0,10.12)
            ax.set_xticks((0,2,4,6,8,10))
            ax.yaxis.set_major_locator(MultipleLocator(5))
            ax.set_ylim(bottom=5)
            ax.grid(axis="y",alpha=.22)
            ax.spines[["right","top"]].set_visible(False)
            ax.set_xlabel("総評価回数（万回）",fontsize=12)
            if j==0:
                ax.set_ylabel("探索開始からの最良Gap（%）",fontsize=12)
                ax.legend(loc="upper right",fontsize=11,frameon=False)
        for pos, group in zip((.072,.555),(METHODS[:2],METHODS[2:])):
            vals=[metrics["overall",m][-1] for m in group]
            fig.text(pos,.128,f"終了時　H {vals[0]:.3f}% ／ ランダム {vals[1]:.3f}%",fontsize=11,color="#232e33")
        fig.text(.072,.053,"終了時は100,001評価。GAのみは全評価をGAに使用。周期SAではGA 64,401評価・SA 35,600評価（178回）。",
                 fontsize=10.5,color="#475157")
        for ext in ("png","svg"):
            fig.savefig(stage/("appendix_evaluation_budget."+ext),dpi=165,
                        metadata={"Date":None} if ext=="svg" else None)
        plt.close(fig)


def generate(data, figure):
    started=perf_counter()
    data.mkdir(exist_ok=True,parents=True)
    figure.mkdir(exist_ok=True,parents=True)
    files={data:("evaluation_budget_means.csv","evaluation_budget_verification.json"),
           figure:("appendix_evaluation_budget.png","appendix_evaluation_budget.svg")}
    check(not any((f/n).exists() for f,ns in files.items() for n in ns),
          "既存の評価予算図または集計があります。未使用の出力先を指定してください。")
    names,metrics,budgets,hashes=curve_data()
    with TemporaryDirectory(dir=data) as d, TemporaryDirectory(dir=figure) as f:
        stage=Path(d)
        figstage=Path(f)
        with (stage/"evaluation_budget_means.csv").open("x",encoding="utf-8",newline="") as csvout:
            writer=csv.writer(csvout,lineterminator="\n")
            writer.writerow(("scope","problem","method","evaluations","n_problems","seeds_per_problem","best_gap_pct"))
            for group in ["overall", *names]:
                for method in METHODS:
                    for t, gap in zip(TICKS,metrics[group,method]):
                        writer.writerow(("overall" if group=="overall" else "problem","" if group=="overall" else group,
                                         method,t,8 if group=="overall" else 1,15,gap))
        draw(metrics,figstage)
        write_json(stage/"evaluation_budget_verification.json", {
            "date":DATE,"runs":480,"paired_blocks":120,"problems":names,"seeds_per_problem":15,
            "metric":"観測する総評価数以下で最後に更新された最良makespanのGap。問題内15 seed平均→8問等重み。",
            "checkpoints":TICKS,"sources":hashes,"sha256_factorial_analysis":file_hash(BASE/"ga_sa_factorial/analysis.json"),
            "sha256_factorial_blocks":file_hash(BASE/"ga_sa_factorial/paired_blocks.csv"),
            "method_budget_ga_sa_calls":budgets,"final_overall_gap_pct":{m:metrics["overall",m][-1] for m in METHODS},
            "final_matches_all_480_scores_and_32_problem_means":True,"initial_best_equal_in_all_120_blocks":True,
            "csv_sha256":file_hash(stage/"evaluation_budget_means.csv"),
            "figure_sha256":{p.name:file_hash(p) for p in figstage.iterdir()},
            "script_sha256":file_hash(Path(__file__)),"elapsed_seconds":perf_counter()-started})
        for folder,items in files.items():
            for n in items:
                os.link((stage if folder==data else figstage)/n,folder/n)


if __name__=="__main__":
    parser=JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=DATA,help="新規CSVと検証情報を保存するフォルダ")
    parser.add_argument("--figures",type=Path,default=FIG,help="新規の図を保存するフォルダ")
    args=parser.parse_args()
    try:
        generate(args.data,args.figures)
        print(f"480試行を評価番号で照合し、補足図を出力しました。{args.figures}")
    except (KeyError,OSError,TypeError,ValueError) as exc:
        sys.exit("補足図の集計または出力に失敗しました。"+format_error(exc))
