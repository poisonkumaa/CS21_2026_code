"""入力照合、1試行の独立検査、圧縮保存。"""
from baseline import *
from design import S,L,canonical,uid,tail
import zlib,math,sqlite3,random,platform,shutil
EXE=ROOT/'build/large22.exe'
BINARY=file_hash(EXE)
WORKERS=10
BUILD='g++ -std=c++17 -O3 -march=native -ffp-contract=off -static -Wall -Wextra -Isrc -Ivendor -Iscripts/friday_critical_entropy scripts/large22/engine.cpp src/evaluation.cpp -o build/large22.exe'
SEEDS={'screen':2030100000,'select':2030200000,'final':2030300000,'time':2030400000}
def invoke(c,p,s,b=S,seconds=0,detail=False,legacy=False):
    args=dict(config=c,seed=s,budget=b,seconds=seconds,detail=detail,ops=OPS[p]['operations'],legacy=legacy)
    proc=subprocess.run([str(EXE)],input=json.dumps(args).encode(),capture_output=True,timeout=max(600,seconds*4),
                        creationflags=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0))
    verify(proc.returncode==0,proc.stderr.decode('utf8',errors='replace')[:600] or f'実行失敗 {proc.returncode}')
    x=json.loads(proc.stdout)
    if legacy:
        run.validate(x,c,OPS[p])
        return x
    verify(x['score']>=INFO[p]['lower_bound'] and (seconds or x['evaluations']==b) and
           x['evaluations']==x['initial']+x['children']+x['sa'],'スコアまたは評価内訳が不正')
    verify(x['updates'][-1][1]==x['score'] and all(a[1]>z[1] and a[0]<z[0] for a,z in zip(x['updates'],x['updates'][1:])),'最良履歴が不正')
    verify(x['cp_draws']==x['cp_trials']+x['cp_empty'] and 0<=x['cp_flipped']<=x['cp_trials']<=x['sa'],'辺の集計が不正')
    if not seconds: verify(len(x['curve'])==100 and x['curve'][-1][1]==x['score'],'1%履歴が不正')
    if 'fraction' in c and not seconds: verify(x['switchEval']==math.floor(b*c['fraction']),'切替時点が不正')
    if 'fraction' not in c:
        if c.get('cp',0)==0: verify(x['cp_draws']==0,'通常近傍にクリティカル交換が混入')
        if c.get('cp')==.5 and x['sa']>1000: verify(abs(x['cp_draws']-.5*x['sa'])<4*math.sqrt(x['sa']),'分岐頻度異常')
    if c==canonical({}) and b==S and not seconds:
        verify([x[k] for k in ['sa','complete','calls']]==[35600,411,178],'FULL検算値の不一致')
    return x
def packed(x):
    return zlib.compress(json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode(),5)
def check():
    m=read(DIR/'confirm/manifest.json')
    def reproduce(t):
        x=invoke(m['configs']['FULL'],t['problem'],t['seed'],legacy=True)
        r=read(DIR/'confirm'/(t['id']+'.json'))
        verify(all(x[k]==r[k] for k in ('score','schedule','initial','children','sa','chromosome','complete')) and
               [z[:2]+z[3:] for z in x['updates']]==[z[:2]+z[3:] for z in r['updates']],'互換モードの不一致')
        return x['score']
    with ThreadPoolExecutor(8) as pool:
        replays=list(pool.map(reproduce,[t for t in m['tasks'] if t['name']=='FULL' and t['seed']==2026121800]))
        print('互換実行一致',replays,flush=True)
        plan=read(OUT/'plan.json')
        tests=[canonical(c) for c in [dict(K=0),dict(e=1,rule='top'),dict(N=40,Q=2000,mode='D'),dict(rule='skip'),
            dict(N=320,e=8,rule='weighted'),dict(rule='J'),dict(rule='rank'),dict(rule='half'),dict(rule='unique98'),
            dict(rule='genDown',**tail(.4,4,.5,diverse=True)),dict(rule='p50',mode='B',reheat=3,L=90,**tail(.3,2,.75)),
            dict(rule='near',op='insert',second=True,target='stale'),dict(solo=True,T=5.,end=.001,cycles=2,cp=.5)]]
        tests.extend(plan['cfg'][v[0]] for v in plan['groups'][str(S)].values())
        def smoke(p):
            prefixes={}
            for c in tests:
                x=invoke(c,p,2026122299,4001,detail=True)
                for j,h in enumerate(x['prefixes']): verify(prefixes.setdefault(j,h)==h,'初期集団が異なります')
            return len(tests)
        print('8問の機能検査',list(pool.map(smoke,PROBLEMS)),flush=True)
        for seconds in (0,.3):
            for c in [canonical({}),canonical(dict(K=0,**tail(.2,4,.5))),canonical(dict(solo=True,T=10.,end=.01,cycles=1,cp=.5))]:
                list(pool.map(lambda p:invoke(c,p,2026122299,4001,seconds),PROBLEMS))
        dump(OUT/'checks.json',dict(legacy=replays,tests=tests,build=BUILD,binary=BINARY,
             sources={str(p.relative_to(ROOT)):file_hash(p) for p in [HERE/'engine.cpp',ROOT/'scripts/dec17/solver.cpp',
                      ROOT/'scripts/dec17/structure.hpp',ROOT/'src/evaluation.cpp',ROOT/'src/search_operators.hpp',HERE/'design.py']}))
def benchmark():
    plan=read(OUT/'plan.json')
    ids=plan['groups'][str(S)]['G0'][:6]
    ids+=list(plan['refs'].values())
    jobs=[(k,p) for k in ids for p in PROBLEMS]
    t=time.perf_counter()
    def one(job):
        i,p=job
        x=invoke(plan['cfg'][i],p,2026122298)
        return dict(id=i,problem=p,elapsed=x['seconds'],size=len(packed(x)),score=x['score'],initial=x['initDigest'],sa=x['sa'],
                    trials=x['cp_trials'],flipped=x['cp_flipped'],branch=x['cp_draws'],empty=x['cp_empty'])
    with ThreadPoolExecutor(WORKERS) as pool:
        first=list(pool.map(one,jobs[:48]))
        for p in PROBLEMS: verify(len({r['initial'] for r in first if r['problem']==p})==1,'320の初期集団が不一致')
        print('320・保存8・幅4の6条件を全8問で照合済',flush=True)
        results=first+list(pool.map(one,jobs[48:]))
    elapsed=time.perf_counter()-t
    dump(OUT/'benchmark.json',dict(wall=elapsed,workers=WORKERS,rows=results))
    print('実測',len(results),elapsed,'秒 平均バイト',statistics.mean(x['size'] for x in results))
if __name__=='__main__':
    check()
    benchmark()
