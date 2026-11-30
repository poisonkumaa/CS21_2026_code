from pathlib import Path
from collections import defaultdict
import hashlib,json, math, sys, subprocess
root=Path.cwd(); dest=Path(__file__).resolve().parent
exe=Path(sys.argv[1]) if len(sys.argv)>1 else root/'build/2026-11-24_entropy_elite_sa/jssp.exe'
instance=root/'benchmarks-main/jobshop/instances/text/FisherThompson1963/ft06.txt'
digest=lambda b:hashlib.sha256(b).hexdigest()
rows=[]
for method,policy in [('elite_pool_sa','band_entropy'),('elite_pool_sa','band_random'),('elite_multistart_sa','band_entropy')]:
 name=method+'_'+policy
 conf=dict(method=method,archive_selection=policy,pool_debug_snapshots=True, log_best_improvements=True,initial_candidates=4,archive_size=4,active_chains=2,sa_chunk_evaluations=10,chain_lifetime_evaluations=40,max_evaluations=500,time_limit_seconds=0,crossover_rate=1,mutation_rate=.2)
 path=dest/(name+'-config.json'); path.write_text(json.dumps(conf),encoding='utf8')
 run=subprocess.run([str(exe),'--instance',str(instance),'--config',str(path),'--seed','3'],capture_output=True,check=True)
 raw=json.loads(run.stdout); p=raw['elite_pool']
 logs=defaultdict(list)
 for row in p['chunks']:
    if row['chain_id']<4: logs[row['chain_id']].append(row)
 q={}
 if method=='elite_multistart_sa':
    q={e['chain_id']: p['reference_allocations'][i] for i,e in enumerate(p['initial_state']['chains'])}
 requests=[dict(seed=3,id=i,q=q.get(i,0),end=logs[i][-1]['n_after'],chromosome=p['debug_initial_chromosomes'][i]) for i in sorted(logs)]
 proc=subprocess.run([str(dest/'oracle.exe'),str(instance)],input=json.dumps(requests).encode(),capture_output=True,check=True)
 oracle=json.loads(proc.stdout)
 worsening=0; across=0; ended_hotter_than_best=0; checked=0
 for i,steps in enumerate(oracle):
    for j,chunk in enumerate(logs[i]):
        lo,hi=chunk['n_before'],chunk['n_after']; part=steps[lo:hi]; last=part[-1]
        state=chunk['state_after']
        assert last['cur']==state['current_chromosome'] and last['best']==state['best_chromosome']
        assert last['rng']==state['rng_fingerprint']
        assert math.isclose(part[0]['t'],chunk['temperature_first'],rel_tol=1e-12) and math.isclose(last['t'],chunk['temperature_last'],rel_tol=1e-12)
        for ck,mk in [('accepted','accepted'),('worsening_accepted','worsening'),('best_improvements','strict')]:
            assert sum(row[mk] for row in part)==chunk[ck]
        if j:
            assert lo==logs[i][j-1]['n_after']
            across+=1
            if logs[i][j-1]['current_after']>logs[i][j-1]['best_after']:
                ended_hotter_than_best+=1
        checked+=1; worsening+=chunk['worsening_accepted']
 assert across>0 and worsening>0 and ended_hotter_than_best>0
 rows.append(dict(variant=name,initial_fingerprint=p['initial_state']['fingerprint'],moves=sum(c['n_after']-c['n_before'] for chunks in logs.values() for c in chunks),checked_chunks=checked,continued_boundaries=across,worsening_moves=worsening,continuations_with_worse_current=ended_hotter_than_best))
assert len(set(r['initial_fingerprint'] for r in rows))==1
report={'solver_sha256':digest(exe.read_bytes()),'instance_sha256':digest(instance.read_bytes()),'oracle_sha256':digest((dest/'oracle.cpp').read_bytes()),'seed':3,'checks':rows}
out=dest/'audit.json'
with out.open('x',encoding='utf8') as fh:json.dump(report,fh,indent=2)
print(json.dumps(report))
