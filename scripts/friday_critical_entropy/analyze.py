"""60試行の対応を確認し、問題別にクリティカル限定Hの効果を表示する。"""
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from itertools import product
from pathlib import Path
from statistics import mean, median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from analyze_elite_selection import analyze_trial
from common import read_instance, chromosome_errors

SOURCE = ROOT/"results/research_records/2026-11-24/friday_critical_entropy"
CONFIG = ROOT/"configs/2026-11-24_friday_critical_entropy"
METHODS = ("critical4","entropy4","random4")
CONTROLS = METHODS[1:]
LABELS = {"critical4":"クリティカル限定H","entropy4":"全対H","random4":"同帯ランダム"}
INSTANCES = ("la37","dmu03","dmu04","swv06")
LEVELS = ("toy","easy","medium","hard")
SEEDS = range(2026112800,2026112805)
OVERALL = "全4問"

def read(path):
    return json.loads(path.read_bytes())

def write(path, obj):
    with path.open("x",encoding="utf-8") as target:
        json.dump(obj,target,ensure_ascii=False,indent=2)

def plot(pairs, target):
    font = Path("C:/Windows/Fonts/meiryo.ttc")
    if font.exists():
        font_manager.fontManager.addfont(str(font))
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=str(font)).get_name()
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4), sharex=True, sharey=True)
    for ax, comparator in zip(axes, CONTROLS):
        ax.axvline(0,color="#65696d",linewidth=.9)
        ax.grid(axis="x",alpha=.17)
        for y, name in enumerate(INSTANCES):
            values = [rec["gap_delta"][comparator] for rec in pairs if rec["instance"] == name]
            ax.scatter(values,[y+(i-2)*.06 for i in range(len(values))],s=30,color="#4e7c9a",label="各seed" if y==0 else None)
            ax.scatter(mean(values),y,s=75,marker="D",facecolors="white",edgecolors="#a3441d",linewidths=2,
                       label="問題内平均" if y==0 else None)
        ax.set_title("対 " + LABELS[comparator])
        ax.spines[["top","right"]].set_visible(False)
    axes[0].set_yticks(range(4),[f"{n}  ({level})" for n,level in zip(INSTANCES,LEVELS)])
    axes[0].invert_yaxis()
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center",ncol=2,frameon=False,bbox_to_anchor=(.5,-.015))
    fig.suptitle("クリティカル機械辺に限ったH選抜の最終Gap差")
    fig.supxlabel("限定H − 比較方式（ポイント）　　負の値ほど限定Hの最終解が良い",y=.11,fontsize=10)
    fig.subplots_adjust(left=.17,right=.98,bottom=.24,top=.82,wspace=.12)
    fig.savefig(target,dpi=170,bbox_inches="tight")
    plt.close(fig)


