"""11月24日までの世代交代型GA+SAのH選抜と帯内ランダムを原記録から対応づける。"""
from __future__ import annotations

import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path, PureWindowsPath
from statistics import mean
import sys
from time import perf_counter

import numpy as np

from analyze_elite_selection import population_h
from cli_ja import format_error
from common import ROOT, file_hash, read_instance, read_json, success_errors, write_json
from research_records import JST, reserve_dated_directory

ARCHIVE = ROOT / "results/research_records"
CASES = {
    "discovery": ("2026-11-20/entropy_elite_100k", "11月20日・発見12問", 12, 20, 100001),
    "repeat": ("2026-11-24/friday_generational", "既存12問・新seed", 12, 10, 100001),
    "heldout": ("2026-11-24/friday_new_instances", "追加8問・従来5 seed", 8, 5, 100001),
    "million": ("2026-11-24/friday_generational_long", "100万評価・4問", 4, 5, 1000001),
    "timed": ("2026-11-24/friday_equal_time", "3秒固定・4問", 4, 5, None),
}
METHODS = ("entropy4", "random4")
BOOT_SEED, DRAWS = 112427, 20000


def require(test, message):
    if not test:
        raise ValueError(message)


def source_path(stored):
    parts = PureWindowsPath(stored).parts
    if "benchmarks-main" not in parts:
        raise ValueError(f"問題ファイルの保存パスを特定できません {stored}")
    return ROOT.joinpath(*parts[parts.index("benchmarks-main"):])


def collect(case):
    folder, label, n_problems, n_seeds, budget = CASES[case]
    source = ARCHIVE / folder
    manifest = read_json(source / "manifest.json")
    names = [PureWindowsPath(i).stem for i in manifest["experiment"]["instances"]]
    seeds = manifest["experiment"]["seeds"]
    require(len(set(names)) == n_problems and len(set(seeds)) == n_seeds, f"問題・seed数が不一致です {label}")
    expected = {(n, s, m) for n in names for s in seeds for m in METHODS}
    inputs = {p["path"]: read_instance(source_path(p["path"])) for p in manifest["instances"]}
    for item in manifest["instances"]:
        require(file_hash(source_path(item["path"])) == item["sha256"], "問題ファイルのハッシュ不一致")
    collected = {}
    for run in manifest["trial_plan"]:
        method = run.get("variant", PureWindowsPath(run["config"]).stem)
        if method not in METHODS:
            continue
        name, seed, run_id = PureWindowsPath(run["instance"]).stem, run["seed"], run["run_id"]
        key = (name, seed, method)
        require(key in expected and key not in collected, f"重複または計画外試行 {key}")
        wrapper = read_json(source / (run_id + ".json"))
        meta = wrapper["run_metadata"]
        raw_path = source / meta["raw_result"]
        require(raw_path.resolve() == (source / "raw" / (run_id + ".json")).resolve(), f"原本名の不一致 {key}")
        raw_bytes = raw_path.read_bytes()
        sha = hashlib.sha256(raw_bytes).hexdigest()
        raw = json.loads(raw_bytes)
        require(meta.get("raw_sha256", sha) == sha and all(wrapper.get(k) == v for k,v in raw.items()),
                f"保存した原本と検査済み記録の不一致 {key}")
        errors = success_errors(raw, inputs[run["instance"]], expected_seed=seed, expected_method="ga_periodic_sa")
        require(not errors and wrapper["validation"]["independent_schedule_check"]
                and wrapper["execution"]["returncode"] == 0, f"工程表または終了状態の不一致 {key} {errors}")
        require(raw["instance"]["name"] == name and wrapper["run_id"] == run_id
                and raw["config"]["elite_selection"] == ("band_entropy" if method == "entropy4" else "band_random"),
                f"実験の問題または方式の不一致 {key}")
        stats = raw["budget"]
        elapsed = stats["elapsed_seconds"]
        evaluations = stats["evaluations"]
        require(evaluations == stats["ga_evaluations"] + stats["sa_evaluations"] and elapsed > 0,
                f"評価配分または時間の不一致 {key}")
        term = raw["result"]["termination_reason"]
        if budget is None:
            require(term == "time_limit" and raw["config"]["time_limit_seconds"] == 3 and elapsed >= 3,
                    f"3秒停止の不一致 {key}")
        else:
            require(term == "evaluation_limit" and evaluations == budget, f"評価上限の不一致 {key}")
        ref = manifest["references"][name]
        require(ref["kind"] == "optimal" and ref["value"] == ref["lower_bound"] == ref["upper_bound"],
                f"公開最適値を確認できません {name}")
        makespan = raw["result"]["makespan"]
        require(raw["best_improvements"][-1]["makespan"] == makespan >= ref["value"], f"最良値の不一致 {key}")
        row = {"run_id": run_id, "raw_sha256": sha, "makespan": makespan, "gap": 100*(makespan-ref["value"])/ref["value"],
               "evaluations": evaluations, "ga_evaluations": stats["ga_evaluations"], "sa_evaluations": stats["sa_evaluations"],
               "sa_calls": stats["sa_calls"], "seconds": elapsed, "process_seconds": wrapper["execution"]["process_elapsed_seconds"],
               "mean_h": population_h(raw["history"], False)[0] if budget == 100001 else None}
        collected[key] = row
    require(set(collected) == expected, f"対応試行が欠落 {label}")
    pairs = []
    for name in names:
        opt = manifest["references"][name]["value"]
        level = manifest["difficulty_catalog"]["instances"][name]["difficulty"]
        for seed in seeds:
            h, r = (collected[name, seed, m] for m in METHODS)
            diff = h["makespan"] - r["makespan"]
            pair = {"cohort": case, "difficulty": level, "instance": name, "seed": seed, "optimum": opt,
                    "delta_makespan": diff, "delta_gap_pp": h["gap"] - r["gap"],
                    "delta_mean_h": h["mean_h"]-r["mean_h"] if budget == 100001 else None}
            for tag, values in [("h", h), ("random", r)]:
                pair.update({tag+"_"+k:v for k,v in values.items()})
            pairs.append(pair)
    provenance = {"manifest": (source/"manifest.json").relative_to(ROOT).as_posix(),
                  "manifest_sha256":file_hash(source/"manifest.json"),
                  "seeds":seeds, "instances":names, "verified_raw_outputs":len(collected)}
    return pairs, provenance


