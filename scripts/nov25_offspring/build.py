"""11月25日の子の観測版を隔離してビルドする。既存のソース・実行ファイルには書き込まない。"""
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_BUILD = ROOT / "build/2026-11-25_offspring"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def edit(path, old, new):
    body = path.read_text(encoding="utf-8")
    if body.count(old) != 1:
        raise ValueError(f"観測を挿入する箇所を一意に確認できません：{path} {old[:30]}")
    path.write_text(body.replace(old, new), encoding="utf-8")

def build(dest):
    original = json.loads((ROOT/"configs/2026-11-24_friday_critical_entropy/source_identity.json").read_bytes())
    for name, digest in original["files"].items():
        if sha(ROOT/name) != digest:
            raise ValueError(f"前回とソースが異なります：{name}")
    dest.mkdir(exist_ok=False, parents=True)
    src = dest / "src"
    shutil.copytree(ROOT/"src",src)
    shutil.copyfile(ROOT/"main.cpp",dest/"main.cpp")
    shutil.copyfile(HERE/"birth_observer.hpp",src/"birth_observer.hpp")
    edit(src/"model.hpp","    Time makespan = 0;", "    int birth_slot = -1;\n    bool birth_slot_improved = false;\n    Time makespan = 0;")
    p = src/"search.cpp"
    edit(p,'#include "evaluation.hpp"','#include "evaluation.hpp"\n#include "birth_observer.hpp"')
    edit(p,'    const Instance& instance_;','    BirthObserver observer_;\n    BirthParents parents_;\n    const Instance& instance_;')
    edit(p,'        next.push_back(population_.front());','        next.push_back(population_.front());\n        next.back().birth_slot = 0;\n        next.back().birth_slot_improved = false;')
    edit(p,'            next.push_back(population_[chosen]);','            next.push_back(population_[chosen]);\n            next.back().birth_slot = slot;\n            next.back().birth_slot_improved = false;')
    edit(p,'        const Individual& first = select_parent();','        const Individual& first = select_parent();\n        parents_ = {&first, nullptr};')
    edit(p,'            chromosome = operators::pox(instance_.jobs, rng_, first.chromosome, select_parent().chromosome);',
         '            const auto& second = select_parent();\n            parents_.second = &second;\n            chromosome = operators::pox(instance_.jobs, rng_, first.chromosome, second.chromosome);')
    edit(p,'                Individual child;','                const Time incumbent = result_.best.makespan;\n                Individual child;')
    edit(p,'                next.push_back(std::move(child));','                observer_.add(parents_, child.makespan, population_.front().makespan, incumbent, result_.evaluations, config_.max_evaluations);\n                next.push_back(std::move(child));')
    edit(p,'            const double before_sa = measure_entropy(next);','            observer_.complete_generation();\n            const double before_sa = measure_entropy(next);')
    edit(p,'                        next[static_cast<std::size_t>(i)] = std::move(outcome.best);',
         '                        outcome.best.birth_slot = next[static_cast<std::size_t>(i)].birth_slot;\n                        outcome.best.birth_slot_improved = true;\n                        next[static_cast<std::size_t>(i)] = std::move(outcome.best);')
    edit(p,'        result_.termination_reason = reason;','        result_.elite_pool = observer_.summary();\n        result_.termination_reason = reason;')
    edit(src/"io.cpp", '    if (config.elite_selection != "fitness") {','    output["birth_observations"] = result.elite_pool;\n    if (config.elite_selection != "fitness") {')
    flags = ["-std=c++17","-O2","-DNDEBUG","-Wall","-Wextra","-Wshadow","-finput-charset=UTF-8","-fexec-charset=UTF-8","-static"]
    compiler = shutil.which("g++")
    if not compiler: raise ValueError("g++を見つけられません。")
    files = [dest/"main.cpp",*(src/name for name in ["evaluation.cpp","search.cpp","elite_pool.cpp","io.cpp"])]
    exe = dest/"jssp.exe"
    subprocess.run([compiler,*flags,"-I",str(ROOT/"vendor"),*map(str,files),"-o",str(exe)],check=True)
    metadata = dict(original=original["files"], variant_sha256=sha(exe), observer_sha256=sha(src/"birth_observer.hpp"),
                    generator_sha256=sha(HERE/"build.py"), compiler=subprocess.check_output([compiler,"--version"],text=True).splitlines()[0],flags=flags)
    (dest/"build.json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding="utf-8")
    print("観測版を保存しました。",exe,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest",type=Path,default=DEFAULT_BUILD)
    build(parser.parse_args().dest.resolve())
