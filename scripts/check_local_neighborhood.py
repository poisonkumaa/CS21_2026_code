"""Verify and audit the swap/insertion neighborhood of each recorded best chromosome."""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from itertools import combinations, product
import os
from pathlib import Path
import shutil
from statistics import mean
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from cli_ja import JapaneseArgumentParser, format_error
from aggregate import load_references
from benchmark_catalog import load_catalog
from common import ROOT, file_hash, read_instance, read_json, resolve_path, success_errors, utc_now, write_json
from research_records import reserve_dated_directory


def build_checker(directory):
    exe = directory / ("check_local_neighborhood.exe" if os.name == "nt" else "check_local_neighborhood")
    compiler = shutil.which("g++")
    if compiler is None:
        raise ValueError("C++17のコンパイラg++が見つかりません")
    sources = ["scripts/check_local_neighborhood.cpp", "src/evaluation.cpp"]
    flags = ["-std=c++17", "-O2", "-DNDEBUG", "-finput-charset=UTF-8", "-fexec-charset=UTF-8", "-I", "src"]
    if os.name == "nt":
        flags.append("-static")
    subprocess.run([compiler, *flags, *sources, "-o", str(exe)], cwd=ROOT, check=True)
    version = subprocess.check_output([compiler, "--version"], encoding="utf-8", errors="replace")
    return exe, {"compiler": version.splitlines()[0], "flags": flags, "binary_sha256": file_hash(exe),
                 "source_sha256": {s: file_hash(ROOT / s) for s in [*sources, "src/evaluation.hpp", "src/model.hpp"]}}


def check_chromosome(exe, instance, chromosome, makespan, optimum, schedule):
    values = [instance["jobs"], instance["machines"]]
    for job in instance["operations"]:
        for machine, duration in job:
            values.extend((machine, duration))
    values.extend(chromosome)
    values.extend((makespan, optimum))
    for op in sorted(schedule, key=lambda r: (r["job"], r["step"])):
        values.extend((op["machine"], op["start"], op["end"]))
    process = subprocess.run([str(exe)], input=" ".join(map(str, values)), capture_output=True,
                             text=True, encoding="utf-8", check=False)
    if process.returncode:
        raise ValueError(process.stderr.strip() or "近傍検証プログラムが異常終了しました")
    move, start, end, score, swaps, inserts, seconds = process.stdout.split()
    if move not in ("local", "swap", "insert"):
        raise ValueError("近傍検証の終了状態が不正です")
    witness = None if move == "local" else {
        "move": move, "from": int(start), "to": int(end), "makespan": int(score)}
    return {"local_optimum": move == "local", "witness": witness, "swap_evaluations": int(swaps),
            "insert_evaluations": int(inserts), "neighbors_evaluated": int(swaps) + int(inserts),
            "verification_seconds": float(seconds)}


def checked_inputs(manifest):
    configs, instances = {}, {}
    for key, records in (("configs", configs), ("instances", instances)):
        declared = manifest["experiment"][key]
        paths = {Path(p.replace("\\", "/")).stem: resolve_path(p) for p in declared}
        if len(paths) != len(declared):
            raise ValueError(f"{key} のファイル名が重複しています")
        for item in manifest[key]:
            name = Path(item["path"].replace("\\", "/")).stem
            path = paths[name]
            if file_hash(path) != item["sha256"]:
                raise ValueError(f"入力ファイルのハッシュが保存記録と一致しません：{path}")
            value = read_json(path) if key == "configs" else read_instance(path)
            records[item["path"]] = (name, value, item["sha256"])
    reference_path = resolve_path(manifest["experiment"]["references"])
    catalog_path = resolve_path(manifest["experiment"]["difficulty_catalog"])
    if (file_hash(reference_path) != manifest["references_file"]["sha256"]
            or file_hash(catalog_path) != manifest["difficulty_catalog_file"]["sha256"]):
        raise ValueError("公開参照値のファイルが実験時の版と異なります")
    references = load_references(reference_path)
    catalog = load_catalog(catalog_path)
    for name, _, digest in instances.values():
        ref = manifest["references"][name]
        if any(ref[k] != references[name][k] for k in ("kind", "value", "upper_bound", "lower_bound")):
            raise ValueError(f"{name} の公開最適値と保存値が一致しません")
        cat = manifest["difficulty_catalog"]["instances"][name]
        if cat["difficulty"] != catalog["instances"][name]["difficulty"] or digest != catalog["instances"][name]["sha256"]:
            raise ValueError(f"{name} の難易度または問題のハッシュが公開分類と一致しません")
    return configs, instances


