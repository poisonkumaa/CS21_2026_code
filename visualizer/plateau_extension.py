"""長時間の実験記録から、最良値を更新した評価番号と停止時の解を検証・抽出する。"""

from __future__ import annotations

from bisect import bisect_right
from itertools import product
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import file_hash, read_instance, read_json, success_errors, write_json
from cli_ja import format_error
from report_records import dated_report

OUT = ROOT / "visualizer/output/plateau_comparison/extension.json"
FAMILIES = {"ga": "ga", "sa": "sa", "periodic": "ga_periodic_sa",
            "h035": "ga_entropy_sa", "h0025": "ga_entropy_sa"}
COOLING = 8_000_001


def validate_trace(run, minimum, patience, cap):
    trace = run["best_improvements"]
    total = run["budget"]["evaluations"]
    if not trace or trace[0]["evaluations"] != 1 or trace[-1]["makespan"] != run["result"]["makespan"]:
        raise ValueError("最良解の更新記録に初期解または最終解が含まれていません")
    previous = None
    for point in trace:
        evaluation, score = point["evaluations"], point["makespan"]
        if type(evaluation) is not int or type(score) is not int or not (1 <= evaluation <= total and score > 0):
            raise ValueError("最良解の更新記録に不正な値があります")
        if previous is not None:
            last = previous["evaluations"]
            if evaluation <= last or score >= previous["makespan"]:
                raise ValueError("最良解の記録が評価順に厳密に改善していません")
            if evaluation > max(minimum, last + patience):
                raise ValueError("停止条件を満たした後も探索を続けています")
        previous = point
    ticks = [point["evaluations"] for point in trace]
    for row in run["history"]:
        ix = bisect_right(ticks, row["evaluations"]) - 1
        if ix < 0 or row["best_makespan"] != trace[ix]["makespan"]:
            raise ValueError("世代履歴の最良値と評価ごとの更新記録が一致しません")
    natural_stop = max(minimum, ticks[-1] + patience)
    expected_reason = "plateau" if natural_stop <= cap else "evaluation_limit"
    if total != min(cap, natural_stop) or run["result"]["termination_reason"] != expected_reason:
        raise ValueError("評価数・最終更新・停止理由が実験の停止規則と一致しません")


