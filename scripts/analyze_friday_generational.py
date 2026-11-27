"""11月20日の世代交代型GA＋SAを新しいseedで再現した結果を照合・集計する。"""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys

import numpy as np

from analyze_elite_selection import CHECKPOINTS, analyze_trial, profile, signs
from cli_ja import JapaneseArgumentParser
from common import ROOT, file_hash, read_instance, read_json, success_errors, write_json


OLD = ROOT / "results/research_records/2026-11-20/entropy_elite_100k/manifest.json"
DEFAULT = ROOT / "results/research_records/2026-11-24/friday_generational"
SEEDS = tuple(range(2026112700, 2026112710))
METHODS = ("entropy4", "random4", "fitness4")
LEVELS = ("toy", "easy", "medium", "hard")
N_BOOT = 20_000


def verify_new_selection(folder, catalog):
    selection = read_json(folder / "selection.json")
    excluded = {Path(p).stem for manifest in selection["source_manifests"]
                for p in read_json(ROOT / manifest)["experiment"]["instances"]}
    if len(excluded) != 35 or excluded != set(selection["excluded"]):
        raise ValueError("事前に除外した35問と、保存した過去manifestの問題が一致しません")
    names = []
    for level in LEVELS:
        eligible = [name for name, v in catalog.items()
                    if name not in excluded and v["difficulty"] == level and v["supported_standard_jssp"]
                    and 15 <= v["jobs"] <= 30 and 10 <= v["machines"] <= 20
                    and v["lower_bound"] is not None and v["lower_bound"] == v["upper_bound"]]
        eligible.sort(key=lambda name: sha256(("friday-jssp-2026-11-24/" + name).encode()).digest())
        if eligible != selection["eligible_ranked"][level] or eligible[:2] != selection["selected"][level]:
            raise ValueError(f"未使用問題の候補一覧またはハッシュ順による抽出が一致しません {level}")
        names.extend(eligible[:2])
    return names


