"""12月17日実験の集計を1つのオフラインHTMLと発表用図にする。"""
from pathlib import Path
from statistics import mean
import base64,csv,html,json,sys
from io import BytesIO
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle
import numpy as np
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT/'scripts/dec17'))
from run import DIR,CFG,read,read_instance,SCHEMA
from report_records import dated_report
from friday_critical_paths.analyze import evaluate

OUT=HERE/'output/dec17_study'
BLUE='#12689c'
GREY='#647481'
ORANGE='#bd551a'
TEAL='#00776c'
INK='#172f43'
COLORS=[BLUE,GREY,TEAL,ORANGE,'#684696','#8f4339','#439db2']
font=next(f for f in ['Meiryo','Yu Gothic','Noto Sans CJK JP','MS Gothic'] if f in {x.name for x in font_manager.fontManager.ttflist})
plt.rcParams.update({'font.family':[font,'DejaVu Sans'],'font.size':11,'axes.spines.right':False,
                     'axes.spines.top':False,'axes.spines.left':False,'axes.edgecolor':'#c2cfd5',
                     'axes.labelcolor':INK,'text.color':INK,'axes.titleweight':'bold','axes.titlelocation':'left',
                     'axes.axisbelow':True,'axes.grid':True,'grid.color':'#e5ebef','legend.frameon':False,
                     'axes.unicode_minus':False,'figure.dpi':110})

def save(fig,stage,stem,title,note):
    fig.suptitle(title,fontsize=18,fontweight='bold',x=.04,y=.985,ha='left')
    fig.tight_layout(rect=[.025,.06,.98,.922],h_pad=2,w_pad=2)
    fig.text(.04,.018,note,fontsize=10,color=GREY)
    fig.savefig(stage/(stem+'.png'),dpi=155,facecolor='white')
    plt.close(fig)

def rows(a):
    return {r['name']:r for r in a['rows'] if r['problem']=='ALL'}

def trial(a,name,problem='ta20js',seed=2026121700):
    for batch in a['batches']:
        folder=DIR/batch
        for t in read(folder/'manifest.json')['tasks']:
            if (t['name'],t['problem'],t['seed'])==(name,problem,seed):
                return read(folder/(t['id']+'.json'))
    raise ValueError('対象試行を特定できません')

def values(d,names,key,mult=1):
    return [d[n][key]*mult if d[n][key] is not None else np.nan for n in names]

def abs_intervals(a,names):
    groups={n:{} for n in names}
    with (DIR/'analysis_screen/trials.csv').open(encoding='utf-8-sig') as stream:
        for r in csv.DictReader(stream):
            groups[r['name']].setdefault(r['problem'],[]).append(float(r['gap']))
    rng=np.random.default_rng(1217)
    intervals={}
    for name,group in groups.items():
        data=np.array(list(group.values()))
        boot=sum(rng.choice(x,(20000,len(x))).mean(axis=1) for x in data)/len(data)
        intervals[name]=np.abs(np.quantile(boot,[.025,.975])-data.mean())
    return intervals

