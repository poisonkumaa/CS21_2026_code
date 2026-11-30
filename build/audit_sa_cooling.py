"""Independently verify archived schedules and cooling, compute paired outcome differences."""
from itertools import combinations, product
import math
from pathlib import Path
from statistics import mean, median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from common import file_hash, read_instance, read_json, success_errors, write_json

CATEGORIES = ('toy','easy','medium','hard')
ARCHIVES = {
    'old_original': ('sa_only_original', ['old30k']),
    'old_holdout': ('sa_only_holdout', ['old30k']),
    'original': ('sa_cooling_original', ['new30k']),
    'holdout': ('sa_cooling_holdout', ['new30k']),
    'long': ('sa_cooling_long_holdout', ['n100k','n1m']),
    'time': ('sa_cooling_time_holdout', ['t025','t05','t1']),
}
CONFIG = {(30000,0):'new30k',(100001,0):'n100k',(1000001,0):'n1m',(0,.25):'t025',(0,.5):'t05',(0,1):'t1'}
def close(a,b): return math.isclose(a,b,abs_tol=1e-10,rel_tol=1e-9)
def extract(label):
    dirname, conditions = ARCHIVES[label]; base=ROOT/'results'/dirname
    m=read_json(base/'manifest.json'); s=read_json(base/'summary.json')
    assert m['run_count']==s['successful_runs']==s['total_runs']==240*len(conditions) and s['failed_runs']==0
    assert m['run_count']==len(m['trial_plan'])==len(list(base.glob('run_*.json')))
    assert set(m['experiment']['seeds'])==set(range(20))
    inputs={r['path']:(r['sha256'],read_instance(Path(r['path']))) for r in m['instances']}
    assert all(file_hash(Path(path))==h for path,(h,_) in inputs.items())
    configs={r['path']:r['sha256'] for r in m['configs']}
    assert all(file_hash(Path(path))==h for path,h in configs.items()) or label.startswith('old')
    rows=[]; dims={}
    for trial in m['trial_plan']:
        rec=read_json(base/(trial['run_id']+'.json')); seed=trial['seed']; sha,inst=inputs[trial['instance']]
        name=inst['name']; meta=rec['run_metadata']; h=rec['history']; b=rec['budget']; e=rec['sa_events']; c=rec['config']; last=rec['result']; re=m['references'][name]
        assert re['kind']=='optimal' and re['value']==re['lower_bound']==re['upper_bound']; assert c['sa_initial_temperature']==10 and c['sa_min_temperature']==.01
        assert last['makespan']>=re['value'] and rec['validation']['independent_schedule_check'] and rec['execution']['returncode']==0
        assert not success_errors(rec,inst,expected_method='sa',expected_seed=seed)
        assert sha==meta['instance_sha256']==m['difficulty_catalog']['instances'][name]['sha256'] and meta['config_sha256']==configs[trial['config']]
        assert meta['binary_sha256']==m['executable']['sha256'] and meta['experiment_sha256']==m['experiment_file']['sha256'] and meta['requested_method']=='sa'
        dims[name]=[m['difficulty_catalog']['instances'][name]['difficulty'],re['value'],sha]
        condition='old30k' if label.startswith('old') else CONFIG[c['max_evaluations'],c['time_limit_seconds']]
        assert condition in conditions
        total=b['evaluations']; wall=b['elapsed_seconds']; cap=c['max_evaluations']; sec=c['time_limit_seconds']
        assert b['ga_evaluations']==0 and total==b['sa_evaluations'] and b['sa_initial_evaluations']==1
        assert b['sa_calls']==len(e) and e[-1]['global_best_after']==h[-1]['best_makespan']==last['makespan']
        assert h[0]['evaluations']==1 and h[-1]['evaluations']==total and h[-1]['elapsed_seconds']<=wall
        assert sum(x['neighbor_evaluations'] for x in e)==total-1
        if sec: assert not cap and wall>=sec and last['termination_reason']=='time_limit' and m.get('workers',1)==1
        else: assert total==cap and last['termination_reason']=='evaluation_limit'
        tail=None
        if condition=='old30k':
            assert len(e)==150 and e[-1]['neighbor_evaluations']==199 and all(x['initial_temperature']==10 for x in e)
            assert all(x['individual_makespan_before']==x['global_best_before'] for x in e)
        else:
            assert len(e)==1 and e[0]['termination_reason']==last['termination_reason'] and rec['diagnostics']['cooling_schedule']=='geometric_budget'
            assert last['generations']==total-1 and e[0]['neighbor_evaluations']==total-1
            assert h[0]['current_makespan']==h[0]['best_makespan'] and h[0]['sa_temperature'] is None and h[0]['sa_progress'] is None
            assert h[-1]['current_makespan']==e[0]['current_makespan_after'] and h[-1]['sa_temperature']==e[0]['final_temperature']
            assert e[0]['evaluations_before']==1 and e[0]['evaluations_after']==total
            assert e[0]['accepted_moves']==sum(e[0][f'accepted_{k}_moves'] for k in ('improving','equal','worsening'))
            assert h[-1]['generation']==last['generations']
            assert tuple(x['generation'] for x in h[1:-1])==tuple(range(c['log_interval'],last['generations'],c['log_interval']))
            if not sec: assert e[0]['initial_temperature']==10 and e[0]['final_temperature']==.01 and h[-1]['sa_progress']==1
            assert all(x['sa_evaluations']==x['evaluations']==x['generation']+1 and x['generation_complete'] is True for x in h)
            prev_t=e[0]['initial_temperature']; prev_p=0
            steps=[h[0]]
            for row in h[1:]:
                older=steps[-1]; g=row['generation']; p=row['sa_progress']; t=row['sa_temperature']
                planned=min(c['max_generations'],cap-1) if cap else c['max_generations']
                count_p=(g-1)/(planned-1); assert prev_p<=p<=1 and .01<=t<=prev_t<=10
                if sec:
                    assert max(count_p,min(1,older['elapsed_seconds']/sec)) <= p+1e-9
                    assert p <= max(count_p,min(1,row['elapsed_seconds']/sec))+1e-9
                else: assert close(p,count_p)
                assert close(t,10*(.01/10)**p) and row['best_makespan']<=row['current_makespan']
                assert row['best_makespan']<=older['best_makespan'] and row['elapsed_seconds']>=older['elapsed_seconds']
                prev_t,prev_p=t,p; steps.append(row)
            if condition=='n1m':
                tail=next(x['best_makespan'] for x in h if x['generation']==900000)
        rows.append(dict(name=name,seed=seed,condition=condition,score=last['makespan'],initial=h[0]['best_makespan'],
                         optimum=re['value'],cat=dims[name][0],evals=total,seconds=wall,tail=tail,
                         end_temp=e[-1]['final_temperature']))
    assert len(dims)==12 and all(sum(v[0]==c for v in dims.values())==3 for c in CATEGORIES)
    assert {(r['name'],r['seed'],r['condition']) for r in rows}==set(product(dims,range(20),conditions))
    write_json(ROOT/'build'/f'cooling_checked_{label}.json',dict(rows=rows,dims=dims,binary=m['executable']['sha256'],manifest=file_hash(base/'manifest.json')),overwrite=True)
    return rows

