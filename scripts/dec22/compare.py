"""順位帯の比較。対応試行の照合、条件選出、確認バッチの集計を行う。"""
from collections import defaultdict
from itertools import product
from statistics import mean
import sys
from bands import (AUDIT, DATA, ROOT, SIZES, name, read, write, verify, read_instance, signature,
                   standard, execute_batch, file_hash, NEW, OLD, run)
from variants import extra, USES_H
from analyze import metrics, aggregate, comparisons, table

def collect(stage,curves=True):
    folder=DATA/stage
    m=read(folder/'manifest.json')
    summary=read(folder/'summary.json')
    verify(not summary['errors'] and summary['new']+summary['reuse']==len(m['tasks']),'バッチが未完了です')
    check=read(DATA/'checks.json')
    binary=check['old' if stage=='standard' else 'executable']
    verify(m['executable']==binary,'検証済みの実行ファイルと異なります')
    configs=m['configs']
    expected=set(product(configs,m['problems'],m['seeds']))
    groups=defaultdict(list)
    trajectory=defaultdict(list)
    inputs={p:read_instance(ROOT/AUDIT['instances'][p]['path']) for p in m['problems']}
    for task in m['tasks']:
        k,p,s=task['name'],task['problem'],task['seed']
        verify((k,p,s) in expected,'予期しない試行または重複です')
        expected.remove((k,p,s))
        source=ROOT/task['source'] if 'source' in task else folder/(task['id']+'.json')
        r=read(source)
        verify(r['ok'] and r['problem']==p and r['seed']==s and r['id']==source.stem,'元ログの識別子が不一致です')
        if 'source' in task:
            origin=read(source.parent/'manifest.json')
            verify(origin['configs'][r['name']]==configs[k] and origin['executable']==binary,'再利用した試行の設定が異なります')
        else: verify(r['name']==k,'選抜法が一致しません')
        run.validate(r,configs[k],inputs[p])
        info=AUDIT['instances'][p]
        row=metrics(r,configs[k],info)
        row.update(name=k,batch=source.parent.name,N=configs[k]['N'],e=configs[k]['e'])
        if curves and stage in ('confirm','matched'):
            for t in [2000*i for i in range(1,50)]+[100001]:
                score=next(x[1] for x in reversed(r['updates']) if x[0]<=t)
                snap=next(x for x in reversed(r['history']) if x[0]<=t)
                trajectory[k,t].append((100*(score-row['optimum'])/row['optimum'],
                                        snap[3],100*snap[8]/row['N'],snap[0]))
        for t in (10000,25000,50000,75000,100001):
            score=next(x[1] for x in reversed(r['updates']) if x[0]<=t)
            row[f'gap_{t}']=100*(score-row['optimum'])/row['optimum']
        verify(row['gap_100001']==row['gap'],'更新履歴と結果が不一致です')
        groups[k].append(row)
    verify(not expected,'試行が不足しています')
    if trajectory:
        points=[]
        for (k,t),values in sorted(trajectory.items()):
            gap,h,distinct,observed=map(mean,zip(*values))
            points.append(dict(name=k,evaluations=t,n=len(values),gap=gap,H=h,
                               distinct_pct=distinct,mean_snapshot_eval=observed))
        table(DATA/(stage+'_curves.csv'),points)
    return groups

def control(k,grid):
    c=grid[k]
    n,e=c['N'],c['e']
    if 'bands' not in c:
        return name(n,e,'R'+str(c['b'])) if c['b']>1 else None
    params=dict(c['bands'],criterion='R')
    if params==dict(widths=[4]*(e-1),criterion='R'): return name(n,e,'R4')
    return next(j for j,v in grid.items() if v==dict(c,bands=params))

def shortlist(grid,groups):
    picks={}
    for n in SIZES:
        titles=[name(n,4,k) for k in ['top','H4','R4']]
        picks.update({k:grid[k] for k in titles})
        candidates={k:c for k,c in grid.items() if c['N']==n}
        pools=[[k for k,c in candidates.items() if 'bands' not in c and c['selection']=='H']]
        for uses_h in (True,False):
            pools.append([k for k,c in candidates.items() if 'bands' in c and
                          (c['bands']['criterion'] in USES_H)==uses_h])
        for options in pools:
            winner=min(options,key=lambda k:(mean(r['gap'] for r in groups[k]),k))
            for k in [winner,control(winner,grid)]: picks[k]=grid[k]
        # 固定幅の探索を見てから追加した確認条件（supplement.md）。
        e=12 if n==160 else 8
        for k in [name(n,e,'R8'),name(n,e,'H8'),name(n,2,'top')]:
            picks[k]=grid[k]
    return picks

def summarize(label,groups,grid):
    dest=DATA/label
    dest.mkdir(exist_ok=False)
    all_rows=[]
    details=[]
    diffs=[]
    pairs=[]
    tests=set()
    for k,rows in sorted(groups.items()):
        n=grid[k]['N']
        for p in ['ALL']+sorted({r['problem'] for r in rows}):
            subset=rows if p=='ALL' else [r for r in rows if r['problem']==p]
            details.append(aggregate(k,p,subset))
        all_rows.extend(rows)
        for base in [name(n,4,'H4'),name(n,4,'top'),control(k,grid),name(n,4,'R4')]:
            if base in groups and base!=k: tests.add((k,base))
    for a,b in sorted(tests):
        results,raw=comparisons(groups[a],groups[b])
        diffs.extend(results)
        pairs.extend(raw)
    table(dest/'trials.csv',all_rows)
    table(dest/'summary.csv',details)
    table(dest/'differences.csv',diffs)
    table(dest/'pairs.csv',pairs)
    write(dest/'analysis.json',dict(configs=grid,rows=details,diffs=diffs))

def main():
    grid={**standard(),**extra()}
    if sys.argv[1]=='screen':
        groups={**collect('standard'),**collect('variants')}
        verify(set(grid)==set(groups),'探索計画の条件が一致しません')
        picks=shortlist(grid,groups)
        print('確認対象',list(picks),flush=True)
        write(DATA/'selected.json',picks)
        summarize('screen_results',groups,grid)
    elif sys.argv[1]=='confirm':
        execute_batch('confirm',read(DATA/'selected.json'))
    elif sys.argv[1]=='report':
        summarize('initial_results',collect('confirm'),read(DATA/'selected.json'))
    elif sys.argv[1]=='combined':
        from matched import paired_grid
        matched=paired_grid()
        verify((DATA/'matched/summary.json').exists(),'先に保存4の対照実験を実行してください')
        groups={**collect('confirm',curves=False),**collect('matched')}
        summarize('confirm_results',groups,{**read(DATA/'selected.json'),**matched})
    else: raise ValueError('screen、confirm、report、combined のいずれかを指定してください')

if __name__=='__main__': main()
