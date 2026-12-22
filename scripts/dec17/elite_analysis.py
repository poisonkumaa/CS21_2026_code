"""保存数・選抜法の対応比較。探索で決めた保存数を新seedの確認に使う。"""
from collections import defaultdict
from itertools import product
from statistics import mean
import sys
from run import DIR, CFG, DEFAULT, ROOT, validate, read, read_instance, verify, write, file_hash
from analyze import aggregate, metrics, comparisons, table
from elite_plan import design, key

def collect(screen):
    audit=read(DIR/'audit/audit.json')
    problems=audit['pilot' if screen else 'develop']
    start=2026121700 if screen else 2026122200
    expected=set(product(problems,range(start,start+5)))
    stage='elite_grid' if screen else 'elite_verify'
    configs=read(CFG/(stage+'.json'))
    labels={(stage,k):k for k in configs}
    if screen:
        labels.update({tuple(v):k for k,v in read(CFG/'elite_sources.json').items()})
    grid=design()
    verify(set(labels.values())==(set(grid) if screen else set(configs)),'計画に過不足があります')
    groups=defaultdict(list)
    instances={p:read_instance(ROOT/audit['instances'][p]['path']) for p in problems}
    binary=read(DIR/'elite_grid/manifest.json')['executable']
    for batch in sorted({x[0] for x in labels}):
        folder=DIR/batch
        m=read(folder/'manifest.json')
        summary=read(folder/'summary.json')
        verify(not summary['errors'] and len(m['tasks'])==summary['runs'] and m['executable']==binary,'実行記録が不正です')
        for spec in m['tasks']:
            name=labels.get((batch,spec['name']))
            if not name: continue
            cfg=m['configs'][spec['name']]
            verify(cfg=={**DEFAULT,**grid[name]},'設定が一致しません')
            r=read(folder/(spec['id']+'.json'))
            verify(r['ok'] and all(r[k]==v for k,v in spec.items()),'試行IDが不一致です')
            p=r['problem']
            info=m['inputs'][p]
            verify(info==audit['instances'][p] and info['lower_bound']==info['upper_bound'],'問題または基準値が不一致です')
            validate(r,cfg,instances[p])
            row=metrics(r,cfg,info)
            row.update(batch=batch,name=name,N=cfg['N'],e=cfg['e'],b=cfg['b'],ratio=100*cfg['e']/cfg['N'],
                       cutoff=1+(cfg['e']-1)*cfg['b'])
            for t in [10000,25000,50000,75000,100001]:
                score=next(x[1] for x in reversed(r['updates']) if x[0]<=t)
                row['gap_'+str(t)]=100*(score-row['optimum'])/row['optimum']
            verify(row['gap_100001']==row['gap'],'最終Gapと更新履歴が一致しません')
            groups[name].append(row)
    for name in labels.values():
        g=groups[name]
        verify(len(g)==len(expected) and {(x['problem'],x['seed']) for x in g}==expected,'対応試行に欠落か重複があります')
    return groups,problems,audit['pilot']

def analyze(screen):
    groups,probs,pilot=collect(screen)
    sets={p:[p] for p in probs}
    sets['ALL']=probs
    if not screen:
        sets.update(OLD=pilot,OTHER=[p for p in probs if p not in pilot])
    rows=[]
    for k,g in sorted(groups.items()):
        for p,ps in sets.items():
            rows.append(aggregate(k,p,[r for r in g if r['problem'] in ps]))
    stats={r['name']:r for r in rows if r['problem']=='ALL'}
    chosen={}
    tests=set()
    for n in (160,320):
        if screen:
            e=min((e for e in [8,16,32,64] if key(n,e,'H') in stats),
                  key=lambda e:(stats[key(n,e,'H')]['gap'],e))
        else:
            e=read(DIR/'analysis_elite_grid/analysis.json')['chosen'][str(n)]
        chosen[str(n)]=e
        print('集団',n,'確認の保存数',e,flush=True)
        for a,x in stats.items():
            if x['N']!=n: continue
            for b in [key(n,4,'H'),key(n,x['e'],'R',x['b']),key(n,x['e'],'Top'),key(n,x['e'],'H')]:
                if b in stats and a!=b and (b,a) not in tests: tests.add((a,b))
        if screen:
            for k in ('H','R'):
                for num,b in [(16,4),(31,2)]: tests.add((key(n,num,k,b),key(n,4,k,20)))
    pairs=[]
    diffs=[]
    for a,b in sorted(tests):
        d,v=comparisons(groups[a],groups[b])
        pairs.extend(v)
        diffs.extend(d)
        if not screen:
            for subset in ['OLD','OTHER']:
                z,_=comparisons(*[[r for r in groups[x] if r['problem'] in sets[subset]] for x in (a,b)])
                diffs.append(dict(z[-1],problem=subset))
    out=DIR/('analysis_elite_grid' if screen else 'analysis_elite_verify')
    out.mkdir(exist_ok=False)
    table(out/'trials.csv',[r for k in sorted(groups) for r in groups[k]])
    table(out/'summary.csv',rows)
    table(out/'comparisons.csv',diffs)
    table(out/'pairs.csv',pairs)
    write(out/'analysis.json',dict(chosen=chosen,rows=rows,diffs=diffs,sets=sets))
    if screen:
        grid=design()
        wanted=[key(int(n),num,k) for n,e in chosen.items() for num,k in [(4,'H'),(e,'H'),(e,'R'),(e,'Top')]]
        candidate={k:grid[k] for k in wanted}
        path=CFG/'elite_verify.json'
        if path.exists(): verify(read(path)==candidate,'確認条件が計画と一致しません')
        else: write(path,candidate)

if __name__=='__main__':
    verify(sys.argv[1:] in (['grid'],['verify']),'grid または verify を指定してください')
    analyze(sys.argv[1]=='grid')
