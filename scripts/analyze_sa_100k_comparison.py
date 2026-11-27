"""追加8問の単独SAと世代交代型GAを100,001総評価の同じ問題・seedで比較する。"""
from __future__ import annotations

import csv
from itertools import product
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from analyze_elite_selection import analyze_trial
from analyze_ga_sa_factorial import DAY as PRIOR_DAY, GA, HYBRID, NBOOT, PREVIOUS, RNG, collect, effects, require
from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, chromosome_errors, file_hash, read_instance, read_json, success_errors, write_json

DAY = ROOT / "results/research_records/2026-11-26"
SA_SOURCE = DAY / "standalone_sa_100k"
REPORT = ROOT / "docs/research_records/2026-11-26/sa_100k_comparison"
METHODS = ("sa", *HYBRID, *GA)
LABEL = dict(sa="単独SA", entropy4="GA＋周期SA＋全対H選抜", random4="GA＋周期SA＋同帯ランダム",
             ga_entropy4="GAのみ＋全対H選抜", ga_random4="GAのみ＋同帯ランダム")
PRIOR = PRIOR_DAY / "ga_sa_factorial" / "analysis.json"


def collect_sa(folder, names, seeds, baseline):
    manifest = read_json(folder / "manifest.json")
    summary = read_json(folder / "summary.json")
    expected = set(product(names, seeds, ["sa"]))
    require(len(expected) == manifest["run_count"] == summary["successful_runs"] == summary["total_runs"] == 120
            and summary["failed_runs"] == 0, "単独SAの120試行が揃っていません")
    require(manifest["experiment"]["seeds"] == seeds and manifest["instances"] == baseline["instances"]
            and manifest["references"] == baseline["references"]
            and manifest["executable"]["sha256"] == baseline["executable"]["sha256"], "両実験の元条件が一致しません")
    artifacts = [manifest["experiment_file"], manifest["executable"], manifest["difficulty_catalog_file"],
                 manifest["references_file"], *manifest["instances"], *manifest["configs"]]
    signatures = {a["path"]: a["sha256"] for a in artifacts}
    for a in artifacts:
        require(file_hash(Path(a["path"])) == a["sha256"], f"計測後に入力が変わりました {a['path']}")
    configs = manifest["configs"]
    require(len(configs) == 1 and configs[0]["sha256"] == file_hash(ROOT/"configs/2026-11-20_entropy_selection/sa.json"),
            "既存の10万評価用単独SA設定と一致しません")
    cfg = read_json(Path(configs[0]["path"]))
    inputs = {i["path"]: read_instance(Path(i["path"])) for i in manifest["instances"]}
    rows = {}
    for item in manifest["trial_plan"]:
        key = (Path(item["instance"]).stem, item["seed"], item["variant"])
        require(key in expected and key not in rows, f"単独SAの予約条件と異なる試行です {key}")
        name, seed, variant = key
        rid = item["run_id"]
        rec = read_json(folder/(rid+".json"))
        raw = folder/"raw"/(rid+".json")
        meta, budget, result = rec["run_metadata"], rec["budget"], rec["result"]
        require(file_hash(raw) == meta["raw_sha256"] and all(rec.get(k) == v for k,v in read_json(raw).items()),
                f"単独SAの原出力と記録が異なります {rid}")
        require(rec["run_id"] == rid and rec["execution"]["returncode"] == 0 and meta["variant"] == variant and
                meta["requested_seed"] == seed and meta["instance_sha256"] == signatures[item["instance"]] and
                meta["experiment_sha256"] == manifest["experiment_file"]["sha256"] and
                meta["binary_sha256"] == manifest["executable"]["sha256"] and meta["config_sha256"] == configs[0]["sha256"]
                and all(rec["config"].get(k)==v for k,v in cfg.items()), f"単独SAの実行条件が不一致 {rid}")
        errors = success_errors(rec, inputs[item["instance"]], expected_seed=seed, expected_method=variant)
        require(not errors and not chromosome_errors(rec, inputs[item["instance"]]), f"単独SAの工程表を復号できません {rid}")
        ref = manifest["references"][name]
        require(ref["kind"] == "optimal" and ref["lower_bound"] == ref["value"] == ref["upper_bound"], f"参照値が異なります {name}")
        require(budget["evaluations"] == budget["sa_evaluations"] == 100001 and budget["ga_evaluations"] == 0 and
                budget["sa_calls"] == budget["sa_initial_evaluations"] == len(rec["sa_events"]) == 1, f"単独SAの評価配分が不正です {rid}")
        event = rec["sa_events"][0]
        require(result["termination_reason"] == event["termination_reason"] == "evaluation_limit" and
                event["neighbor_evaluations"] == result["generations"] == 100000 and
                event["initial_temperature"] == 10.0 and event["final_temperature"] == 0.01, f"予算・温度の終端が不一致 {rid}")
        trial = analyze_trial(rec, "sa", ref["value"])
        rows[key] = dict(problem=name, difficulty=manifest["difficulty_catalog"]["instances"][name]["difficulty"],
                         seed=seed, variant=variant, run_id=rid, source=folder.name, optimum=ref["value"],
                         makespan=result["makespan"], gap=trial["gap_pct"], generations=result["generations"],
                         **{k: budget[k] for k in ("evaluations","ga_evaluations","sa_evaluations","sa_calls","elapsed_seconds")})
    require(set(rows)==expected, "単独SAの対応ブロックに欠落があります")
    return rows, dict(manifest_sha256=file_hash(folder/"manifest.json"), timing=summary["timing"])


