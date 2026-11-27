"""Run every instance/config/seed combination and retain failures as JSON."""

from __future__ import annotations

import itertools
import os
import random
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aggregate import aggregate_results, load_references
from benchmark_catalog import load_catalog
from cli_ja import JapaneseArgumentParser, format_error
from common import (POOL_METHODS, ROOT, environment_metadata, file_hash, is_finite_number, is_int, read_instance,
                    read_json, resolve_path, success_errors, utc_now, write_json)
from research_records import JST, reserve_dated_directory


def _text(value: str | bytes | None) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value or ""


def run_solver(command: list[str], timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout_seconds,
                          check=False)


def _file_info(path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"path": str(path), "sha256": None}
    try:
        info["sha256"] = file_hash(path)
    except OSError as error:
        info["error"] = format_error(error)
    return info


def _error_record(method: str, seed: int, config: Any,
                  instance: dict[str, Any] | None, instance_name: str) -> dict[str, Any]:
    return {
        "schema_version": 1, "status": "error", "method": method, "seed": seed,
        "config": config if isinstance(config, dict) else {},
        "instance": {"name": instance_name,
                     "jobs": instance["jobs"] if instance else None,
                     "machines": instance["machines"] if instance else None,
                     "lower_bound": None},
        "result": {"makespan": None, "valid": False,
                   "termination_reason": "runner_error"},
        "budget": {"evaluations": 0, "ga_evaluations": 0, "sa_evaluations": 0,
                   "sa_calls": 0, "elapsed_seconds": 0.0},
        "schedule": [], "history": [], "environment": {},
    }


def _manifest(path: Path) -> dict[str, Any]:
    experiment = read_json(path)
    if not isinstance(experiment, dict):
        raise ValueError("実験設定はJSONオブジェクトで指定してください")
    for field in ("instances", "configs"):
        entries = experiment.get(field)
        if (not isinstance(entries, list) or not entries
                or any(not isinstance(value, str) or not value for value in entries)):
            raise ValueError(f"実験設定の{field}には、ファイルパスを1件以上含む配列を指定してください")
    seeds = experiment.get("seeds")
    if (not isinstance(seeds, list) or not seeds
            or any(not is_int(seed) or seed > 0xFFFFFFFF for seed in seeds)):
        raise ValueError("実験設定のseedsには、0以上4294967295以下の整数を1件以上含む配列を指定してください")
    timeout = experiment.get("timeout_seconds", 30)
    if not is_finite_number(timeout) or timeout <= 0:
        raise ValueError("timeout_secondsには正の有限の数値を指定してください")
    experiment["timeout_seconds"] = timeout
    if "references" in experiment and (not isinstance(experiment["references"], str)
                                       or not experiment["references"]):
        raise ValueError("referencesには空でないファイルパスを指定してください")
    if "trial_order_seed" in experiment and not is_int(experiment["trial_order_seed"]):
        raise ValueError("trial_order_seedには0以上の整数を指定してください")
    if "difficulty_catalog" in experiment and (not isinstance(experiment["difficulty_catalog"], str)
                                                or not experiment["difficulty_catalog"]):
        raise ValueError("difficulty_catalogには空でないファイルパスを指定してください")
    if "difficulty_filter" in experiment and "difficulty_catalog" not in experiment:
        raise ValueError("difficulty_filterを使用する場合はdifficulty_catalogも指定してください")
    return experiment


def difficulty_snapshot(experiment: dict[str, Any]) -> tuple[dict[str, Any] | None, Path | None]:
    """Freeze declared classifications and reject a mislabeled input before running."""
    if "difficulty_catalog" not in experiment:
        return None, None
    path = resolve_path(experiment["difficulty_catalog"])
    catalog = load_catalog(path)
    chosen = experiment.get("difficulty_filter")
    if chosen is not None and (not isinstance(chosen, str)
                               or chosen not in {item["id"] for item in catalog["categories"]}):
        raise ValueError(f"difficulty_filterに未対応の難易度が指定されています：{chosen}")
    for value in experiment["instances"]:
        instance = resolve_path(value)
        entry = catalog["instances"].get(instance.stem)
        if not entry or not entry.get("supported_standard_jssp"):
            raise ValueError(f"難易度カタログに対応する標準JSSP問題の登録がありません：{instance.name}")
        if entry.get("sha256") != file_hash(instance):
            raise ValueError(f"問題ファイルの内容が難易度カタログの記録と一致しません：{instance.name}")
        if chosen is not None and entry.get("difficulty") != chosen:
            raise ValueError(f"問題{instance.name}は指定した難易度{chosen}に属していません")
    return catalog, path


