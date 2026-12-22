"""JSSP実験の確認試験、評価数と時間の推移を描画する。"""
import csv
from collections import defaultdict
from dec17_figures import (plt,np,rows,save,values,BLUE,ORANGE,GREY,TEAL,COLORS,INK,DIR,read)
CAPTION='確認8問 × 各15 seed（2026121800～14）｜ 各100,001評価　　差は左の方式 − 右の方式（負で改善）'
def comparison(a,stage):
    d=rows(a)
    fig,(score,effect)=plt.subplots(1,2,figsize=(14,8),gridspec_kw={'width_ratios':[1,1.4]})
    keys=sorted(d,key=lambda k:d[k]['gap'])
    ys=np.arange(len(keys))
    gaps=values(d,keys,'gap')
    score.barh(ys,gaps,color=[BLUE if k=='FULL' else ORANGE if k.startswith('SA') else TEAL if k in ['TUNED','CONT','RESET','FULL-noH','R160'] else GREY for k in keys])
    score.set_yticks(ys,keys)
    score.set_xlim(0,max(gaps)*1.23)
    for i,x in enumerate(gaps):
        score.text(x+.13,i,f'{x:.3f}',va='center',fontsize=10)
    score.invert_yaxis()
    score.set_title('最終Gap（%）　小さいほど良い')
    pairs=[('FULL','H'),('FULL','TUNED'),('FULL','FULL-noH'),('FULL','SA'),('FULL','SA-STRUCT'),
           ('TUNED','H'),('TUNED','R160'),('D','A'),('CONT','RESET'),('SA-STRUCT','SA')]
    effect.axvline(0,color=GREY,lw=1)
    for i,(x,y) in enumerate(pairs):
        r=next(r for r in a['comparisons'] if (r['new'],r['base'],r['problem'])==(x,y,'ALL'))
        color=BLUE if r['high']<0 else ORANGE if r['low']>0 else GREY
        effect.plot([r['low'],r['high']],[i,i],color=color,lw=2.5)
        effect.scatter(r['diff'],i,color=color,s=45)
        effect.text(r['high']+.13,i,f"{r['diff']:+.3f}",va='center',size=10)
    effect.set_yticks(range(len(pairs)),[x+' − '+y for x,y in pairs])
    effect.set_xlim(right=effect.get_xlim()[1]+1.15)
    effect.invert_yaxis()
    effect.set_title('対応平均差と95%区間（ポイント）')
    save(fig,stage,'confirmation','確認実験　集団サイズ・継続・近傍・H選抜の寄与',CAPTION)

def by_problem(a,stage):
    pairs=[('FULL','H'),('FULL','TUNED'),('FULL','FULL-noH'),('FULL','SA')]
    fig,axes=plt.subplots(1,4,figsize=(15,6.6),sharey=True)
    names=['ta10js','la23','la29','dmu08','ta20js','ta18js','yn3','ta22js','ALL']
    for ax,(x,y) in zip(axes,pairs):
        ax.axvline(0,color=GREY,lw=1)
        ax.axhspan(7.6,8.4,color='#e4f1f6')
        for i,n in enumerate(names):
            r=next(r for r in a['comparisons'] if (r['new'],r['base'],r['problem'])==(x,y,n))
            color=BLUE if r['diff']<0 else ORANGE
            ax.plot([r['low'],r['high']],[i,i],color=color,lw=2)
            ax.scatter(r['diff'],i,color=color,s=30)
        ax.set_yticks(range(len(names)),names[:-1]+['8問平均'])
        ax.set_title(f'{x} − {y}',fontsize=12)
        ax.set_xlabel('差（ポイント）')
        ax.set_ylim(8.5,-.6)
    save(fig,stage,'problems','問題別の対応平均差と95%区間　各図の横軸範囲は異なる',CAPTION)

SCENARIOS={'confirm':'確認8問 × 15 seed（2026121800～14）・100,001評価',
           'long':'開発4問 × 2 seed（2026121900～01）・1,000,001評価',
           'time':'開発4問 × 2 seed（2026122000～01）・3秒・1並列',
           'holdout':'留保4問 × 5 seed（2026122100～04）・100,001評価'}

