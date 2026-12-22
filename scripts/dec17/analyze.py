"""日付別の確定したバッチを再集計し、検証可能な対応表と経過曲線を保存する。"""
from collections import defaultdict
from statistics import mean, median, stdev
import csv, json, sys, math
from pathlib import Path
import numpy as np
from run import DIR, CFG, read, write, verify, validate, read_instance, ROOT, file_hash

def divide(a,b):
    return a/b if b else None

def table(path,rows):
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def metrics(r,c,info):
    opt=info['lower_bound']
    hist=r['history'][1:]
    ev=r['events']
    lives=r['lives']
    seen=set()
    repeat=[]
    for x in ev:
        if x[0] in seen: repeat.append(x)
        seen.add(x[0])
    gap=lambda x:100*(x-opt)/opt
    child=r['children']
    result={k:r[k] for k in ('name','problem','seed','id','score','seconds','process_seconds','evaluations',
        'initial','children','sa','complete','partial','calls','ga_records','sa_records','sa_seconds',
        'selection_seconds','cp_seconds','decode_seconds','visited','revisits','freezes',
        'cp_trials','cp_fallback','cp_flipped','cp_improve','improve','worse','uphill','crosses','mutants')}
    result.update(optimum=opt,difficulty=info['difficulty'],gap=gap(r['score']),optimal=int(opt==r['score']),
        sa_fraction=r['sa']/r['evaluations'],H=mean(x[3] for x in hist) if hist else None,
        elite_H=mean(x[4] for x in hist) if hist else None,
        mean_gap=mean(gap(x[5]) for x in hist) if hist else None,
        elite_gap=mean(gap(x[6]) for x in hist) if hist else None,
        distance=mean(x[7] for x in hist) if hist else None,distinct=mean(x[8]/c['N'] for x in hist) if hist else None,
        parent_gap=gap(r['parent_sum']/child) if child else None,child_gap=gap(r['child_sum']/child) if child else None,
        parent_win=divide(r['better'],child),revisit=divide(len(repeat),len(ev)),repeat_ids=divide(r['repeat_ids'],r['visited']),
        current_diff=divide(sum(x[7]!=x[9] for x in repeat),len(repeat)),floor=divide(r['freezes'],len(ev)),
        starts_at_floor=divide(sum(x[5]<=.01 for x in ev),len(ev)),gain_calls=divide(sum(x[10]<x[9] for x in ev),len(ev)),
        repeat_gain=divide(sum(x[10]<x[9] for x in repeat),len(repeat)),
        mean_life=mean((x[2] if x[2]>=0 else r['complete']+1)-x[1] for x in lives) if lives else None,
        longest=max((x[4] for x in lives),default=None),mean_chain=mean(x[4] for x in lives) if lives else None,
        flip=divide(r['cp_flipped'],r['cp_trials']),cp_rate=divide(r['cp_improve'],r['cp_trials']),
        cp_edge_mean=divide(r['cp_edges'],r['cp_trials']+r['cp_fallback']),
        sa_improve=divide(r['improve'],r['sa']),uphill_rate=divide(r['uphill'],r['worse']),
        acceptance=divide(sum(x[12]+x[13]+x[14] for x in ev),r['sa']),
        fresh=divide(r['fresh_sum'],r['bands']),selected_fresh=divide(r['chosen_sum'],r['bands']),
        ga_gain=sum(gap(x[1])-gap(y[1]) for x,y in zip(r['updates'],r['updates'][1:]) if y[3]=='GA'),
        sa_gain=sum(gap(x[1])-gap(y[1]) for x,y in zip(r['updates'],r['updates'][1:]) if y[3]=='SA'),
        last_record=r['updates'][-1][0],late_gain=gap(next(x[1] for x in reversed(r['updates']) if x[0]<=r['evaluations']*.75))-gap(r['score']))
    return result

def curve(r,c,opt):
    timed=bool(c['seconds'])
    update=0
    position=-1
    points=[]
    for j in range(1,51):
        stop=(c['seconds'] if timed else c['budget'])*j/50
        while update+1<len(r['updates']) and r['updates'][update+1][2 if timed else 0]<=stop: update+=1
        while position+1<len(r['history']) and r['history'][position+1][int(timed)]<=stop: position+=1
        points.append([stop,100*(r['updates'][update][1]-opt)/opt,r['history'][position][3] if position>=0 else None])
    return points

def comparisons(a,b):
    left={(x['problem'],x['seed']):x for x in a}
    right={(x['problem'],x['seed']):x for x in b}
    verify(left.keys()==right.keys() and len(left)==len(a)==len(b),'比較対象に欠落または重複があります')
    rng=np.random.default_rng(1217)
    groups=defaultdict(list)
    pairs=[]
    for k in sorted(left):
        x,y=left[k],right[k]
        diff=100*(x['score']-y['score'])/x['optimum']
        groups[k[0]].append(diff)
        pairs.append(dict(new=x['name'],base=y['name'],problem=k[0],seed=k[1],new_score=x['score'],
                          base_score=y['score'],new_gap=x['gap'],base_gap=y['gap'],diff=diff))
    def stats(name,values,samples):
        low,high=np.quantile(samples,[.025,.975])
        return dict(new=a[0]['name'],base=b[0]['name'],problem=name,n=len(values),diff=mean(values),
                    low=float(low),high=float(high),wins=sum(x<0 for x in values),ties=values.count(0),losses=sum(x>0 for x in values))
    out=[]
    total=np.zeros(20000)
    for name,values in groups.items():
        samples=rng.choice(values,size=(20000,len(values))).mean(axis=1)
        total+=samples/len(groups)
        out.append(stats(name,values,samples))
    out.append(stats('ALL',[x['diff'] for x in pairs],total))
    return out,pairs

