"""探索後の改良、独立選定、候補凍結、最終評価。各段階は全8問完了が必要。"""
from queue22 import *
from design import GROUPS, TIMING, SHAPES, draw, P, RULES
from collections import defaultdict, Counter

def ranking(db,stage,b,count):
    by=defaultdict(dict)
    sql="""select id,p,avg(score),count(*) from jobs where stage=? and budget=? and state='done'
           group by id,p"""
    for i,p,score,num in db.execute(sql,(stage,b)):
        if num==count: by[i][p]=100*(score/INFO[p]['lower_bound']-1)
    return sorted((i for i,v in by.items() if len(v)==8),key=lambda i:(statistics.mean(by[i].values()),max(by[i].values()),i))

def pure(c):
    return c.get('rule')=='H' and not c.get('diverse')
def no_h(c):
    return not c.get('solo') and c['rule'] in ('R','J','first','last','distinct','top','skip') and not c.get('diverse')
def key_order(ids,ordered):
    accept=set(ids)
    return [i for i in ordered if i in accept]
def extend(c,**kw):
    return canonical({**c,**kw})

def contrasts(c):
    if c.get('solo'):
        return {'通常近傍':extend(c,cp=0.)} if c['cp']!=0 else {}
    out={}
    rule=c['rule']
    if rule not in ('top','skip','R'):
        out['同帯ランダム']=extend(c,rule='R')
    if rule in ('J','rank','half','weighted'):
        out['全対H']=extend(c,rule='H')
        out['構造のみ']=extend(c,rule='J')
    if c.get('mode','A')!='A':out['リセット']=extend(c,mode='A')
    if c.get('reheat'):out['再加熱なし']=extend(c,reheat=0)
    if c.get('cp',0)!=0 or c.get('tailcp',0)!=0:
        out['通常近傍']=extend(c,cp=0.,**({'tailcp':0.} if 'fraction' in c else {}))
    if c.get('diverse'):out['後半品質順']=extend(c,diverse=False)
    if 'fraction' in c:
        out['切替なし']=canonical({k:v for k,v in c.items() if k not in ['fraction','chains','cycles','diverse'] and not k.startswith('tail')})
    return {k:v for k,v in out.items() if v!=c}

GA_KEYS=('N','e','widths','rule','k','second','cross','mut','op')
BLOCKS=[('N','e','widths'),('rule',),('k',),('cross',),('mut','op'),('second',),('cp',),('L',),('K',),
        ('T',),('end',),('mode','reheat'),('rate','Q'),('target',),('fraction',),('chains','diverse'),
        ('tailT',),('tailEnd',),('tailcp',),('cycles',)]
def replace(c,donor,keys):
    x=dict(c)
    for k in keys:
        x.pop(k,None)
        if k in donor: x[k]=donor[k]
    return x