PILOT='開発4問 × 5 seed（2026121700～04）｜ 各100,001評価　　H＝全対H、R＝同順位帯ランダム'
def ga_figures(a,stage):
    d=rows(a)
    intervals=abs_intervals(a,list(d))
    with (stage/'gap_intervals.csv').open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['name','gap','low','high'])
        for k,(lo,hi) in intervals.items():
            writer.writerow([k,d[k]['gap'],d[k]['gap']-lo,d[k]['gap']+hi])
    def draw(ax,names,labels,color,label):
        ax.errorbar(range(len(names)),values(d,names,'gap'),yerr=np.array([intervals[n] for n in names]).T,
                    color=color,lw=2,marker='o',capsize=3,label=label)
        ax.set_xticks(range(len(labels)),labels)
    fig,axes=plt.subplots(2,2,figsize=(12,8))
    for i,prefix in enumerate(['GA-','']):
        sizes=[20,40,80,160]+([320] if not prefix else [])
        for s,color in [('H',BLUE),('R',GREY)]:
            names=[prefix+s+('' if n==40 else str(n)) for n in sizes]
            draw(axes[0,i],names,sizes,color,s)
            axes[1,i].plot(range(len(sizes)),values(d,names,'parent_win',100),marker='o',color=color,label=s)
        axes[1,i].set_xticks(range(len(sizes)),sizes)
        axes[0,i].set_title(('GAのみ' if prefix else 'GA＋SA（子360評価ごとに200近傍）')+'　最終Gap（%）')
        axes[1,i].set_title('良い方の親を上回った子の割合（%）')
        axes[1,i].set_xlabel('集団サイズ N')
        axes[0,i].legend()
    save(fig,stage,'population','集団サイズと子の改善率',PILOT+'　｜　縦線は平均の95%区間')
    for stem,settings in [('sensitivity',[('e','保存数',[2,4,8],4),('b','順位帯幅',[1,2,4,8],4),
                   ('tournament','トーナメント人数',[2,3,5],3),('cross','交叉率',[0,.5,.9,1],.9),
                   ('mutation','突然変異率',[.05,.1,.2,.4,.8],.2)] )]:
        fig,axes=plt.subplots(2,3,figsize=(14,8))
        for ax,(key,title,choices,base) in zip(axes.flat,settings):
            for s,color in [('H',BLUE),('R',GREY)]:
                names=[s if x==base else 'H-b1' if key=='b' and x==1 else f'{s}-{key}{x}' for x in choices]
                draw(ax,names,choices,color,s)
            ax.set_title(title)
        axes.flat[0].legend()
        ax=axes.flat[-1]
        for s,color in [('H',BLUE),('R',GREY)]:
            names=[s+'20',s,s+'80',s+'160',s+'320']
            ax.plot(range(5),values(d,names,'H'),marker='o',color=color)
        ax.set_xticks(range(5),[20,40,80,160,320])
        ax.set_title('集団サイズと平均集団H')
        save(fig,stage,stem,'GA＋SAのパラメータ感度　左上から5図は最終Gap（%）',PILOT+'　｜　縦線は平均の95%区間。帯幅1は共通')
    fig,axes=plt.subplots(2,2,figsize=(12,8))
    for ax,keys,labels,title in [
            (axes[0,0],['L100','H','L500','L1000','L2000'],[100,200,500,1000,2000],'1回の近傍数と最終Gap（%）'),
            (axes[0,1],['GA-H','H','P360','P840','P3240','SA'],['GA','35.7','50','70','90','SA'],'目標SA配分（%）と最終Gap（%）'),
            (axes[1,0],['Temp2','Temp5','H','Temp20','Temp50'],[2,5,10,20,50],'開始温度と最終Gap（%）')]:
        draw(ax,keys,labels,BLUE,'H')
        ax.set_title(title)
    ax=axes[1,1]
    keys=['GA-H','H','P360','P840','P3240','SA']
    ix=range(len(keys))
    ax.bar(ix,values(d,keys,'ga_records'),label='GAの子',color=BLUE)
    ax.bar(ix,values(d,keys,'sa_records'),bottom=values(d,keys,'ga_records'),label='SA',color=ORANGE)
    ax.set_xticks(ix,['GA','35.7','50','70','90','SA'])
    ax.set_title('目標SA配分（%）と全体最良の更新回数')
    ax.legend()
    save(fig,stage,'allocation','周期SAの分割と配分　N＝40、全対H選抜',PILOT+'　｜　端点はGAのみ・単独SA、縦線は95%区間')

def lineage(a,stage):
    fig,axes=plt.subplots(3,1,figsize=(12,9),gridspec_kw={'height_ratios':[1,1,1.3]})
    examples={}
    for key,color,label in [('H',GREY,'従来'),('A',ORANGE,'A　毎回リセット'),('D',BLUE,'D　完全継続')]:
        r=trial(a,key)
        examples[key]={k:r[k] for k in ('id','events','lives','seed','problem')}
        for i,ev in enumerate(r['events'][:23]):
            axes[0].plot(ev[2:4],ev[5:7],color=color,label=label if i==0 else None)
    ax=axes[0]
    ax.set_yscale('log')
    ax.set_title('最初の23回のSA　横軸は初期化からの総評価数、線の切れ目はGA')
    ax.set_ylabel('温度（対数）')
    ax.legend(ncol=3,fontsize=9,loc='lower left')
    ax=axes[1]
    events=examples['D']['events']
    for k,label,color in [(8,'SA現在解',ORANGE),(10,'GAに渡す系列最良解',BLUE)]:
        ax.plot([x[3] for x in events],[x[k] for x in events],color=color,label=label)
    ax.legend()
    ax.set_title('Dの各SA終了時のメイクスパン　横軸は総評価数')
    ax=axes[2]
    lives=sorted(examples['D']['lives'],key=lambda x:x[1])
    for i,(uid,birth,death,*_) in enumerate(lives):
        ax.hlines(i,birth,death if death>=0 else r['complete'],lw=4,color='#b8d8e6')
        ax.scatter([x[1] for x in events if x[0]==uid],[i for x in events if x[0]==uid],s=13,color=BLUE)
    ax.set_xscale('log')
    ax.set_yticks(range(len(lives)),[str(x[0]) for x in lives])
    ax.set_ylabel('個体ID')
    ax.set_xlabel('世代（対数）')
    ax.set_title('DでSAを受けた個体　線は生存区間、点はSAの呼び出し')
    save(fig,stage,'lineages','同じ個体にSAを再適用したときの温度と解','ta20js、seed 2026121700、100,001評価　｜　開発用の先頭seed。線は各SAの開始・終了温度を結ぶ')
    (stage/'lineage.json').write_text(json.dumps(examples),encoding='utf8')