def anytime(data,stage):
    fig,axes=plt.subplots(2,2,figsize=(14,9))
    for ax,(label,title) in zip(axes.flat,SCENARIOS.items()):
        for i,name in enumerate(['FULL','FULL-noH','TUNED','SA','SA-STRUCT','H']):
            series=[r for r in data[label]['curves'] if r['name']==name]
            ax.plot([r['x'] if label=='time' else r['x']/10000 for r in series],
                    [r['gap'] for r in series],color=COLORS[i],label=name,ls=['-','--','-.','-','--',':'][i],
                    lw=2 if i in (0,3) else 1.5)
        ax.set_title(title,fontsize=11)
        ax.set_xlabel('秒' if label=='time' else '総評価数（万）')
        ax.set_ylabel('最良Gap（%）')
    axes[0,0].legend(ncol=2,fontsize=9)
    save(fig,stage,'anytime','探索予算の2%ごとに見た最良Gap','各パネルは別々の試行。固定時間では時間を横軸にし、単独SAは試行ごとの上限に合わせて冷却した。')
    # Hは観測された世代の評価番号で示す。直前値の繰越による初期値のずれを避ける。
    folder=DIR/'confirm'
    observations=defaultdict(list)
    for task in read(folder/'manifest.json')['tasks']:
        if task['name'] in ('H','R','A','D','TUNED','CONT','FULL','FULL-noH'):
            for row in read(folder/(task['id']+'.json'))['history']:
                observations[task['name'],row[0]].append(row[3])
    with (stage/'entropy_samples.csv').open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['name','evaluation','n','H'])
        for (name,evaluation),points in sorted(observations.items()):
            if len(points)!=120:
                raise ValueError('集団Hの観測数がそろっていません')
            writer.writerow([name,evaluation,len(points),np.mean(points)])
    fig,axes=plt.subplots(1,2,figsize=(13,6),sharey=True)
    for i,name in enumerate(['H','R','A','D','TUNED','CONT','FULL','FULL-noH']):
        series=sorted((ev,np.mean(v)) for (key,ev),v in observations.items() if key==name)
        ax=axes[i//4]
        ax.plot([x/10000 for x,y in series],[y for x,y in series],label=name,color=COLORS[i%4])
        ax.set_xlabel('総評価数（万）')
        ax.set_ylabel('全対集団H')
        ax.set_title('集団40' if i<4 else '集団160')
        ax.legend()
    save(fig,stage,'entropy','集団全体の機械順序エントロピーの推移','確認8問 × 15 seed（2026121800～14）・100,001評価。観測した完了世代の評価数で集計。単独SAの集団Hは未定義。')

def costs(data,stage):
    fig,axes=plt.subplots(1,2,figsize=(13,6))
    names=['H','TUNED','FULL','FULL-noH','SA','SA-STRUCT']
    for i,label in enumerate(['confirm','time']):
        ax=axes[i]
        d=rows(data[label])
        x=np.arange(len(names))
        left=np.zeros(len(x))
        for k,color,title in [('decode_seconds',BLUE,'復号'),('selection_seconds',TEAL,'エリート選抜'),('cp_seconds',ORANGE,'SAの構造計算'),('other',GREY,'その他')]:
            vals=np.array(values(d,names,'seconds'))-left if k=='other' else np.array(values(d,names,k))
            ax.barh(x,vals,left=left,color=color,label=title)
            left+=vals
        ax.set_yticks(x,names)
        ax.set_xlabel('1試行の平均探索秒数')
        ax.invert_yaxis()
        ax.set_title(['100,001評価・12並列','3秒・1並列'][i])
    axes[0].legend(loc='upper center',bbox_to_anchor=(.5,-.13),ncol=2,fontsize=10)
    save(fig,stage,'costs','探索時間の内訳　並列度が異なるため図内で比較','左は確認8問 × 15 seed（2026121800～14）。右は開発4問 × 2 seed（2026122000～01）。その他は交叉・変異・受理・観測等。')
