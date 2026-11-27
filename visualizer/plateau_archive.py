"""100万評価まで続けた同一試行の保存履歴から、途中の最良値の範囲を集計する。"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import format_error
from common import file_hash, read_json, success_errors, write_json
from report_records import dated_report

OUT = ROOT / "visualizer/output/plateau_comparison/archive.json"
CAP = 1_000_001
TAIL = 900_000
CHECKPOINTS = (1_001, 3_001, 10_001, 30_001, *range(100_001, 900_002, 100_000), 950_001, 990_001, CAP)
SEEDS = range(20)
METHODS = ("sa", "periodic", "h035", "h0025")
DIFFICULTIES = ("toy", "easy", "medium", "hard")
ARCHIVES = {
    "sa_cooling_long_holdout": {"moves_1000000.json": "sa"},
    "hybrid_budget_evaluations": {"periodic_eval_1000001.json": "periodic",
                                  "entropy_035_eval_1000001.json": "h035",
                                  "entropy_0025_eval_1000001.json": "h0025"},
}


def capture(history, optimum, final):
    counts = [h["evaluations"] for h in history]
    best = [h["best_makespan"] for h in history]
    if (not counts or counts[0] > CHECKPOINTS[0] or counts[-1] != CAP or best[-1] != final
            or final < optimum or any(b <= a for a, b in zip(counts, counts[1:]))
            or any(b > a for a, b in zip(best, best[1:]))):
        raise ValueError("最良値履歴の評価順序、終了時点またはmakespanが不正です")
    # For a minimization problem, a later observation bounds the unobserved
    # incumbent from below; the earlier observed incumbent bounds it from above.
    before = [best[bisect_right(counts, x) - 1] for x in CHECKPOINTS]
    after = [best[bisect_left(counts, x)] for x in CHECKPOINTS]
    return {
        "upper": [100 * (s - optimum) / optimum for s in before],
        "lower": [100 * (s - optimum) / optimum for s in after],
        "late_min": final < best[bisect_left(counts, TAIL)],
        "late_max": final < best[bisect_right(counts, TAIL) - 1],
        "optimum_hit": final == optimum,
    }


def collect_archive(directory, selected, instances, rows):
    path = ROOT / "results" / directory
    manifest = read_json(path / "manifest.json")
    summary = read_json(path / "summary.json")
    if (summary["failed_runs"] or manifest["run_count"] != len(manifest["trial_plan"])
            or manifest["run_count"] != summary["successful_runs"]
            or summary["total_runs"] != summary["successful_runs"]):
        raise ValueError(f"{directory} の試行が完了していません")
    configs = {r["path"]: r["sha256"] for r in manifest["configs"]}
    inputs = {r["path"]: r["sha256"] for r in manifest["instances"]}
    selected_hashes = {}
    for trial in manifest["trial_plan"]:
        config_filename = Path(trial["config"].replace("\\", "/")).name
        method = selected.get(config_filename)
        if method is None:
            continue
        run_id = trial["run_id"]
        run = read_json(path / (run_id + ".json"))
        cfg, meta = run["config"], run["run_metadata"]
        name = Path(trial["instance"].replace("\\", "/")).stem
        seed = trial["seed"]
        cat, ref = manifest["difficulty_catalog"]["instances"][name], manifest["references"][name]
        family = {"sa": "sa", "periodic": "ga_periodic_sa",
                  "h035": "ga_entropy_sa", "h0025": "ga_entropy_sa"}[method]
        errors = success_errors(run, expected_seed=seed, expected_method=family)
        if (errors or run["run_id"] != run_id or cfg["method"] != family or run["instance"]["name"] != name
                or seed not in SEEDS or meta["requested_seed"] != seed or meta["requested_method"] != family
                or meta["config_sha256"] != configs[trial["config"]] or meta["config_path"] != trial["config"]
                or meta["instance_sha256"] != inputs[trial["instance"]] or cat["sha256"] != meta["instance_sha256"]
                or meta["binary_sha256"] != manifest["executable"]["sha256"]
                or meta["experiment_sha256"] != manifest["experiment_file"]["sha256"]
                or run["execution"]["returncode"] != 0 or not run["validation"]["independent_schedule_check"]
                or not run["validation"]["valid"] or cfg["max_evaluations"] != CAP or cfg["time_limit_seconds"] != 0
                or run["budget"]["evaluations"] != CAP or run["result"]["termination_reason"] != "evaluation_limit"
                or ref["kind"] != "optimal" or not (ref["value"] == ref["lower_bound"] == ref["upper_bound"])
                or (method == "sa" and run["diagnostics"].get("cooling_schedule") != "geometric_budget")
                or (method in ("h035", "h0025") and cfg["entropy_threshold"] != {"h035": .35, "h0025": .025}[method])):
            raise ValueError(f"{directory}/{run_id} の試行条件・入力・解を照合できません。" + "、".join(errors))
        item = {"difficulty": cat["difficulty"], "optimum": ref["value"], "instance_sha256": cat["sha256"]}
        key = (method, name, seed)
        if instances.setdefault(name, item) != item or key in rows:
            raise ValueError(f"{directory}/{run_id} の問題情報が一致しないか、同じ試行が重複しています")
        rows[key] = capture(run["history"], ref["value"], run["result"]["makespan"])
        selected_hashes[method] = meta["config_sha256"]
    return {"directory": directory, "manifest_sha256": file_hash(path / "manifest.json"),
            "binary_sha256": manifest["executable"]["sha256"], "config_sha256": selected_hashes}


def summarize(rows):
    return {"runs": len(rows), "mean_gap_pct": [mean(v) for v in zip(*(r["upper"] for r in rows))],
            "mean_gap_lower_pct": [mean(v) for v in zip(*(r["lower"] for r in rows))],
            "late_improved_min": sum(r["late_min"] for r in rows),
            "late_improved_max": sum(r["late_max"] for r in rows),
            "optimum_hits": sum(r["optimum_hit"] for r in rows)}


def collect():
    instances, rows = {}, {}
    sources = [collect_archive(name, selected, instances, rows) for name, selected in ARCHIVES.items()]
    if (Counter(p["difficulty"] for p in instances.values()) != {g: 3 for g in DIFFICULTIES}
            or set(rows) != set(product(METHODS, instances, SEEDS))):
        raise ValueError("4手法・各難易度3問・各20 seedの対応する試行が揃っていません")

    def by_method(names):
        return {m: summarize([rows[m, n, s] for n in names for s in SEEDS]) for m in METHODS}

    return {
        "schema_version": 1, "evaluation_limit": CAP, "checkpoints": list(CHECKPOINTS),
        "tail_start": TAIL, "methods": list(METHODS), "seeds": list(SEEDS), "sources": sources,
        "groups": {g: by_method([n for n, p in instances.items() if g == "all" or p["difficulty"] == g])
                   for g in ("all", *DIFFICULTIES)},
        "problems": {n: {**p, "methods": by_method([n])} for n, p in sorted(instances.items())},
    }


def main():
    try:
        report = collect()
        with dated_report(OUT.parent, "archive-data", first_export=False) as (staging, published):
            write_json(staging / OUT.name, report)
        print(f"100万評価までの同一試行の推移を保存しました。{published / OUT.name}")
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"保存履歴の集計に失敗しました。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
