"""既存対照の生ログを全件再照合し、別8問の移行検証を集計する。"""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from itertools import product
from pathlib import Path
from statistics import mean, median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from analyze_elite_selection import analyze_trial
from common import read_instance, chromosome_errors, success_errors

SOURCE = ROOT/"results/research_records/2026-11-24/friday_critical_transfer"
OLD = ROOT/"results/research_records/2026-11-24/friday_new_instances"
CONFIG = ROOT/"configs/2026-11-24_friday_critical_transfer"
METHODS = ("critical4","entropy4","random4")
NAMES = ("限定H","全対H","同帯ランダム")
INSTANCES = ("ta10js","la23","la29","dmu08","ta20js","ta18js","yn3","ta22js")
LEVELS = ("toy","toy","easy","easy","medium","medium","hard","hard")
SEEDS = set(range(2026112700,2026112705))
OVERALL = "8問全体"
IGNORED_KEYS = {"elapsed_seconds","process_seconds","ga_seconds","sa_seconds","elapsed_seconds_after",
                "elapsed_seconds_before","duration_seconds","environment"}

def read(path):
    return json.loads(path.read_bytes())

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def without_runtime(obj):
    if isinstance(obj,list):
        return [without_runtime(x) for x in obj]
    if isinstance(obj,dict):
        return {k:without_runtime(v) for k,v in obj.items() if k not in IGNORED_KEYS}
    return obj

def plot(pairs, png):
    font=Path("C:/Windows/Fonts/meiryo.ttc")
    if font.exists():
        font_manager.fontManager.addfont(str(font))
        plt.rcParams["font.family"]=font_manager.FontProperties(fname=str(font)).get_name()
    fig, axes=plt.subplots(1,2,figsize=(9.4,5.3),sharex=True,sharey=True)
    for ax,control,label in zip(axes,METHODS[1:],NAMES[1:]):
        ax.axvline(0,color="#56626d",linewidth=1)
        ax.grid(axis="x",alpha=.15)
        ax.set_title("対 " + label)
        for y,name in enumerate(INSTANCES):
            ds=[p["gap_delta"][control] for p in pairs if p["instance"]==name]
            ax.scatter(ds,[y+(s-2)*.063 for s in range(5)],s=26,color="#477f99",label="各seed" if y==0 else None)
            ax.scatter(mean(ds),y,marker="D",s=64,edgecolors="#a14819",facecolors="white",linewidths=1.8,
                       label="問題内平均" if y==0 else None)
        ax.spines[["top","right"]].set_visible(False)
    axes[0].set_yticks(range(8),[f"{n}（{l}）" for n,l in zip(INSTANCES,LEVELS)])
    axes[0].invert_yaxis()
    hs,ls=axes[0].get_legend_handles_labels()
    fig.legend(hs,ls,loc="lower center",ncol=2,frameon=False,bbox_to_anchor=(.5,-.02))
    fig.suptitle("別の8問題で検証したクリティカル限定Hの性能")
    fig.supxlabel("最終Gap差（限定H − 対照、ポイント）　負なら限定Hが良い",y=.055,fontsize=10)
    fig.subplots_adjust(left=.20,right=.98,top=.86,bottom=.16,wspace=.11)
    fig.savefig(png,dpi=170,bbox_inches="tight")
    plt.close(fig)

