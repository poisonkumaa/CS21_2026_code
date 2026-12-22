"""第2版の入力・旧記録照合。過去ログは読み取り専用。"""
from pathlib import Path
import sys,os,json,hashlib,csv,time,subprocess,gzip,base64,io,re,statistics
from concurrent.futures import ThreadPoolExecutor
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'scripts/dec17'))
import run
from run import read,verify,read_instance,file_hash,DIR
OUT=ROOT/'results/research_records/2026-12-22/large_v2'
PREV=OUT.parent/'bands'
OLD=read(DIR/'audit/audit.json')
PROBLEMS=OLD['develop']
INFO={p:OLD['instances'][p] for p in PROBLEMS}
OPS={p:read_instance(ROOT/v['path']) for p,v in INFO.items()}
def dump(path,obj):
    data=json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=1)
    if path.exists():
        verify(read(path)==obj,f'既存記録が異なります {path}')
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp'+str(os.getpid()))
    temp.write_text(data,encoding='utf8')
    temp.rename(path)
def replay(exe,c,old):
    p=old['problem']
    req=dict(config=c,seed=old['seed'],ops=OPS[p]['operations'])
    proc=subprocess.run([str(exe)],input=json.dumps(req).encode(),capture_output=True,check=True)
    r=json.loads(proc.stdout)
    run.validate(r,c,OPS[p])
    verify(all(old[k]==r[k] for k in ['score','initial','children','sa','calls','complete','chromosome','schedule','cp_trials']) and
           [x[:2]+x[3:] for x in old['updates']]==[x[:2]+x[3:] for x in r['updates']],'旧試行と挙動が異なります')
    return dict(problem=p,seed=old['seed'],score=r['score'],ga=r['initial']+r['children'],sa=r['sa'],complete=r['complete'],cp=r['cp_trials'],seconds=r['seconds'])
def audit():
    import psutil
    OUT.mkdir(exist_ok=True,parents=True)
    catalog=read(ROOT/'configs/benchmarks/catalog.json')['instances']
    bks={x['instance']:x for x in read(ROOT/'benchmarks-main/jobshop/solutions/bks.json')}
    for p,c in INFO.items():
        verify(c['lower_bound']==c['upper_bound']==bks[p]['lower_bound']==bks[p]['upper_bound']==catalog[p]['lower_bound']
               and file_hash(ROOT/c['path'])==c['sha256'] and bks[p]['status']=='closed','問題または上下界が不一致です')
    seeds=set()
    paths=list((ROOT/'results').rglob('manifest.json'))
    for path in paths:
        if OUT in path.parents: continue
        m=read(path)
        seeds.update(int(j) for j in re.findall(r'\b2030[1-4]\d{5}\b',json.dumps(m)))
    verify(not seeds.intersection([s+j for s in (2030100000,2030200000,2030300000,2030400000) for j in range(30)]),'新規seedの衝突です')
    dump(OUT/'inputs.json',dict(inputs=INFO,source='benchmarks-main/jobshop/solutions/bks.json',manifests=len(paths),
          cpu=run.environment_metadata(),memory=psutil.virtual_memory()._asdict(),free_disk=psutil.disk_usage(str(ROOT)).free,
          affinity=psutil.Process().cpu_affinity(),physical=psutil.cpu_count(logical=False)))
    jobs=[]
    for stage,folder,exe,seed,names in [('17',DIR/'confirm',run.EXE,2026121800,{'FULL','FULL-noH','TUNED','H','SA','SA-STRUCT'}),
                 ('22',PREV/'confirm',ROOT/'build/bands22.exe',2026122250,{'N160-E8-H4','N320-E8-mix'})]:
        m=read(folder/'manifest.json')
        verify(m['executable']==file_hash(exe),'バイナリが変わっています')
        for t in m['tasks']:
            if t['name'] in names and t['seed']==seed:
                jobs.append((stage,t['name'],exe,m['configs'][t['name']],folder/(t['id']+'.json')))
    def test(item):
        stage,label,exe,c,path=item
        r=replay(exe,c,read(path))
        if label=='FULL': verify((r['ga'],r['sa'],r['complete'])==(64401,35600,411) and r['cp']>0,'FULLの内訳が違います')
        return dict(stage=stage,label=label,path=str(path.relative_to(ROOT)),**r)
    t=time.time()
    with ThreadPoolExecutor(8) as pool: rows=list(pool.map(test,jobs))
    verify(len(rows)==64,'再現照合の件数が違います')
    dump(OUT/'replay.json',dict(rows=rows,wall=time.time()-t))
    print('再現照合',len(rows),'件',flush=True)
    html=next((ROOT/'visualizer/output/elite_bands/records/2026-12-22').glob('160653789955*/index.html')).read_text(encoding='utf8')
    total=0
    pairs={}
    for stage in ['screen','confirm']:
        data=base64.b64decode(re.search(f'download="{stage}_trials.csv" href="data:text/csv;base64,([^"]+)',html)[1])
        verify(data==(PREV/(stage+'_results')/'trials.csv').read_bytes(),'HTMLとCSVが異なります')
        for x in csv.DictReader(io.StringIO(data.decode('utf-8-sig'))):
            batch=x['batch']
            folder=(PREV if (PREV/batch).exists() else DIR)/batch
            r=read(folder/(x['id']+'.json'))
            verify(int(x['score'])==r['score'] and int(x['seed'])==r['seed'] and r['problem']==x['problem'] and r['cp_trials']==0,'旧ログとCSVが異なります')
            total+=1
            if stage=='confirm' and x['name'] in ('N160-E8-H4','N160-E8-R4'):
                pairs.setdefault((x['problem'],r['seed']),{})[x['name'][-2]]=r['updates']
    verify(total==3776 and len(pairs)==40,'旧ログが揃っていません')
    rows=[]
    for (p,seed),pair in pairs.items():
        opt=INFO[p]['lower_bound']
        row=dict(problem=p,seed=seed)
        for pct in (10,25,50,75,100):
            for k,seq in pair.items():
                row[k+str(pct)]=next(x[1] for x in reversed(seq) if x[0]<=100001*pct/100)
            row['D'+str(pct)]=100*(row['H'+str(pct)]-row['R'+str(pct)])/opt
        for k,seq in pair.items():
            for source in ['GA','SA']:
                row[k+source]=sum(100*(a[1]-b[1])/opt for a,b in zip(seq,seq[1:]) if b[0]>50000 and b[3]==source)
        rows.append(row)
    dump(OUT/'old_pairs.json',dict(checked=total,rows=rows))
    print('HTML照合',total,'10%負→最終勝',sum(x['D10']>0 and x['D100']<0 for x in rows),flush=True)
if __name__=='__main__': audit()
