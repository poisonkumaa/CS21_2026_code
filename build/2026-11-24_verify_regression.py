from pathlib import Path
import subprocess,sys,json,hashlib
ROOT=Path.cwd()
d=Path('build/2026-11-24_entropy_baseline')
out=Path('build/2026-11-24_entropy_elite_sa/regression');out.mkdir(exist_ok=False)
def scrub(x):
    if isinstance(x,dict):return {k:scrub(v) for k,v in x.items() if not (k.endswith('_seconds') or k.startswith('elapsed_seconds'))}
    if isinstance(x,list):return list(map(scrub,x))
    return x
report=[]
for r in json.loads((d/'index.json').read_bytes()):
    cfg=Path(r['config'])
    dest=out/(cfg.stem+'.json')
    subprocess.run([str(Path(sys.argv[1]).resolve()),'--instance',r['input'],'--config',str(cfg),'--seed',str(r['seed']),'--output',str(dest)],check=True)
    before=json.loads(Path(r['record']).read_bytes());after=json.loads(dest.read_bytes())
    fields=['status','result','chromosome','schedule','best_improvements','history','sa_events','budget','config']
    if 'elite_selection_counts' in before:fields.append('elite_selection_counts')
    for k in fields:
        if scrub(before[k])!=scrub(after[k]):raise ValueError((cfg.stem,k))
    report.append(dict(config=cfg.stem,score=r['best'],strict_updates=len(after['best_improvements']),history=len(after['history']),sa_calls=len(after['sa_events']),checked_fields=fields))
summary=dict(legacy_binary_sha256=r['binary_sha256'],new_binary_sha256=hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest(),instance=r['input'],seed=r['seed'],matched=report)
with Path('docs/research_records/2026-11-24/legacy_regression.json').open('x',encoding='utf8') as f:json.dump(summary,f,indent=2)
print('7 matched')
