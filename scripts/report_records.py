"""可視化を日本時間の日付別に保存する。公開済みの記録には書き込まない。"""

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from research_records import JST


def _record_root(output: Path) -> Path:
    root = output / "records"
    if output.absolute() != output.resolve() or root.resolve() != output.resolve() / "records":
        raise ValueError(f"記録の保存先に別の場所へのリンクがあります：{root}")
    return root


def _first_export(output: Path, record: Path) -> None:
    """初回の互換用コピー。部分的な旧出力や利用者のファイルも保持する。"""
    guard = output / ".first-export"
    try:
        guard.mkdir()
    except FileExistsError:
        return
    try:
        files = sorted(p for p in record.rglob("*") if p.is_file())
        top_names = {p.relative_to(record).parts[0] for p in files} | {"index.html"}
        if any((output / n).exists() or (output / n).is_symlink() for n in top_names):
            return
        # 個別ファイルも排他的に新規作成し、HTMLを最後に公開する。
        for src in sorted(files, key=lambda p: p == record / "index.html"):
            dest = output / src.relative_to(record)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.resolve() != output.resolve() / src.relative_to(record):
                raise ValueError(f"出力先に別の場所へのリンクがあります：{dest}")
            with src.open("rb") as source, dest.open("xb") as target:
                shutil.copyfileobj(source, target)
    finally:
        guard.rmdir()


@contextmanager
def dated_report(output: Path, label: str, *, first_export: bool = True):
    """全生成物を同じ日付版として公開する。途中で失敗した版は公開しない。"""
    now = datetime.now(JST)
    root = _record_root(output)
    day = root / now.date().isoformat()
    if day.resolve() != root.resolve() / day.name:
        raise ValueError(f"記録の日付フォルダに別の場所へのリンクがあります：{day}")
    day.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=day, prefix=".render-") as tmp:
        temporary = Path(tmp)
        stage = temporary / "files"
        stage.mkdir()
        # 一時フォルダの一意な末尾により並行実行・同時刻の生成も別々になる。
        target = day / f"{now:%H%M%S%f}_{temporary.name.removeprefix('.render-')}_{label}"
        yield stage, target
        if target.exists():
            raise FileExistsError(f"同じ保存先の記録がすでにあります：{target}")
        stage.rename(target)
    if first_export:
        _first_export(output, target)


def latest_file(output: Path, label: str, filename: str) -> Path:
    """日付別の完成版から探し、旧形式の出力も読み込めるようにする。"""
    root = _record_root(output)
    files = sorted(root.glob(f"????-??-??/[0-9]*_{label}/{filename}"), reverse=True)
    for path in files:
        if path.is_file() and path.resolve().is_relative_to(root.resolve()):
            return path
    return output / filename
