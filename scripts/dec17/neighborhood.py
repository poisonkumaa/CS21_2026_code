"""保存した最良染色体への事後検査。追加の評価は探索には戻さない。"""
from collections import defaultdict
import time
from analyze import table
from run import ROOT,DIR,SCHEMA,read,write,read_instance,verify
from friday_critical_paths.analyze import evaluate

def decode(ops,seq):
    machines=len(ops[0])
    steps=[0]*len(ops)
    ready=[0]*len(ops)
    slots=[[] for _ in range(machines)]
    starts=[0]*len(seq)
    for job in seq:
        k=steps[job]
        steps[job]+=1
        machine,duration=ops[job][k]
        t=ready[job]
        row=slots[machine]
        i=0
        while i<len(row) and t+duration>row[i][0]:
            t=max(t,row[i][1])
            i+=1
        starts[job*machines+k]=t
        ready[job]=t+duration
        row.insert(i,(t,t+duration))
    return max(ready),starts

def inspect(r,ops):
    seq=r['chromosome'][:]
    m=len(ops[0])
    jobs=len(ops)
    orders=[[] for _ in range(m)]
    duration=[]
    for u,(job,k,machine,start,end) in enumerate(r['schedule']):
        verify(u==job*m+k,'工程の索引が不正です')
        duration.append(end-start)
        orders[machine].append(u)
    for row in orders:
        row.sort(key=lambda u:r['schedule'][u][3])
    edges=[[u+1] if u%m!=m-1 else [] for u in range(len(seq))]
    score,es,topo,succ=evaluate(edges,orders,duration)
    verify((score,es)==decode(ops,seq) and score==r['score'],'グラフと復号が一致しません')
    tail=duration.copy()
    for u in reversed(topo):
        tail[u]+=max((tail[v] for v in succ[u]),default=0)
    steps=[0]*jobs
    pos=[0]*len(seq)
    for i,job in enumerate(seq):
        pos[job*m+steps[job]]=i
        steps[job]+=1
    counts={k:dict(trials=0,improved=0,equal=0,worse=0,flipped=0,best_gain=0) for k in ['critical','other']}
    for order in orders:
        for u,v in zip(order,order[1:]):
            flag=es[u]+duration[u]+tail[v]==score
            x=counts['critical' if flag else 'other']
            i,j=pos[u],pos[v]
            seq[i],seq[j]=seq[j],seq[i]
            value,start=decode(ops,seq)
            seq[i],seq[j]=seq[j],seq[i]
            x['trials']+=1
            x['flipped']+=start[u]>start[v]
            x['improved']+=value<score
            x['equal']+=value==score
            x['worse']+=value>score
            x['best_gain']=max(x['best_gain'],score-value)
    return counts

def main():
    start=time.perf_counter()
    methods=['SA','SA-cp50','SA-cp100','H','H160','H160-cp50']
    output=[]
    for batch in ['first','structure','extend']:
        manifest=read(DIR/batch/'manifest.json')
        problems={n:read_instance(ROOT/c['path'])['operations'] for n,c in manifest['inputs'].items()}
        for t in manifest['tasks']:
            if t['name'] not in methods: continue
            r=read(DIR/batch/(t['id']+'.json'))
            for group,measures in inspect(r,problems[t['problem']]).items():
                output.append({**t,'batch':batch,'group':group,**measures})
    verify(len(output)==240,'最終工程表に不足があります')
    summary=[]
    for key in methods:
        for group in ['critical','other']:
            rows=[r for r in output if r['name']==key and r['group']==group]
            total={k:sum(x[k] for x in rows) for k in ('trials','improved','equal','worse','flipped')}
            summary.append(dict(name=key,group=group,positive=sum(x['improved']>0 for x in rows),**total))
    path=DIR/'posthoc'
    path.mkdir(exist_ok=False)
    table(path/'neighbors.csv',output)
    write(path/'summary.json',dict(rows=summary,wall=time.perf_counter()-start))
    print('事後診断',sum(x['trials'] for x in summary),'交換')
if __name__=='__main__':
    main()
