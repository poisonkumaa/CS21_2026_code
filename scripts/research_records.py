"""Reserve a fresh, date-labeled directory for an experimental record."""

from datetime import datetime, timedelta, timezone
from itertools import count
from pathlib import Path


JST = timezone(timedelta(hours=9), "JST")


def reserve_dated_directory(base: Path, name: str, *, when: datetime | None = None) -> Path:
    """Allocate base/YYYY-MM-DD/name (or name-002, ...) with an exclusive mkdir."""
    if not name or name in {".", ".."} or Path(name).name != name:
        raise ValueError("記録名には1つのフォルダ名を指定してください")
    moment = when if when is not None else datetime.now(JST)
    if moment.utcoffset() is None:
        raise ValueError("記録日時にはタイムゾーンを指定してください")
    day = base / moment.astimezone(JST).date().isoformat()
    day.mkdir(parents=True, exist_ok=True)
    for index in count(1):
        path = day / (name if index == 1 else f"{name}-{index:03d}")
        try:
            path.mkdir()
        except FileExistsError:
            continue
        return path
