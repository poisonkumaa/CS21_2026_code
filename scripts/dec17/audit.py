"""Phase 0. 旧生ログとバイナリを照合し、開発用と留保用の入力を固定する。"""
from pathlib import Path
import json, statistics, subprocess, sys, time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import ROOT, file_hash, read_instance, chromosome_errors, environment_metadata

def read(path):
    return json.loads(path.read_bytes())

def verify(ok, message):
    if not ok:
        raise ValueError(message)

def main():
    target = ROOT/'results/research_records/2026-12-17/audit'
    target.mkdir(parents=True,exist_ok=True)
    exe = ROOT/'build/jssp.exe'
    build = read(exe.with_suffix('.build.json'))
    verify(file_hash(exe)==build['binary_sha256'],'旧バイナリが変更されています')
    changed=[n for n,v in build['source_sha256'].items() if file_hash(ROOT/n)!=v]
    cat = read(ROOT/'configs/benchmarks/catalog.json')['instances']
    bks = {x['instance']:x for x in read(ROOT/'benchmarks-main/jobshop/solutions/bks.json')}
    pilot = ['la23','dmu08','ta20js','ta22js']
    develop = [Path(i).stem for i in read(ROOT/'configs/2026-11-25_ga_sa_factorial/experiment.json')['instances']]
    prior = set(read(ROOT/'configs/2026-11-24_friday_new_instances/selection.json')['excluded'])|set(develop)
    used_seeds = set()
    for path in (ROOT/'results').rglob('manifest.json'):
        m=read(path)
        for r in m.get('trial_plan',[]):
            prior.add(Path(r['instance']).stem)
            used_seeds.add(r['seed'])
        prior.update(Path(x).stem for x in m.get('experiment',{}).get('instances',[]) if isinstance(x,str))
    holdout=[]
    for d in ('toy','easy','medium','hard'):
        choices=sorted((c['machines']*c['jobs'],n) for n,c in cat.items() if c['difficulty']==d and n not in prior
                       and n in bks and bks[n]['status']=='closed' and c['lower_bound']==c['upper_bound'])
        holdout.append(choices[0][1])
    verify(not used_seeds.intersection(range(2026121700,2026122105)),'今回のseedは過去の試行に含まれます')
    instances={}
    for n in develop+holdout+['ft06']:
        c=cat[n]
        verify(file_hash(ROOT/c['path'])==c['sha256'] and c['lower_bound']==bks[n]['upper_bound']==bks[n]['lower_bound'],'問題または最適値が不一致')
        instances[n]=c
    print('留保問題',holdout,flush=True)
    for n in ['ft06','la23']:
        p=subprocess.run([str(exe),'--instance',cat[n]['path'],'--config','configs/2026-11-20_entropy_selection/entropy4.json','--seed','42'],cwd=ROOT,capture_output=True,check=True)
        r=json.loads(p.stdout)
        verify(not chromosome_errors(r,read_instance(ROOT/cat[n]['path'])),'小規模再デコード不一致')
        print('旧版確認',n,r['result'],flush=True)
    rows=[]
    for sub in ['25/ga_only_factorial','25/all_pairs_extension','26/standalone_sa_100k']:
        path=ROOT/('results/research_records/2026-11-'+sub)
        m=read(path/'manifest.json')
        verify(m['executable']['sha256']==build['binary_sha256'],'旧バイナリ不一致')
        for cfg in m['configs']:
            verify(file_hash(Path(cfg['path']))==cfg['sha256'],'旧設定不一致')
        for trial in m['trial_plan']:
            raw=path/(trial['run_id']+'.json')
            r=read(raw)
            n=r['instance']['name']
            cfg=r['config']
            method=trial['variant']
            sa=method=='sa'
            ga=method.startswith('ga_')
            b=r['budget']
            verify(r['seed']==trial['seed'] and b['evaluations']==100001 and r['validation']['valid']
                   and r['run_metadata']['instance_sha256']==cat[n]['sha256']
                   and r['run_metadata']['config_sha256']==file_hash(Path(trial['config']))
                   and r['run_metadata']['binary_sha256']==build['binary_sha256']
                   and not chromosome_errors(r,read_instance(ROOT/cat[n]['path'])),f'旧ログ不一致 {raw}')
            verify((b['ga_evaluations'],b['sa_evaluations'],b['sa_calls'],r['result']['generations'])==
                   ((0,100001,1,100000) if sa else (100001,0,0,2776) if ga else (64401,35600,178,1787)),'旧予算不一致')
            rows.append(dict(method=method,problem=n,seed=r['seed'],path=raw.relative_to(ROOT).as_posix(),
                             score=r['result']['makespan'],gap=100*(r['result']['makespan']/cat[n]['lower_bound']-1),
                             seconds=b['elapsed_seconds'],h=None if sa else r['history'][-1]['entropy_after_sa']))
    verify(len(set((r['method'],r['problem'],r['seed']) for r in rows))==len(rows)==600,'旧標本重複')
    means={}
    for key in sorted(set(r['method'] for r in rows)):
        x=[r for r in rows if r['method']==key]
        means[key]=[statistics.mean(r['gap'] for r in x),statistics.mean(r['gap'] for r in x if r['problem'] in pilot and r['seed']<2026113005)]
    print(means)
    out=dict(changed_sources=changed,environment=environment_metadata(),binary=build['binary_sha256'],means=means,rows=rows,
             pilot=pilot,develop=develop,holdout=holdout,instances=instances,excluded=sorted(prior))
    with (target/'audit.json').open('x',encoding='utf8') as f:
        json.dump(out,f,ensure_ascii=False,indent=2)

if __name__=='__main__':
    main()
