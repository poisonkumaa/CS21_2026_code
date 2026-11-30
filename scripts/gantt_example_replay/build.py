"""元ソースを照合し、最終完了世代の工程表を読み出す隔離版を作る。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from generation_population.build import digest, replace


def build(target):
    expected = json.loads((ROOT / "configs/2026-11-24_friday_critical_entropy/source_identity.json").read_bytes())["files"]
    for name, sha in expected.items():
        if digest(ROOT / name) != sha:
            raise ValueError(f"保存した原本とソースが異なります：{name}")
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
            "        if (complete && generation == 1787) snapshot_schedules(population_);\n"
            "        latest_entry_.generation = generation;")
    flags = ["-std=c++17", "-Wall", "-Wextra", "-Wshadow", "-O2", "-DNDEBUG", "-static",
             "-finput-charset=UTF-8", "-fexec-charset=UTF-8"]
    sources = [target / "main.cpp", *(src / f for f in ("evaluation.cpp", "search.cpp", "elite_pool.cpp", "io.cpp"))]
    exe = target / "jssp.exe"
    subprocess.run([compiler, *flags, "-I", str(ROOT / "vendor"), *map(str, sources), "-o", str(exe)], check=True)
    meta = dict(original=expected, observer_sha256=digest(observer), patched_search_sha256=digest(src / "search.cpp"),
                compiler=subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
                flags=flags, executable_sha256=digest(exe))
    (target / "build.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return exe
