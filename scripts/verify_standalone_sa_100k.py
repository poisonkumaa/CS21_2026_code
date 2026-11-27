"""単独SAの10万近傍試行を11月25日の比較条件と照合する。"""
from bisect import bisect_right
from itertools import product
from math import isclose
from pathlib import Path
from statistics import mean
from time import perf_counter
import sys

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, chromosome_errors, file_hash, read_instance, read_json, success_errors, write_json

BASE = ROOT / "results/research_records/2026-11-26/standalone_sa_100k"
REFERENCE = ROOT / "results/research_records/2026-11-25/all_pairs_extension/manifest.json"
OLD = ROOT / "results/research_records/2026-11-20/entropy_elite_100k/manifest.json"
CFG = ROOT / "configs/2026-11-20_entropy_selection/sa.json"


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


def audit(folder):
    start = perf_counter()
    manifest = read_json(folder / "manifest.json")
    old, reference = read_json(OLD), read_json(REFERENCE)
    summary = read_json(folder / "summary.json")
    inputs = {r["path"]: read_instance(Path(r["path"])) for r in manifest["instances"]}
    input_hashes = {r["path"]: r["sha256"] for r in manifest["instances"]}
    cfg = read_json(CFG)
    original_cfg = next(x for x in old["configs"] if Path(x["path"]) == CFG)
    ensure(manifest["configs"] == [original_cfg] and manifest["executable"]["sha256"] ==
           old["executable"]["sha256"] == reference["executable"]["sha256"], "従来の単独SA設定・exeとの一致を確認できません")
    for rec in [*manifest["instances"],original_cfg,manifest["executable"],manifest["references_file"],
                manifest["difficulty_catalog_file"], manifest["experiment_file"]]:
        ensure(file_hash(Path(rec["path"])) == rec["sha256"], f"原本の指紋が異なります {rec['path']}")
    ensure(manifest["instances"] == reference["instances"] and manifest["references"] == reference["references"]
           and manifest["difficulty_catalog_file"] == reference["difficulty_catalog_file"]
           and manifest["experiment"]["seeds"] == reference["experiment"]["seeds"] == list(range(2026113000,2026113015))
           and manifest["run_count"] == summary["total_runs"] == summary["successful_runs"] == 120
           and summary["failed_runs"] == 0, "同一問題・seed・最適値・完了数を確認できません")
    records = []
    seen = set()
    for run in manifest["trial_plan"]:
        run_id, ip, seed = run["run_id"], run["instance"], run["seed"]
        name = Path(ip).stem
        ensure((name,seed) not in seen and run["variant"] == "sa", f"条件の重複または方式不一致 {run_id}")
        seen.add((name,seed))
        wrapped = read_json(folder / (run_id + ".json"))
        metadata, b = wrapped["run_metadata"], wrapped["budget"]
        raw = folder / "raw" / (run_id+".json")
        ensure(file_hash(raw) == metadata["raw_sha256"] and
               all(wrapped.get(k) == v for k,v in read_json(raw).items()), f"生ログと収録結果の不一致 {run_id}")
        ensure(metadata["binary_sha256"] == manifest["executable"]["sha256"] and
               metadata["config_sha256"] == original_cfg["sha256"] and
               metadata["instance_sha256"] == input_hashes[ip] and metadata["experiment_sha256"] == manifest["experiment_file"]["sha256"]
               and wrapped["run_id"] == run_id and wrapped["execution"]["returncode"] == 0
               and all(wrapped["config"].get(k) == v for k,v in cfg.items()),f"設定の再現確認に失敗 {run_id}")
        errors = success_errors(wrapped,inputs[ip],expected_seed=seed,expected_method="sa")
        ensure(not errors, f"工程表の検証に失敗 {run_id} {errors}")
        errors = chromosome_errors(wrapped, inputs[ip])
        ensure(not errors,f"最終染色体から復号した工程表が一致しません {run_id} {errors}")
        best = wrapped["best_improvements"]
        scores = [x["makespan"] for x in best]
        ticks = [x["evaluations"] for x in best]
        ensure(ticks[0] == 1 and ticks[-1] <= 100001 and all(a<b for a,b in zip(ticks,ticks[1:]))
               and all(a>b for a,b in zip(scores,scores[1:])) and scores[-1] == wrapped["result"]["makespan"]
               and wrapped["result"]["termination_reason"] == "evaluation_limit"
               and wrapped["result"]["generations"] == 100000, f"最良値または停止理由の不一致 {run_id}")
        ensure([b[k] for k in ("evaluations","sa_initial_evaluations","sa_evaluations","ga_evaluations","sa_calls")]
               == [100001,1,100001,0,1],f"評価予算の不一致 {run_id}")
        ensure(len(wrapped["sa_events"]) == 1,f"SA実行数の不一致 {run_id}")
        event = wrapped["sa_events"][0]
        ensure([event[k] for k in ("initial_temperature","final_temperature","neighbor_evaluations",
                                   "evaluations_before","evaluations_after","global_best_before","global_best_after")]
               == [10,.01,100000,1,100001,scores[0],scores[-1]] and event["termination_reason"] == "evaluation_limit",
               f"温度端点・近傍評価数の不一致 {run_id}")
        history = wrapped["history"]
        ensure([r["generation"] for r in history] == list(range(0,100001,1000)),f"温度ログの時点が異なります {run_id}")
        for row in history:
            step = row["generation"]
            ensure(row["evaluations"] == 1+step and row["entropy_after_sa"] is None and
                   row["best_makespan"] == scores[bisect_right(ticks,step+1)-1],f"履歴の最良値または時点が異なります {run_id}")
            if step:
                expected_t = 10*(.01/10)**((step-1)/99999)
                ensure(isclose(expected_t,row["sa_temperature"],rel_tol=1e-12), f"100,000近傍での幾何冷却に不一致 {run_id}")
        opt = manifest["references"][name]
        ensure(opt["kind"] == "optimal" and opt["value"] == opt["lower_bound"] == opt["upper_bound"] <= scores[-1],
               f"公開最適値との整合を確認できません {run_id}")
        records.append({"run_id":run_id,"instance":name,"seed":seed,"makespan":scores[-1],"optimal":opt["value"],
                        "gap_pct":100*(scores[-1]-opt["value"])/opt["value"],"elapsed_seconds":b["elapsed_seconds"],
                        "raw_sha256":metadata["raw_sha256"]})
    ensure(seen == set(product((Path(x).stem for x in inputs),reference["experiment"]["seeds"])), "対応条件に不足があります")
    return {"verified_runs":len(records),"matched_problem_seed_blocks":len(seen),"source_manifest_sha256":file_hash(folder/"manifest.json"),
            "reference_hybrid_sha256":file_hash(REFERENCE),"historic_sa_sha256":file_hash(OLD),"binary_sha256":manifest["executable"]["sha256"],
            "config_sha256":original_cfg["sha256"],"checks":["工程表の制約・時間","染色体からの工程表の独立復号","生ログSHA-256と原本内容",
            "budget/イベント/全履歴の冷却・最良値","同一の8問題・15seed・SHA-256・公開最適値"],
            "mean_gap_pct":mean(r["gap_pct"] for r in records),"mean_search_seconds":mean(r["elapsed_seconds"] for r in records),
            "timing":summary["timing"],"solver":{"initial_evaluations":1,"neighbor_evaluations":100000,"total":100001,
            "temperature_start":10,"temperature_last":.01,"calls":1,"neighborhood":"異なるジョブの2位置を選び、1/2ずつで交換または挿入"},
            "audit_elapsed_seconds":perf_counter()-start,"runs":records}


if __name__=="__main__":
    p = JapaneseArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=BASE,help="ソルバーの原記録を含むフォルダ")
    p.add_argument("--output",type=Path,help="新しく作成する検証結果JSON")
    args=p.parse_args()
    try:
        output=args.output or args.source/"verification.json"
        ensure(not output.exists(),"保存先が既に存在します。新しいファイル名を指定してください。")
        stats=audit(args.source)
        write_json(output,stats)
        print(f"{stats['verified_runs']}試行の照合を完了しました {output}")
    except (OSError,ValueError,KeyError) as exc:
        sys.exit("単独SAの照合に失敗しました。"+format_error(exc))
