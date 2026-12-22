"""確定済みの試行だけを読み出す。探索速報、独立確認、同一時間を混ぜない。"""
from queue22 import *
from collections import defaultdict
from itertools import product
import numpy as np
import html,zipfile
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, font_manager
FONT=next((f for f in ['BIZ UDPGothic','BIZ UDPゴシック','Meiryo','Yu Gothic','MS Gothic'] if f in {z.name for z in font_manager.fontManager.ttflist}),'DejaVu Sans')
plt.rcParams.update({'font.family':[FONT,'DejaVu Sans'],'axes.unicode_minus':False,'axes.spines.right':False,
                     'axes.spines.top':False,'axes.grid':True,'grid.color':'#e1e8ef','axes.axisbelow':True})
COLORS=['#0f6394','#738190','#008778','#c15320','#74449e','#9b425b']
OUTPUT=ROOT/'visualizer/output/large_v2/records/2026-12-22'
def table(path,rows):
    if not rows:return
    with gzip.open(path,'wt',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=sorted({k for x in rows for k in x}))
        writer.writeheader()
        writer.writerows(rows)

def save(out,fig,stem):
    fig.tight_layout(pad=1.8)
    fig.savefig(out/(stem+'.png'),dpi=140,bbox_inches='tight')
    fig.savefig(out/(stem+'.svg'),bbox_inches='tight')
    plt.close(fig)

def decoded(p,chromosome):
    ops=OPS[p]
    steps=[0]*ops['jobs']
    ready=[0]*ops['jobs']
    lists=[[] for _ in range(ops['machines'])]
    schedule=[]
    for j in chromosome:
        t=steps[j]
        m,d=ops['operations'][j][t]
        a=ready[j]
        pos=0
        for begin,end in lists[m]:
            if a+d<=begin:break
            a=max(a,end)
            pos+=1
        lists[m].insert(pos,(a,a+d))
        steps[j]+=1
        ready[j]=a+d
        schedule.append((j,t,m,a,a+d))
    return schedule

def gain(seq,opt,begin,source):
    return sum(100*(a[1]-z[1])/opt for a,z in zip(seq,seq[1:]) if z[0]>begin and z[2].startswith(source))

