"""ta20jsの保存試行を再生し、第1,787世代の全工程表を検証して保存する。"""
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import gzip
from itertools import combinations
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from gantt_example_replay.build import build, digest
from cli_ja import JapaneseArgumentParser, format_error
# 古い観測版ランナーの build 参照は、そのランナーと同じディレクトリを基準とする。
sys.path.insert(0, str(ROOT / "scripts/generation_population"))
from generation_population.run import need, read, remove_times, signature

ORIGINAL = ROOT / "results/research_records/2026-11-25/all_pairs_extension"
PRIOR = ROOT / "results/research_records/2026-11-30/entropy_scale_replay"
DEST = ROOT / "results/research_records/2026-11-30/gantt_example_replay"
SEED = 2026113003
GENERATION = 1787


def parse_population(stderr, instance):
    jobs, machines = instance["jobs"], instance["machines"]
    specs = {(op["job"], op["step"]): (op["machine"], op["duration"]) for op in instance["operations"]}
    members, votes = [], [0] * (machines * math.comb(jobs, 2))
    for line in stderr.decode("ascii").splitlines():
        slot, makespan, *packed = map(int, line.split())
        need(slot == len(members) + 1 and len(packed) == jobs * machines * 5, "工程表の個体IDまたは工程数が不正です。")
        ops = [packed[i:i+5] for i in range(0, len(packed), 5)]
        need(len({(j,s) for j,s,*_ in ops}) == jobs * machines, "工程に重複があります。")
        previous_end = [0] * jobs
        machine_ops = [[] for _ in range(machines)]
        for j,s,m,start,end in sorted(ops):
            need(start >= previous_end[j] and (m, end-start) == specs[j,s], "ジョブの順序・機械・処理時間が問題と一致しません。")
            previous_end[j] = end
            machine_ops[m].append((start,end,j))
        need(max(previous_end) == makespan, "最終完了時刻がメイクスパンと一致しません。")
        feature = 0
        for items in machine_ops:
            items.sort()
            need(len(items) == jobs and len({j for _,_,j in items}) == jobs and
                 all(a[1] <= b[0] for a,b in zip(items,items[1:])), "機械に工程の重複または欠落があります。")
            rank = {j:i for i,(_,_,j) in enumerate(items)}
            for a,b in combinations(range(jobs), 2):
                votes[feature] += rank[a] < rank[b]
                feature += 1
        members.append(dict(id=slot, makespan=makespan, operations=ops))
    need(len(members) == 40, "観測した集団の個体数が40と異なります。")
    histogram = [0]*21
    for k in votes:
        histogram[min(k,40-k)] += 1
    return members, histogram