def make_report(target,stats,contrasts,manifest,summary):
    folder = ROOT/"docs/research_records/2026-11-24/friday_critical_transfer"
    folder.mkdir(parents=True,exist_ok=True)
    path = folder/("results.md" if not (folder/"results.md").exists() else target.name + ".md")
    def rel(p):
        return os.path.relpath(p,folder).replace(os.sep,"/")
    all_stats = stats[OVERALL]
    lines = ["# クリティカル限定Hを別の8問へ移した結果","",
             "世代最良の工程表でクリティカルだった機械の隣接仕事対を使って、次の世代のエリートを選ぶ。4問で設計を試した後、その設定を固定し、別の8問・各5 seedで全対Hと同帯ランダムを比較した。8問の従来2方式の結果は計画時点で既知で、限定Hの結果は未観測だった。予備4問を集計に含めていない。",
             "",f"新しい8問の平均最終Gapは限定H {all_stats['critical4']['gap_pct']:.4f}%、全対H {all_stats['entropy4']['gap_pct']:.4f}%、同帯ランダム {all_stats['random4']['gap_pct']:.4f}%。"]
    for c,label in zip(METHODS[1:],NAMES[1:]):
        q=contrasts[OVERALL][c]; w,t,l=q["win_tie_loss"]
        problem_diffs=[contrasts[n][c]["mean_gap_delta"] for n in INSTANCES]
        lines.append(f"限定Hの{label}との差は平均{q['mean_gap_delta']:+.4f}ポイント（対応中央値{q['median_gap_delta']:+.4f}）。問題平均では{sum(v<0 for v in problem_diffs)}勝{sum(v==0 for v in problem_diffs)}分{sum(v>0 for v in problem_diffs)}敗、40対応では{w}勝{t}分{l}敗だった。")
    lines += ["",f"![別8問の全対応差]({rel(target/'paired_gap.png')})","",
              "## 問題ごとの成績","","| 問題 | 最適値 | 限定H Gap | 全対H Gap | ランダム Gap | 対 全対H 勝/分/敗 | 対 ランダム 勝/分/敗 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for n,lev in zip(INSTANCES,LEVELS):
        row=[f"{n}（{lev}）",str(manifest['references'][n]['value'])]
        row += [f"{stats[n][m]['gap_pct']:.3f}%" for m in METHODS]
        row += ["/".join(map(str,contrasts[n][c]["win_tie_loss"])) for c in METHODS[1:]]
        lines.append("| "+" | ".join(row)+" |")
    lines += ["","Gapは最適値に対する最終最良メイクスパンの超過率。同じ問題・seedでメイクスパンの小さい方を勝ちとした。各問題内は5 seedの平均、全体は8問の等重み平均。",
              "","## 集団Hと計算時間","","| 選抜 | 集団全体の平均H | 平均探索秒 / 試行 | 平均SA評価数 |",
              "|---|---:|---:|---:|"]
    for m,name in zip(METHODS,NAMES):
        s=all_stats[m]
        lines.append(f"| {name} | {s['mean_h']:.5f} | {s['elapsed_seconds']:.3f} | {s['sa_evaluations']:.0f} |")
    lines += ["",f"全方式100,001評価、6並列の等評価実験。120試行全体の実経過は{summary['timing']['batch_wall_seconds']:.2f}秒。平均探索秒は各ソルバが計測した壁時計時間で、並列時の値。等時間での優劣は直接評価していない。集団Hは選抜に使った特徴集合とは別に、すべての機械・仕事対に対して集団40個体を共通に測った。完了世代の値を次の交代まで維持し、評価10,001～100,001の区間で評価回数により平均した。",
              "","## 実装と照合","",
              "操作・パラメータ・バイナリは予備4問で使ったものを固定した。クリティカル限定Hは現世代最良の全最長経路に含まれる機械隣接辺の和集合上で、各順位帯の1個体を選択済み集団に加えたHを最大化する。該当辺が0なら全対Hへ戻す。他の選択、交叉、突然変異、定期SAは共通。エリートは4個体、最良を保存して順位2～5、6～9、10～13から各1個を選んだ。",
              "","従来2方式も同じ隔離バイナリで再実行した。80試行全てで以前の生ログと今回の生ログを照合し、計時フィールドと実行環境を除く全ての値が一致した。設定の時間制限値も比較に含めた。全120試行の最終染色体をPythonで独立再デコードし、全工程の開始・終了時刻が保存された工程表と一致した。",
              "","予備4問で全対Hより小さかった限定Hの平均Gapは、今回の8問では全対Hより0.117ポイント大きかった。一方、両方のH方式とも同帯ランダムより平均Gapが小さかった。yn3では限定Hと全対Hの5 seedのメイクスパン合計が厳密に一致した。問題平均の勝分敗は同じ問題内の整数メイクスパン差の合計で判定した。1問題内の5 seedは同じ入力への反復である。全40対応の勝敗と8つの問題平均の勝敗は異なる単位を表す。8問は既存実験で抽出された有限の集合で、ベンチマーク全体への優位性や、探索中に局所解から脱出した回数はこの比較だけでは確定できない。",
              "",f"[事前計画]({rel(CONFIG/'protocol.md')}) ・ [凍結した入力ハッシュ]({rel(CONFIG/'frozen_inputs.json')}) ・ [別8問の元の抽出記録]({rel(ROOT/'configs/2026-11-24_friday_new_instances/selection.json')}) ・ [全40対応と80件の生ログ照合]({rel(target/'analysis.json')}) ・ [全生ログ]({rel(SOURCE/'raw')}/) ・ [マニフェスト]({rel(SOURCE/'manifest.json')}) ・ [集計コード]({rel(HERE/'analyze.py')}) ・ [予備4問の別レポート]({rel(ROOT/'docs/research_records/2026-11-24/friday_critical_entropy/results.md')})",
              ""]
    with path.open("x",encoding="utf-8") as file:
        file.write("\n".join(lines))
    return path

def main():
    manifest,summary,prior = read(SOURCE/"manifest.json"),read(SOURCE/"summary.json"),read(OLD/"manifest.json")
    assert summary["failed_runs"] == 0 and summary["successful_runs"] == summary["total_runs"] == 120
    frozen = read(CONFIG/"frozen_inputs.json")
    assert all(digest(ROOT/name)==val for name,val in frozen.items())
    assert manifest["executable"]["sha256"] == frozen["build/2026-11-24_friday_critical_entropy/jssp.exe"]
    historical={(Path(p["instance"]).stem,p["variant"],p["seed"]):p["run_id"] for p in prior["trial_plan"]}
    assert set(historical)==set(product(INSTANCES,METHODS[1:],SEEDS))
    records, audited={},[]
    for plan in manifest["trial_plan"]:
        run_id=plan["run_id"]
        enhanced=read(SOURCE/(run_id+".json"))
        name,method,seed=enhanced["instance"]["name"],enhanced["run_metadata"]["variant"],enhanced["seed"]
        key=name,method,seed
        assert key not in records and method==plan["variant"] and name==Path(plan["instance"]).stem and seed==plan["seed"]
        problem=read_instance(Path(enhanced["instance"]["path"]))
        assert enhanced["validation"]["valid"] and enhanced["validation"]["independent_schedule_check"]
        assert not success_errors(enhanced,problem,expected_seed=seed,expected_method=enhanced["method"])
        assert not chromosome_errors(enhanced,problem)
        assert manifest["references"][name]["kind"] == "optimal"
        trial=analyze_trial(enhanced,"entropy4" if method=="critical4" else method,manifest["references"][name]["value"])
        records[key]=dict(instance=name,method=method,seed=seed,run_id=run_id,
                          **{k:trial[k] for k in ("makespan","gap_pct","mean_h","elapsed_seconds","sa_evaluations")})
        if method in METHODS[1:]:
            new_file=SOURCE/"raw"/(run_id+".json")
            old_file=OLD/"raw"/(historical[key]+".json")
            assert without_runtime(read(new_file))==without_runtime(read(old_file)), key
            audited.append({"instance":name,"method":method,"seed":seed,"old_run":historical[key],
                            "new_run":run_id,"old_raw_sha256":digest(old_file),"new_raw_sha256":digest(new_file)})
    assert set(records)==set(product(INSTANCES,METHODS,SEEDS)) and len(audited)==80
    pairs=[]
    for inst,seed in product(INSTANCES,sorted(SEEDS)):
        gaps={m:records[inst,m,seed]["gap_pct"] for m in METHODS}
        scores={m:records[inst,m,seed]["makespan"] for m in METHODS}
        pairs.append({"instance":inst,"seed":seed,"makespans":scores,"gaps":gaps,
                      "gap_delta":{m:100 * (scores["critical4"]-scores[m])/manifest["references"][inst]["value"] for m in METHODS[1:]},
                      "score_delta":{m:scores["critical4"]-scores[m] for m in METHODS[1:]}})
    stats,contrasts={},{}
    for n in [*INSTANCES,OVERALL]:
        sub=[v for v in records.values() if n==OVERALL or v["instance"]==n]
        stats[n]={m:{k:mean(x[k] for x in sub if x["method"]==m) for k in
                   ("gap_pct","mean_h","elapsed_seconds","sa_evaluations")} for m in METHODS}
        contrasts[n]={}
        for control in METHODS[1:]:
            diffs=[p["gap_delta"][control] for p in pairs if n==OVERALL or p["instance"]==n]
            # For a single problem the denominators match exactly. Sum the integer
            # makespan differences first so an exact problem tie remains zero.
            avg = mean(diffs) if n == OVERALL else 100 * sum(
                p["score_delta"][control] for p in pairs if p["instance"] == n
            ) / (len(diffs) * manifest["references"][n]["value"])
            contrasts[n][control]={"mean_gap_delta":avg,"median_gap_delta":median(diffs),
                                   "win_tie_loss":[sum(v<0 for v in diffs),sum(v==0 for v in diffs),sum(v>0 for v in diffs)]}
    now=datetime.now(timezone(timedelta(hours=9)))
    out=ROOT/"visualizer/output/friday_critical_transfer/records"/now.strftime("%Y-%m-%d")/now.strftime("%H%M%S%f")
    out.mkdir(parents=True,exist_ok=False)
    plot(pairs,out/"paired_gap.png")
    with (out/"analysis.json").open("x",encoding="utf-8") as file:
        json.dump(dict(created_jst=now.isoformat(),summary=stats,contrasts=contrasts,pairs=pairs,trials=list(records.values()),
                       control_reproduction=audited,excluded_from_raw_comparison=sorted(IGNORED_KEYS),
                       source_timing=summary["timing"]),file,ensure_ascii=False,indent=2)
    print(make_report(out,stats,contrasts,manifest,summary))
    print(out)
    print(json.dumps(stats[OVERALL],ensure_ascii=False))
    print(json.dumps(contrasts,ensure_ascii=False))
    print(summary["timing"]["batch_wall_seconds"])
if __name__ == "__main__":
    main()