def collect(directory, minimum, patience, cap, seeds):
    folder = ROOT / "results" / directory
    manifest = read_json(folder / "manifest.json")
    summary = read_json(folder / "summary.json")
    configs = {r["path"]: r["sha256"] for r in manifest["configs"]}
    hashes = {r["path"]: r["sha256"] for r in manifest["instances"]}
    inputs = {Path(p).stem: read_instance(ROOT / p) for p in manifest["experiment"]["instances"]}
    planned = len(inputs) * len(FAMILIES) * len(seeds)
    if not (len(manifest["trial_plan"]) == manifest["run_count"] == summary["total_runs"]
            == summary["successful_runs"] == planned and summary["failed_runs"] == 0):
        raise ValueError(f"{directory}の予定試行と完了件数が一致しません")
    records = {}
    for trial in manifest["trial_plan"]:
        run_id = trial["run_id"]
        run = read_json(folder / (run_id + ".json"))
        method = Path(trial["config"].replace("\\", "/")).stem
        family = FAMILIES[method]
        name = Path(trial["instance"].replace("\\", "/")).stem
        seed = trial["seed"]
        ref = manifest["references"][name]
        cat = manifest["difficulty_catalog"]["instances"][name]
        optimum = ref["value"]
        errors = success_errors(run, inputs[name], expected_seed=seed, expected_method=family)
        meta, cfg = run["run_metadata"], run["config"]
        if (errors or run["run_id"] != run_id or run["execution"]["returncode"] != 0
                or run["validation"]["independent_schedule_check"] is not True
                or meta["config_sha256"] != configs[trial["config"]]
                or meta["instance_sha256"] != hashes[trial["instance"]]
                or meta["instance_sha256"] != cat["sha256"]
                or meta["binary_sha256"] != manifest["executable"]["sha256"]
                or meta["experiment_sha256"] != manifest["experiment_file"]["sha256"]
                or cfg["method"] != family or cfg["time_limit_seconds"] != 0
                or cfg["stop_at_lower_bound"] or cfg["log_best_improvements"] is not True
                or (cfg["plateau_min_evaluations"], cfg["plateau_patience_evaluations"],
                    cfg["max_evaluations"]) != (minimum, patience, cap)
                or (method == "sa" and (cfg["sa_cooling_evaluations"] != COOLING
                    or run["diagnostics"]["cooling_schedule"] != "geometric_fixed_horizon"))
                or (method in ("h035", "h0025") and cfg["entropy_threshold"] != {"h035": .35, "h0025": .025}[method])
                or ref["kind"] != "optimal" or not (ref["upper_bound"] == optimum == ref["lower_bound"])
                or run["result"]["makespan"] < optimum):
            raise ValueError(f"{directory}/{run_id} の入力・条件・スケジュールの照合に失敗しました。" + "、".join(errors))
        try:
            validate_trace(run, minimum, patience, cap)
        except ValueError as error:
            raise ValueError(f"{directory}/{run_id}：{error}") from error
        reason = run["result"]["termination_reason"]
        key = (name, seed, method)
        if key in records:
            raise ValueError(f"重複した試行があります：{key}")
        records[key] = {
            "instance": name, "difficulty": cat["difficulty"], "optimum": optimum, "seed": seed,
            "method": method, "run_id": run_id, "evaluations": run["budget"]["evaluations"],
            "makespan": run["result"]["makespan"], "termination_reason": reason,
            "optimal": run["result"]["makespan"] == optimum, "plateau": reason == "plateau",
            "last_improvement_evaluation": run["best_improvements"][-1]["evaluations"],
            "best_improvements": run["best_improvements"],
        }
    if set(records) != set(product(inputs, seeds, FAMILIES)):
        raise ValueError(f"{directory} の問題・seed・手法の組が揃っていません")
    return {
        "minimum_evaluations": minimum, "patience_evaluations": patience,
        "max_evaluations": cap, "sa_cooling_evaluations": COOLING,
        "methods": list(FAMILIES), "seeds": list(seeds),
        "source": {"directory": directory, "manifest_sha256": file_hash(folder / "manifest.json"),
                   "binary_sha256": manifest["executable"]["sha256"]},
        "runs": [records[k] for k in sorted(records)],
    }


def generate():
    study = collect("plateau_extension", 8_000_001, 2_000_000, 32_000_001, range(3))
    confirm = collect("plateau_confirmation", 10_000_001, 4_000_000, 64_000_001, [0])
    primary = {(r["instance"], r["seed"], r["method"]): r for r in study["runs"]}
    if {r["instance"] for r in confirm["runs"]} != {"la37", "dmu03", "dmu04", "swv06"}:
        raise ValueError("追加観測の対象問題が実験計画と一致しません")
    for r in confirm["runs"]:
        original = primary[r["instance"], r["seed"], r["method"]]
        end = original["evaluations"]
        prefix = [p for p in r["best_improvements"] if p["evaluations"] <= end]
        if (r["evaluations"] < end + 2_000_000 or prefix != original["best_improvements"]
                or r["optimum"] != original["optimum"] or r["difficulty"] != original["difficulty"]):
            raise ValueError("追加観測で元の試行の軌跡または追跡期間を確認できません")
        r["initial_stop_evaluations"] = end
        r["initial_stop_makespan"] = original["makespan"]
    study["schema_version"] = 1
    study["confirmation"] = confirm
    with dated_report(OUT.parent, "extension-data", first_export=False) as (staging, published):
        write_json(staging / OUT.name, study)
    print(f"長時間試行と追加観測の更新履歴を保存しました。{published / OUT.name}")
    return study


if __name__ == "__main__":
    try:
        generate()
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"長時間試行の集計に失敗しました。{format_error(error)}", file=sys.stderr)
        sys.exit(1)
