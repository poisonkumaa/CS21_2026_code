"""Build the solver or core tests with the existing C++17 compiler."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import ROOT, environment_metadata, file_hash, write_json
from cli_ja import JapaneseArgumentParser, format_error


def build(mode: str = "release", compiler: str | None = None,
          tests: bool = False, output_dir: Path | None = None) -> Path:
    requested = compiler or "g++"
    compiler_path = shutil.which(requested)
    if compiler_path is None:
        raise ValueError(f"C++コンパイラが見つかりません。--compilerまたはPATHを確認してください：{requested}")
    source_names = (["tests/test_core.cpp", "src/evaluation.cpp"] if tests else
                    ["main.cpp", "src/evaluation.cpp", "src/search.cpp", "src/elite_pool.cpp", "src/io.cpp"])
    sources = [ROOT / name for name in source_names]
    for path in [*sources, ROOT / "vendor/nlohmann/json.hpp"]:
        if not path.is_file():
            raise ValueError(f"必要なソースファイルが見つかりません：{path}")
    build_dir = ROOT / (output_dir or "build")
    build_dir.mkdir(exist_ok=True)
    stem = "test_core" if tests else "jssp"
    if mode == "debug":
        stem += "_debug"
    executable = build_dir / (stem + (".exe" if os.name == "nt" else ""))
    metadata_path = build_dir / f"{stem}.build.json"
    flags = ["-std=c++17", "-Wall", "-Wextra", "-Wshadow",
             "-finput-charset=UTF-8", "-fexec-charset=UTF-8"]
    flags += ["-O0", "-g"] if mode == "debug" else ["-O2", "-DNDEBUG"]
    if os.name == "nt":
        # The active Anaconda PATH contains incompatible runtime DLLs. Static
        # MinGW runtimes let the executable run without editing the user's PATH.
        flags.append("-static")
    include_flags = ["-I", str(ROOT / "vendor"), "-I", str(ROOT / "src"), "-I", str(ROOT)]
    command = [compiler_path, *flags, *include_flags,
               *(str(source) for source in sources), "-o", str(executable)]
    version = subprocess.run([compiler_path, "--version"], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", check=True)
    print(f"{stem}をビルドしています（{mode}, C++17）...", flush=True)
    subprocess.run(command, cwd=ROOT, check=True)
    # Hash headers too: a changed decoder declaration or vendored library must
    # distinguish binaries even when the compilation-unit list is unchanged.
    tracked_sources = set(sources)
    tracked_sources.add(ROOT / "vendor/nlohmann/json.hpp")
    for suffix in ("*.h", "*.hpp"):
        tracked_sources.update((ROOT / "src").rglob(suffix))
    source_hashes = {
        path.relative_to(ROOT).as_posix(): file_hash(path)
        for path in sorted(tracked_sources)
    }
    metadata = {
        "schema_version": 1,
        "target": "core_tests" if tests else "solver",
        "mode": mode,
        "compiler": {"path": compiler_path, "version": version.stdout.strip()},
        "flags": flags,
        "command": command,
        "sources": source_names,
        "source_sha256": source_hashes,
        "executable": str(executable),
        "binary_sha256": file_hash(executable),
        "environment": environment_metadata(),
    }
    write_json(metadata_path, metadata, overwrite=True)
    print(f"ビルド完了: {executable}\nビルド情報: {metadata_path}", flush=True)
    return executable


def main() -> int:
    parser = JapaneseArgumentParser(description="C++17コンパイラでソルバーまたは単体テストをビルドします。")
    parser.add_argument("--mode", choices=("debug", "release"), default="release")
    parser.add_argument("--compiler", help="コンパイラの実行ファイルのパスまたはコマンド（既定値: g++）")
    parser.add_argument("--tests", action="store_true", help="コア処理の単体テストをビルドします")
    parser.add_argument("--output-dir", type=Path, help="別のディレクトリにビルドして既存の実行ファイルを保持します")
    arguments = parser.parse_args()
    try:
        build(arguments.mode, arguments.compiler, arguments.tests, arguments.output_dir)
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"ビルドに失敗しました：{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
