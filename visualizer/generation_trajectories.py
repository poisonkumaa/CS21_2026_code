"""全対Hと同じ順位帯の無作為選抜について、完了世代ごとの推移を集計・作図する。"""
from __future__ import annotations

import csv
import gzip
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error

DATA = ROOT / "results/research_records/2026-11-25/generation_trajectories"
FIG = ROOT / "visualizer/output/generation_trajectories/2026-11-25"
ORIGINAL = ROOT / "results/research_records/2026-11-25/all_pairs_extension"
METHODS = ("entropy4", "random4")
METHOD_LABELS = ("全対H選抜", "同順位帯ランダム")
COLORS = ("#1764A0", "#626A72")
DASHES = ("solid", (0, (4, 2.4)))
LAST = 1787
GEN = np.arange(LAST + 1)
CHECKPOINTS = (0, 1, 2, 5, 10, 15, 16, 20, 50, 100, 250, 500, 894, 1341, 1608, 1687, 1750, LAST)
PLOTS = ("slide14_overall", "slide15_examples", "appendix_all_gap", "appendix_all_h")


def load_series(source, manifest):
    names = [Path(p).stem for p in manifest["experiment"]["instances"]]
    seeds = manifest["experiment"]["seeds"]
    if len(names) != 8 or len(set(names)) != 8 or len(seeds) != 15:
        raise ValueError("予定の8問・15 seedを特定できません。")
    lookup = {r["run_id"]: (names.index(Path(r["instance"]).stem), seeds.index(r["seed"]), METHODS.index(r["variant"]))
              for r in manifest["trial_plan"]}
    if len(lookup) != 240 or len(set(lookup.values())) != 240 or len(set(seeds)) != 15:
        raise ValueError("問題・seed・方式の組に欠落または重複があります。")
    data = np.full((8,15,2,LAST+1,2), np.nan)
    term = np.full((8,15,2,2), np.nan)
    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = lookup[row["run_id"]]
            name = names[key[0]]
            g = int(row["completed_generations"])
            if (row["problem"] != name or int(row["seed"]) != seeds[key[1]] or
                    row["method"] != METHODS[key[2]] or int(row["optimum"]) != manifest["references"][name]["value"]):
                raise ValueError("世代履歴とマニフェストが一致しません。")
            values = (float(row["best_gap_pct"]), float(row["population_h"]))
            if row["phase"] == "terminal_partial":
                if g != LAST or np.isfinite(term[key][0]):
                    raise ValueError("途中世代の終端に不足、重複または世代番号違いがあります。")
                term[key] = values
            else:
                if (not 0 <= g <= LAST or int(row["generation"]) != g or
                        row["phase"] != ("initial" if g == 0 else "post_generation") or
                        np.isfinite(data[key][g,0])):
                    raise ValueError("完了世代の履歴に不正な番号または重複があります。")
                data[key][g] = values
    if not np.isfinite(data).all() or not np.isfinite(term).all() or (np.diff(data[...,0],axis=-1) > 1e-10).any():
        raise ValueError("世代履歴に欠損または最良Gapの増加があります。")
    if not np.array_equal(data[:,:,0,0], data[:,:,1,0]):
        raise ValueError("同じ問題・seedの初期状態が方式間で異なります。")
    return names, seeds, data, term


def first_true(mask):
    idx = np.flatnonzero(mask)
    return int(idx[0]) if idx.size else None


def first_uninterrupted(mask):
    if not mask[-1]:
        return None
    neg = np.flatnonzero(~mask)
    return int(neg[-1]) + 1 if neg.size else 0


def scope_metrics(a, end):
    # a の軸は問題・seed・方式・世代・指標。最初にseed平均、その後に問題平均を求める。
    curve = a.mean(axis=1).mean(axis=0)
    paired = a[:,:,0] - a[:,:,1]
    diff = paired.mean(axis=1).mean(axis=0)
    eps = 1e-12
    signs = {}
    for col, name in enumerate(("best_gap_pct","population_h")):
        matrix = paired[...,col]
        signs[name] = [np.sum(m,axis=(0,1)) for m in (matrix < -eps, np.abs(matrix) <= eps, matrix > eps)]
    def trend_stats(field):
        line = diff[:,field]
        return {"first_lower": first_true(line < -eps), "first_higher": first_true(line > eps),
                "lower_through_last_from": first_uninterrupted(line < -eps),
                "higher_through_last_from": first_uninterrupted(line > eps),
                "lower_generations": int((line < -eps).sum()), "equal_generations": int((abs(line)<=eps).sum()),
                "higher_generations": int((line > eps).sum())}
    def checkpoint(g):
        return {"generation":g, **{method: {"mean_best_gap_pct":float(curve[j,g,0]),"mean_population_h":float(curve[j,g,1])}
                                  for j,method in enumerate(METHODS)},
                "best_gap_diff_pp":float(diff[g,0]), "population_h_diff":float(diff[g,1]),
                "paired_h_lower_equal_higher":[int(z[g]) for z in signs["population_h"]]}
    changes = {}
    for start in (894,1341,1608,1687,1750):
        gain = a[:,:,:,start,0] - a[:,:,:,-1,0]
        changes[str(start)] = {
            method:{"trials_strictly_improved":int((gain[:,:,j] > eps).sum()),
                    "mean_gap_reduction_pp":float(gain[:,:,j].mean())}
            for j,method in enumerate(METHODS)}
    metrics = {
        "problems":a.shape[0], "seeds_per_problem":a.shape[1],
        "paired_blocks":a.shape[0]*a.shape[1], "checkpoints":[checkpoint(g) for g in CHECKPOINTS],
        "overall_sign_by_generation_h_minus_random":{
            "best_gap_pct":trend_stats(0), "population_h":trend_stats(1)},
        "pairs_h_lower_at_least_one_generation_after_initial":int((paired[:,:,1:,1] < -eps).any(axis=-1).sum()),
        "pairs_h_higher_at_least_one_generation_after_initial":int((paired[:,:,1:,1] > eps).any(axis=-1).sum()),
        "pairs_h_higher_every_generation_after_initial":int((paired[:,:,1:,1] > eps).all(axis=-1).sum()),
        "strict_improvement_from_generation_to_last":changes,
        "terminal_partial_new_best_count":{m:int((end[:,:,j,0] < a[:,:,j,-1,0]-eps).sum())
                                           for j,m in enumerate(METHODS)}
    }
    return curve, diff, signs, metrics


