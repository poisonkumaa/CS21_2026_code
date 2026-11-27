"""11月25日全対H・同帯ランダム240原本の探索を観測付きで再生する。"""
from __future__ import annotations

import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path
import statistics
import subprocess
import sys
from time import perf_counter

from build import DEFAULT, ROOT, digest
from cli_ja import JapaneseArgumentParser, format_error

SOURCE = ROOT/"results/research_records/2026-11-25/all_pairs_extension"
OUTPUT = SOURCE.parent/"generation_population_replay"
FIELDS = ("run_id", "generation", "generation_complete", "evaluations", "population_size",
          "population_makespan_sum", "population_mean_gap_pct")


def need(condition, why):
    if not condition:
        raise ValueError(why)


def read(p):
    return json.loads(p.read_bytes())


def save(p, obj):
    with p.open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def remove_times(raw):
    # 実測時計だけを除外する。time_limit_seconds、コンパイラ、乱数型などの設定・環境も比較する。
    raw.pop("process_seconds")
    for key in ("elapsed_seconds", "ga_seconds", "sa_seconds"):
        raw["budget"].pop(key)
    for row in raw["history"]:
        row.pop("elapsed_seconds")
    for event in raw["sa_events"]:
        for key in ("elapsed_seconds_before", "elapsed_seconds_after", "duration_seconds"):
            event.pop(key)