def refine(db,plan,rnd):
    cfg=plan['cfg']
    rng=random.Random(122213+int(rnd))
    items=[]
    for b,quota in [(S,1024),(L,256)]:
        groups=plan['groups'][str(b)]
        ranked=ranking(db,'screen',b,3)
        winners={g:key_order(groups[g],ranked)[:5] for g in GROUPS}
        verify(all(len(v)==5 for v in winners.values()),'上位候補が不足しています')
        for g in GROUPS:
            for j in range(quota//4):
                for attempt in range(5000):
                    a=rng.choice(winners[g])
                    c=cfg[a]
                    second=''
                    if j<quota//8:
                        kind='mutate'
                        donor=draw(rng,g)
                        options=[block for block in BLOCKS if any(c.get(k)!=donor.get(k) for k in block)]
                        if len(options)<2: continue
                        keys=sum(rng.sample(options,rng.randint(2,min(len(options),5))),())
                        x=replace(c,donor,keys)
                    elif j<quota*3//16:
                        kind='combine'
                        second=rng.choice([i for v in winners.values() for i in v if i!=a])
                        x=replace(c,cfg[second],GA_KEYS)
                    else:
                        kind='new'
                        a=''
                        x=draw(rng,g)
                    try: x=canonical(x)
                    except ValueError:continue
                    i=uid(x)
                    if i in cfg: continue
                    break
                else: raise RuntimeError('重複なく改良案を作れません')
                cfg[i]=x
                groups[g].append(i)
                items.append(dict(budget=b,id=i,group=g,kind=kind,first=a,second=second,config=x))
    return items

def execute_round(db,plan,rnd):
    path=OUT/f'round{rnd}.json'
    items=read(path) if path.exists() else refine(db,plan,rnd)
    dump(path,items)
    for x in items:
        plan['cfg'][x['id']]=x['config']
        g=plan['groups'][str(x['budget'])][x['group']]
        if x['id'] not in g:g.append(x['id'])
    post(db,'screen',[(b,[x['id'] for x in items if x['budget']==b],plan['cfg'],3,0) for b in (S,L)])
    execute(db,'screen')

def selection(db,plan):
    cfg=plan['cfg']
    out={}
    for b in (S,L):
        ranked=ranking(db,'screen',b,3)
        groups=plan['groups'][str(b)]
        ids=set(ranked[:64])|set(plan['refs'].values())
        for group in ['G0','G1','G1rel','G2','G3','G4','G5','G6','G7',*GROUPS,'solo']:
            order=key_order(groups.get(group,[]),ranked)
            ids.update(order[:8])
            seen=set()
            for i in order:
                mechanism=cfg[i].get('rule','solo')
                if mechanism not in seen:
                    ids.add(i)
                    seen.add(mechanism)
        for test in (no_h,pure):ids.update([i for i in ranked if test(cfg[i])][:16])
        adaptive={}
        for i in groups['G7']:
            c=cfg[i]
            if c['rule'] not in TIMING[4:]:continue
            rates=[json.loads(zlib.decompress(r[0]))['Huse'] for r in db.execute(
                "select log from jobs where stage='screen' and budget=? and id=? order by p,seed",(b,i))]
            verify(len(rates)==24,'Hの使用率が揃っていません')
            rate=statistics.mean(rates)
            other=extend(c,rule='fixed',prob=rate) if 0<rate<1 else extend(c,rule='H' if rate else 'R')
            j=uid(other)
            adaptive[i]=j; cfg[j]=other;ids.update([i,j])
        for i in list(ids):
            for x in contrasts(cfg[i]).values():
                cfg[uid(x)]=x;ids.add(uid(x))
        out[str(b)]=dict(ids=sorted(ids),adaptive=adaptive,ranking=ranked)
    return out

def freeze(db,plan,selected):
    cfg=plan['cfg']
    ids=set(plan['refs'].values())|set(plan['groups'][str(S)]['G0'])
    choices={}
    removed={}
    for b in (S,L):
        order=ranking(db,'select',b,10)
        verify(set(order)==set(selected[str(b)]['ids']),'選定試行の欠落')
        groups=plan['groups'][str(b)]
        winners=dict(overall=order[0],pure=next(i for i in order if pure(cfg[i])),
                     noH=next(i for i in order if no_h(cfg[i])),solo=next(i for i in order if cfg[i].get('solo')))
        for g in GROUPS: winners[g]=key_order(groups[g],order)[0]
        paired=selected[str(b)]['adaptive']
        winners['adaptive']=key_order(paired,order)[0]
        winners['adaptive_control']=paired[winners['adaptive']]
        winners['pure_control']=uid(extend(cfg[winners['pure']],rule='R'))
        ids.update(winners.values())
        for w in ['overall','pure']:
            i=winners[w]
            removed[i]={}
            for label,c in contrasts(cfg[i]).items():
                cfg[uid(c)]=c
                removed[i][label]=uid(c)
                ids.add(uid(c))
        choices[str(b)]={'winners':winners,'order':order}
    return dict(choices=choices,ablation=removed,refs=plan['refs'],configs={i:cfg[i] for i in sorted(ids)},
                binary=BINARY,seed=SEEDS,main=['overall-FULL','overall-solo','pure-pure_control'],
                intervals=[.95,1-.05/6],repeats=[20000,100000],g0=plan['groups'][str(S)]['G0'],
                analysis=file_hash(HERE/'report.py'),protocol=file_hash(OUT/'protocol.md'))

def finish(db):
    plan=read(OUT/'plan.json')
    for r in (1,2): execute_round(db,plan,r)
    selected=selection(db,plan)
    dump(OUT/'selection.json',selected)
    post(db,'select',[(b,selected[str(b)]['ids'],plan['cfg'],10,0) for b in (S,L)])
    execute(db,'select')
    fixed=freeze(db,plan,selected)
    dump(OUT/'frozen.json',fixed)
    candidates=fixed['configs']
    post(db,'final',[(b,list(candidates),candidates,30,0) for b in (S,L)])
    execute(db,'final')
    from report import report,diagnostics
    report(db,plan,fixed)
    diagnostics(db,fixed)
    # 時間測定は評価実験・詳細再生が終了してから直列のみで行う。
    with db:
        for p in PROBLEMS:invoke(plan['cfg'][plan['refs']['FULL']],p,2030499999,S,1)
        jobs=[('time',S if t==3 else L,i,p,SEEDS['time']+s,t) for t,i,p,s in P([3,30],sorted(candidates),PROBLEMS,range(10))]
        random.Random(20304).shuffle(jobs)
        db.executemany("INSERT OR IGNORE INTO jobs(stage,budget,id,p,seed,seconds) VALUES (?,?,?,?,?,?)",jobs)
    execute(db,'time',1)
    report(db,plan,fixed,timed=True)
