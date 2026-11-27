"""予備実験の計時と検証結果から固定時間比較の設定を新しい場所に保存する。"""

from collections import defaultdict
from datetime import datetime
import math
from pathlib import Path
from statistics import median
import sys

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_json, resolve_path, write_json
from research_records import JST


CONFIG_DIR = ROOT / "configs/2026-11-24_entropy_elite_sa"
VARIANTS = ("elite_sa_entropy", "elite_sa_random", "elite_multistart_continuous", "single_sa")


def freeze(pilot_dir, target):
    manifest = read_json(pilot_dir / "manifest.json")
    summary = read_json(pilot_dir / "summary.json")
    plan = read_json(CONFIG_DIR / "pilot.json")
    if (manifest["experiment"] != plan or manifest["workers"] != 1
            or len(manifest["trial_plan"]) != 60 or summary["successful_runs"] != 60
            or summary["failed_runs"] or manifest["run_count"] != 60):
        raise ValueError("指定の逐次予備実験60件が完了していません。")
    timings = defaultdict(list)
    fingerprints = defaultdict(dict)
    run_sizes = defaultdict(list)
    for trial in manifest["trial_plan"]:
        path = pilot_dir / (trial["run_id"] + ".json")
        raw = read_json(path)
        instance, variant = Path(trial["instance"]).stem, Path(trial["config"]).stem
        if (raw["status"] != "ok" or not raw["validation"]["valid"]
                or raw["budget"]["evaluations"] != 100000
                or raw["result"]["termination_reason"] != "evaluation_limit"):
            raise ValueError("予備実験の実行可能性または終了条件が一致しません。")
        if variant != "single_sa":
            pool = raw["elite_pool"]
            if pool["initial_evaluations"] != 4040:
                raise ValueError("初期化費用が4,040評価と一致しません。")
            fingerprints[instance, trial["seed"]][variant] = pool["initial_state"]["fingerprint"]
        timings[instance, variant].append(raw["budget"]["elapsed_seconds"])
        run_sizes[instance, variant].append(path.stat().st_size + (pilot_dir / "raw" / path.name).stat().st_size)
    if (len(fingerprints) != 15 or any(len(v) != 3 or len(set(v.values())) != 1 for v in fingerprints.values())
            or len(timings) != 12 or any(len(v) != 5 for v in timings.values())):
        raise ValueError("3方式の初期状態または12組の計時を照合できません。")
    medians = {f"{k[0]}/{k[1]}": median(v) for k, v in sorted(timings.items())}
    limit = max(0.5, math.ceil(2 * max(medians.values())) / 2)
    main = read_json(CONFIG_DIR / "main.json")
    def size_class(file):
        j, m = map(int, resolve_path(file).read_text(encoding="utf-8-sig").splitlines()[0].split())
        return j * m
    reps = {size_class(f): Path(f).stem for f in plan["instances"]}
    times = sum(medians[reps[size_class(f)] + "/" + v] for f in main["instances"] for v in VARIANTS) * len(main["seeds"])
    size = sum(median(run_sizes[reps[size_class(f)], v]) for f in main["instances"] for v in VARIANTS) * len(main["seeds"])
    resolution = {
        "created_jst": datetime.now(JST).isoformat(), "pilot_manifest_sha256": file_hash(pilot_dir / "manifest.json"),
        "pilot_validated_runs": 60, "matched_initializations": 15, "workers": 1,
        "pilot_batch_seconds": summary["timing"]["batch_wall_seconds"],
        "search_median_seconds": medians, "limit_seconds": limit,
        "main_estimated_serial_search_seconds": times, "main_ideal_wall_seconds_at_8_workers": times / 8,
        "main_estimated_raw_and_checked_bytes": round(size),
        "estimation": "同じ作業数の予備問題の中央値から推定。8並列値は理想値で、起動・検証・I/O・負荷競合を含まない。",
    }
    configs = []
    target.mkdir(parents=True, exist_ok=False)
    for v in VARIANTS:
        cfg = read_json(CONFIG_DIR / (v + ".json"))
        cfg.update(max_evaluations=0, time_limit_seconds=limit)
        p = target / (v + ".json")
        write_json(p, cfg)
        configs.append(str(p.relative_to(ROOT).as_posix()) if p.is_relative_to(ROOT) else str(p))
    time_plan = dict(plan, configs=configs, seeds=main["seeds"][:5], trial_order_seed=2026112403,
                     timeout_seconds=max(240, math.ceil(5 * limit + 20)))
    write_json(target / "time_validation.json", time_plan)
    write_json(target / "timing_decision.json", resolution)
    print(f"時間上限を{limit:g}秒に固定しました。保存先 {target}")


def main():
    parser = JapaneseArgumentParser(description="完了した予備実験の計時から固定時間比較の設定を新規保存します。")
    parser.add_argument("--pilot", required=True, help="60試行の予備実験フォルダ")
    parser.add_argument("--output-dir", default=str(CONFIG_DIR / "time"), help="新しい設定の保存先")
    args = parser.parse_args()
    try:
        freeze(resolve_path(args.pilot), resolve_path(args.output_dir))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"時間条件を決められませんでした。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