def distribution(pairs):
    a = np.array([r["delta_gap_pp"] for r in pairs])
    wins, ties = (sum(r["delta_makespan"] < 0 for r in pairs), sum(r["delta_makespan"] == 0 for r in pairs))
    losses = len(pairs)-wins-ties
    q = np.quantile(a,[0,.25,.5,.75,1]).tolist()
    return {"pairs": len(pairs), "wins":wins,"ties":ties,"losses":losses,
            "h_gap": mean(r["h_gap"] for r in pairs), "random_gap": mean(r["random_gap"] for r in pairs),
            "delta_gap_pp":float(a.mean()),"min":q[0],"q25":q[1],"median":q[2],"q75":q[3],"max":q[4],
            "win_mean_pp": float(a[a<0].mean()) if wins else None,
            "loss_mean_pp": float(a[a>0].mean()) if losses else None,
            "h_evaluations":mean(r["h_evaluations"] for r in pairs),"random_evaluations":mean(r["random_evaluations"] for r in pairs),
            "h_seconds":mean(r["h_seconds"] for r in pairs), "random_seconds":mean(r["random_seconds"] for r in pairs)}


def summarize(pairs):
    names = list(dict.fromkeys(r["instance"] for r in pairs))
    groups = [[r for r in pairs if r["instance"] == n] for n in names]
    seeds = [r["seed"] for r in groups[0]]
    require(all([r["seed"] for r in g] == seeds for g in groups), "問題間でseedの順序が不一致")
    out = distribution(pairs)
    out["problem_wtl"] = [sum(int(np.sign(sum(r["delta_makespan"] for r in g))) == s for g in groups) for s in [-1,0,1]]
    rng = np.random.default_rng(BOOT_SEED)
    draws = rng.integers(len(seeds),size=(DRAWS,len(names),len(seeds)))
    for field in ("delta_gap_pp", "delta_mean_h"):
        if groups[0][0][field] is None:
            continue
        values = np.array([[r[field] for r in g] for g in groups])
        boot = values[np.arange(len(names))[None,:,None],draws].mean(axis=(1,2))
        out[field] = float(values.mean())
        out[field+"_ci95"] = np.quantile(boot,[.025,.975]).tolist()
    return out