def resume_manifest(source: Path, current: dict[str, Any]) -> str:
    old = read_json(source / "manifest.json")
    # Older manifests already have a unique config path but no display label.
    if isinstance(old, dict):
        for trial in old.get("trial_plan", []):
            if isinstance(trial, dict) and isinstance(trial.get("config"), str):
                trial.setdefault("variant", Path(trial["config"]).stem)
    for key in ("schema_version", "experiment", "experiment_file", "executable", "instances",
                "configs", "references_file", "references", "difficulty_catalog_file",
                "workers", "trial_plan", "trial_order_seed"):
        if old.get(key) != current[key]:
            raise ValueError(f"再開元と今回の実験条件・入力ハッシュが一致しません：{key}")
    artifacts = [current["experiment_file"], current["executable"], *current["instances"],
                 *current["configs"], current["references_file"], current["difficulty_catalog_file"]]
    if any(a is not None and not a.get("sha256") for a in artifacts):
        raise ValueError("再開には実行ファイル・実験計画・問題・設定等のハッシュが必要です")
    return file_hash(source / "manifest.json")


def matches_requested_config(record: dict[str, Any], requested: dict[str, Any]) -> bool:
    # Historical full logs omit the false default, including when explicitly requested.
    effective = {"pool_compact_log": False, **record.get("config", {})}
    return all(effective.get(key) == value for key, value in requested.items())


def reuse_trial(source: Path, destination: Path, trial: dict[str, Any],
                hashes: dict[Path, dict[str, Any]], manifest: dict[str, Any],
                instance: dict[str, Any], config: dict[str, Any]) -> str | None:
    """Copy only an intact, successful, independently validated trial; keep its origin untouched."""
    rid = trial["run_id"]
    record_path = source / (rid + ".json")
    if not record_path.is_file():
        return "検証済み試行の保存前"
    raw_path = source / "raw" / (rid + ".json")
    expected = {"instance_sha256": hashes[Path(trial["instance"])]["sha256"],
                "config_sha256": hashes[Path(trial["config"])]["sha256"],
                "experiment_sha256": manifest["experiment_file"]["sha256"],
                "binary_sha256": manifest["executable"]["sha256"], "requested_seed": trial["seed"],
                "requested_method": config["method"], "raw_result": "raw/" + rid + ".json",
                "instance_path": trial["instance"], "config_path": trial["config"]}
    try:
        record = read_json(record_path)
        if record.get("status") != "ok" or record.get("validation", {}).get("valid") is not True:
            return "再開元で未成功"
        meta = record["run_metadata"]
        if record["run_id"] != rid or any(meta.get(k) != v for k, v in expected.items()):
            return "再開元の試行ID・条件・入力ハッシュの不一致"
        if meta.get("raw_sha256") and meta["raw_sha256"] != file_hash(raw_path):
            return "再開元のソルバー出力ハッシュの不一致"
        raw = read_json(raw_path)
        if (not isinstance(raw, dict) or any(record.get(k) != v for k, v in raw.items())
                or not matches_requested_config(raw, config)):
            return "再開元の生データと検証済み試行・設定の不一致"
        errors = success_errors(raw, instance, expected_seed=trial["seed"],
                                expected_method=config["method"])
        if errors:
            return "再開元の独立検証失敗：" + "、".join(errors)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return "再開元の記録を確認できません：" + format_error(error)
    # Destination is newly and exclusively allocated; never modify the source archive.
    for path in (raw_path, record_path):
        target = destination / path.relative_to(source)
        with path.open("rb") as original, target.open("xb") as copy:
            shutil.copyfileobj(original, copy)
    return None