def signature(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def replay(output, source, plan, opt, exe):
    rid = plan["run_id"]
    args = [str(exe), "--instance",plan["instance"],"--config",plan["config"],"--seed",str(plan["seed"])]
    t = perf_counter()
    run = subprocess.run(args, cwd=ROOT, check=True, capture_output=True, timeout=350)
    elapsed = perf_counter()-t
    obs = json.loads(run.stdout)
    process_seconds = obs["process_seconds"]
    search_seconds = obs["budget"]["elapsed_seconds"]
    raw = source/"raw"/(rid+".json")
    record = read(source/(rid+".json"))
    sha = digest(raw)
    orig = read(raw)
    need(sha == record["run_metadata"]["raw_sha256"] and all(orig[k] == record[k] for k in orig),
         f"元の実行結果のハッシュまたは保存内容に不一致 {rid}")
    sums = []
    for i,row in enumerate(obs["history"]):
        n = row.pop("observed_population_size")
        make_sum = row.pop("observed_population_sum")
        need(i == row["generation"] and n == 40 and type(make_sum) is int and
             make_sum >= 40*row["best_makespan"] >= 40*opt, f"世代か集団の計測値に不整合 {rid} {i}")
        sums.append(make_sum)
    need(len(sums)==1789 and len(orig["history"])==len(sums), f"履歴行数が異なります {rid}")
    need(all(x["generation_complete"] for x in obs["history"][:-1]) and
         not obs["history"][-1]["generation_complete"] and not obs["history"][-1]["sa_applied"] and
         obs["history"][-1]["evaluations"]-obs["history"][-2]["evaluations"]==29 and
         obs["history"][-1]["sa_evaluations"]==obs["history"][-2]["sa_evaluations"] and
         sums[-1]==sums[-2], f"終端で最後の確定集団を保持する条件が満たされません {rid}")
    remove_times(orig)
    remove_times(obs)
    if orig!=obs:
        changed = [k for k in set(orig)|set(obs) if orig.get(k) != obs.get(k)]
        raise ValueError(f"観測再生の決定論的出力が元と一致しません {rid} {changed}")
    need(orig["status"] == "ok" and orig["seed"] == plan["seed"] and
         orig["config"]["population_size"]==40 and orig["result"]["termination_reason"]=="evaluation_limit" and
         (orig["budget"]["evaluations"],orig["budget"]["ga_evaluations"],orig["budget"]["sa_evaluations"],
          orig["budget"]["sa_calls"])==(100001,64401,35600,178), f"元の試行条件に不整合 {rid}")
    artifact = output/"observations"/(rid+".json.gz")
    with gzip.open(artifact,"xt",encoding="utf-8",compresslevel=3) as f:
        json.dump(dict(run_id=rid,problem=orig["instance"]["name"],seed=plan["seed"],method=plan["variant"],
                       population_size=40,optimum=opt,sums_by_generation=sums),f,ensure_ascii=False,separators=(",",":"))
    return dict(run_id=rid, instance=orig["instance"]["name"], seed=plan["seed"], method=plan["variant"],
                run_seconds=elapsed, process_seconds=process_seconds, search_seconds=search_seconds, rows=len(sums),
                original_raw_sha256=sha, replay_stdout_sha256=hashlib.sha256(run.stdout).hexdigest(),
                identical_deterministic_sha256=signature(orig), observation_sha256=digest(artifact))


def main(dest, source, build, workers):
    start=perf_counter()
    timestamp=datetime.now(timezone.utc).isoformat()
    m=read(source/"manifest.json")
    build_meta=read(build/"build.json")
    exe=build/"jssp.exe"
    need(digest(exe)==build_meta["executable_sha256"] and 1<=workers<=32, "ビルド情報か並列数が不正です")
    for file in [m["executable"],m["references_file"],m["experiment_file"],*m["configs"],*m["instances"]]:
        need(digest(Path(file["path"]))==file["sha256"],f"保存済みの入力と現在の入力が異なります {file['path']}")
    plans=m["trial_plan"]
    names=[Path(p).stem for p in m["experiment"]["instances"]]
    keys={(Path(p["instance"]).stem,p["seed"],p["variant"]) for p in plans}
    need(len(plans)==240 and len({p["run_id"] for p in plans})==240 and
         keys==set(product(names,range(2026113000,2026113015),('entropy4','random4'))),
         "8問×15seed×2方式の対応に不足または重複があります")
    dest.mkdir(exist_ok=False,parents=True)
    (dest/"observations").mkdir()
    save(dest/"manifest.json",{"purpose":"対照原本の再生による40個体のメイクスパン合計測定",
         "origin":source.relative_to(ROOT).as_posix() if source.is_relative_to(ROOT) else str(source),
         "source_manifest_sha256":digest(source/"manifest.json"),"source_binary_sha256":m["executable"]["sha256"],
         "script_sha256":digest(Path(__file__)), "build":build_meta, "start_utc":timestamp, "workers":workers,
         "plan":[{k:v for k,v in p.items() if k in ("run_id","seed","variant")} | {"problem":Path(p["instance"]).stem} for p in plans]})
    def execute(plan):
        ref=m["references"][Path(plan["instance"]).stem]
        need(ref["kind"]=="optimal" and ref["value"]==ref["upper_bound"]==ref["lower_bound"],"最適値を確認できません")
        return replay(dest,source,plan,ref["value"],exe)
    # 本番を流す前に1件で元の決定論的フィールドが完全一致することを確認する。
    checks=[execute(plans[0])]
    print("最初の試行で元の決定論的出力と一致しました。",flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks=[pool.submit(execute,p) for p in plans[1:]]
        for result in as_completed(tasks):
            checks.append(result.result())
            if len(checks)%20==0:
                print(f"原本と照合済み {len(checks)}/240",flush=True)
    wall_solver=perf_counter()-start
    checks.sort(key=lambda x:x["run_id"])
    with (dest/"replay_verification.csv").open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(checks[0]))
        writer.writeheader()
        writer.writerows(checks)
    csv_file=dest/"population_means.csv.gz"
    with gzip.open(csv_file,"xt",encoding="utf-8",newline="",compresslevel=5) as f:
        writer=csv.writer(f)
        writer.writerow(FIELDS)
        for check in checks:
            run=check["run_id"]
            path=dest/"observations"/(run+".json.gz")
            need(digest(path)==check["observation_sha256"],f"観測ファイルが異なります {run}")
            with gzip.open(path,"rt",encoding="utf-8") as g:
                obs=json.load(g)
            orig=read(source/"raw"/(run+".json"))["history"]
            optimum=obs["optimum"]
            for val,row in zip(obs["sums_by_generation"],orig,strict=True):
                gap=100*(val-40*optimum)/(40*optimum)
                writer.writerow([run,row["generation"],int(row["generation_complete"]),row["evaluations"],40,val,gap])
    timing={k:{"mean_search_seconds":statistics.mean(c["search_seconds"] for c in checks if c["method"]==k),
               "sum_search_seconds":sum(c["search_seconds"] for c in checks if c["method"]==k)}
            for k in ('entropy4','random4')}
    save(dest/"verification.json",dict(verified_runs=len(checks), row_count=sum(c["rows"] for c in checks), workers=workers,
        timing=timing, wall_seconds_through_replays=wall_solver, wall_seconds_including_aggregation=perf_counter()-start,
        finished_utc=datetime.now(timezone.utc).isoformat(), history_sha256=digest(csv_file),
        verification_csv_sha256=digest(dest/"replay_verification.csv"), 
        excluded_original_fields=["process_seconds","budget.elapsed_seconds","budget.ga_seconds","budget.sa_seconds",
            "history[].elapsed_seconds","sa_events[].elapsed_seconds_before","sa_events[].elapsed_seconds_after",
            "sa_events[].duration_seconds"],
        semantic="世代0は初期40個体、完了世代は必要ならSAを反映した確定40個体。終端1788は新規子29個体の生成後に停止し、集団は1787の40個体を保持。"
    ))
    print(f"全{len(checks)}試行と世代集団の合計値を保存しました {csv_file}",flush=True)


if __name__=="__main__":
    p=JapaneseArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=SOURCE,help="原試行のフォルダ")
    p.add_argument("--out",type=Path,default=OUTPUT,help="新規の観測保存先")
    p.add_argument("--build",type=Path,default=DEFAULT,help="観測版のビルド先")
    p.add_argument("--workers",type=int,default=8,help="並列実行数")
    ns=p.parse_args()
    try:
        main(ns.out.resolve(),ns.source.resolve(),ns.build.resolve(),ns.workers)
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as e:
        sys.exit("観測再生の実行または照合に失敗しました。"+format_error(e))
