"""ft06の初期系統を、区切りのないループで独立再生する。"""
import hashlib
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser

INSTANCE = ROOT / "benchmarks-main/jobshop/instances/text/FisherThompson1963/ft06.txt"
VARIANTS = (
    ("elite_pool_sa", "band_entropy"),
    ("elite_pool_sa", "band_random"),
    ("elite_multistart_sa", "band_entropy"),
)


def require(check, message):
    if not check:
        raise ValueError(message)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trial(solver, oracle, tmp, method, policy):
    variant = method + "_" + policy
    config = dict(method=method, archive_selection=policy, pool_debug_snapshots=True,
                  log_best_improvements=True, initial_candidates=4, archive_size=4,
                  active_chains=2, sa_chunk_evaluations=10, chain_lifetime_evaluations=40,
                  max_evaluations=500, time_limit_seconds=0, crossover_rate=1, mutation_rate=.2)
    path = tmp / (variant + ".json")
    with path.open("x", encoding="utf-8") as f:
        json.dump(config, f)
    run = subprocess.run(
        [str(solver), "--instance", str(INSTANCE), "--config", str(path), "--seed", "3"],
        cwd=ROOT, capture_output=True, check=True)
    pool = json.loads(run.stdout)["elite_pool"]
    logs = defaultdict(list)
    for row in pool["chunks"]:
        if row["chain_id"] < config["initial_candidates"]:
            logs[row["chain_id"]].append(row)
    require(sorted(logs) == [0, 1, 2, 3], "初期4系統の区間を特定できません。")
    q = {}
    if method == "elite_multistart_sa":
        q = {chain["chain_id"]: pool["reference_allocations"][slot]
             for slot, chain in enumerate(pool["initial_state"]["chains"])}
    requests = [dict(seed=3, id=i, q=q.get(i, 0), end=rows[-1]["n_after"],
                     chromosome=pool["debug_initial_chromosomes"][i])
                for i, rows in sorted(logs.items())]
    replay = subprocess.run([str(oracle), str(INSTANCE.relative_to(ROOT))], cwd=ROOT,
                            input=json.dumps(requests).encode(), capture_output=True, check=True)
    complete = json.loads(replay.stdout)
    continued = worse_at_boundary = worsening = checked = 0
    for chain, steps in enumerate(complete):
        for j, chunk in enumerate(logs[chain]):
            lo, hi = chunk["n_before"], chunk["n_after"]
            part = steps[lo:hi]
            last, state = part[-1], chunk["state_after"]
            require(last["cur"] == state["current_chromosome"] and last["best"] == state["best_chromosome"],
                    "区間の連結によってcurrentまたはbestの染色体が変化しました。")
            require(last["rng"] == state["rng_fingerprint"], "区間終了時の乱数状態が一致しません。")
            require(math.isclose(part[0]["t"], chunk["temperature_first"], rel_tol=1e-12)
                    and math.isclose(last["t"], chunk["temperature_last"], rel_tol=1e-12),
                    "区間の最初または最後の温度が一致しません。")
            for key, expected in (("accepted", "accepted"), ("worsening_accepted", "worsening"),
                                  ("best_improvements", "strict")):
                require(sum(move[expected] for move in part) == chunk[key], "区間内の受理・改善件数が一致しません。")
            if j:
                previous = logs[chain][j - 1]
                require(lo == previous["n_after"], "累積近傍評価が区間境界で不連続です。")
                continued += 1
                worse_at_boundary += previous["current_after"] > previous["best_after"]
            checked += 1
            worsening += chunk["worsening_accepted"]
    require(continued and worsening and worse_at_boundary,
            "悪化受理後に現在解を引き継ぐ境界をこの試行で観測できません。")
    return dict(variant=variant, initial_fingerprint=pool["initial_state"]["fingerprint"],
                moves=sum(r["end"] for r in requests), checked_chunks=checked,
                continued_boundaries=continued, worsening_moves=worsening,
                continuations_with_worse_current=worse_at_boundary)


def run():
    parser = JapaneseArgumentParser(description="既存結果を保持し、SAの区間連結を独立に検証します。")
    parser.add_argument("solver", type=Path, help="検証するビルド済みソルバーの場所")
    parser.add_argument("--compiler", default="g++", help="C++17コンパイラ")
    args = parser.parse_args()
    start = perf_counter()
    jst = timezone(timedelta(hours=9))
    started = datetime.now(jst).isoformat()
    solver = args.solver.resolve(strict=True)
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="continuity24_", dir=ROOT / "build") as temp:
        tmp = Path(temp)
        oracle = tmp / ("oracle.exe" if os.name == "nt" else "oracle")
        flags = ["-std=c++17", "-O2", "-I.", "-Ivendor"]
        if os.name == "nt":
            flags.append("-static")
        subprocess.run([args.compiler, *flags, str(HERE / "oracle.cpp"), "src/evaluation.cpp",
                        "-o", str(oracle)], cwd=ROOT, check=True)
        checks = [trial(solver, oracle, tmp, method, policy) for method, policy in VARIANTS]
    require(len(set(r["initial_fingerprint"] for r in checks)) == 1, "3方式の初期状態が異なります。")
    report = dict(started_jst=started, finished_jst=datetime.now(jst).isoformat(),
                  wall_seconds=perf_counter() - start, solver_sha256=sha256(solver),
                  instance_sha256=sha256(INSTANCE), oracle_source_sha256=sha256(HERE / "oracle.cpp"),
                  audit_script_sha256=sha256(Path(__file__)), compiler=args.compiler, flags=flags,
                  seed=3, checks=checks)
    today = datetime.now(jst).date().isoformat()
    label = "audit" if today == "2026-11-24" else "audit-" + today
    serial = 1
    while True:
        target = HERE / ((label if serial == 1 else f"{label}-{serial:03d}") + ".json")
        try:
            with target.open("x", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
                f.write("\n")
            print(f"SA区間の連結監査を保存しました。{target}")
            return
        except FileExistsError:
            serial += 1


if __name__ == "__main__":
    try:
        run()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"SA連結監査に失敗しました。{exc}", file=sys.stderr)
        sys.exit(1)