def collect(source):
    plan = read_json(source / "manifest.json")
    old = read_json(OLD)
    summary = read_json(source / "summary.json")
    folder = Path(plan["experiment_file"]["path"]).parent
    held_out = folder == ROOT / "configs/2026-11-24_friday_new_instances"
    if not held_out and folder != ROOT / "configs/2026-11-24_friday_generational":
        raise ValueError("この集計は世代交代型の既存12問追試と新8問に対応しています")
    seeds = SEEDS[:5] if held_out else SEEDS
    methods = METHODS[:2] if held_out else METHODS
    names = [Path(p).stem for p in plan["experiment"]["instances"]]
    expected_names = (verify_new_selection(folder, read_json(Path(plan["difficulty_catalog_file"]["path"]))["instances"])
                      if held_out else [Path(p).stem for p in old["experiment"]["instances"]])
    expected = len(names) * len(seeds) * len(methods)
    if (plan["experiment"]["seeds"] != list(seeds) or names != expected_names
            or set(seeds).intersection(old["experiment"]["seeds"])
            or [Path(p).stem for p in plan["experiment"]["configs"]] != list(methods)):
        raise ValueError("事前計画の問題・方式・乱数seedとの不一致があります")
    if (len(plan["trial_plan"]), plan["run_count"], summary["successful_runs"], summary["failed_runs"]) != (expected, expected, expected, 0):
        raise ValueError(f"全{expected}試行の正常終了を確認できません")
    artifacts = [plan["executable"], plan["references_file"], plan["difficulty_catalog_file"],
                 *plan["instances"], *plan["configs"]]
    legacy = [old["executable"], old["references_file"], old["difficulty_catalog_file"],
              *old["instances"], *old["configs"]]
    old_hashes = {x["path"]: x["sha256"] for x in legacy}
    if held_out:
        # 新8問の原本は旧manifestに未掲載。前回と同一ハッシュの難易度カタログに照合する。
        catalog = read_json(Path(old["difficulty_catalog_file"]["path"]))["instances"]
        old_hashes.update({item["path"]: catalog[Path(item["path"]).stem]["sha256"] for item in plan["instances"]})
    for artifact in artifacts:
        if file_hash(Path(artifact["path"])) != artifact["sha256"] or old_hashes[artifact["path"]] != artifact["sha256"]:
            raise ValueError(f"11月20日と今回の入力または実行ファイルが異なります {artifact['path']}")
    experiment_hash = file_hash(Path(plan["experiment_file"]["path"]))
    if plan["experiment_file"]["sha256"] != experiment_hash:
        raise ValueError("測定時の実験設定と現在のファイルが異なります")
    instances = {x["path"]: read_instance(Path(x["path"])) for x in plan["instances"]}
    configs = {x["path"]: read_json(Path(x["path"])) for x in plan["configs"]}
    records, levels = {}, {}
    for run in plan["trial_plan"]:
        record = read_json(source / (run["run_id"] + ".json"))
        meta = record["run_metadata"]
        raw = source / "raw" / (run["run_id"] + ".json")
        if file_hash(raw) != meta["raw_sha256"] or any(record.get(k) != v for k, v in read_json(raw).items()):
            raise ValueError(f"ソルバーの原本と加工後の記録が一致しません {run['run_id']}")
        name, method, seed = Path(run["instance"]).stem, run["variant"], run["seed"]
        cfg = configs[run["config"]]
        ref = plan["references"][name]
        cat = plan["difficulty_catalog"]["instances"][name]
        errors = success_errors(record, instances[run["instance"]], expected_seed=seed, expected_method=cfg["method"])
        if (errors or not record["validation"]["independent_schedule_check"] or record["execution"]["returncode"] != 0
                or record["run_id"] != run["run_id"] or record["result"]["termination_reason"] != "evaluation_limit"
                or any(record["config"].get(k) != v for k, v in cfg.items())
                or ref["kind"] != "optimal" or not ref["lower_bound"] == ref["upper_bound"] == ref["value"]
                or not old_hashes[run["instance"]] == meta["instance_sha256"] == cat["sha256"]
                or meta["config_sha256"] != old_hashes[run["config"]] or meta["variant"] != method
                or meta["binary_sha256"] != plan["executable"]["sha256"] or meta["experiment_sha256"] != experiment_hash):
            raise ValueError(f"条件またはスケジュールの照合に失敗しました {run['run_id']} {errors}")
        budget = record["budget"]
        if [budget[k] for k in ("evaluations", "ga_evaluations", "sa_evaluations", "sa_calls")] != [100001, 64401, 35600, 178]:
            raise ValueError(f"評価配分に不一致があります {run['run_id']}")
        levels[name] = cat["difficulty"]
        key = (name, method, seed)
        if key in records:
            raise ValueError(f"同一試行の重複があります {key}")
        records[key] = {"instance": name, "seed": seed, "method": method, "run_id": run["run_id"],
                        **analyze_trial(record, method, ref["value"], independent_check=seed == SEEDS[0])}
    if (set(product(names, methods, seeds)) != set(records)
            or Counter(levels.values()) != {level: len(names) // 4 for level in LEVELS}):
        raise ValueError("事前に定めた4難易度・全方式・全seedの組が揃っていません")
    return names, levels, records, summary["timing"], plan["executable"]["sha256"], methods, seeds, folder


def aggregate(names, records, methods, seeds):
    groups = {m: profile([records[n, m, s] for n in names for s in seeds]) for m in methods}
    rng = np.random.default_rng(112427)
    # 固定問題内で独立に再標本化し、対応する両方式は同じseedを取る。
    draws = rng.integers(len(seeds), size=(N_BOOT, len(names), len(seeds)))
    index = np.arange(len(names))[None, :, None]
    controls = {}
    for control in methods[1:]:
        outcomes = {}
        for field in ("gap_pct", "mean_h"):
            matrix = np.array([[records[n, "entropy4", s][field] - records[n, control, s][field]
                                for s in seeds] for n in names])
            boot = matrix[index, draws].mean(axis=(1, 2))
            # 同一問題の平均Gap差の正負は整数makespanで厳密に判定できる。
            direction = ([sum(records[n, "entropy4", s]["makespan"] - records[n, control, s]["makespan"] for s in seeds)
                          for n in names] if field == "gap_pct" else matrix.mean(axis=1).tolist())
            outcomes[field] = {
                "difference": float(matrix.mean()), "ci95": np.quantile(boot, [.025, .975]).tolist(),
                "lower_equal_higher": signs(matrix.flatten().tolist()), "problem_lower_equal_higher": signs(direction),
            }
        controls[control] = outcomes
    return {"methods": groups, "pairs": controls}


def analyze(source):
    names, levels, records, timing, exe_hash, methods, seeds, folder = collect(source)
    return {
        "schema_version": 1, "date": "2026-11-24", "seeds": list(seeds), "methods": list(methods),
        "checkpoints": list(CHECKPOINTS), "timing": timing,
        "checks": {"paired_blocks": len(names)*len(seeds), "verified_runs": len(records), "verified_original_solver_outputs": len(records),
                   "independently_recomputed_h_integrals": len(names)*len(methods), "evaluations": 100001,
                   "ga_evaluations": 64401, "sa_evaluations": 35600, "sa_calls": 178},
        "provenance": {"old_manifest_sha256": file_hash(OLD), "manifest_sha256": file_hash(source / "manifest.json"),
                       "solver_sha256": exe_hash, "protocol_sha256": file_hash(folder / "protocol.md"),
                       "analysis_script_sha256": file_hash(Path(__file__))},
        "bootstrap": {"resamples": N_BOOT, "seed": 112427, "bounds": [0.025, 0.975],
                      "unit": "問題を固定し、各問題内で対応付きseedを復元抽出。各問題を等重み。差はH選択−対照。"},
        "overall": aggregate(names, records, methods, seeds),
        "groups": {level: aggregate([n for n in names if levels[n] == level], records, methods, seeds) for level in LEVELS},
        "by_problem": {n: {"difficulty": levels[n], **aggregate([n], records, methods, seeds)} for n in names},
        "runs": [records[key] for key in sorted(records)],
    }


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT, help="再現実験の原記録フォルダ")
    parser.add_argument("--output", type=Path, help="新規に作成する集計JSON（既定は原記録内のanalysis.json）")
    args = parser.parse_args()
    try:
        target = args.output or args.source / "analysis.json"
        if target.exists():
            raise ValueError(f"既存の集計結果を保護するため、新規の保存先を指定してください {target}")
        write_json(target, analyze(args.source))
        print(f"照合と集計が完了しました {target}")
    except (OSError, KeyError, ValueError) as error:
        print(f"照合または集計に失敗しました {error}", file=sys.stderr)
        sys.exit(1)
