"""Shared paths, reproducibility metadata, and independent result checks."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cli_ja import format_error


ROOT = Path(__file__).resolve().parents[1]


def resolve_path(value: str | Path) -> Path:
    """Resolve all CLI/manifest relative paths against the project root."""
    path = Path(value)
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _reject_constant(value: str) -> None:
    raise ValueError(f"JSONに有限ではない数値が含まれています：{value}")


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"JSONに有限ではない数値が含まれています：{value}")
    return number


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSONの項目名が重複しています：{key}")
        result[key] = value
    return result


def read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            return json.load(handle, parse_constant=_reject_constant, parse_float=_finite_float,
                             object_pairs_hook=_unique_object)
    except (ValueError, UnicodeError) as error:
        raise ValueError(f"{path}：{format_error(error)}") from error


def write_json(path: Path, value: Any, *, overwrite: bool = False) -> None:
    # Serialize first so a bad value cannot truncate an existing result.
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with path.open("w" if overwrite else "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def git_metadata() -> dict[str, Any]:
    """Read revision and dirty state without retaining a repository snapshot."""
    try:
        commit = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10, check=False,
        )
        status = subprocess.run(
            ["git", "-C", str(ROOT), "status", "--porcelain"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10, check=False,
        )
        return {
            "commit": commit.stdout.strip() if commit.returncode == 0 else None,
            "dirty": bool(status.stdout.strip()) if status.returncode == 0 else None,
        }
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None}


def environment_metadata() -> dict[str, Any]:
    return {
        "recorded_at": utc_now(),
        "os": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "python_version": platform.python_version(),
        "python_executable": sys.executable,
        "git": git_metadata(),
    }


def is_int(value: Any, minimum: int = 0) -> bool:
    return type(value) is int and value >= minimum


def is_finite_number(value: Any, minimum: float = 0) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value) and value >= minimum
    except OverflowError:
        return False


def read_instance(path: Path) -> dict[str, Any]:
    """Read standard JSSP text, independently of the C++ input reader."""
    tokens: list[str] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        tokens.extend(line.split("#", 1)[0].split())
    try:
        values = [int(token) for token in tokens]
    except ValueError as error:
        raise ValueError(f"問題ファイルに整数以外の値が含まれています：{path}") from error
    if len(values) < 2:
        raise ValueError("問題ファイルの先頭にジョブ数と機械数を指定してください")
    jobs, machines = values[:2]
    if jobs <= 0 or machines <= 0:
        raise ValueError("ジョブ数と機械数は正の整数で指定してください")
    if len(values) != 2 + 2 * jobs * machines:
        raise ValueError("標準JSSP形式の問題ファイルで工程数がジョブ数・機械数と一致しません")
    operations: list[list[tuple[int, int]]] = []
    position = 2
    for _ in range(jobs):
        row: list[tuple[int, int]] = []
        seen: set[int] = set()
        for _ in range(machines):
            machine, duration = values[position:position + 2]
            position += 2
            if machine < 0 or machine >= machines or machine in seen:
                raise ValueError("各ジョブはすべての機械をちょうど1回ずつ使用する必要があります")
            if duration <= 0:
                raise ValueError("処理時間は正の整数で指定してください")
            seen.add(machine)
            row.append((machine, duration))
        operations.append(row)
    return {"name": path.stem, "jobs": jobs, "machines": machines,
            "operations": operations}


def success_errors(payload: Any, instance: dict[str, Any] | None = None,
                   *, expected_seed: int | None = None,
                   expected_method: str | None = None) -> list[str]:
    """Validate both the success schema and the returned schedule.

    When an input instance is available, prescribed machines and durations are
    checked too. Aggregation still checks precedence/capacity and makespan even
    if the original input is no longer available.
    """
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["結果はJSONオブジェクトである必要があります"]
    if type(payload.get("schema_version")) is not int or payload["schema_version"] != 1:
        errors.append("schema_versionが未指定、または未対応の値です")
    if payload.get("status") != "ok":
        errors.append(f"実行が正常終了していません（status: {payload.get('status', '未指定')}）")
    method = payload.get("method")
    if not isinstance(method, str) or not method:
        errors.append("手法名（method）がありません")
    elif expected_method is not None and method != expected_method:
        errors.append("結果の手法名が指定した手法と一致しません")
    seed = payload.get("seed")
    if not is_int(seed) or seed > 0xFFFFFFFF:
        errors.append("seedは0以上4294967295以下の整数で指定してください")
    elif expected_seed is not None and seed != expected_seed:
        errors.append("結果のseedが指定したseedと一致しません")
    if not isinstance(payload.get("config"), dict):
        errors.append("設定オブジェクト（config）がありません")
    info = payload.get("instance")
    if not isinstance(info, dict):
        return errors + ["問題情報オブジェクト（instance）がありません"]
    jobs, machines = info.get("jobs"), info.get("machines")
    if not isinstance(info.get("name"), str) or not info["name"]:
        errors.append("問題名がありません")
    if not is_int(jobs, 1) or not is_int(machines, 1):
        return errors + ["問題のジョブ数または機械数が不正です"]
    if instance is not None:
        if jobs != instance["jobs"] or machines != instance["machines"]:
            return errors + ["結果のジョブ数・機械数が入力と一致しません"]
        if info.get("name") != instance["name"]:
            errors.append("結果の問題名が入力と一致しません")
    result = payload.get("result")
    if not isinstance(result, dict):
        return errors + ["結果オブジェクト（result）がありません"]
    if result.get("valid") is not True:
        errors.append("ソルバーがスケジュールを有効と判定していません")
    makespan = result.get("makespan")
    if not is_int(makespan, 1) or makespan > 0x7FFFFFFFFFFFFFFF:
        errors.append("makespanは正の符号付き64ビット整数である必要があります")
    if not isinstance(result.get("termination_reason"), str):
        errors.append("終了理由（termination_reason）がありません")
    budget = payload.get("budget")
    if not isinstance(budget, dict):
        errors.append("計算予算オブジェクト（budget）がありません")
    else:
        for field in ("evaluations", "ga_evaluations", "sa_evaluations", "sa_calls"):
            if not is_int(budget.get(field)):
                errors.append(f"budget.{field}は0以上の整数である必要があります")
        elapsed = budget.get("elapsed_seconds")
        if not is_finite_number(elapsed):
            errors.append("budget.elapsed_secondsは0以上の有限の数値である必要があります")
    if not isinstance(payload.get("history"), list):
        errors.append("履歴配列（history）がありません")
    if not isinstance(payload.get("environment"), dict):
        errors.append("実行環境オブジェクト（environment）がありません")
    schedule = payload.get("schedule")
    if not isinstance(schedule, list) or len(schedule) != jobs * machines:
        return errors + ["スケジュールには各工程の情報がちょうど1件ずつ必要です"]
    operations: dict[tuple[int, int], dict[str, int]] = {}
    machine_intervals: list[list[tuple[int, int]]] = [[] for _ in range(machines)]
    job_machines: list[set[int]] = [set() for _ in range(jobs)]
    for index, operation in enumerate(schedule):
        if not isinstance(operation, dict):
            errors.append(f"スケジュールの要素{index}がオブジェクトではありません")
            continue
        if any(not is_int(operation.get(field))
               for field in ("job", "step", "machine", "start", "end")):
            errors.append(f"スケジュールの要素{index}に不正な整数項目があります")
            continue
        job, step, machine = (operation[field] for field in ("job", "step", "machine"))
        start, end = operation["start"], operation["end"]
        if start > 0x7FFFFFFFFFFFFFFF or end > 0x7FFFFFFFFFFFFFFF:
            errors.append(f"スケジュールの要素{index}の時刻が符号付き64ビット整数の範囲を超えています")
            continue
        if job >= jobs or step >= machines or machine >= machines:
            errors.append(f"スケジュールの要素{index}に範囲外のジョブ・工程・機械番号があります")
            continue
        if (job, step) in operations:
            errors.append(f"工程（ジョブ{job}、工程{step}）が重複しています")
            continue
        operations[job, step] = operation
        job_machines[job].add(machine)
        if end <= start:
            errors.append(f"工程（ジョブ{job}、工程{step}）の処理時間が正ではありません")
        if instance is not None:
            expected_machine, duration = instance["operations"][job][step]
            if machine != expected_machine or end - start != duration:
                errors.append(f"工程（ジョブ{job}、工程{step}）の機械または処理時間が入力と一致しません")
        machine_intervals[machine].append((start, end))
    if len(operations) != jobs * machines:
        errors.append("スケジュールに欠けている工程または不正な工程があります")
    for job in range(jobs):
        if len(job_machines[job]) != machines:
            errors.append(f"ジョブ{job}がすべての機械をちょうど1回ずつ使用していません")
        for step in range(1, machines):
            before, after = operations.get((job, step - 1)), operations.get((job, step))
            if before is not None and after is not None and before["end"] > after["start"]:
                errors.append(f"ジョブ{job}が工程の順序制約に違反しています")
    for machine, intervals in enumerate(machine_intervals):
        intervals.sort()
        for previous, current in zip(intervals, intervals[1:]):
            if previous[1] > current[0]:
                errors.append(f"機械{machine}の工程の処理時間帯が重複しています")
                break
    if operations and max(operation["end"] for operation in operations.values()) != makespan:
        errors.append("結果のmakespanがスケジュールの最終完了時刻と一致しません")
    validation = payload.get("validation")
    if isinstance(validation, dict) and validation.get("valid") is False:
        errors.append("実験実行時の結果検証に失敗しています")
    return errors