def collect(db,stage,b,count,ids):
    sets={}
    expected=set(product(PROBLEMS,range(SEEDS[stage],SEEDS[stage]+count)))
    for i in ids:
        rows={}
        for p,s,blob in db.execute("select p,seed,log from jobs where stage=? and budget=? and id=? and state='done'",(stage,b,i)):
            x=json.loads(zlib.decompress(blob))
            opt=INFO[p]['lower_bound']
            seq=x['updates']
            x.update(problem=p,seed=s,budget=b,id=i,opt=opt,gap=100*(x['score']-opt)/opt,
                     last=seq[-1][0],origin=seq[-1][2],optimal=int(x['score']==opt))
            for pct in (10,25,50,75,100):
                if stage=='time':
                    score=x['curve'][pct-1][1]
                else:
                    score=next(t[1] for t in reversed(seq) if t[0]<=pct*b/100)
                x['gap'+str(pct)]=100*(score-opt)/opt
            for source,den in [('GA',x['children']),('SA',x['sa'])]:
                x[source+'Late']=gain(seq,opt,b//2,source) if stage!='time' else None
                x[source+'Gain10k']=gain(seq,opt,0,source)*10000/den if den else None
            x.update(lateGain=x['gap75']-x['gap'],parentWin=x['parentWins']/max(1,x['children']),
                     switches=(100*(x['switchScore']-opt)/opt if x['switchEval'] else None),
                     branchRate=x['cp_draws']/max(1,x['sa']),flipRate=x['cp_flipped']/max(1,x['cp_trials']),
                     acceptance=x['accepted']/max(1,x['sa']),worseAcceptance=x['uphill']/max(1,x['bad']),
                     floorRate=x['floor']/max(1,x['sa']),repeatRate=x['revisits']/max(1,x['calls']),
                     overshoot=x['seconds']-(3 if b==S else 30) if stage=='time' else None)
            rows[p,s]=x
        if set(rows)==expected:sets[i]=rows
    return sets

def describe(i,sample):
    out=[]
    for p in ['ALL']+PROBLEMS:
        v=[x for (problem,s),x in sample.items() if problem==p or p=='ALL']
        gaps=[r['gap'] for r in v]
        n=math.ceil(len(v)*.1)
        item=dict(id=i,problem=p,count=len(v),sd=statistics.stdev(gaps),median=statistics.median(gaps),
                  worst10=statistics.mean(sorted(gaps)[-n:]))
        for k in v[0]:
            if k in ('seed','initDigest'):continue
            vals=[x[k] for x in v if isinstance(x[k],(int,float))]
            if vals:item[k]=statistics.mean(vals)
        out.append(item)
    return out

def contrast(label,samples,terms,level=.95,primary=False):
    keys=sorted(next(iter(samples.values())))
    pairs=[]
    for p,s in keys:
        get=lambda k:sum(w*samples[i][p,s][k] for i,w in terms)
        pairs.append(dict(label=label,problem=p,seed=s,diff=get('gap'),**{k:get(k) for k in
              ['gap10','gap25','gap50','gap75','gap100','lateGain']}))
        for k in ['GALate','SALate']:
            if samples[terms[0][0]][p,s][k] is not None:pairs[-1][k]=get(k)
    v=np.array([r['diff'] for r in pairs]).reshape(8,-1)
    def interval(n,confidence):
        rng=np.random.default_rng(12222026)
        values=sum(rng.choice(a,(n,len(a))).mean(axis=1) for a in v)/8
        return list(np.quantile(values,[(1-confidence)/2,(1+confidence)/2+confidence]))
    ci=interval(20000,.95)
    summary=dict(label=label,mean=float(v.mean()),median=float(np.median(v)),n=v.size,
        low=ci[0],high=ci[1],wins=int((v<0).sum()),ties=int((v==0).sum()),losses=int((v>0).sum()),
        reversal=sum(x['gap10']>0 and x['diff']<0 for x in pairs),effect=' '.join(f'{w:+}*{i}' for i,w in terms))
    if level>.95:
        summary['adjustedLow'],summary['adjustedHigh']=interval(100000 if primary else 20000,level)
    for j,p in enumerate(sorted(PROBLEMS)):
        summary[p]=v[j].mean()
        summary['omit_'+p]=np.delete(v,j,axis=0).mean()
    return summary,pairs

def comparisons(samples,plan,b,final):
    from design import canonical
    tests=[]
    def pair(n,e,w,cp):
        return [(uid(canonical(dict(N=n,e=e,b=w,cp=cp,rule=k))),s) for k,s in [('H',1),('R',-1)]]
    def minus(a,z):return a+[(i,-s) for i,s in z]
    if final:
        c=final['choices'][str(b)]['winners']
        for label,a,z in [('総合−FULL',c['overall'],plan['refs']['FULL']),('総合−調整SA',c['overall'],c['solo']),
                          ('純H−同帯無作為',c['pure'],c['pure_control']),('総合−調整済HなしGA',c['overall'],c['noH']),
                          ('適応−使用率固定',c['adaptive'],c['adaptive_control'])]:
            tests.append((label,[(a,1),(z,-1)],1-.05/6 if len(tests)<3 else .95,len(tests)<3))
        for i,controls in final['ablation'].items():
            for label,z in controls.items():tests.append((i+'−'+label,[(i,1),(z,-1)],.95,False))
    a=pair(320,8,4,0.)
    for j,terms in enumerate([a,minus(pair(320,4,4,0.),pair(160,4,4,0.)),minus(pair(320,8,4,.5),a),
                            minus(pair(320,8,4,.5),pair(160,8,4,.5))],1):
        tests.append((f'G0-{j}',terms,.9875 if b==S else .95,False))
    for n,e,w,c in product([160,320],[4,8],[4,8],[0.,.5]):
        tests.append((f'N{n} e{e} b{w} c{c}',pair(n,e,w,c),.95,False))
    results=[];raw=[]
    for k,t,l,primary in tests:
        if all(i in samples for i,w in t):
            summary,pairs=contrast(k,samples,t,l,primary)
            results.append(summary);raw.extend(pairs)
    return results,raw

def charts(out,plan,samples,means,final,b):
    cfg=plan['cfg']
    fig,axes=plt.subplots(1,2,figsize=(12,4.8),sharey=True)
    for cp,ax in zip([0.,.5],axes):
        for j,r in enumerate(['R','p50','H']):
            vals=[]
            for n,e in product([160,320],[4,8]):
                i=uid(canonical(dict(N=n,e=e,b=4,cp=cp,rule=r)))
                vals.append(means.get(i,{}).get('gap',np.nan))
            ax.plot(range(4),vals,'o-',lw=2,label=['同帯無作為','各枠50%','全対H'][j],color=[COLORS[1],COLORS[2],COLORS[0]][j])
        ax.set_xticks(range(4),['160 / 4','160 / 8','320 / 4','320 / 8'])
        ax.set_title('通常近傍' if not cp else 'クリティカル交換 50%')
        ax.set_xlabel('集団サイズ / 保存個体数')
    axes[0].set_ylabel('平均最良Gap（%）')
    axes[1].legend()
    save(out,fig,'g0')
    fig,axes=plt.subplots(2,1,figsize=(10.5,7.5),sharex=True)
    ids=dict(plan['refs'])
    if final:ids={'総合1位':final['choices'][str(b)]['winners']['overall'],**ids}
    for j,(label,i) in enumerate(list(ids.items())[:7]):
        if i not in samples:continue
        for ax,k in zip(axes,[1,2]):
            data=np.array([[np.nan if row[k] is None else float(row[k]) if k==2 else 100*(row[k]-x['opt'])/x['opt']
                            for row in x['curve']] for x in samples[i].values()])
            if np.isfinite(data).any():ax.plot(np.arange(1,101),np.mean(data,axis=0),label=label,color=COLORS[j%6],lw=1.8)
    axes[0].set_ylabel('最良Gap（%）');axes[1].set_ylabel('直近の集団H')
    axes[1].set_xlabel('予算消費割合（%）')
    if axes[0].lines:axes[0].legend(ncol=3)
    save(out,fig,'curves')
def generate(db,plan,b,stage,final=None):
    kind={'screen':'探索速報','final':'独立確認','time':'同一時間'}[stage]
    count={'screen':3,'final':30,'time':10}[stage]
    ids=list(final['configs']) if final else list(dict.fromkeys(plan['groups'][str(b)]['G0']+list(plan['refs'].values())))
    samples=collect(db,stage,b,count,ids)
    if not samples:return
    verify(stage=='screen' or len(samples)==len(ids),'確認結果が不足しています')
    out=OUTPUT/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_'+stage+'_'+str(b))
    out.mkdir(exist_ok=False,parents=True)
    summaries=[];trials=[];curves=[];schedules=[]
    for i,v in samples.items():
        summaries.extend(describe(i,v))
        for (p,s),x in v.items():
            trial={k:z for k,z in x.items() if not isinstance(z,(dict,list))}
            trial['childStats']=json.dumps(x['childStats'])
            trials.append(trial)
            curves.append(dict(id=i,problem=p,seed=s,curve=json.dumps(x['curve']),updates=json.dumps(x['updates']),starts=json.dumps(x['starts'])))
            schedule=decoded(p,x['chromosome'])
            verify(max(z[-1] for z in schedule)==x['score'],'工程表の再計算が不一致')
            schedules.append(dict(id=i,problem=p,seed=s,schedule=json.dumps(schedule),chromosome=json.dumps(x['chromosome'])))
    table(out/'trials.csv.gz',trials)
    table(out/'curves.csv.gz',curves)
    table(out/'schedules.csv.gz',schedules)
    table(out/'summary.csv.gz',summaries)
    old=read(OUT/'old_pairs.json')['rows']
    table(out/'previous_reversals.csv.gz',old)
    diffs,pairs=comparisons(samples,plan,b,final if stage=='final' else None)
    table(out/'effects.csv.gz',diffs);table(out/'pairs.csv.gz',pairs)
    means={r['id']:r for r in summaries if r['problem']=='ALL'}
    charts(out,plan,samples,means,final,b)
    cfg=plan['cfg']
    dump(out/'configs.json',{i:cfg[i] for i in samples})
    titles={v:k for k,v in plan['refs'].items()}
    def label(i):
        if i in titles:return titles[i]
        c=cfg[i]
        if c.get('solo'):return '単独SA '+i[:6]
        r={'p50':'各枠50%','H':'全対H','R':'無作為'}.get(c['rule'],c['rule'])
        return f"集団{c['N']} 保存{c['e']} 幅{c['widths'][0] if c['widths'] else 0} {r} CP{c.get('cp',0)}"
    ranked=sorted(means,key=lambda i:(means[i]['gap'],max(x['gap'] for x in summaries if x['id']==i and x['problem']!='ALL'),i))
    budget=('3秒' if b==S else '30秒') if stage=='time' else ('10万評価' if b==S else '100万評価')
    lines=[f'# JSSP {kind}　{budget}',f'{len(samples)}設定 × 8問 × {count} seed。全{len(trials):,}試行。']
    if final:
        win=final['choices'][str(b)]['winners']
        lines+=['## 凍結済み設定']+[f"{k}  {v}   {json.dumps(cfg[v],ensure_ascii=False)}" for k,v in win.items()]
    else:
        lines+=['G0と常設対照のうち全8問・3 seedが揃ったものを掲載する。独立追試前であり、推奨設定は未確定。']
    lines+=['## 設定別の平均Gap','|選抜条件|設定ID|Gap %|集団H|平均秒|','|---|---|---:|---:|---:|']
    for i in ranked:
        r=means[i]
        lines.append(f"|{label(i)}|{i}|{r['gap']:.4f}|{r['H']:.4f}|{r['seconds']:.3f}|")
    lines+=['## 対応差','差は前者−後者のポイント数。負は改善。Nの行は全対H−同帯無作為。CPはクリティカル交換を試みる確率。8問固定、問題内で対応seedを復元抽出して20,000反復。探索の区間は記述用。',
      'G0-1は320・保存8・幅4・通常近傍でのH効果。G0-2は保存4・幅4の通常近傍で集団320と160のH効果の差。G0-3はG0-1の混合近傍と通常近傍の差。G0-4は保存8・幅4の混合近傍で集団320と160のH効果の差。交互作用の勝敗列は差の差が負・ゼロ・正の組数。',
      '|比較|平均差|95%区間|補正区間|勝 / 同 / 敗|10%負→最終勝|','|---|---:|---:|---:|---:|---:|']
    for r in diffs:
        adjusted=f"[{r['adjustedLow']:.3f}, {r['adjustedHigh']:.3f}]" if 'adjustedLow' in r else '—'
        lines.append(f"|{r['label']}|{r['mean']:+.3f}|[{r['low']:+.3f}, {r['high']:+.3f}]|{adjusted}|{r['wins']} / {r['ties']} / {r['losses']}|{r['reversal']}|")
    lines+=['G0の短期4比較は各98.75%区間。独立確認の主比較6本は各99.1667%区間、100,000反復。','## 問題別の平均Gap（%）',
            '|設定ID|'+'|'.join(PROBLEMS)+'|','|---|'+'---:|'*8]
    for i in ranked:
        d={x['problem']:x['gap'] for x in summaries if x['id']==i}
        lines.append('|'+i+'|'+'|'.join(f'{d[p]:.3f}' for p in PROBLEMS)+'|')
    lines+=['## 旧記録の逆転分析','12月22日の旧版、集団160・保存8・幅4・通常近傍の40組。新規試行と分けて集計した。10%で負けて最終で勝った組は16組。',
            '進捗10%、25%、50%、75%、100%のH−無作為は順に'+ '、'.join(f"{statistics.mean(r['D'+str(p)] for r in old):+.3f}" for p in [10,25,50,75,100])+'ポイント。',
            '後半の改善量は全対HでGA 0.305、SA 0.852ポイント、無作為でGA 0.119、SA 0.296ポイントだった。']
    lines+=['## 卒論で主張できる結果','上表はこの8問と使用seedでの実測値。対応差は同じ問題・seedの整数メイクスパンから計算した。','## 原因についての仮説',
            '多様な個体を残すことで後半の改善機会が変わる可能性がある。前回の後半改善量の差はGAとSAの両方に現れた。','## 今回のデータでは判断できない点',
            '未使用の問題への一般化と局所最適性は未検証。探索段階の順位は独立追試での優位を意味しない。']
    text='\n\n'.join(lines[:2])+'\n\n'+'\n'.join(lines[2:])
    (out/'results.md').write_text(text,encoding='utf8')
    config_text=json.dumps({i:cfg[i] for i in ranked},ensure_ascii=False,indent=1)
    (out/'GPT_handoff.txt').write_text(text+'\n\n全設定\n'+config_text+'\n\n'+(OUT/'protocol.md').read_text(encoding='utf8')+
        '\n\n実装版 '+BINARY+'\n試行別整数値は trials.csv.gz。工程表はジョブ・工程・機械・開始・終了順。curveは評価数、最良値、集団H、種類数割合、世代数。',encoding='utf8')
    import markdown
    body=markdown.markdown(text,extensions=['tables'])
    figures=''.join('<img alt="'+k+'" src="data:image/png;base64,'+base64.b64encode((out/(k+'.png')).read_bytes()).decode()+'">' for k in ['g0','curves'])
    body=body.replace('<h2>設定別の平均Gap',figures+'<h2>設定別の平均Gap')
    page='<!doctype html><html lang="ja"><meta charset="utf-8"><title>JSSP '+kind+' '+budget+'</title><style>body{max-width:1150px;margin:30px auto;padding:0 3%;font:16px/1.7 Meiryo,sans-serif;color:#15334a}img{width:100%}table{display:block;overflow:auto;border-collapse:collapse;font-size:14px}td,th{white-space:nowrap;border-bottom:1px solid #ccdce4;padding:6px 10px;text-align:right}td:first-child{text-align:left}th{background:#edf6fa}tr:hover{background:#ecf8f6}h2{margin-top:2em}</style>'+body+'</html>'
    (out/'index.html').write_text(page,encoding='utf8')
    with zipfile.ZipFile(out/'GPT.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in out.iterdir():
            if p.suffix in ('.txt','.gz','.json','.md','.png'):z.write(p,p.name)
        for p in [OUT/'inputs.json',OUT/'protocol.md',OUT/'checks.json']:z.write(p,p.name)
    print(out,flush=True)
    return out

def diagnostics(db,fixed):
    folder=OUT/'replay_detail'
    folder.mkdir(exist_ok=True)
    for b in [S,L]:
        for i,c in fixed['configs'].items():
            for p,s,data in db.execute("select p,seed,log from jobs where stage='final' and id=? and budget=? and seed<?",(i,b,SEEDS['final']+5)):
                path=folder/f'{b}_{i}_{p}_{s}.json.gz'
                if path.exists():continue
                x=invoke(c,p,s,b,detail=True)
                old=json.loads(zlib.decompress(data))
                verify([r[:3] for r in x['updates']]==[r[:3] for r in old['updates']] and x['chromosome']==old['chromosome'],'詳細再生が不一致です')
                tmp=path.with_suffix('.tmp')
                with gzip.open(tmp,'wt',encoding='utf8',compresslevel=3) as f:json.dump(x,f,separators=(',',':'))
                tmp.rename(path)

def report(db,plan,fixed,timed=False):
    for b in (S,L):generate(db,plan,b,'time' if timed else 'final',fixed)
if __name__=='__main__':
    database=connect()
    current=read(OUT/'plan.json')
    for budget in [S,L]:generate(database,current,budget,'screen')