def inspect_trial(folder, exe, trial, manifest, configs, instances):
    timer = time.perf_counter()
    run = read_json(folder / (trial["run_id"] + ".json"))
    name, instance, instance_hash = instances[trial["instance"]]
    method, cfg, cfg_hash = configs[trial["config"]]
    ref = manifest["references"][name]
    cat = manifest["difficulty_catalog"]["instances"][name]
    meta = run["run_metadata"]
    if (run["run_id"] != trial["run_id"] or any(run["config"].get(k) != v for k, v in cfg.items())
            or run["execution"]["returncode"] != 0 or run["validation"].get("independent_schedule_check") is not True
            or meta["binary_sha256"] != manifest["executable"]["sha256"] or meta["config_sha256"] != cfg_hash
            or meta["instance_sha256"] != instance_hash or cat["sha256"] != instance_hash
            or meta["experiment_sha256"] != manifest["experiment_file"]["sha256"]
            or meta["config_path"] != trial["config"] or meta["instance_path"] != trial["instance"]
            or ref["kind"] != "optimal" or ref["lower_bound"] != ref["value"] or ref["upper_bound"] != ref["value"]):
        raise ValueError(f"{trial['run_id']} の設定・元データ・公開最適値が照合できません")
    errors = success_errors(run, instance, expected_method=cfg["method"], expected_seed=trial["seed"])
    if errors:
        raise ValueError(f"{trial['run_id']} のスケジュールが不正です：" + "、".join(errors))
    score = run["result"]["makespan"]
    result = check_chromosome(exe, instance, run["chromosome"], score, ref["value"], run["schedule"])
    return {"instance": name, "difficulty": cat["difficulty"], "seed": trial["seed"], "method": method,
            "run_id": trial["run_id"], "optimum": ref["value"], "makespan": score,
            **result, "trial_wall_seconds": time.perf_counter() - timer}


def inspect_plan(folder, exe, manifest, configs, instances, workers, follow):
    plan = manifest["trial_plan"]
    if len({r["run_id"] for r in plan}) != len(plan) or len(plan) != manifest["run_count"]:
        raise ValueError("マニフェストの試行番号または試行数が不正です")
    expected = set(product(instances, configs, manifest["experiment"]["seeds"]))
    if expected != {(t["instance"], t["config"], t["seed"]) for t in plan} or len(expected) != len(plan):
        raise ValueError("問題・手法・seedの組に不足または重複があります")
    summary_file = folder / "summary.json"
    if not follow and not summary_file.is_file():
        raise ValueError("元の実験がまだ集計されていません。完了した試行から検証するには --follow を指定してください")
    seen_sizes, results, inflight = {}, [], set()
    remaining = {r["run_id"]: r for r in plan}
    idle = 0.0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while remaining or inflight:
            finished = summary_file.is_file()
            for key in list(remaining):
                if len(inflight) >= workers * 2:
                    break
                path = folder / (key + ".json")
                if not path.is_file():
                    if finished:
                        raise ValueError(f"完了した実験に結果ファイルがありません：{path}")
                    continue
                # The main runner serializes JSON before a direct write. Wait for a stable
                # size on two polls during live runs, so readers see the finished output.
                size = path.stat().st_size
                if not finished and (not size or seen_sizes.get(key) != size):
                    seen_sizes[key] = size
                    continue
                f = pool.submit(inspect_trial, folder, exe, remaining.pop(key), manifest, configs, instances)
                inflight.add(f)
            if inflight:
                ready, inflight = wait(inflight, timeout=1, return_when=FIRST_COMPLETED)
                for f in ready:
                    results.append(f.result())
                    if len(results) % 100 == 0 or len(results) == len(plan):
                        print(f"近傍を検証しました：{len(results)}/{len(plan)}", flush=True)
            elif remaining:
                started = time.perf_counter()
                time.sleep(1)
                idle += time.perf_counter() - started
    while not summary_file.is_file():
        started = time.perf_counter()
        time.sleep(1)
        idle += time.perf_counter() - started
    summary = read_json(summary_file)
    if not (summary["successful_runs"] == summary["total_runs"] == len(results) and summary["failed_runs"] == 0):
        raise ValueError("元の実験の成功試行数と検証件数が一致しません")
    return sorted(results, key=lambda r: r["run_id"]), idle