def run_experiment(experiment_path: Path, output_dir: Path | None = None,
                   executable: Path | None = None, *, workers: int = 1,
                   resume_dir: Path | None = None) -> dict[str, Any]:
    batch_started = datetime.now(timezone.utc)
    batch_timer = time.perf_counter()
    if not is_int(workers, 1):
        raise ValueError("並行して実行する試行数には1以上の整数を指定してください")
    experiment_path = resolve_path(experiment_path)
    executable = resolve_path(executable or (ROOT / "build" /
                              ("jssp.exe" if os.name == "nt" else "jssp")))
    experiment = _manifest(experiment_path)
    references_path = resolve_path(experiment["references"]) if "references" in experiment else None
    references = load_references(references_path)
    difficulty_catalog, difficulty_path = difficulty_snapshot(experiment)
    # Refuse any existing directory, including an empty directory, so a repeated
    # command can never replace old experimental records.
    if output_dir is None:
        name = experiment_path.stem
        if experiment_path.is_relative_to(ROOT / "configs"):
            parts = experiment_path.relative_to(ROOT / "configs").with_suffix("").parts
            name = "-".join(parts[:-1] if len(parts) > 1 and parts[-1] == "experiment" else parts)
        output_dir = reserve_dated_directory(ROOT / "results/research_records", name, when=batch_started)
    else:
        output_dir = resolve_path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=False)
    resume_dir = resolve_path(resume_dir) if resume_dir is not None else None
    print(f"実験の保存先: {output_dir}", flush=True)
    raw_dir = output_dir / "raw"
    raw_dir.mkdir()
    environment = environment_metadata()
    build_info_path = executable.with_name(executable.stem + ".build.json")
    build_info: Any = None
    build_info_error: str | None = None
    if build_info_path.is_file():
        try:
            build_info = read_json(build_info_path)
        except (OSError, ValueError) as error:
            build_info_error = format_error(error)
    executable_info = _file_info(executable)
    if isinstance(build_info, dict):
        recorded_hash = build_info.get("binary_sha256")
        if recorded_hash != executable_info["sha256"]:
            build_info_error = "ビルド情報に記録されたハッシュ値が実行ファイルと一致しません"
    write_json(output_dir / "environment.json", {
        "runner": environment, "executable": executable_info,
        "build_metadata": build_info, "build_metadata_error": build_info_error,
    })
    instances = [resolve_path(value) for value in experiment["instances"]]
    configs = [resolve_path(value) for value in experiment["configs"]]
    # Cache read-only input metadata once, even when many seeds use the same file.
    input_cache: dict[Path, tuple[dict[str, Any] | None, str | None]] = {}
    config_cache: dict[Path, tuple[dict[str, Any] | None, str | None]] = {}
    artifacts = {path: _file_info(path) for path in [*instances, *configs]}
    for path in instances:
        try:
            input_cache[path] = (read_instance(path), None)
        except (OSError, ValueError) as error:
            input_cache[path] = (None, format_error(error))
    for path in configs:
        try:
            config = read_json(path)
            if not isinstance(config, dict) or not isinstance(config.get("method"), str):
                raise ValueError("設定には手法名の文字列（method）を含むJSONオブジェクトを指定してください")
            config_cache[path] = (config, None)
        except (OSError, ValueError) as error:
            config_cache[path] = (None, format_error(error))
    trials = list(itertools.product(instances, configs, experiment["seeds"]))
    trial_order_seed = experiment.get("trial_order_seed")
    if trial_order_seed is not None:
        # Isolate run-order randomness from the solver seeds and global RNG.
        random.Random(trial_order_seed).shuffle(trials)
    trial_plan = [
        {"run_id": f"run_{index:06d}", "instance": str(instance_path),
         "config": str(config_path), "variant": config_path.stem, "seed": seed}
        for index, (instance_path, config_path, seed) in enumerate(trials, start=1)
    ]
    manifest = {
        "schema_version": 1, "created_at": utc_now(),
        "created_at_jst": batch_started.astimezone(JST).isoformat(),
        "experiment": experiment, "experiment_file": _file_info(experiment_path),
        "executable": executable_info,
        "instances": [artifacts[path] for path in instances],
        "configs": [artifacts[path] for path in configs],
        "references_file": _file_info(references_path) if references_path else None,
        "references": {path.stem: references[path.stem] for path in instances
                       if path.stem in references},
        "difficulty_catalog_file": _file_info(difficulty_path) if difficulty_path else None,
        "difficulty_catalog": difficulty_catalog,
        "run_count": len(trials),
        "workers": workers,
        "trial_order_seed": trial_order_seed,
        "trial_plan": trial_plan,
    }
    if resume_dir is not None:
        manifest["resume_source"] = {"directory": str(resume_dir),
                                     "manifest_sha256": resume_manifest(resume_dir, manifest)}
    write_json(output_dir / "manifest.json", manifest)
    def run_trial(item: tuple[int, tuple[Path, Path, int]]) -> str:
        index, (instance_path, config_path, seed) = item
        run_id = f"run_{index:06d}"
        raw_output = raw_dir / f"{run_id}.json"
        output = output_dir / f"{run_id}.json"
        instance, input_error = input_cache[instance_path]
        config, config_error = config_cache[config_path]
        method = config.get("method", "<unknown>") if config else "<unknown>"
        record = _error_record(method, seed, config, instance, instance_path.stem)
        command = [str(executable), "--instance", str(instance_path),
                   "--config", str(config_path), "--seed", str(seed),
                   "--output", str(raw_output)]
        started = utc_now()
        timer = time.perf_counter()
        solver_process_elapsed: float | None = None
        returncode: int | None = None
        stdout, stderr = "", ""
        error_kind: str | None = None
        error_messages: list[str] = []
        if input_error or config_error:
            error_kind = "invalid_input"
            error_messages = [message for message in (input_error, config_error) if message]
        else:
            process_started = time.perf_counter()
            try:
                completed = run_solver(command, float(experiment["timeout_seconds"]))
                solver_process_elapsed = time.perf_counter() - process_started
                returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
                try:
                    payload = read_json(raw_output)
                    if not isinstance(payload, dict):
                        raise ValueError("ソルバーの出力がJSONオブジェクトではありません")
                    record = payload
                except (OSError, ValueError) as error:
                    error_kind = "invalid_output"
                    error_messages.append(format_error(error))
                if returncode != 0:
                    error_kind = "solver_exit"
                    error_messages.append(f"ソルバーが正常終了しませんでした（終了コード: {returncode}）")
                elif error_kind is None and record.get("status") == "ok":
                    error_messages = success_errors(record, instance, expected_seed=seed,
                                                    expected_method=method)
                    if method in POOL_METHODS or config.get("log_improvement_details"):
                        if not matches_requested_config(record, config):
                            error_messages.append("実際のソルバー設定が計画の設定と一致しません")
                    if error_messages:
                        error_kind = "validation_error"
                elif error_kind is None and record.get("status") == "no_solution":
                    # This is a completed trial without a feasible solution, not
                    # a successful makespan observation.
                    record["validation"] = {"valid": False, "errors": ["実行可能な解が得られませんでした"]}
                elif error_kind is None:
                    error_kind = "solver_error"
                    error_messages = [f"ソルバーがエラーを返しました（status: {record.get('status', '未指定')}）"]
            except subprocess.TimeoutExpired as error:
                solver_process_elapsed = time.perf_counter() - process_started
                error_kind = "timeout"
                error_messages = [f"制限時間の{experiment['timeout_seconds']}秒以内に処理が終了しませんでした"]
                stdout, stderr = _text(error.stdout), _text(error.stderr)
            except OSError as error:
                error_kind = "launch_error"
                error_messages = [format_error(error)]
        elapsed = time.perf_counter() - timer
        if error_kind is not None:
            record["status"] = "error"
            if isinstance(record.get("result"), dict):
                record["result"]["valid"] = False
            record["error"] = {"kind": error_kind, "messages": error_messages}
            record["validation"] = {"valid": False, "errors": error_messages}
        elif record.get("status") == "ok":
            record["validation"] = {"valid": True, "independent_schedule_check": True,
                                    "errors": []}
            if method in POOL_METHODS or config.get("log_improvement_details"):
                record["validation"]["independent_chromosome_decode"] = True
        record["run_id"] = run_id
        record["run_metadata"] = {
            "instance_name": instance_path.stem,
            "instance_path": str(instance_path),
            "instance_sha256": artifacts[instance_path]["sha256"],
            "requested_method": method,
            "variant": config_path.stem,
            "config_path": str(config_path),
            "config_sha256": artifacts[config_path]["sha256"],
            "requested_seed": seed,
            "binary_sha256": executable_info["sha256"],
            "experiment_sha256": manifest["experiment_file"]["sha256"],
            "raw_result": raw_output.relative_to(output_dir).as_posix(),
            "raw_sha256": file_hash(raw_output) if raw_output.is_file() else None,
            "environment_file": "environment.json",
        }
        record["execution"] = {
            "started_at": started, "finished_at": utc_now(),
            "process_elapsed_seconds": elapsed,
            "solver_process_elapsed_seconds": solver_process_elapsed,
            "command": command, "working_directory": str(ROOT),
            "returncode": returncode, "stdout": _text(stdout), "stderr": _text(stderr),
            "timeout_seconds": experiment["timeout_seconds"],
        }
        write_json(output, record)
        return f"[{index}/{len(trials)}] {instance_path.stem} / {config_path.stem} / seed={seed}: {record['status']}"

    indexed_trials = []
    reused = []
    pending_reasons = {}
    for index, trial in enumerate(trials, start=1):
        if resume_dir is not None:
            ip, cp, _ = trial
            reason = reuse_trial(resume_dir, output_dir, trial_plan[index - 1], artifacts, manifest,
                                 input_cache[ip][0], config_cache[cp][0])
            rid = trial_plan[index - 1]["run_id"]
            if reason is None:
                reused.append(rid)
                continue
            pending_reasons[rid] = reason
        indexed_trials.append((index, trial))
    if resume_dir is not None:
        write_json(output_dir / "resume.json", {"source": manifest["resume_source"],
                   "checked_reused_runs": reused, "new_or_repeated": pending_reasons})
        print(f"元試行を照合して{len(reused)}件を再利用、残り{len(indexed_trials)}件を実行します。", flush=True)
    if workers == 1:
        for trial in indexed_trials:
            print(run_trial(trial), flush=True)
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for message in executor.map(run_trial, indexed_trials):
                print(message, flush=True)
    summary = aggregate_results(output_dir, references)
    summary["timing"].update({
        "workers": workers,
        "batch_started_at": batch_started.isoformat(),
        "batch_finished_at": utc_now(),
        "batch_wall_seconds": time.perf_counter() - batch_timer,
    })
    if resume_dir is not None:
        summary["timing"].update({"reused_runs": len(reused), "executed_runs": len(indexed_trials),
                                  "batch_wall_scope": "この再開処理の入力照合・コピー・残り試行実行・集計"})
    write_json(output_dir / "summary.json", summary)
    print(f"集計結果: {output_dir / 'summary.json'} "
          f"（成功{summary['successful_runs']}件 / 全{summary['total_runs']}件、"
          f"実経過{summary['timing']['batch_wall_seconds']:.2f}秒、並列数{workers}）", flush=True)
    return summary


def main() -> int:
    parser = JapaneseArgumentParser(description="問題・手法・seedの組み合わせごとに実験を実行し、結果とエラーをJSONに保存します。")
    parser.add_argument("--experiment", required=True, help="実験設定のJSONファイル")
    parser.add_argument("--output-dir", help="新規作成する結果の保存先。省略時はresults/research_records/日本時間の日付/実験名に保存し、同日の再実行には連番を付けます")
    parser.add_argument("--executable", help="ソルバーの実行ファイル")
    parser.add_argument("--resume-dir", help="既存の実験から検証済み試行だけを引き継ぎ、新規フォルダで残りを再開します")
    parser.add_argument("--workers", type=int, default=1, help="並行して実行する試行数（既定1）。時間比較には1を使用します")
    arguments = parser.parse_args()
    try:
        summary = run_experiment(resolve_path(arguments.experiment),
                                 resolve_path(arguments.output_dir) if arguments.output_dir else None,
                                 resolve_path(arguments.executable) if arguments.executable else None,
                                 workers=arguments.workers, resume_dir=arguments.resume_dir)
        return 0 if summary["failed_runs"] == 0 else 1
    except (OSError, ValueError) as error:
        print(f"実験の実行に失敗しました：{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
