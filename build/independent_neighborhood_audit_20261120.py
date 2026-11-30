import json
from collections import Counter
from itertools import groupby
from pathlib import Path
from datetime import datetime,timezone
from time import perf_counter
import sys
sys.path.insert(0,'scripts')
from common import read_instance,write_json,file_hash
folder=Path('results/research_records/2026-11-20/entropy_neighborhood')
report=folder/'local.json'
d=json.loads(report.read_bytes()); src=Path(d['source']); mf=json.loads((src/'manifest.json').read_bytes())
instances={Path(a['path']).stem:read_instance(Path(a['path'])) for a in mf['instances']}
def makespan(chrom,ins):
    # Alternate decoder operates on free machine intervals and splits each occupied gap.
    upper_bound=sum(duration for job in ins['operations'] for _,duration in job)
    gaps=[[(0,upper_bound)] for _ in range(ins['machines'])]
    steps=[0]*ins['jobs'];ready=[0]*ins['jobs']
    for job in chrom:
        machine,duration=ins['operations'][job][steps[job]]
        for i,(l,h) in enumerate(gaps[machine]):
            t=max(ready[job],l)
            if t+duration<=h:break
        else:raise ValueError('no interval')
        end=t+duration
        gaps[machine][i:i+1]=([ (l,t) ] if l<t else [])+([ (end,h) ] if end<h else [])
        ready[job]=end;steps[job]+=1
    return max(ready)
start=perf_counter(); local=improve=counts=0
for r in d['runs']:
    original=json.loads((src/(r['run_id']+'.json')).read_bytes())['chromosome']
    ins=instances[r['instance']]
    assert makespan(original,ins)==r['makespan']
    if r['local_optimum']:
        n=len(original); swaps=(n*(n-1)-sum(k*(k-1) for k in Counter(original).values()))//2
        lengths=[sum(1 for _ in g) for _,g in groupby(original)]
        inserts=n*(n-1)-sum(k*(k-1) for k in lengths)
        assert (r['swap_evaluations'],r['insert_evaluations'])==(swaps,inserts)
        assert r['witness'] is None
        local+=1;counts+=swaps+inserts
    else:
        w=r['witness'];a,b=w['from'],w['to'];c=list(original)
        if w['move']=='insert': c.insert(b,c.pop(a))
        elif w['move']=='swap': c[a],c[b]=c[b],c[a]
        else:raise ValueError('unknown move')
        assert c!=original and makespan(c,ins)==w['makespan']<r['makespan']
        improve+=1
out={'at':datetime.now(timezone.utc).isoformat(),'local_report_sha256':file_hash(report),'oracle_sha256':file_hash(Path(__file__)),'validated_original_scores':len(d['runs']),'verified_strict_witnesses':improve,'verified_exhaustive_count_certificates':local,'n_duplicate_inclusive_moves_for_exhaustively_verified_runs':counts,'wall_seconds':perf_counter()-start}
write_json(folder/'certificate_audit.json',out)
print(out)