def describe(runs):
    n = len(runs)
    local = sum(r["local_optimum"] for r in runs)
    return {"runs": n, "local_optima": local, "improvable": n - local,
            "mean_gap_pct": mean(100 * (r["makespan"] - r["optimum"]) / r["optimum"] for r in runs),
            "neighbors_evaluated": sum(r["neighbors_evaluated"] for r in runs),
            "verification_seconds_total": sum(r["verification_seconds"] for r in runs)}


def summarize(runs):
    methods, difficulties = defaultdict(list), defaultdict(lambda: defaultdict(list))
    for row in runs:
        methods[row["method"]].append(row)
        difficulties[row["difficulty"]][row["method"]].append(row)
    pairs = []
    lookup = {m: {(r["instance"], r["seed"]): r["local_optimum"] for r in rows} for m, rows in methods.items()}
    for a, b in combinations(sorted(methods), 2):
        counts = Counter((value, lookup[b][key]) for key, value in lookup[a].items())
        pairs.append({"first": a, "second": b, "both_local": counts[True, True],
                      "only_first_local": counts[True, False], "only_second_local": counts[False, True],
                      "neither_local": counts[False, False]})
    return {"methods": {m: describe(v) for m, v in sorted(methods.items())}, "pairs": pairs,
            "groups": {d: {m: describe(rows) for m, rows in group.items()} for d, group in difficulties.items()}}


def main():
    parser = JapaneseArgumentParser(description="保存された最良解の交換・挿入近傍を調べ、厳密改善の証人または局所最適の判定を日付付きで保存します。")
    parser.add_argument("--input-dir", required=True, help="実験結果フォルダ")
    parser.add_argument("--output-dir", help="新規フォルダ。省略時は研究記録の日付フォルダを使用します")
    parser.add_argument("--workers", type=int, default=1, help="同時に近傍を調べる試行数")
    parser.add_argument("--follow", action="store_true", help="進行中の実験から保存済み試行を順次検証します")
    args = parser.parse_args()
    try:
        timer, started_at = time.perf_counter(), utc_now()
        if args.workers < 1:
            raise ValueError("--workersには正の整数を指定してください")
        folder = resolve_path(args.input_dir)
        manifest_path = folder / "manifest.json"
        manifest = read_json(manifest_path)
        configs, instances = checked_inputs(manifest)
        if args.output_dir:
            out = resolve_path(args.output_dir)
            out.mkdir(parents=True, exist_ok=False)
        else:
            out = reserve_dated_directory(ROOT / "results/research_records", "entropy_neighborhood")
        build = ROOT / "build"
        build.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=build, prefix="neighborhood-") as temporary:
            exe, metadata = build_checker(Path(temporary))
            compile_seconds = time.perf_counter() - timer
            runs, idle = inspect_plan(folder, exe, manifest, configs, instances, args.workers, args.follow)
        report = {
            "schema_version": 1, "source": str(folder), "manifest_sha256": file_hash(manifest_path),
            "source_binary_sha256": manifest["executable"]["sha256"], "checker": metadata,
            "workers": args.workers, "started_at": started_at, "finished_at": utc_now(),
            "preparation_seconds": compile_seconds, "source_idle_wait_seconds": idle,
            "verification_seconds_total": sum(r["verification_seconds"] for r in runs),
            "trial_wall_seconds_total": sum(r["trial_wall_seconds"] for r in runs),
            "move_definition": "格納された染色体の異なる2位置の交換、および1要素を0始まりのfrom位置から最終to位置へ挿入。"
                               "元の列と異なる移動を対象に、既存デコーダによる厳密改善1件で打切り。改善がなければ両近傍を全列挙。"
                               "同一候補に至る複数の移動は別々に評価している。",
            **summarize(runs), "runs": runs,
        }
        report["wall_seconds"] = time.perf_counter() - timer
        write_json(out / "local.json", report)
        print(f"近傍検証の結果を保存しました：{out / 'local.json'}")
        return 0
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"近傍検証に失敗しました：{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
