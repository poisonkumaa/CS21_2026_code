"""12/22 順位帯実験。既存ログを参照し、追加分だけを排他的に保存。"""
from pathlib import Path
import sys
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts/dec17'))
import run
from run import read, write, file_hash, verify, read_instance, DEFAULT, DIR, SCHEMA

DATA = DIR.parent/'2026-12-22'/'bands'
CFG = ROOT/'configs/2026-12-22_bands'
NEW = ROOT/'build/bands22.exe'
OLD = run.EXE
AUDIT = read(DIR/'audit/audit.json')
SIZES = [160,320]

def name(n, e, strategy):
    return f'N{n}-E{e}-{strategy}'

def config(n, e, how='R', width=1, **extra):
    return dict(DEFAULT, N=n, e=e, selection=how, b=width, every_children=360, **extra)

def standard():
    grid = {}
    for n in SIZES:
        for e in [1,2,3,4,6,8,12,16]:
            grid[name(n,e,'top')] = config(n,e)
            if e == 1: continue
            for width in [2,4,8]+({4:[16,32],8:[16]}.get(e,[])):
                for how in ['H','R']:
                    grid[name(n,e,how+str(width))] = config(n,e,how,width)
    return grid

def signature(c):
    return json.dumps(c,sort_keys=True)

def old_runs(configs):
    found = {}
    titles = {signature(c):k for k,c in configs.items()}
    for batch in ['first','extend','elite_grid']:
        m = read(DIR/batch/'manifest.json')
        verify(m['executable']==file_hash(OLD),'12月17日のソルバーと一致しません')
        for t in m['tasks']:
            k = titles.get(signature(m['configs'][t['name']]))
            if k:
                found[k,t['problem'],t['seed']] = str((DIR/batch/(t['id']+'.json')).relative_to(ROOT))
    return found

def execute_batch(label, configs):
    confirm = label in ('confirm','matched')
    run.EXE = OLD if label=='standard' else NEW
    names = AUDIT['develop' if confirm else 'pilot']
    seeds = list(range(2026122250,2026122255) if confirm else range(2026121700,2026121703))
    catalog = {}
    for p in names:
        info = AUDIT['instances'][p]
        verify(file_hash(ROOT/info['path'])==info['sha256'] and info['lower_bound']==info['upper_bound'],'入力または最適値が不一致です')
        catalog[p] = read_instance(ROOT/info['path'])
    verify(len(set(map(signature,configs.values())))==len(configs),'重複条件があります')
    old = old_runs(configs) if label=='standard' else {}
    tasks = []
    for k in configs:
        for p in names:
            for s in seeds:
                task = dict(name=k,problem=p,seed=s)
                if (k,p,s) in old: task['source'] = old[k,p,s]
                tasks.append(task)
    random.Random(20261222).shuffle(tasks)
    for i,t in enumerate(tasks,1): t['id']=f'run_{i:05}'
    pending = [t for t in tasks if 'source' not in t]
    folder = DATA/label
    folder.mkdir(parents=True,exist_ok=True)
    sources = ['scripts/dec17/solver.cpp','scripts/dec17/structure.hpp','scripts/dec17/run.py',
               'scripts/dec22/bands.py','configs/2026-12-22_bands/protocol.md','src/evaluation.cpp','src/search_operators.hpp']
    if label!='standard': sources += ['scripts/dec22/selection.hpp','scripts/dec22/variants.py']
    if label=='matched': sources += ['scripts/dec22/matched.py','scripts/dec22/compare.py']
    write(folder/'manifest.json',dict(configs=configs,tasks=tasks,problems=names,seeds=seeds,workers=12,
          start=datetime.now(timezone(timedelta(hours=9))).isoformat(),schema=SCHEMA,executable=file_hash(run.EXE),
          hashes={f:file_hash(ROOT/f) for f in sources}))
    start = time.perf_counter()
    print(label,len(configs),'条件',len(pending),'新規',len(tasks)-len(pending),'再利用',flush=True)
    errors = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(run.execute,t,catalog,configs,folder):t for t in pending}
        for j,f in enumerate(as_completed(futures),1):
            try: f.result()
            except Exception as ex:
                errors.append([futures[f]['id'],str(ex)])
                if len(errors)<=3: print(errors[-1],flush=True)
            if j%100==0 or j==len(pending):
                print(label,j,len(pending),'失敗',len(errors),'経過秒',round(time.perf_counter()-start,1),flush=True)
    write(folder/'summary.json',dict(new=len(pending),reuse=len(tasks)-len(pending),wall=time.perf_counter()-start,errors=errors))
    verify(not errors,'試行に失敗しました')

if __name__=='__main__':
    execute_batch('standard',standard())