def replay(plan, exe, inputs, instance):
    run_id, method = plan["run_id"], plan["variant"]
    raw_path = ORIGINAL / "raw" / (run_id+".json")
    record, source = read(ORIGINAL / (run_id+".json")), read(raw_path)
    need(digest(raw_path) == record["run_metadata"]["raw_sha256"] and
         all(record[k] == source[k] for k in source), f"元試行の原本が一致しません：{run_id}")
    for key in ("instance", "config"):
        path = Path(plan[key])
        need(digest(path) == inputs[path], f"元試行の入力と異なります：{path}")
    start = perf_counter()
    run = subprocess.run([str(exe),"--instance",plan["instance"],"--config",plan["config"],"--seed",str(SEED)],
                         cwd=ROOT, capture_output=True,check=True,timeout=240)
    seconds = perf_counter()-start
    observed = json.loads(run.stdout)
    search_seconds = observed["budget"]["elapsed_seconds"]
    for output in (observed, source):
        remove_times(output)
    need(source == observed, f"元試行と再生試行の探索結果が一致しません：{run_id}")
    members, hist = parse_population(run.stderr, instance)
    with (PRIOR / "runs.csv").open(encoding="utf-8-sig", newline="") as f:
        ref = next(r for r in csv.DictReader(f) if r["run_id"] == run_id)
    row = source["history"][GENERATION]
    need(row["generation"] == GENERATION and row["generation_complete"] and row["evaluations"] == int(ref["evaluations"])
         and observed["budget"]["evaluations"] == 100001 and [int(ref[f"minority_{k}"]) for k in range(21)] == hist,
         f"評価回数または集団の機械順序ヒストグラムが保存値と一致しません：{run_id}")
    entropy = 0.
    for k in range(1,21):
        p = k/40
        entropy -= hist[k] * (p*math.log2(p)+(1-p)*math.log2(1-p))/sum(hist)
    need(abs(entropy-row["entropy_after_sa"]) < 1e-12, f"票分布と保存Hが一致しません：{run_id}")
    sum_path = ORIGINAL.parent / "generation_population_replay" / "observations" / (run_id+".json.gz")
    with gzip.open(sum_path,"rt",encoding="utf-8") as f:
        need(sum(m["makespan"] for m in members) == json.load(f)["sums_by_generation"][GENERATION],
             f"40個体のメイクスパン合計が過去の再生と異なります：{run_id}")
    data = dict(run_id=run_id, entropy=entropy, evaluations=row["evaluations"], individuals=members)
    evidence = dict(raw_sha256=digest(raw_path), identical_deterministic_sha256=signature(observed),
                    histogram=hist, archive_entropy=row["entropy_after_sa"], budget=observed["budget"],
                    best_so_far=row["best_makespan"], observation_seconds=seconds, search_seconds=search_seconds)
    return method, data, evidence


def main(dest, existing_build):
    start = perf_counter()
    manifest = read(ORIGINAL / "manifest.json")
    inputs = {Path(i["path"]):i["sha256"] for i in manifest["instances"]+manifest["configs"]}
    plans = [p for p in manifest["trial_plan"] if p["seed"] == SEED and Path(p["instance"]).stem == "ta20js"]
    need(len(plans) == 2 and {p["variant"] for p in plans} == {"random4","entropy4"}, "対象の元試行を特定できません。")
    inst_path = ROOT / "benchmarks-main/jobshop/instances/json/ta20js.json"
    instance = read(inst_path)
    need(not dest.exists(), f"同じ記録がすでにあります：{dest}")
    with TemporaryDirectory() as temporary:
        exe = existing_build / "jssp.exe" if existing_build else build(Path(temporary)/"solver")
        identity = read(exe.parent / "build.json")
        need(digest(exe) == identity["executable_sha256"] and
             digest(Path(__file__).with_name("observe.hpp")) == identity["observer_sha256"], "隔離ビルドの同一性を確認できません。")
        with ThreadPoolExecutor(max_workers=2) as pool:
            entries = list(pool.map(lambda p: replay(p,exe,inputs,instance), plans))
    data = dict(problem="ta20js", seed=SEED, generation=GENERATION, jobs=instance["jobs"], machines=instance["machines"],
                operation_fields=["job","step","machine","start","end"], methods={m:d for m,d,_ in entries})
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temporary:
        stage = Path(temporary)/"files"
        stage.mkdir()
        with (stage/"populations.json").open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",",":"))
        audit = dict(date_jst=datetime.now(timezone(timedelta(hours=9))).isoformat(), generation=GENERATION,
                     replayed_runs=len(entries), verified_individuals=80, original_manifest_sha256=digest(ORIGINAL/"manifest.json"),
                     input_instance_json_sha256=digest(inst_path), prior_votes_sha256=digest(PRIOR/"runs.csv"), build=identity,
                     populations_sha256=digest(stage/"populations.json"), replay_script_sha256=digest(Path(__file__)),
                     seconds=perf_counter()-start, verified={m:v for m,_,v in entries})
        (stage/"verification.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf-8")
        stage.rename(dest)
    print(dest/"populations.json", flush=True)


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEST, help="新しく作成する記録ディレクトリ")
    parser.add_argument("--build", type=Path, help="作成済みの同一観測版ビルド")
    args = parser.parse_args()
    try:
        main(args.dest, args.build)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        sys.exit("ガントチャートの工程表を再生できませんでした。" + format_error(error))