def report(stats, contrasts, timing, target, refs):
    import os
    dest = ROOT/"docs/research_records/2026-11-24/friday_critical_entropy"
    dest.mkdir(parents=True,exist_ok=True)
    file = dest/("results.md" if not (dest/"results.md").exists() else target.name + ".md")
    def link(path):
        return os.path.relpath(path,dest).replace(os.sep,"/")
    g = stats[OVERALL]
    lines = ["# 世代最良のクリティカル機械辺だけでエリートを選ぶとどうなるか",
             "",f"新方式を各難易度1問・各5 seed・10万1評価で調べた。平均最終Gapはクリティカル限定Hが{g['critical4']['gap_pct']:.3f}%、全対Hが{g['entropy4']['gap_pct']:.3f}%、同帯ランダムが{g['random4']['gap_pct']:.3f}%。",
             "",f"![各問題・seedで見た新方式と2対照の最終Gap差]({link(target/'paired_gap.png')})",
             "","## スコアと対応比較","",
             "| 難易度・問題 | 公開最適値 | 限定H | 全対H | 同帯ランダム | 限定H 対 全対Hの勝/分/敗 | 限定H 対 ランダムの勝/分/敗 |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for name,level in zip([*INSTANCES,OVERALL],[*LEVELS,""]):
        s = stats[name]; c = contrasts[name]
        row = [f"{level} {name}".strip(), str(refs[name]["value"]) if level else "—"]
        row += [f"{s[m]['gap_pct']:.3f}%" for m in METHODS]
        row += [" / ".join(map(str,c[m]["win_tie_loss"])) for m in CONTROLS]
        lines.append("| " + " | ".join(row) + " |")
    lines += ["","同じ問題・seedの最終メイクスパン差で勝分敗を決定した。Gapは公開最適値からの超過率。各問題内は5 seed平均、総合は4問を等重みで平均した。"]
    for comp in CONTROLS:
        delta = contrasts[OVERALL][comp]
        lines.append(f"限定Hと{LABELS[comp]}の対応差（限定Hから対照を引いた値）は平均{delta['gap_delta_mean']:+.3f}ポイント、中央値{delta['gap_delta_median']:+.3f}ポイントだった。")
    lines += ["","## 集団の多様性と計算時間","","| 選抜 | 全対の平均集団H | 1試行の平均探索秒 | 平均SA近傍評価数 |",
              "|---|---:|---:|---:|"]
    for m in METHODS:
        lines.append(f"| {LABELS[m]} | {g[m]['mean_h']:.5f} | {g[m]['elapsed_seconds']:.3f} | {g[m]['sa_evaluations']:.0f} |")
    lines += ["",f"60試行は4並列で実行した。開始から終了まで{timing['batch_wall_seconds']:.1f}秒。各試行の探索秒数はソルバ内の実測経過で、並列実行時の値として記録した。全方式の計算予算は100,001評価で揃えた。",
              "","集団Hは選抜後の4エリートだけでなく、集団40個体全体の全機械・全仕事対のHを共通に測った。完了世代のHを次の交代まで維持し、10,001～100,001評価の区間を評価数で重み付けした平均。限定Hで選抜するために当該世代の最良個体から取った特徴集合は毎世代変わる。その部分集合だけのHや、各世代で辺が0だった回数は本実験のログに含まれない。",
              "","## 選抜で変えた操作","",
              "世代最良を必ず残し、残り3枠を品質順位2～5、6～9、10～13の各帯から1個ずつ選ぶ。候補を1個加えたときの二値エントロピーが最大になる順序を貪欲に選ぶ。全対Hは全機械・全仕事対を数える。限定Hは当該世代最良の工程表の有向グラフを作り、最長経路のどれかに乗る機械の隣接仕事対をすべて抽出する。その同じ特徴集合で3枠を順に選ぶ。該当する辺が0なら全対へ戻す。同帯ランダムは同じ帯をシャッフルした先頭を採用する。2つのH方式も同点は同じシャッフルの先頭を使う。3方式のSA発動条件、温度・回数、交叉、突然変異、乱数ストリームを共通にした。",
              "","直前の工程表診断では、1機械の隣接交換がメイクスパンを短縮するには元の最長経路を変える必要があった。今回の操作ではこの構造に基づき、親候補の多様性を測る特徴を絞った。現世代最良でクリティカルな関係と、子や別の親でクリティカルになる関係は異なりうる。各難易度が1問ずつの探索的比較であり、各難易度全般への優位性と探索中の局所最適からの脱出頻度はこの数値からは判断できない。",
              "","## 再現と検証","",
              "共用ソルバを変更せず、基準ソースとその作業時点のSHA-256、差分、追加ヘッダを保存した。2本の最長経路に別々の機械辺を持つ玩具例で和集合を確認した。非クリティカル辺の除外、該当0辺での全対復帰、帯内で全対と限定Hの選択が逆転する例、同点時の選択順も検査した。従来2方式については、基準バイナリと隔離バイナリで4件の短い探索を実行し、時間・実行環境以外のフィールドが全て一致した。本計測60件は既存ランナーで全工程表の実行可能性を検証し、集計時に全ての最終染色体をPythonで独立に再デコードして保存された全工程の開始・終了時刻と照合した。",
              "",f"[事前計画]({link(CONFIG/'protocol.md')}) ・ [基準ソースの識別情報]({link(CONFIG/'source_identity.json')}) ・ [差分]({link(HERE/'search.cpp.patch')}) ・ [限定Hの計算]({link(HERE/'critical_entropy.hpp')}) ・ [玩具検査]({link(HERE/'test_critical.cpp')}) ・ [検査の記録]({link(CONFIG/'preflight.json')}) ・ [全対応差・個別結果]({link(target/'analysis.json')}) ・ [全生ログ]({link(SOURCE/'raw')}/) ・ [実行マニフェスト]({link(SOURCE/'manifest.json')})",
              "", "再現手順はリポジトリ直下で新しいビルド先と出力先を指定する。以下の名前が既に使用済みなら別の末尾を使う。","","```powershell",
              "python scripts/friday_critical_entropy/build.py build/friday_critical_repeat",
              "python scripts/run_experiments.py --experiment configs/2026-11-24_friday_critical_entropy/experiment.json --executable build/friday_critical_repeat/jssp.exe --output-dir results/research_records/2026-11-24/friday_critical_repeat --workers 4",
              "```", ""]
    with file.open("x",encoding="utf-8") as out:
        out.write("\n".join(lines))
    return file


def main():
    manifest, summary = read(SOURCE/"manifest.json"), read(SOURCE/"summary.json")
    assert summary["successful_runs"] == summary["total_runs"] == 60 and summary["failed_runs"] == 0
    assert manifest["executable"]["sha256"] == read(CONFIG/"preflight.json")["experimental_binary"]
    records = {}
    for plan in manifest["trial_plan"]:
        raw = read(SOURCE/(plan["run_id"]+".json"))
        instance, method, seed = raw["instance"]["name"], raw["run_metadata"]["variant"], raw["seed"]
        assert method == plan["variant"] and seed == plan["seed"]
        assert all(raw["validation"][k] for k in ("valid","independent_schedule_check"))
        assert not chromosome_errors(raw, read_instance(Path(raw["instance"]["path"])))
        optimum = manifest["references"][instance]["value"]
        assert manifest["references"][instance]["kind"] == "optimal"
        stats = analyze_trial(raw,"entropy4" if method=="critical4" else method,optimum,independent_check=False)
        rec = {k:stats[k] for k in ("makespan","gap_pct","mean_h","elapsed_seconds","sa_evaluations",
                                       "strict_gain_over_first","band_decisions")}
        key = instance, method, seed
        assert key not in records
        records[key] = dict(instance=instance, method=method, seed=seed, run_id=plan["run_id"], **rec)
    assert set(records) == set(product(INSTANCES,METHODS,SEEDS))
    pairs = []
    for instance,seed in product(INSTANCES,SEEDS):
        def get(method, key):
            return records[instance,method,seed][key]
        pairs.append({"instance":instance,"seed":seed,
                      "gap_delta":{c:get("critical4","gap_pct")-get(c,"gap_pct") for c in CONTROLS},
                      "makespan_delta":{c:get("critical4","makespan")-get(c,"makespan") for c in CONTROLS}})
    stats = {}
    contrasts = {}
    for label in [*INSTANCES,OVERALL]:
        subset = [r for r in records.values() if label==OVERALL or r["instance"]==label]
        stats[label]={method:{k:mean(r[k] for r in subset if r["method"]==method)
                             for k in ("gap_pct","mean_h","elapsed_seconds","sa_evaluations")}
                      for method in METHODS}
        filtered = [p for p in pairs if label==OVERALL or p["instance"]==label]
        contrasts[label] = {}
        for c in CONTROLS:
            diffs = [p["gap_delta"][c] for p in filtered]
            contrasts[label][c] = {"gap_delta_mean":mean(diffs), "gap_delta_median":median(diffs),
                                   "win_tie_loss":[sum(d<0 for d in diffs),sum(d==0 for d in diffs),sum(d>0 for d in diffs)]}
    now = datetime.now(timezone(timedelta(hours=9)))
    target = ROOT/"visualizer/output/friday_critical_entropy/records"/now.strftime("%Y-%m-%d")/now.strftime("%H%M%S%f")
    target.mkdir(parents=True, exist_ok=False)
    plot(pairs, target/"paired_gap.png")
    write(target/"analysis.json",{"created_jst":now.isoformat(),"timing":summary["timing"],
         "stats":stats,"contrasts":contrasts,"paired":pairs,"trials":list(records.values())})
    print(report(stats,contrasts,summary["timing"],target,manifest["references"]))
    print(target)
    print(json.dumps(stats,ensure_ascii=False))
    print(json.dumps(contrasts,ensure_ascii=False))
    print(summary["timing"])

if __name__ == "__main__":
    main()
