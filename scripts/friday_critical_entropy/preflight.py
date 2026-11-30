import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONFIG = ROOT / "configs/2026-11-24_friday_critical_entropy"
BUILD = ROOT / "build/2026-11-24_friday_critical_entropy"

def read(path):
    return json.loads(path.read_bytes())

def stable(obj):
    if isinstance(obj, list):
        return [stable(v) for v in obj]
    if isinstance(obj, dict):
        return {k:stable(v) for k,v in obj.items() if "seconds" not in k and k != "environment"}
    return obj

def main():
    original = ROOT/"build/jssp.exe"
    variant = BUILD/"jssp.exe"
    old = read(ROOT/"results/research_records/2026-11-24/friday_generational/manifest.json")
    assert hashlib.sha256(original.read_bytes()).hexdigest() == old["executable"]["sha256"]
    subprocess.run([str(BUILD/"test_critical.exe")], check=True)
    exp = read(CONFIG/"experiment.json")
    checks = []
    with tempfile.TemporaryDirectory(dir=BUILD) as scratch:
        for mode in ("entropy4","random4"):
            config = read(ROOT/f"configs/2026-11-20_entropy_selection/{mode}.json")
            config["max_evaluations"] = 1501
            path = Path(scratch) / (mode + ".json")
            path.write_text(json.dumps(config),encoding="utf-8")
            for inst, seed in [(exp["instances"][0],456), (exp["instances"][1],789)]:
                cmd = ["--config",str(path),"--instance",inst,"--seed",str(seed)]
                outputs = [json.loads(subprocess.check_output([str(exe),*cmd], cwd=ROOT)) for exe in (original,variant)]
                assert stable(outputs[0]) == stable(outputs[1]), (mode,inst,seed)
                checks.append(dict(mode=mode, instance=Path(inst).stem, seed=seed,
                                   evaluations=outputs[0]["budget"]["evaluations"]))
    record = {"toy_tests":"複数経路の和集合・非クリティカル機械辺の除外・0辺時の全対復帰・選抜順位の逆転・同点順序を検証",
              "baseline_binary":old["executable"]["sha256"],
              "experimental_binary":hashlib.sha256(variant.read_bytes()).hexdigest(),
              "timing_removed_identical":checks}
    result = CONFIG/"preflight.json"
    with result.open("x",encoding="utf-8") as out:
        json.dump(record,out,ensure_ascii=False,indent=2)
    print("既存2方式の4例で、時刻と実行環境以外の全フィールドが一致しました。")

if __name__ == "__main__":
    main()
