"""12月17日の実験ランナー。各バッチを排他的に保存する。"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime,timezone,timedelta
from pathlib import Path
import json,random,subprocess,sys,time,os
from audit import ROOT,read,verify,read_instance,file_hash,environment_metadata,chromosome_errors

DIR=ROOT/'results/research_records/2026-12-17'
CFG=ROOT/'configs/2026-12-17_study'
EXE=ROOT/'build/dec17_regression/study.exe'
DEFAULT=dict(method='hybrid',selection='H',N=40,e=4,b=4,tournament=3,cross=.9,mutation=.2,
             budget=100001,seconds=0,I=10,L=200,Q=0,target=0,every_children=0,cp=0.,
             weight=0.,temperature=10.,end=.01,legacy=True,mode='A',cp_mutation=False)
BASE={'GA-H':dict(method='ga'),'GA-R':dict(method='ga',selection='R'),'H':{},'R':dict(selection='R'),'SA':dict(method='sa')}
OLD=dict(entropy4='H',random4='R',ga_entropy4='GA-H',ga_random4='GA-R',sa='SA')
ENV='g++ -std=c++17 -O3 -march=native -ffp-contract=off -static -Wall -Wextra -Isrc -Ivendor -Iscripts/friday_critical_entropy scripts/dec17/solver.cpp src/evaluation.cpp -o build/dec17_regression/study.exe'
SCHEMA={
    'history':'evaluation seconds completed H elite_H mean elite_mean distance distinct best',
    'events':'id generation from_eval to_eval cumulative T_in T_out current_in current_out best_in best_out worse accepted_worse improving equal gains global_in global_out',
    'lives':'id birth death_or_minus1 calls steps last_gain',
    'updates':'evaluation best seconds source','schedule':'job step machine start end'}
def write(path,obj):
    with path.open('x',encoding='utf8') as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False)

def methods(stage):
    if stage in ('check','first'):
        methods=dict(BASE)
        if stage=='check':
            methods.update(cumulative=dict(every_children=360),copy=dict(cross=0.,mutation=0.,mode='D',Q=2000),
                           split=dict(mode='D',Q=2000,target=4),mixed=dict(selection='CP',weight=.5,cp=.5),
                           short=dict(budget=449),partial=dict(budget=401,mode='D',Q=2000))
            return methods
        for n in [20,80,160]:
            for s in ['H','R']:
                methods[f'GA-{s}{n}']=dict(method='ga',selection=s,N=n)
                methods[f'{s}{n}']=dict(selection=s,N=n,every_children=360)
        for length in [100,500,1000,2000]:
            methods[f'L{length}']=dict(I=length//20,L=length)
        for length in [360,840,3240]:
            methods[f'P{length}']=dict(L=length)
        for mode in 'ABCD':
            methods[mode]=dict(mode=mode,Q=2000)
        for t in [1,2,4]:
            methods[f'D-T{t}']=dict(mode='D',Q=2000,target=t)
        return methods
    if stage=='ga':
        methods={}
        for param,values in dict(e=[2,8],b=[1,2,8],tournament=[2,5],cross=[0,.5,1],mutation=[.05,.1,.4,.8]).items():
            for value in values:
                for sel in ['H','R']:
                    if param=='b' and value==1 and sel=='R': continue
                    methods[f'{sel}-{param}{value}']={param:value,'selection':sel,'every_children':360}
        for temp in [2,5,20,50]:
            methods[f'Temp{temp}']=dict(temperature=temp)
        methods['Cold']=dict(legacy=False)
        return methods
    if stage=='structure':
        methods={'SCP':dict(selection='CP',weight=1.),'Mix':dict(selection='CP',weight=.5),
                 'R-D':dict(selection='R',mode='D',Q=2000),'R-A':dict(selection='R',mode='A',Q=2000),
                 'MutCP':dict(cp_mutation=True),'R-T4':dict(selection='R',mode='D',Q=2000,target=4)}
        for name,cfg in [('SA',BASE['SA']),('H',{}),('D',dict(Q=2000,mode='D')),('A',dict(Q=2000,mode='A'))]:
            for p in [.5,1.]:
                methods[f'{name}-cp{int(100*p)}']=dict(cfg,cp=p)
        return methods
    return read(CFG/(stage+'.json'))

def validate(r,c,instance):
    verify(r['initial']+r['children']+r['sa']==r['evaluations'] and (c['seconds'] or r['evaluations']==c['budget']),'予算回数が不一致です')
    verify(r['score']==max(x[-1] for x in r['schedule'])==r['updates'][-1][1],'最終最良値が不一致です')
    verify(not chromosome_errors(dict(chromosome=r['chromosome'],schedule=[dict(zip(SCHEMA['schedule'].split(),x)) for x in r['schedule']]),instance),'独立復号の結果に差があります')
    verify(r['calls']==len(r['events']) and sum(x[3]-x[2] for x in r['events'])==r['sa'],'SA予算が不一致です')
    prev={}
    for ev in r['events']:
        i,g,a,z,steps,temp,after,cur,last,score,new=ev[:11]
        old=prev.get(i)
        verify(steps==(old[4] if old else 0)+z-a and new<=score,'累積評価数または最良解が不正です')
        verify(cur==(old[8] if old and c['mode'] in 'CD' else score) and temp==(old[6] if old and c['mode'] in 'BD' else c['temperature']),'温度または現在解の継続が不正です')
        if old:
            verify(old[10]==score and old[1]<g,'系列の最良値が不正です')
        prev[i]=ev
    if c['method']!='sa':
        verify(len(r['lives'])==len(prev)==len(set(x[0] for x in r['lives'])),'系列IDの生存記録に不一致があります')
        for i,birth,death,count,length,gain in r['lives']:
            verify(length==prev[i][4] and birth<=prev[i][1] and (death<0 or prev[i][1]<death),'生存区間が不正です')
    verify(r['calls']-len(prev)==r['revisits'],'再訪数が不正です')

def execute(spec,catalog,configs,folder):
    config=configs[spec['name']]
    instance=catalog[spec['problem']]
    request=dict(seed=spec['seed'],config=config,ops=instance['operations'],test=spec.get('test',False))
    path=folder/(spec['id']+'.json')
    start=time.perf_counter()
    try:
        p=subprocess.run([str(EXE)],input=json.dumps(request).encode(),capture_output=True,timeout=240)
        verify(p.returncode==0,p.stderr.decode('utf8',errors='replace')[:500] or f'異常終了 {p.returncode}')
        r=json.loads(p.stdout)
        validate(r,config,instance)
        if 'past' in spec:
            past=read(ROOT/spec['past'])
            verify([v[:2] for v in r['updates']]==[[x['evaluations'],x['makespan']] for x in past['best_improvements']]
                   and r['chromosome']==past['chromosome'],'旧ログの最良更新または染色体と不一致')
        write(path,dict(**spec,**r,ok=True,process_seconds=time.perf_counter()-start))
        return r['score']
    except Exception as exc:
        write(path,dict(**spec,ok=False,error=str(exc),process_seconds=time.perf_counter()-start))
        raise

def run(stage,tag):
    audit=read(DIR/'audit/audit.json')
    names=audit['pilot']
    seeds=range(2026121700,2026121705)
    workers=12
    overrides={}
    if stage=='check':
        names=['ft06','la23']
        seeds=[97]
    elif stage=='confirm':
        names=audit['develop']
        seeds=range(2026121800,2026121815)
    elif stage=='long':
        overrides=dict(budget=1000001)
        seeds=range(2026121900,2026121902)
    elif stage=='time':
        seeds=range(2026122000,2026122002)
        overrides=dict(seconds=3)
        workers=1
    elif stage=='holdout':
        names=audit['holdout']
        seeds=range(2026122100,2026122105)
    elif stage=='elite_verify':
        names=audit['develop']
        seeds=range(2026122200,2026122205)
    catalog={}
    for n in names:
        info=audit['instances'][n]
        verify(file_hash(ROOT/info['path'])==info['sha256'],'入力ファイルが変化しています')
        catalog[n]=read_instance(ROOT/info['path'])
    configs={k:{**DEFAULT,**v,**overrides} for k,v in methods(stage).items()}
    verify(len({json.dumps(c,sort_keys=True) for c in configs.values()})==len(configs),'重複条件があります')
    tasks=[]
    for n in names:
        for seed in seeds:
            for key in configs:
                s=dict(name=key,problem=n,seed=seed)
                if stage=='check' and key in (*BASE,'cumulative') and n=='la23':
                    s['seed']=2026113000
                    alias='H' if key=='cumulative' else key
                    s['past']=next(r['path'] for r in audit['rows'] if r['problem']==n and r['seed']==s['seed'] and OLD[r['method']]==alias)
                elif stage=='check':
                    if key=='split' and n=='la23': s['test']=True
                tasks.append(s)
    if stage=='check':
        for key in [*BASE,'cumulative']:
            small=key+'-small'
            configs[small]=dict(configs[key],budget=2401)
            for s in tasks:
                if s['problem']=='ft06' and s['name']==key: s['name']=small
    random.Random(20261217).shuffle(tasks)
    for j,s in enumerate(tasks): s['id']=f'run_{j+1:05}'
    folder=DIR/tag
    folder.mkdir(exist_ok=False)
    files=['scripts/dec17/solver.cpp','scripts/dec17/structure.hpp','scripts/dec17/run.py',
           'src/evaluation.cpp','src/search_operators.hpp','scripts/friday_critical_entropy/critical_entropy.hpp',
           'configs/2026-12-17_study/protocol.md']
    if stage in ('elite_grid','elite_verify'):
        files.extend(['scripts/dec17/elite_plan.py', 'configs/2026-12-17_study/elite_protocol.md',
                      f'configs/2026-12-17_study/{stage}.json'])
    manifest=dict(stage=stage,workers=workers,configs=configs,tasks=tasks,timeout=240,executable=file_hash(EXE),
                  build=ENV,compiler=subprocess.check_output(['g++','--version']).decode(errors='replace').splitlines()[0],
                  schema=SCHEMA,inputs={k:audit['instances'][k] for k in names},environment=environment_metadata(),
                  start=datetime.now(timezone(timedelta(hours=9))).isoformat(),hashes={k:file_hash(ROOT/k) for k in files})
    write(folder/'manifest.json',manifest)
    start=time.perf_counter()
    errors=[]
    def show(j):
        print(tag,j,'/',len(tasks),'失敗',len(errors),'経過秒',round(time.perf_counter()-start,1),flush=True)
    with ThreadPoolExecutor(workers) as pool:
        futures={pool.submit(execute,s,catalog,configs,folder):s for s in tasks}
        for j,future in enumerate(as_completed(futures),1):
            try: future.result()
            except Exception as ex:
                errors.append((futures[future]['id'],str(ex)))
                if len(errors)<4: print(errors[-1],flush=True)
            if j%50==0 or j==len(tasks): show(j)
    write(folder/'summary.json',dict(runs=len(tasks),errors=errors,wall=time.perf_counter()-start))
    verify(not errors,'失敗試行があります。集計を停止します')

if __name__=='__main__':
    for arg in sys.argv[1:]:
        run(arg.split(':')[0],arg.split(':')[-1])