def reconstruct(ops,seq):
    jobs=len(ops)
    m=len(ops[0])
    steps=[0]*jobs
    ready=[0]*jobs
    order=[[] for _ in range(m)]
    slots=[None]*len(seq)
    for j in seq:
        k=steps[j]
        steps[j]+=1
        machine,duration=ops[j][k]
        start=ready[j]
        i=0
        row=order[machine]
        while i<len(row) and start+duration>slots[row[i]][0]:
            start=max(start,slots[row[i]][1])
            i+=1
        u=j*m+k
        row.insert(i,u)
        slots[u]=(start,start+duration,machine)
        ready[j]=start+duration
    duration=[y-x for x,y,_ in slots]
    edges=[[u+1] if u%m!=m-1 else [] for u in range(len(seq))]
    makespan,es,topo,succ=evaluate(edges,order,duration)
    assert es==[x[0] for x in slots]
    tails=duration[:]
    for u in reversed(topo):
        tails[u]+=max((tails[v] for v in succ[u]),default=0)
    cp=[(u,v) for row in order for u,v in zip(row,row[1:]) if es[u]+duration[u]+tails[v]==makespan]
    operations=[u for u in topo if es[u]+tails[u]==makespan]
    return dict(slots=slots,critical=operations,edges=cp,cmax=makespan)

def gantt(a,stage):
    r=trial(a,'H-cp100','la23')
    info=read(DIR/'audit/audit.json')['instances']['la23']
    ops=read_instance(ROOT/info['path'])['operations']
    example=r['example']
    before,after=[reconstruct(ops,example[k]) for k in ('before','after')]
    u,v=example['edge']
    assert (u,v) in before['edges'] and after['slots'][u][0]>after['slots'][v][0]
    assert [before['cmax'],after['cmax']]==[example['old'],example['new']]
    fig,axes=plt.subplots(2,1,figsize=(14,8),sharex=True)
    for ax,frame,label in zip(axes,[before,after],['変更前','変更後']):
        for i,(x,y,m) in enumerate(frame['slots']):
            color=ORANGE if i in (u,v) else BLUE if i in frame['critical'] else '#dbe4e9'
            ax.add_patch(Rectangle((x,m-.35),y-x,.7,facecolor=color,edgecolor='white',lw=.5))
            if i in (u,v):
                ax.annotate('J'+str(i//len(ops[0])+1),((x+y)/2,m),xytext=(-15 if x<frame['slots'][v if i==u else u][0] else 15,18),
                    textcoords='offset points',color=ORANGE,weight='bold',ha='center',
                    arrowprops={'arrowstyle':'-','color':ORANGE,'lw':1})
        for x,y in frame['edges']:
            _,t,m=frame['slots'][x]
            ax.plot([t,t],[m-.41,m+.41],lw=1.2,color=INK)
        ax.set_xlim(0,max(before['cmax'],after['cmax'])*1.02)
        ax.set_ylim(len(ops[0])-.4,-.9)
        ax.set_yticks(range(len(ops[0])),['M'+str(i+1) for i in range(len(ops[0]))])
        ax.set_title(f"{label}　メイクスパン {frame['cmax']}　｜　クリティカル機械辺 {len(frame['edges'])} 本")
        ax.axvline(frame['cmax'],color=ORANGE,linestyle='--')
    axes[-1].set_xlabel('工程の開始・終了時刻')
    save(fig,stage,'gantt','実測例　橙は交換対象、青はほかの最長経路上の工程、黒線は最長経路上の機械辺',
         f"la23・H-cp100・seed 2026121700・100,001評価中の{example['evaluation']:,}評価目。反転して改善した最初の例。ジョブ・機械番号は1始まり。")
    (stage/'gantt.json').write_text(json.dumps(dict(raw=example,before=before,after=after)),encoding='utf8')

def mechanism(a,stage):
    d=rows(a)
    fig,axes=plt.subplots(2,2,figsize=(13,8))
    for ax,keys,key,mult,title in [
        (axes[0,0],['H','A','B','C','D','D-T1','D-T2','D-T4'],'gap',1,'継続条件と最終Gap（%）'),
        (axes[0,1],['H','A','B','C','D','D-T1','D-T2','D-T4'],'revisit',100,'同じ個体への再訪率（%）'),
        (axes[1,0],['R','H','SCP','Mix','MutCP'],'gap',1,'選抜・突然変異の変更と最終Gap（%）'),
        (axes[1,1],['SA','SA-cp50','SA-cp100','H','H-cp50','H-cp100'],'sa_improve',100,'SAの全提案に対する改善率（%）')]:
        y=values(d,keys,key,mult)
        ax.bar(range(len(keys)),y,color=[BLUE if k in ('H','D','SA') else TEAL if 'cp' in k else GREY for k in keys])
        ax.set_xticks(range(len(keys)),keys,rotation=15)
        ax.set_title(title)
        ax.set_ylim(0,max(y)*1.23)
        for i,x in enumerate(y): ax.text(i,x+max(y)*.03,f'{x:.2f}',ha='center',fontsize=9)
    save(fig,stage,'mechanisms','SA状態の継続とクリティカル構造の利用',PILOT+'　｜　cp50/100 は対象交換の指定確率（%）')
