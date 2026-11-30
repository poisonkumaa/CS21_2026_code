"""Verify the completed difficulty experiment against its frozen plan."""

import itertools
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import file_hash, read_instance, read_json, success_errors, write_json

budget_name = sys.argv[1]
assert budget_name in ("evaluations", "time"), "未対応の計算予算です"
directory = ROOT / "results" / f"difficulty_balanced_{budget_name}"
manifest = read_json(directory / "manifest.json")
summary = read_json(directory / "summary.json")
plan = read_json(ROOT / "configs/difficulty_comparison/plan.json")
assert summary["successful_runs"] == summary["total_runs"] == manifest["run_count"] == 720, "予定した720試行が揃っていません"
assert summary["failed_runs"] == 0, "失敗した試行があります"
assert file_hash(ROOT / "build/jssp.exe") == manifest["executable"]["sha256"] == plan["solver_binary_sha256"], "実行ファイルが事前計画と一致しません"
catalog = manifest["difficulty_catalog"]
assert file_hash(Path(manifest["difficulty_catalog_file"]["path"])) == plan["catalog"]["sha256"], "カタログが変更されています"
inputs = {Path(value).stem: read_instance(ROOT / value) for value in manifest["experiment"]["instances"]}
for item in manifest["instances"] + manifest["configs"]:
    assert file_hash(Path(item["path"])) == item["sha256"], "入力または設定が計測開始後に変更されています"
methods = ("ga", "ga_periodic_sa", "ga_entropy_sa")
expected = set(itertools.product(inputs, range(20), methods))
seen = set()
observations = {}
elapsed, process_elapsed, evaluations = [], [], []
terminations = set()
for path in sorted(directory.glob("run_*.json")):
    record = read_json(path)
    name, seed, method = record["instance"]["name"], record["seed"], record["method"]
    key = name, seed, method
    assert key in expected and key not in seen, "予定外または重複した試行があります"
    seen.add(key)
    errors = success_errors(record, inputs[name], expected_seed=seed, expected_method=method)
    assert not errors, f"{path.name}の検証に失敗しました：{errors}"
    assert record["execution"]["returncode"] == 0, "正常終了していない試行があります"
    assert record["run_metadata"]["binary_sha256"] == plan["solver_binary_sha256"], "試行のバイナリ識別情報が一致しません"
    assert record["run_metadata"]["instance_sha256"] == catalog["instances"][name]["sha256"], "試行の入力識別情報が一致しません"
    expected_reason = "evaluation_limit" if budget_name == "evaluations" else "time_limit"
    assert record["result"]["termination_reason"] == expected_reason, "指定した予算以外の条件で終了した試行があります"
    terminations.add(record["result"]["termination_reason"])
    if budget_name == "evaluations":
        assert record["budget"]["evaluations"] == 30000, "評価回数が30,000回ではありません"
    else:
        assert record["budget"]["elapsed_seconds"] >= 0.5, "時間予算より前に終了した試行があります"
    reference = manifest["references"][name]
    assert reference["kind"] == "optimal", "参照値の最適性を確認できません"
    makespan = record["result"]["makespan"]
    assert makespan >= reference["value"], "既知最適値を下回る結果です。検証が必要です"
    observations.setdefault((name, method), []).append(100 * (makespan - reference["value"]) / reference["value"])
    elapsed.append(record["budget"]["elapsed_seconds"])
    process_elapsed.append(record["execution"]["process_elapsed_seconds"])
    evaluations.append(record["budget"]["evaluations"])
assert seen == expected, "不足している試行があります"
groups = {}
for category in ("toy", "easy", "medium", "hard"):
    names = [name for name in inputs if catalog["instances"][name]["difficulty"] == category]
    assert len(names) == 3, "難易度別の問題数が3件ではありません"
    groups[category] = {
        "instances": names, "run_count": 180, "complete_triplets": 60,
        "macro_mean_gap_percent": {
            method: statistics.mean(statistics.mean(observations[name, method]) for name in names)
            for method in methods
        },
    }
audit = {
    "schema_version": 1, "budget": budget_name, "successful_runs": len(seen),
    "complete_triplets": len(seen) // 3, "failure_count": 0,
    "termination_reasons": sorted(terminations),
    "search_seconds": {"min": min(elapsed), "mean": statistics.mean(elapsed), "max": max(elapsed)},
    "process_seconds_sum": sum(process_elapsed),
    "evaluations": {"min": min(evaluations), "mean": statistics.mean(evaluations), "max": max(evaluations)},
    "groups": groups,
}
write_json(ROOT / "build" / f"difficulty_{budget_name}_audit.json", audit)
print(json.dumps(audit, ensure_ascii=False, indent=2))
