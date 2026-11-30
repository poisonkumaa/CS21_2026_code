"""11月25日の原本ソースを照合して、順序の票数のみを読む隔離版を作る。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from generation_population.build import digest, replace

DEFAULT = ROOT / "build/2026-11-30_entropy_scale_replay"


def build(target):
    original = json.loads((ROOT / "configs/2026-11-24_friday_critical_entropy/source_identity.json").read_bytes())["files"]
    for name, expected in original.items():
        if digest(ROOT / name) != expected:
            raise ValueError(f"原本ソースが異なります：{name}")
    compiler = shutil.which("g++")
    if not compiler:
        raise ValueError("g++が見つかりません。")
    target.mkdir(parents=True, exist_ok=False)
    src = target / "src"
    shutil.copytree(ROOT / "src", src)
    shutil.copyfile(ROOT / "main.cpp", target / "main.cpp")
    observer = Path(__file__).with_name("observe.hpp")
    shutil.copyfile(observer, src / observer.name)
    replace(src / "search.cpp", '#include "evaluation.hpp"', '#include "evaluation.hpp"\n#include "observe.hpp"')
    replace(src / "search.cpp", "        latest_entry_.generation = generation;",
            "        if (complete) observe_order_votes(instance_, population_, generation);\n"
            "        latest_entry_.generation = generation;")
    flags = ["-std=c++17", "-Wall", "-Wextra", "-Wshadow", "-O2", "-DNDEBUG", "-static",
             "-finput-charset=UTF-8", "-fexec-charset=UTF-8"]
    sources = [target / "main.cpp", *(src / f for f in ("evaluation.cpp", "search.cpp", "elite_pool.cpp", "io.cpp"))]
    exe = target / "jssp.exe"
    subprocess.run([compiler, *flags, "-I", str(ROOT / "vendor"), *map(str, sources), "-o", str(exe)], check=True)
    with (target / "build.json").open("x", encoding="utf-8") as out:
        json.dump(dict(original=original, observer_sha256=digest(observer), observed_search_sha256=digest(src / "search.cpp"),
                       compiler=subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
                       flags=flags, executable_sha256=digest(exe)), out, indent=2)
    return exe


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEFAULT, help="新しく作成するビルド先")
    try:
        print(build(parser.parse_args().dest.resolve()), flush=True)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit("観測版をビルドできませんでした。" + format_error(error))