def aggregate(name,problem,rows):
    gap=[r['gap'] for r in rows]
    stats=dict(name=name,problem=problem,n=len(gap),median=median(gap),sd=stdev(gap),best=min(gap),worst=max(gap))
    for key in rows[0]:
        if key in ('name','problem','seed','id','batch','difficulty'): continue
        values=[r[key] for r in rows if r[key] is not None]
        stats[key]=mean(values) if values else None
    return stats
def collect(batches):
    configs,groups,curves={},defaultdict(list),defaultdict(list)
    binary=None
    for batch in batches:
        folder=DIR/batch
        manifest=read(folder/'manifest.json')
        summary=read(folder/'summary.json')
        check=set()
        verify(not summary['errors'] and summary['runs']==len(manifest['tasks']),'バッチが正常完了していません')
        verify(binary in (None,manifest['executable']),'比較対象のバイナリが不一致です')
        binary=manifest['executable']
        configs.update(manifest['configs'])
        for task in manifest['tasks']:
            r=read(folder/(task['id']+'.json'))
            verify(r['ok'] and all(r[k]==v for k,v in task.items()),'実行計画と出力が不一致です')
            key=r['name']
            info=manifest['inputs'][r['problem']]
            row=metrics(r,configs[key],info)
            row['batch']=batch
            groups[key].append(row)
            curves[key].append(curve(r,configs[key],info['lower_bound']))
            check.add((r['name'],r['problem'],r['seed']))
        verify(len(check)==summary['runs'],'試行に重複があります')
    return groups,configs,curves

def contrasts(groups):
    wanted=[]
    for name in groups:
        if name!='H': wanted.append((name,'H'))
        if name.startswith('H') and 'R'+name[1:] in groups: wanted.append((name,'R'+name[1:]))
        if name.startswith('GA-H'): wanted.append((name,name.replace('GA-H','GA-R')))
        if name.startswith('SA-'): wanted.append((name,'SA'))
    wanted.extend([('TUNED','R160'),('CONT','RESET'),('SA-STRUCT','SA'),
                   ('H160-cp50','H160'),('H160-D','H160-A'),('H160-e8','H160'),
                   ('H320-cp50','H320'),('H320-D','H320'),('H160-e16','H160'),
                   ('D-cp50','D'),('D-cp100','D'),('A-cp50','A'),('A-cp100','A'),
                   ('B','A'),('C','A'),('D','A'),('D','B'),('D','C'),('R-D','R-A'),('R-T4','R-D'),
                   ('D','R-D'),('D-T4','R-T4'),('D-cp100','A-cp100'),('D-cp50','A-cp50'),
                   ('Mix','SCP'),('D-T1','D'),('D-T2','D'),('D-T4','D'),('H','SA'),('H','GA-H')])
    for key in groups:
        if key not in ('FULL','H'): wanted.append(('FULL',key))
    for key in ('CONT','STRUCT','RESET'):
        wanted.append((key,'TUNED'))
    return [(x,y) for x,y in dict.fromkeys(wanted) if x in groups and y in groups and x!=y]

def analyze(label,batches):
    groups,configs,series=collect(batches)
    rows=[]
    levels=[]
    changes=[]
    pairs=[]
    curves=[]
    for name,group in groups.items():
        for problem in ['ALL']+sorted({r['problem'] for r in group}):
            items=[r for r in group if problem=='ALL' or r['problem']==problem]
            rows.append(aggregate(name,problem,items))
        for level in sorted({r['difficulty'] for r in group}):
            items=[r for r in group if r['difficulty']==level]
            levels.append(aggregate(name,level,items))
        for checkpoint in zip(*series[name]):
            h=[x[2] for x in checkpoint if x[2] is not None]
            curves.append(dict(name=name,x=checkpoint[0][0],gap=mean(x[1] for x in checkpoint),H=mean(h) if h else None))
    for x,y in contrasts(groups):
        comp,details=comparisons(groups[x],groups[y])
        changes.extend(comp)
        pairs.extend(details)
    dest=DIR/('analysis_'+label)
    dest.mkdir(exist_ok=False)
    trials=[r for items in groups.values() for r in items]
    for file,content in [('trials',trials),('summary',rows),('difficulty',levels),('comparisons',changes),('paired',pairs),('curves',curves)]:
        table(dest/(file+'.csv'),content)
    write(dest/'analysis.json',dict(batches=batches,configs=configs,rows=rows,comparisons=changes,curves=curves))
    print(label,len(trials),'件、平均Gap（%）')
    for r in sorted([x for x in rows if x['problem']=='ALL'],key=lambda x:x['gap']):
        print(r['name'],round(r['gap'],3),round(r['seconds'],2),round(r['H'] or 0,4),round(r['revisit'] or 0,3))

if __name__=='__main__':
    analyze(sys.argv[1],sys.argv[2:])