def save_data(out, names, seeds, a, term):
    out.mkdir(exist_ok=True, parents=True)
    settings = {
        "methods":list(METHODS), "problems":names, "seeds":seeds, "last_complete_generation":LAST,
        "method_difference":"全対H選抜−同順位帯ランダム。最良Gapが負なら全対H選抜の方が良い。",
        "weighting":"固定した各問題の15 seedを平均し、次に対象問題を等重み平均。",
        "scope_of_lines":"世代0と完了世代。SA実施世代ではSA後。部分的な最後の29個の子は別の終端観測。",
        "crossing_rule":"記述的な平均曲線の符号。浮動小数の同点許容差1e-12。多時点の統計的検定は行わない。"
    }
    with gzip.open(out/'generation_means.csv.gz', 'xt', encoding="utf-8", newline="") as means, \
            gzip.open(out/'paired_generation_signs.csv.gz','xt',encoding='utf-8', newline='') as counts:
        m = csv.writer(means)
        m.writerow(["scope","problem","method","completed_generations","n_problems","seeds_per_problem","n_trials",
                    "mean_best_gap_pct","mean_population_h"])
        c = csv.writer(counts)
        c.writerow(["scope","problem","completed_generations","n_pairs","best_gap_diff_pp","n_gap_lower",
                    "n_gap_equal","n_gap_higher","population_h_diff","n_h_lower","n_h_equal","n_h_higher"])
        curves={}
        for i,key in enumerate(["ALL",*names]):
            sa,se = (a,term) if i==0 else (a[i-1:i],term[i-1:i])
            curve, diff, signs, one = scope_metrics(sa,se)
            scope = "overall" if key=="ALL" else "problem"
            settings.setdefault("groups",{})[key] = one
            curves[key]=curve
            n=one["paired_blocks"]
            for g in range(LAST+1):
                for j,method in enumerate(METHODS):
                    m.writerow([scope,key,method,g,sa.shape[0],len(seeds),n,*curve[j,g]])
                c.writerow([scope,key,g,n,diff[g,0],*[x[g] for x in signs["best_gap_pct"]],diff[g,1],
                            *[x[g] for x in signs["population_h"]]])
    with (out/"curve_findings.json").open("x",encoding="utf-8") as fh:
        json.dump(settings,fh,indent=2,ensure_ascii=False,allow_nan=False)
    return curves


def set_style():
    installed = {f.name for f in font_manager.fontManager.ttflist}
    font = next((f for f in ("BIZ UDPGothic","Yu Gothic","Meiryo","Noto Sans CJK JP") if f in installed), "sans-serif")
    matplotlib.rcParams.update({"font.family":font,"font.size":13,"savefig.facecolor":"white",
        "axes.spines.top":False,"axes.spines.right":False,"axes.edgecolor":"#82909C","axes.linewidth":0.8,
        "axes.labelcolor":"#1D303E","xtick.color":"#253746","ytick.color":"#253746","axes.unicode_minus":False,
        "legend.frameon":False,"svg.fonttype":"path","path.simplify":False,"xtick.major.size":3,"ytick.major.size":3})


def draw(ax, curves, field, until=LAST, y_min=None, y_max=None, small=False):
    for j in (1,0):
        ax.plot(GEN[:until+1],curves[j,:until+1,field],color=COLORS[j],ls=DASHES[j],
                linewidth=(1.65 if small else 2.15) if j==0 else (1.7 if small else 2.2))
    ax.set_xlim(0,until)
    ax.set_xticks(([0,500,1000,1500,LAST] if until==LAST else [0,10,20,30,40,50]))
    ax.grid(axis="y",color="#DDE3E8",linewidth=.7)
    ax.set_axisbelow(True)
    if y_min is not None:
        ax.set_ylim(y_min,y_max)
    if field==1:
        ax.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%.2f"))
    ax.tick_params(labelsize=10.5 if small else 12.5)