def write_csv(path, records):
    with path.open("x",encoding="utf-8-sig",newline="") as fh:
        writer=csv.DictWriter(fh,fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def relative(target, origin):
    return Path(os.path.relpath(target, origin)).as_posix()


def make_report(stats, dest, data):
    conditions = stats["overall"]["conditions"]
    contrast = stats["overall"]["contrasts"]["sa_minus_entropy4"]
    comparison = conditions["sa"]["gap"] < conditions["entropy4"]["gap"]
    winner = "単独SA" if comparison else "周期SA＋H選抜"
    pair = contrast["lower_equal_higher_pairs"]
    prob = contrast["lower_equal_higher_problems"]
    sec = stats["sources"]["standalone_sa_100k"]["timing"]
    def interval(vals):
        return f"［{vals[0]:+.3f}, {vals[1]:+.3f}］"
    lines = ["# 10万評価を使い切った単独SAとGA＋周期SAの比較", "",
       f"2026年11月26日。11月25日の発表データと同じ8問・新規15 seedで単独SAを120試行追加した。"
       f"最終平均Gapは単独SA {conditions['sa']['gap']:.3f}%、全対H選抜を用いるGA＋周期SA {conditions['entropy4']['gap']:.3f}%。"
       f"単独SA − GA＋周期SA＋Hの平均差は {contrast['diff']:+.3f} ポイント、固定8問の対応95%区間は {interval(contrast['ci95'])}。"
       f"8問を等重みにすると{winner}の平均Gapが小さかった。単独SAから見た問題・seed別勝分敗は {pair[0]}勝{pair[1]}分{pair[2]}敗、問題平均は {prob[0]}勝{prob[1]}分{prob[2]}敗。", "",
       "## 発表用の数値", "",
       "| 方式 | 平均Gap | GA側の評価数 | SA側の評価数 | SA呼出／試行 | 平均探索秒（参考） |",
       "|---|---:|---:|---:|---:|---:|"]
    for m in METHODS:
        d = conditions[m]
        lines.append(f"| {LABEL[m]} | {d['gap']:.3f}% | {d['ga_evaluations']:,.0f} | {d['sa_evaluations']:,.0f} | {d['sa_calls']:.0f} | {d['elapsed_seconds']:.3f} |")
    lines.extend(["","全方式の総予算は初期化込み100,001評価。単独SAは初期解1回＋近傍100,000回を1本の軌跡で探索し、温度を10から0.01まで全近傍にわたり幾何冷却した。GA＋SAは40個体、4エリートで、10世代ごとに最良個体へ200近傍、計178回SAを適用した。GAのみは全予算をGAに使った。全対Hとランダムで候補とする品質順位帯をそろえた。単独SAとGA系では初期個体数と評価配分が異なる。", "",
         "## 問題ごとの比較", "",
         "| 難易度 | 問題（公開最適値） | 単独SA | GA＋SA＋H | GA＋SA＋ランダム | SA − Hの差［95%区間］（ポイント） | 単独SAの勝／分／敗 |",
         "|---|---|---:|---:|---:|---:|---:|"])
    for n in stats["problems"]:
        v = stats["by_problem"][n]
        c, a = v["conditions"], v["contrasts"]["sa_minus_entropy4"]
        wins = "／".join(map(str,a["lower_equal_higher_pairs"]))
        lines.append(f"| {v['difficulty']} | {n}（{v['optimum']}） | {c['sa']['gap']:.3f}% | {c['entropy4']['gap']:.3f}% | {c['random4']['gap']:.3f}% | {a['diff']:+.3f} {interval(a['ci95'])} | {wins} |")
    base=(ROOT/"visualizer/output/sa_100k_comparison/2026-11-26")
    lines.extend(["",f"![8問の最終成績]({relative(base/'endpoint_by_problem.png',dest)})",
               "",f"![総評価回数に対する最良Gap]({relative(base/'evaluation_trajectory.png',dest)})",
               "", "## 予算・統計・計時", "",
               "- Gapは100 ×（試行の最良メイクスパン − 公開最適値）÷ 公開最適値。小さいほど良い。問題内の15 seedを平均し、各問題を等重みにした。差の符号は単独SAから比較相手を引いた値で、負は単独SAが良い。勝敗は丸める前の整数メイクスパンを比較した。",
               "- 各問題・seedで5方式を対応付けた。区間は問題を固定し、同一問題内の対応seedを全方式まとめて復元抽出した20,000回の2.5・97.5パーセンタイル（NumPy default_rng、乱数112427）。個別問題の区間は多重性未調整。結果は測定した8問でのseed変動を表す。",
               "- 単独SAは100,001評価で温度0.01に到達する。100万評価設定を10万評価で中間観測した単独SAはまだ冷却途中であり、問題・seedも異なるため比較値の代用はできない。",
               f"- 追加した単独SAバッチは{sec['workers']}並列で実経過{sec['batch_wall_seconds']:.2f}秒。GA系の4列は11月25日に別バッチで計測済みの480試行。探索秒には計測日の違いと同時負荷が含まれる。今回は同一評価予算での比較として解釈する。元の工程表・染色体、入力・実行ファイルのハッシュ、参照最適値、評価配分を検証し、既存GA系の4方式の問題別・全体平均を11月25日の集計と照合した。",
               "",f"[全体・問題別の表]({relative(data/'problem_summary.csv',dest)}) ／ [120組の原スコアと対応差]({relative(data/'paired_blocks.csv',dest)}) ／ [600試行の成績と探索秒]({relative(data/'runs.csv',dest)}) ／ [数値集計JSON]({relative(data/'analysis.json',dest)})", "",
               f"[単独SA計測マニフェスト]({relative(SA_SOURCE/'manifest.json',dest)}) ／ [11月25日の4条件集計]({relative(PRIOR,dest)}) ／ [再集計スクリプト]({relative(Path(__file__).resolve(),dest)})", ""])
    return "\n".join(lines)


def main():
    p = JapaneseArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=DAY/"sa_100k_comparison",help="集計の新規保存先")
    p.add_argument("--report-dir",type=Path,default=REPORT,help="報告の新規保存先")
    a = p.parse_args()
    out, doc = a.out.resolve(),a.report_dir.resolve()
    names = [Path(s).stem for s in read_json(PREVIOUS)["experiment"]["instances"]]
    seeds = list(range(2026113000,2026113015))
    baseline = read_json(PREVIOUS)
    prior = read_json(PRIOR)
    require(names == prior["problems"] and seeds==prior["seeds"], "11月25日の問題順・seedと異なります")
    rows, sa_info = collect_sa(SA_SOURCE, names, seeds, baseline)
    sources = {SA_SOURCE.name: sa_info}
    for folder,ids in [(PRIOR_DAY/"all_pairs_extension",HYBRID), (PRIOR_DAY/"ga_only_factorial",GA)]:
        r,sources[folder.name] = collect(folder,ids,seeds,False,baseline)
        rows.update(r)
        require(sources[folder.name]["manifest_sha256"] == prior["sources"][folder.name]["manifest_sha256"], "11月25日の原本ハッシュ不一致")
    require(set(rows)==set(product(names,seeds,METHODS)),"5条件の対応が不足しています")
    contrasts = {"sa_minus_"+m:[("sa",1),(m,-1)] for m in METHODS if m!="sa"}
    groups = {"ALL":effects(rows,names,seeds,METHODS,contrasts)}
    for n in names:
        groups[n] = effects(rows,[n],seeds,METHODS,contrasts)
        r = rows[n,seeds[0],"sa"]
        groups[n].update(difficulty=r["difficulty"],optimum=r["optimum"])
    summaries=[]
    for n,v in groups.items():
        condition = v["conditions"]
        old = prior["overall" if n=="ALL" else "by_problem"]
        if n!="ALL":
            old=old[n]
        for m in METHODS[1:]:
            for field, value in condition[m].items():
                require(math.isclose(value,old["conditions"][m][field],abs_tol=1e-11),f"既存集計との不一致 {n} {m} {field}")
        comparison = v["contrasts"]["sa_minus_entropy4"]
        win,eq,loss=comparison["lower_equal_higher_pairs"]
        summaries.append(dict(scope="overall" if n=="ALL" else "problem",problem=n,
                              difficulty=v.get("difficulty",""),optimum=v.get("optimum",""),blocks=win+eq+loss,
                              **{m:condition[m]["gap"] for m in METHODS},sa_minus_entropy4_pp=comparison["diff"],
                              ci95_low=comparison["ci95"][0],ci95_high=comparison["ci95"][1],sa_wins=win,ties=eq,sa_losses=loss))
    stats=dict(problems=names,seeds=seeds,methods=list(METHODS),trials=len(rows),blocks=len(names)*len(seeds),new_sa_runs=120,
               reused_ga_runs=480,overall=groups.pop("ALL"),by_problem=groups,sources=sources,solver_sha256=baseline["executable"]["sha256"],
               bootstrap=dict(resamples=NBOOT,seed=RNG,unit="固定した各問題内の同一seed。全5方式を対応付けて復元抽出"))
    output_files=["analysis.json","problem_summary.csv","paired_blocks.csv","runs.csv"]
    require(not any((out/f).exists() for f in output_files) and not (doc/"results.md").exists(), "既存ファイルがあります。新しい保存先を指定してください。")
    out.mkdir(parents=True,exist_ok=True); doc.mkdir(parents=True,exist_ok=True)
    blocks=[]
    for n,s in product(names,seeds):
        reference=groups[n]["optimum"]
        b=dict(problem=n,difficulty=groups[n]["difficulty"],seed=s,optimum=reference)
        for m in METHODS:
            row=rows[n,s,m]; b[m+"_makespan"]=row["makespan"]; b[m+"_gap"]=row["gap"]; b[m+"_run"]=row["run_id"]
        for m in METHODS[1:]:
            b["sa_minus_"+m+"_pp"]=100*(b["sa_makespan"]-b[m+"_makespan"])/reference
        blocks.append(b)
    with TemporaryDirectory(dir=out) as temporary:
        stage=Path(temporary)
        write_json(stage/"analysis.json",stats)
        write_csv(stage/"problem_summary.csv",summaries)
        write_csv(stage/"paired_blocks.csv",blocks)
        columns=tuple(rows[names[0],seeds[0],"sa"])
        write_csv(stage/"runs.csv",[{k:r[k] for k in columns} for r in rows.values()])
        for name in output_files:
            os.link(stage/name,out/name)
    with (doc/"results.md").open("x",encoding="utf-8",newline="\n") as fh:
        fh.write(make_report(stats,doc,out))
    print(f"原本{len(rows)}試行・{len(blocks)}対応組を照合しました {out}")


if __name__ == "__main__":
    try:
        main()
    except (OSError,KeyError,ValueError) as e:
        sys.exit("単独SAの比較に失敗しました。"+format_error(e))