def grouped(rows):
    buckets={}
    for r in rows:
        buckets.setdefault(r['condition'],{})[r['name'],r['seed']]=r
    return buckets

def compare(labels):
    sets=[read_json(ROOT/'build'/f'cooling_checked_{k}.json') for k in labels]
    assert all(s['dims']==sets[0]['dims'] for s in sets)
    assert len({s['binary'] for k,s in zip(labels,sets) if not k.startswith('old')})==1
    b=grouped([r for s in sets for r in s['rows']]); keys=set(next(iter(b.values())))
    assert all(set(records)==keys for records in b.values())
    assert all(len({records[key]['initial'] for records in b.values()})==1 for key in keys)
    ans={}
    for cat in (*CATEGORIES,'all'):
        names=sorted(n for n,(diff,opt,sha) in sets[0]['dims'].items() if cat=='all' or cat==diff)
        selected=list(product(names,range(20))); per={}; comparisons={}
        for variant,records in b.items():
            vals=[records[k] for k in selected]
            pct=mean(mean(100*(records[n,s]['score']/records[n,s]['optimum']-1) for s in range(20)) for n in names)
            per[variant]=dict(gap_pct=pct,evals=mean(r['evals'] for r in vals),duration=mean(r['seconds'] for r in vals),
                              min_evals=min(r['evals'] for r in vals),max_evals=max(r['evals'] for r in vals),
                              min_elapsed=min(r['seconds'] for r in vals),max_elapsed=max(r['seconds'] for r in vals),
                              optimum_hits=sum(r['score']==r['optimum'] for r in vals),
                              instances_with_optimum=sorted({r['name'] for r in vals if r['score']==r['optimum']}),
                              max_last_temperature=max(r['end_temp'] for r in vals))
            if variant=='n1m':
                assert all(r['score']<=r['tail'] for r in vals)
                per[variant]['improved_last_100k']=sum(r['score']<r['tail'] for r in vals)
                per[variant]['gap_after_900k']=mean(mean(100*(records[n,s]['tail']/records[n,s]['optimum']-1) for s in range(20)) for n in names)
        for first,second in combinations(b,2):
            delta={k:b[second][k]['score']-b[first][k]['score'] for k in selected}
            by_inst=[sum(delta[n,s] for s in range(20)) for n in names]
            def wtl(x): return [sum(d<0 for d in x),sum(d==0 for d in x),sum(d>0 for d in x)]
            comparisons[f'{second}_vs_{first}']=dict(gap_diff_pp=per[second]['gap_pct']-per[first]['gap_pct'],
                                                    seed_wtl=wtl(list(delta.values())),problem_wtl=wtl(by_inst))
        ans[cat]=dict(methods=per,pairs=comparisons)
    return ans
if __name__=='__main__':
    labels=sys.argv[1:]
    for label in labels:
        p=ROOT/'build'/f'cooling_checked_{label}.json'
        if not p.is_file(): extract(label)
    res=compare(labels)
    write_json(ROOT/'build'/('cooling_audit_'+'_'.join(labels)+'.json'),res,overwrite=True)
    print('labels',labels)
    for key,val in res.items():
        print(key,{k:round(x['gap_pct'],6) for k,x in val['methods'].items()})
    print(res['all'])
