"""保存済みの全240試行を再生し、世代集団の順序の分岐とHを直接照合する。"""
import csv
import hashlib
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
import statistics
import subprocess
import sys
from time import perf_counter

from build import DEFAULT, ROOT, digest
from cli_ja import JapaneseArgumentParser, format_error
from generation_population.run import need, read, remove_times, save, signature

SOURCE = ROOT / "results/research_records/2026-11-25/all_pairs_extension"
DEST = ROOT / "results/research_records/2026-11-30/entropy_scale_replay"
GENS = [0, 1, 16, 50, 250, 894, 1787]


def entropy(k):
    p = k / 40
    return -(p * math.log2(p) + (1-p) * math.log2(1-p)) if k else 0.0


def replay(plan, exe, output):
    rid = plan["run_id"]
    start = perf_counter()
    cmd = [str(exe), "--instance", plan["instance"], "--config", plan["config"], "--seed", str(plan["seed"])]
    run = subprocess.run(cmd, cwd=ROOT, capture_output=True, check=True, timeout=300)
    wall = perf_counter() - start
    observed = json.loads(run.stdout)
    source_file = SOURCE / "raw" / (rid + ".json")
    source = read(source_file)
    record = read(SOURCE / (rid + ".json"))
    need(digest(source_file) == record["run_metadata"]["raw_sha256"] and all(source[k] == record[k] for k in source),
         f"元試行の保存内容が異なります：{rid}")
    search_seconds = observed["budget"]["elapsed_seconds"]
    for full in [source, observed]:
        remove_times(full)
    need(source == observed, f"時計以外の決定論的出力が一致しません：{rid}")
    problem = source["instance"]["name"]
    jobs, machines = (source["instance"][k] for k in ("jobs", "machines"))
    features = machines * jobs * (jobs-1) // 2
    rows = []
    for line in run.stderr.decode("ascii").splitlines():
        prefix, *values = line.split()
        g, n, *hist = map(int, values)
        need(prefix == "votes" and n == 40 and len(hist) == 21 and sum(hist) == features and min(hist) >= 0,
             f"集団票の集計に不整合があります：{rid} 第{g}世代")
        row = source["history"][g]
        h = sum(entropy(k) * count for k, count in enumerate(hist)) / features
        # 異なる2個体を抽出する780通りのうち、少数票kと多数票40-kにまたがるのはk(40-k)通り。
        discordant = sum(k * (40-k) * count for k, count in enumerate(hist))
        need(row["generation"] == g and row["generation_complete"] and
             math.isclose(h, row["entropy_after_sa"], abs_tol=1e-12, rel_tol=0),
             f"元の集団Hとの差が許容範囲を超えました：{rid} 第{g}世代")
        rows.append(dict(run_id=rid, problem=problem, seed=plan["seed"], method=plan["variant"], generation=g,
                         features=features, population_size=n, entropy=h, logged_entropy=row["entropy_after_sa"],
                         disagreement=discordant/(math.comb(n, 2)*features), variable_fraction=1-hist[0]/features,
                         expected_discordant_features=discordant/math.comb(n, 2), best_makespan=row["best_makespan"],
                         evaluations=row["evaluations"], **{f"minority_{k}": v for k,v in enumerate(hist)},
                         search_seconds=search_seconds))
    need([r["generation"] for r in rows] == GENS and source["history"][-2]["generation"] == 1787 and
         not source["history"][-1]["generation_complete"] and source["budget"]["evaluations"] == 100001,
         f"観測世代または評価上限が一致しません：{rid}")
    verification = dict(run_id=rid, source_sha256=record["run_metadata"]["raw_sha256"],
                        replay_stdout_sha256=hashlib.sha256(run.stdout).hexdigest(), deterministic_sha256=signature(source),
                        replay_seconds=wall, search_seconds=search_seconds)
    save(output / "observations" / (rid + ".json"), dict(rows=rows, verification=verification))
    return rows, verification


def write_csv(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main(dest, build_dir, workers):
    start = perf_counter()
    manifest = read(SOURCE / "manifest.json")
    identity = read(build_dir / "build.json")
    exe = build_dir / "jssp.exe"
    need(1 <= workers <= 32 and digest(exe) == identity["executable_sha256"], "並列数または実行ファイルが不正です。")
    for item in [manifest["executable"], manifest["references_file"], manifest["experiment_file"], *manifest["configs"], *manifest["instances"]]:
        need(digest(Path(item["path"])) == item["sha256"], f"元試行の入力と一致しません：{item['path']}")
    plans = sorted(manifest["trial_plan"], key=lambda p: (p["seed"], p["instance"], p["variant"]))
    names = [Path(p).stem for p in manifest["experiment"]["instances"]]
    need(len(plans) == len({p["run_id"] for p in plans}) == 240 and
         {(Path(p["instance"]).stem, p["seed"], p["variant"]) for p in plans}
         == set(product(names,range(2026113000,2026113015),("entropy4","random4"))),
         "8問×15 seed×2方式で試行が揃っていません。")
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "observations").mkdir()
    save(dest / "manifest.json", dict(origin=SOURCE.relative_to(ROOT).as_posix(), source_manifest_sha256=digest(SOURCE / "manifest.json"),
         start_utc=datetime.now(timezone.utc).isoformat(), build=identity, script_sha256=digest(Path(__file__)),
         generations=GENS, workers=workers, seeds_per_problem=15, population_size=40, expected_runs=len(plans),
         weighting="同じ問題・世代・方式の15 seedを平均し、8問を等重み平均。各試行では全機械・全ジョブ対を等重み。"))
    rows, checks = [], []
    def observe(plan):
        return replay(plan, exe, dest)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for values, check in pool.map(observe, plans):
            rows.extend(values)
            checks.append(check)
            if len(checks) % 16 == 0:
                print(f"照合済み {len(checks)}/{len(plans)}", flush=True)
    final = [r for r in rows if r["generation"] == GENS[-1]]
    write_csv(dest / "runs.csv", final)
    write_csv(dest / "checkpoints.csv", rows)
    write_csv(dest / "replay_verification.csv", checks)
    summary = {}
    for method in ("entropy4", "random4"):
        subset = [r for r in final if r["method"] == method]
        summary[method] = {k:statistics.mean(r[k] for r in subset) for k in
                           ("entropy", "disagreement", "variable_fraction", "expected_discordant_features", "search_seconds")}
    save(dest / "verification.json", dict(verified_runs=len(checks), verified_checkpoint_rows=len(rows),
         maximum_entropy_error=max(abs(r["entropy"]-r["logged_entropy"]) for r in rows), final=summary,
         wall_seconds=perf_counter()-start, finish_utc=datetime.now(timezone.utc).isoformat(),
         csv_sha256={f.name:digest(f) for f in dest.glob("*.csv")}))
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEST, help="新しく作成する観測記録の保存先")
    parser.add_argument("--build", type=Path, default=DEFAULT, help="観測版のビルド先")
    parser.add_argument("--workers", type=int, default=8, help="並列数")
    args = parser.parse_args()
    try:
        main(args.dest.resolve(), args.build.resolve(), args.workers)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit("観測再生できませんでした。" + format_error(error))
