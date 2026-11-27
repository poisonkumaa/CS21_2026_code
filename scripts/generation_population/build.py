"""標準ソースの隔離コピーに世代集団の観測だけを足してビルドする。"""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT = ROOT/"build/2026-11-25_generation_population"
sys.path.insert(0, str(ROOT/"scripts"))
from cli_ja import JapaneseArgumentParser, format_error

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def replace(p, before, after):
    text = p.read_text(encoding="utf-8")
    if text.count(before) != 1:
        raise ValueError(f"原ソースの観測位置が一意ではありません {p.name}")
    p.write_text(text.replace(before, after), encoding="utf-8")

def build(target):
    source_manifest = ROOT/"configs/2026-11-24_friday_critical_entropy/source_identity.json"
    expected = json.loads(source_manifest.read_bytes())["files"]
    for name, key in expected.items():
        if digest(ROOT/name) != key:
            raise ValueError(f"原ソースに相違があります {name}")
    target.mkdir(parents=True, exist_ok=False)
    shutil.copytree(ROOT/"src", target/"src")
    shutil.copyfile(ROOT/"main.cpp", target/"main.cpp")
    src = target/"src"
    # 整数で合計してJSONに保存。選択・ソート・乱数・目的関数評価の処理には触れない。
    replace(src/"search.hpp", "struct HistoryEntry {", "struct HistoryEntry {\n    std::int64_t observed_population_sum = 0;\n    int observed_population_size = 0;")
    replace(src/"search.cpp", "        latest_entry_.generation = generation;", """        latest_entry_.observed_population_sum = 0;
        latest_entry_.observed_population_size = static_cast<int>(population_.size());
        for (const auto& individual : population_) {
            latest_entry_.observed_population_sum += individual.makespan;
        }
        latest_entry_.generation = generation;""")
    replace(src/"io.cpp", '{"generation_complete", entry.generation_complete},', '{"generation_complete", entry.generation_complete},\n            {"observed_population_sum", entry.observed_population_sum}, {"observed_population_size", entry.observed_population_size},')
    compiler = shutil.which("g++")
    if not compiler:
        raise ValueError("g++が見つかりません。")
    exe = target/"jssp.exe"
    flags = ["-std=c++17","-Wall","-Wextra","-Wshadow","-finput-charset=UTF-8","-fexec-charset=UTF-8","-O2","-DNDEBUG","-static"]
    files = [target/"main.cpp", *(src/f for f in ("evaluation.cpp","search.cpp","elite_pool.cpp","io.cpp"))]
    subprocess.run([compiler,*flags,"-I",str(ROOT/"vendor"),*map(str,files),"-o",str(exe)], check=True)
    version = subprocess.check_output([compiler,"--version"],text=True).splitlines()[0]
    meta = dict(compiler=version, flags=flags, build_script_sha256=digest(Path(__file__)),
                original=expected, observed_sources={f:digest(target/f) for f in ("src/search.hpp","src/search.cpp","src/io.cpp")},
                executable_sha256=digest(exe))
    with (target/"build.json").open("x",encoding="utf-8") as f:
        json.dump(meta,f,ensure_ascii=False,indent=2)
    print(f"観測版ビルド完了 {target}",flush=True)

if __name__ == "__main__":
    parser=JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--dest",type=Path,default=DEFAULT,help="新しいビルド先")
    try:
        build(parser.parse_args().dest.resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit("観測版のビルドに失敗しました。"+format_error(exc))
