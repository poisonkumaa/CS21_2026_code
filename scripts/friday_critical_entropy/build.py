"""隔離したsearch.cppに保存済み差分を適用し、生成物を新しいビルド先に保存する。"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONFIG = ROOT / "configs/2026-11-24_friday_critical_entropy"
BUILD = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT/"build/2026-11-24_friday_critical_entropy"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    base = json.loads((CONFIG/"source_identity.json").read_text(encoding="utf-8"))
    for relative, digest in base["files"].items():
        if sha(ROOT/relative) != digest:
            raise ValueError(f"元のソースとハッシュが一致しません：{relative}")
    BUILD.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(ROOT/"src/search.cpp", BUILD/"search.cpp")
    subprocess.run(["git","apply","--no-index","--directory=" + BUILD.relative_to(ROOT).as_posix(),
                    str(HERE/"search.cpp.patch")],cwd=ROOT,check=True)
    compiler = shutil.which("g++")
    flags = ["-std=c++17","-O2","-DNDEBUG","-Wall","-Wextra","-Wshadow",
             "-finput-charset=UTF-8","-fexec-charset=UTF-8","-static"]
    includes = [flag for path in [ROOT/"vendor",ROOT/"src",ROOT,HERE] for flag in ["-I",str(path)]]
    sources = [ROOT/"main.cpp", ROOT/"src/evaluation.cpp", BUILD/"search.cpp", ROOT/"src/elite_pool.cpp",ROOT/"src/io.cpp"]
    executable = BUILD/"jssp.exe"
    command = [compiler,*flags,*includes,*map(str,sources),"-o",str(executable)]
    subprocess.run(command,cwd=ROOT,check=True)
    info = {"schema_version":1,"flags":flags,"command":command,"binary_sha256":sha(executable),
            "source_sha256":{str(p.relative_to(ROOT)):sha(p) for p in [*sources,HERE/"critical_entropy.hpp"]},
            "base_identity":base,"compiler":subprocess.check_output([compiler,"--version"],text=True).splitlines()[0]}
    (BUILD/"jssp.build.json").write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding="utf-8")
    print(executable)

if __name__ == "__main__":
    main()