def legend(fig):
    handles=[Line2D([],[],color=COLORS[j],lw=2.8,ls=DASHES[j],label=METHOD_LABELS[j]) for j in range(2)]
    fig.legend(handles=handles,loc="upper center",bbox_to_anchor=(.5,.997),ncol=2,
               handlelength=3,handletextpad=.55,columnspacing=2.8,borderaxespad=0,fontsize=14.5)


def save(fig, out, name):
    for ext in ("png","svg"):
        dest=out/(name+"."+ext)
        if dest.exists():
            raise FileExistsError(f"図が既に存在します。{dest}")
        fig.savefig(dest,dpi=172)
    plt.close(fig)


def plot(out, curves, names):
    set_style()
    out.mkdir(exist_ok=True, parents=True)
    fig, axs = plt.subplots(2,2,figsize=(11.35,6.05),gridspec_kw={"width_ratios":[2.08,1]},sharex="col")
    legend(fig)
    fig.subplots_adjust(left=.092,right=.980,bottom=.123,top=.840,hspace=.28,wspace=.20)
    for col,until in enumerate((LAST,50)):
        axs[0,col].set_title("全期間" if col==0 else "最初の50世代を拡大",fontsize=15,pad=7)
        draw(axs[0,col],curves["ALL"],0,until,8,27)
        draw(axs[1,col],curves["ALL"],1,until,0,.35)
        axs[1,col].set_xlabel("完了世代数",fontsize=14)
    axs[0,0].set_ylabel("最良Gap（%）",fontsize=14)
    axs[1,0].set_ylabel("集団H",fontsize=14)
    save(fig,out,"slide14_overall")

    fig,axs=plt.subplots(2,2,figsize=(11.35,6.05),sharex="col")
    fig.subplots_adjust(left=.094,right=.975,bottom=.123,top=.835,hspace=.28,wspace=.18)
    legend(fig)
    for j,name in enumerate(("ta20js","la23")):
        axs[0,j].set_title(name,fontsize=18,fontweight="bold",pad=6)
        draw(axs[0,j],curves[name],0,y_min=10 if j==0 else 0,y_max=30 if j==0 else 20)
        draw(axs[1,j],curves[name],1,y_min=0,y_max=.40)
        axs[1,j].set_xlabel("完了世代数",fontsize=14)
    axs[0,0].set_ylabel("最良Gap（%）",fontsize=14)
    axs[1,0].set_ylabel("集団H",fontsize=14)
    save(fig,out,"slide15_examples")

    for field,name in enumerate(("appendix_all_gap","appendix_all_h")):
        fig,axs=plt.subplots(4,2,figsize=(11,10.5),sharex="col",sharey=True)
        fig.subplots_adjust(left=.09,right=.98,bottom=.082,top=.920,hspace=.46,wspace=.13)
        legend(fig)
        if field==0:
            ylim=(0,5*np.ceil(max(curves[n][:,0,0].max() for n in names)/5))
        else:
            ylim=(0,.4)
        for ax,prob in zip(axs.flat,names,strict=True):
            ax.set_title(prob,fontsize=14,fontweight="bold",loc="left",pad=3)
            draw(ax,curves[prob],field,y_min=ylim[0],y_max=ylim[1],small=True)
        fig.supylabel("最良Gap（%）" if field==0 else "集団H",x=.012,fontsize=15)
        fig.supxlabel("完了世代数",y=.014,fontsize=15)
        save(fig,out,name)


def main(argv=None):
    parser=JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=DATA/"base_history.csv.gz",help="検証済みの世代履歴CSV.gz")
    parser.add_argument("--manifest",type=Path,default=ORIGINAL/"manifest.json",help="11月25日の240試行のマニフェスト")
    parser.add_argument("--data-dir",type=Path,default=DATA,help="集約CSV・解析JSONの新規保存先")
    parser.add_argument("--output-dir",type=Path,default=FIG,help="PNG・SVGの新規保存先")
    args=parser.parse_args(argv)
    try:
        targets=[args.data_dir/n for n in ("generation_means.csv.gz","paired_generation_signs.csv.gz","curve_findings.json")]
        targets.extend(args.output_dir/(n+"."+ext) for n in PLOTS for ext in ("png","svg"))
        if any(p.exists() for p in targets):
            raise ValueError("既存出力があります。再集計には --data-dir と --output-dir で新しい保存先を指定してください。")
        manifest=json.loads(args.manifest.read_text(encoding="utf-8"))
        names,seeds,a,end=load_series(args.source,manifest)
        curves=save_data(args.data_dir,names,seeds,a,end)
        plot(args.output_dir,curves,names)
        print(f"240試行、完了1,787世代および初期世代を集計しました。{args.output_dir}")
        return 0
    except (OSError,ValueError,KeyError) as exc:
        print("世代推移の集計・作図に失敗しました。"+format_error(exc),file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
