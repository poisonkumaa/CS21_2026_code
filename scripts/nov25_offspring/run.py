"""固定した80条件の親・子を観測し、標準実行と照合可能な実行単位の記録を保存する。"""
import argparse
import hashlib
import itertools
import json
import os
import random
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from build import DEFAULT_BUILD, HERE, ROOT, sha

OUT=ROOT/"results/research_records/2026-11-25/offspring"
ORIGINAL=ROOT/"results/research_records/2026-11-24/friday_new_instances/manifest.json"
EXPERIMENT=ROOT/"configs/2026-11-24_friday_new_instances/experiment.json"
PROTOCOL=ROOT/"configs/2026-11-25_offspring/protocol.md"
SEEDS=list(range(2026113000,2026113005))

def read(path):
    return json.loads(path.read_bytes())

def write(path,value):
    with path.open("x",encoding="utf-8") as file:
        json.dump(value,file,ensure_ascii=False,indent=2)

def stable(item):
    if isinstance(item,list): return [stable(x) for x in item]
    if isinstance(item,dict):
        return {k:stable(v) for k,v in item.items() if k not in ("environment","birth_observations")
                and "seconds" not in k}
    return item

def fingerprint(raw):
    content=json.dumps(stable(raw),sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()
    return hashlib.sha256(content).hexdigest()

def observe(plan,output,executable):
    start=time.perf_counter()
    run=subprocess.run([str(executable),"--instance",str(ROOT/plan["instance"]),
                        "--config",str(ROOT/plan["config"]),"--seed",str(plan["seed"])],
                       check=True,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=300)
    raw=json.loads(run.stdout)
    if raw["status"]!="ok" or raw["budget"]["evaluations"]!=100001:
        raise ValueError(f"観測試行の予算・状態が不正です：{plan}")
    observation=raw["birth_observations"]
    born=sum(v["children"] for v in observation["bins"])
    if born!=raw["budget"]["ga_evaluations"]-40:
        raise ValueError(f"GAの評価数と子の総数が一致しません：{plan}")
    for row in observation["bins"]:
        if row["parent_slots"] != row["children"] * (2 if row["crossed"] else 1):
            raise ValueError("親の総数と交叉記録の対応が崩れました。")
    result={**plan,"budget":raw["budget"],"best_makespan":raw["result"]["makespan"],
            "process_seconds":time.perf_counter()-start,"base_trajectory_sha256":fingerprint(raw),
            "observation":observation}
    write(output/(plan["id"]+".json"),result)

def main(output,build,workers):
    experiment=read(EXPERIMENT)
    former=read(ORIGINAL)
    if set(SEEDS).intersection(experiment["seeds"]): raise ValueError("既存seedと重複しています。")
    assets={}
    for key in ("instances","configs"):
        for file,old in zip(experiment[key],former[key],strict=True):
            assets[file]=sha(ROOT/file)
            if assets[file]!=old["sha256"]: raise ValueError(f"前回と実験入力が異なります：{file}")
    output.mkdir(parents=True,exist_ok=False)
    original_exe=ROOT/"build/jssp.exe"
    exe=build/"jssp.exe"
    if sha(original_exe)!=former["executable"]["sha256"]: raise ValueError("標準版ハッシュが一致しません。")
    cmd=list(itertools.product(experiment["instances"],SEEDS,experiment["configs"]))
    random.Random(2026112501).shuffle(cmd)
    plan=[dict(id=f"run_{i:03d}",instance=x,seed=s,config=c,name=Path(x).stem,variant=Path(c).stem) for i,(x,s,c) in enumerate(cmd,1)]
    write(output/"manifest.json",dict(seeds=SEEDS,workers=workers,trial_order_seed=2026112501,trial_plan=plan,
            inputs=assets,protocol_sha256=sha(PROTOCOL),run_script_sha256=sha(HERE/"run.py"),build=read(build/"build.json"),
            standard_binary_sha256=sha(original_exe),references={k:v["value"] for k,v in former["references"].items()}))
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks=[pool.submit(observe,row,output,exe) for row in plan]
        for i,future in enumerate(as_completed(tasks),1):
            future.result()
            if i%10==0: print(f"観測完了 {i}/{len(plan)}",flush=True)
    write(output/"timing.json",dict(wall_seconds=time.perf_counter()-start,workers=workers,count=len(plan)))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=OUT)
    parser.add_argument("--build",type=Path,default=DEFAULT_BUILD)
    parser.add_argument("--workers",type=int,default=2)
    args=parser.parse_args()
    main(args.output.resolve(),args.build.resolve(),args.workers)