def write_csv(path,rows):
    with path.open("x",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def md_table(head,rows):
    return ["| "+" | ".join(head)+" |","|"+"|".join(["---"]*len(head))+"|",
            *["| "+" | ".join(map(str,r))+" |" for r in rows]]


def render_report(out, audit, distributions, pairs, figure):
    from os.path import relpath
    rel = lambda p: Path(relpath(p,out)).as_posix()
    head = ["条件","H / ランダムの平均Gap（%）","対応差（pt）","95%区間（pt）","H 勝/分/敗（問題・seed）","H 勝/分/敗（問題平均）"]
    rows = []
    for tag, (_,label,*_) in CASES.items():
        g = audit["cohorts"][tag]["all"]
        rows.append([label, f'{g["h_gap"]:.3f} / {g["random_gap"]:.3f}',f'{g["delta_gap_pp"]:+.3f}',
                     "～".join(f"{x:+.3f}" for x in g["delta_gap_pp_ci95"]),f'{g["wins"]}/{g["ties"]}/{g["losses"]}',
                     "/".join(map(str,g["problem_wtl"]))])
    lines = ["# 全対順序エントロピー選抜と同順位帯ランダムの対応差", "",
             "11月25日に11月24日までのソルバーの原出力を再集計した。1組は同一問題・同一seed・同一予算の2方式である。差はH選抜からランダムを引き、負ならH有利。1ポイント（pt）は最適値からの超過率1パーセントポイントに相当する。", "",
             *md_table(head,rows),"","問題と予算を固定して比べると、既存12問の追試では平均差の区間全体が負、追加8問の5 seedでは0を含んだ。100万評価の4問はswv06への依存があり、3秒比較は平均差の向きと個別の勝敗多数が逆になった。発見段階、同じ問題の追試、追加問題、異なる予算はそれぞれ別に示した。", "",
             "## 追加8問の問題別分布（既存の各5 seed）", "",
             "差を全点表示する。括弧内の平均や極端な1点だけで結果を読むことを避けるため、元のseed順をそろえた。値の単位はpt。", ""]
    seed_labels = [str(s) for s in audit["cohorts"]["heldout"]["seeds"]]
    table = []
    for n in audit["cohorts"]["heldout"]["instances"]:
        subset=[r for r in pairs if r["cohort"]=="heldout" and r["instance"]==n]
        d=distribution(subset)
        table.append([n, *[f'{r["delta_gap_pp"]:+.3f}' for r in subset],f'{d["delta_gap_pp"]:+.3f}',
                      f'{d["wins"]}/{d["ties"]}/{d["losses"]}'])
    lines += md_table(["問題",*seed_labels,"平均","勝/分/敗"],table)
    lines += ["", f'![追加8問の5 seedと平均の対応差]({rel(figure)})', "",
              "全40組・全8問で探索中の集団平均Hが上昇した。問題平均Gapが増えたのはla23とyn3。各問題のQ1・中央値・Q3・最小最大、最適値、各方式の平均は [問題別CSV](problem_distribution.csv) に記録した。5点から得る四分位点は記述値である。", "",
              "## 100万評価のswv06感度と3秒固定の勝敗", ""]
    rows=[]
    for name in audit["cohorts"]["million"]["instances"]:
        ds=[next(r for r in distributions if r["cohort"]==tag and r["instance"]==name) for tag in ("million","timed")]
        rows.append([name,*[f'{d["delta_gap_pp"]:+.3f}（{d["wins"]}/{d["ties"]}/{d["losses"]}）' for d in ds]])
    lines+=md_table(["問題","100万評価の差と勝/分/敗","3秒固定の差と勝/分/敗"],rows)
    g=audit["without_swv06"];t=audit["cohorts"]["timed"]["all"];sc=audit["swv06_contribution"]
    lines+=["",f'100万評価の4問全体で−0.617 ptだった。swv06の等重み平均への寄与は {sc:+.3f} pt（問題別差÷4）。同問題を除く3問ではH {g["h_gap"]:.3f}%、ランダム {g["random_gap"]:.3f}%、差 {g["delta_gap_pp"]:+.3f} pt、対応15組で{g["wins"]}勝{g["ties"]}分{g["losses"]}敗。除外は事後の感度分析である。', "",
           f'3秒固定ではHは{t["wins"]}勝{t["losses"]}敗だが、勝った組の平均差は {t["win_mean_pp"]:+.3f} pt、負けた組は {t["loss_mean_pp"]:+.3f} pt。多数の小差と少数の大差では、勝数と平均差が異なる方向を示し得る。今回の中央値は {t["median"]:+.3f} pt。平均評価数はH {t["h_evaluations"]:,.1f}、ランダム {t["random_evaluations"]:,.1f}。H計算を含むソルバー内の平均探索時間は {t["h_seconds"]:.6f} 秒と {t["random_seconds"]:.6f} 秒だった。過去計測は一度に1試行で実施。固定時間ではOS負荷なども到達評価数に影響する。', "",
           "## 95%区間の計算と適用範囲", "",
           "各問題・各seedで2方式の最良メイクスパンと、公開上下界が一致した最適値を読み、Gap = 100 ×（得られた値 − 最適値）/ 最適値を計算した。問題内のseed差を平均し、問題間を等重みにした。勝敗は整数メイクスパンで厳密に判定した。問題平均の勝敗も同一問題での整数差の総和で判定した。", "",
           f'各問題を固定し、その問題に属する対応差を元と同じ個数だけ復元抽出する。各問題の抽出は独立で、2方式は常に同じseedを組にする。NumPy default_rng({BOOT_SEED})で{DRAWS:,}回、問題順・seed順はmanifest順（乱数配列の軸は反復、問題、seed）。各反復で問題を等重みにして、2.5%・97.5%分位点（線形補間）を取った。11月24日の既存12問・追加8問はGapと平均Hの両端点を当時のanalysis.jsonと照合済み。11月20日の発見、100万評価、3秒固定は同じ方法でこの監査時に算出した参考区間。', "",
           "この区間が表すのは固定した問題集合のseed変動。新しい問題を抽出したときの変動、機種や負荷の再現性、複数条件を同時に検定した際の誤差は含まない。同じseed番号を複数問題で使用し、各問題内で抽出する既存手順を維持した。", "",
           "集団平均Hは短期計測で10,001以上100,001未満の各評価時点に有効だった完成世代の40個体のHを加重平均した。長期・時間計測は世代記録が間引かれているため、この列は空欄にした。", "",
           "## 実行数の照合と再現", "",
           "11月24日の7本のmanifestに列挙された実行数は、360＋80＋60＋60＋90＋60＋120＝830。別8問へのクリティカル限定の確認には全対H・無作為の再実行80件が含まれる。保存集団型90件のうち30件は既存seedによる再現・比較確認、主要比較は新seedの60件（30組）。独立な標本数は比較ごとの問題・seedに即して扱う。異なる予算で重なる問題・seedもある。", "",
           "11月24日分で今回採用したH対同帯ランダムは120＋40＋20＋20＝200組（400出力）。11月20日の発見12問×20組＝240組は別日・別seedの背景比較。これらをまとめた推定は行わない。400＋480＝880出力の原本と保存ラッパー、manifestの対応、公開最適値、終了条件、評価配分、最終メイクスパンと工程表を照合した。個々の原本ハッシュと識別子はCSVにある。", "",
           f'再集計は研究ルートで `python scripts/audit_friday_paired.py`。日付別の新規フォルダに保存する。今回の解析・作図時間は{audit["analysis_seconds_before_writing_report"]:.2f}秒。ソルバーの再実行は0件。元実験の方法別の探索秒・プロセス秒は対応表に収録した。', "",
           "[問題・seedごとの対応差と元出力ID](paired_runs.csv) ／ [全条件・問題別分布](problem_distribution.csv) ／ [集計値・区間・原本参照](audit.json)", ""]
    return "\n".join(lines)


def draw(held, out):
    from matplotlib import font_manager
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fonts={f.name for f in font_manager.fontManager.ttflist}
    fam=next((f for f in ("Yu Gothic","Meiryo","MS Gothic","Noto Sans CJK JP") if f in fonts),None)
    if fam:
        plt.rcParams["font.family"]=fam
    fig,ax=plt.subplots(figsize=(8.5,4.7),layout="constrained")
    names=list(dict.fromkeys(r["instance"] for r in held))
    for i,n in enumerate(names):
        ds=[p["delta_gap_pp"] for p in held if p["instance"]==n]
        ax.scatter(ds, i+np.linspace(-.16,.16,len(ds)), s=32,alpha=.78,color="#477998",label="各seed" if i==0 else None)
        ax.scatter(mean(ds),i,s=67,marker="D",color="#af481a",edgecolor="white",linewidth=.8,label="問題平均" if i==0 else None)
    ax.axvline(0,color="#3c4349",lw=.9)
    ax.set_yticks(range(len(names)),names)
    ax.invert_yaxis()
    ax.set_xlabel("最終Gapの対応差（H − 同帯ランダム、ポイント）")
    ax.set_title("追加8問・従来の各5 seed　　負の値でH選抜が改善")
    ax.grid(axis="x",alpha=.16)
    ax.legend(loc="best",frameon=False)
    fig.savefig(out,dpi=160)
    plt.close(fig)


def main():
    started=perf_counter()
    cohorts, all_pairs, distributions = {}, [], []
    for tag in CASES:
        pairs, cohort=collect(tag)
        cohort["all"]=summarize(pairs)
        if tag in ("repeat","heldout"):
            reference=read_json(ARCHIVE/CASES[tag][0]/"analysis.json")["overall"]["pairs"]["random4"]
            for k,field in [("delta_gap_pp","gap_pct"),("delta_mean_h","mean_h")]:
                require(np.allclose(cohort["all"][k+"_ci95"],reference[field]["ci95"],rtol=0,atol=1e-13)
                        and abs(cohort["all"][k]-reference[field]["difference"])<1e-13, "11月24日の区間を再現できません")
        for name in cohort["instances"]:
            subset=[r for r in pairs if r["instance"]==name]
            d={"cohort":tag,"instance":name,"difficulty":subset[0]["difficulty"],"optimum":subset[0]["optimum"], **distribution(subset)}
            distributions.append(d)
        all_pairs.extend(pairs)
        cohorts[tag]=cohort
    batches={}
    for group in ("friday_generational","friday_new_instances","friday_generational_long","friday_equal_time",
                  "friday_matched_band_1m","friday_critical_entropy","friday_critical_transfer"):
        d=ARCHIVE/"2026-11-24"/group
        m=read_json(d/"manifest.json")
        s=read_json(d/"summary.json")
        require(m["run_count"]==len(m["trial_plan"])==s["successful_runs"] and s["failed_runs"]==0,f"計画と実行数の不一致 {group}")
        batches[group]=m["run_count"]
    require(sum(batches.values())==830,"既存の全実行数を照合できません")
    keep=[r for r in all_pairs if r["cohort"]=="million" and r["instance"]!="swv06"]
    contribution=next(r["delta_gap_pp"] for r in distributions if r["cohort"]=="million" and r["instance"]=="swv06")/4
    now=datetime.now(JST)
    out=reserve_dated_directory(ROOT/"docs/research_records","paired_audit",when=now)
    visual=reserve_dated_directory(ROOT/"visualizer/output/paired_audit/records","fixed_instances",when=now)
    fig=visual/"per_seed_gap.png"
    draw([r for r in all_pairs if r["cohort"]=="heldout"],fig)
    write_csv(out/"paired_runs.csv",all_pairs)
    write_csv(out/"problem_distribution.csv",distributions)
    audit={"date_jst":now.isoformat(),"analysis_seconds_before_writing_report":perf_counter()-started,
           "script_sha256":file_hash(Path(__file__)), "cohorts":cohorts, "without_swv06":summarize(keep),
           "swv06_contribution":contribution,"historical_batch_runs":batches,"paired_gap_sign":"H minus same-band random",
           "bootstrap":{"numpy_version":np.__version__,"rng_seed":BOOT_SEED,"repeats":DRAWS,"rng":"default_rng/PCG64",
                        "unit":"問題固定、各問題内で対応seedを復元抽出。問題等重み。","quantile":"linear"},
           "figure":fig.relative_to(ROOT).as_posix()}
    write_json(out/"audit.json",audit)
    (out/"results.md").write_text(render_report(out,audit,distributions,all_pairs,fig),encoding="utf-8")
    print(f"対応差 {len(all_pairs)} 組を照合しました。{out}")


if __name__=="__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, ImportError) as error:
        print(f"対応差の監査に失敗しました。{format_error(error)}",file=sys.stderr)
        sys.exit(1)

