"""発表用の3系列群を独立に取り出す。図の集計CSVと全点で照合する。"""
from pathlib import Path
from collections import defaultdict
import numpy as np
import json
base=Path(__file__).resolve().parents[2]
folder=base / "results/research_records/2026-11-25/all_pairs_extension"
plan=json.loads((folder/"manifest.json").read_bytes())
a=defaultdict(list)
for t in plan["trial_plan"]:
    name,method,seed=Path(t["instance"]).stem,t["variant"],t["seed"]
    raw=json.loads((folder/"raw"/(t["run_id"]+".json")).read_bytes())
    assert raw["seed"]==seed and raw["result"]["generations"]==1787
    hist=[r for r in raw["history"] if r["generation_complete"]]
    assert [r["generation"] for r in hist]==list(range(1788))
    opt=plan["references"][name]["value"]
    a[name,method].append([[100*(r["best_makespan"]-opt)/opt,r["entropy_after_sa"]] for r in hist])
means={k:np.mean(v,axis=0) for k,v in a.items()}
ps=[Path(x).stem for x in plan["experiment"]["instances"]]
for m in ("entropy4","random4"):
    means["ALL",m]=np.mean([means[n,m] for n in ps],axis=0)
small={n:{m:means[n,m].T.tolist() for m in ("entropy4","random4")} for n in ("ALL","ta20js","la23")}
out=Path(__file__).parent/"chart_data.json"
out.write_text(json.dumps(small,ensure_ascii=False),encoding="utf8")
for n in small:
    h,r=means[n,"entropy4"],means[n,"random4"]
    print(n)
    for i in (0,1,2,5,10,20,50,100,250,500,893,1000,1500,1787):
        print(i,*[round(x,5) for x in [*h[i],*r[i]]])
