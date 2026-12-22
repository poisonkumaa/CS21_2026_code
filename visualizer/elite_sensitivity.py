"""大集団におけるエリート選抜の感度と新seedでの再確認。"""
from pathlib import Path
import sys, base64, webbrowser

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent/'scripts')]
from dec17_figures import DIR, read, plt, dated_report, save, BLUE, GREY, TEAL, ORANGE, INK
from elite_plan import key
from cli_ja import JapaneseArgumentParser

LABELS={'H':'全対H','R':'同帯ランダム','Top':'上位順','CP':'クリティカル辺','Mix':'H＋クリティカル辺'}
COLORS=[BLUE,GREY,ORANGE,TEAL,'#9054a2']
SIZES=(160,320)
def index(data,problem='ALL'):
    return {r['name']:r for r in data['rows'] if r['problem']==problem}

def diff(data,a,b,p='ALL'):
    for r in data['diffs']:
        if r['problem']!=p: continue
        if (r['new'],r['base'])==(a,b): return r
        if (r['new'],r['base'])==(b,a):
            return dict(r,new=a,base=b,diff=-r['diff'],low=-r['high'],high=-r['low'],wins=r['losses'],losses=r['wins'])
    raise ValueError(f'{a}と{b}の対応差がありません。')

def plots(out,g,v):
    rows=index(g)
    fig,axes=plt.subplots(1,2,figsize=(12,5.2),sharey=True)
    for n,ax in zip(SIZES,axes):
        counts=[e for e in (4,8,16,32,64) if e<=n//5]
        for k,col,m in zip(LABELS,COLORS,'osD^P'):
            xy=[(i,rows[key(n,e,k)]['gap']) for i,e in enumerate(counts) if key(n,e,k) in rows]
            ax.plot(*zip(*xy),color=col,label=LABELS[k],marker=m,ms=7,linewidth=2,ls='--' if k in ('CP','Mix') else '-')
        ax.set_xticks(range(len(counts)),[f'{e}個体\n{100*e/n:g}%' for e in counts])
        ax.set_title(f'集団 {n} 個体',pad=10)
        ax.grid(axis='x',visible=False)
        ax.margins(y=.15)
    axes[0].set_ylabel('最終の平均最良 Gap（%） ↓')
    axes[1].legend(loc='best',fontsize=9,frameon=True,edgecolor='none')
    save(fig,out,'selection','保存する個体数と選抜方法による解品質の違い',
         '探索  ｜  4問 × 5 seed、100,001評価。上位順の帯幅は1、他は4。破線の2方式は保存8・16のみ。')
    fig,axes=plt.subplots(1,2,figsize=(12,5.6),sharey=True)
    problems=v['sets']['ALL']+['ALL']
    for n,ax in zip(SIZES,axes):
        e=v['chosen'][str(n)]
        a=key(n,e,'H')
        ax.axvline(0,color=INK,lw=1)
        ax.axhline(7.5,color='#b2c3cd',lw=1)
        for i,p in enumerate(problems):
            d=diff(v,a,key(n,4,'H'),p)
            col=BLUE if d['diff']<0 else ORANGE
            ax.plot([d['low'],d['high']],[i,i],color=col,lw=2)
            ax.scatter(d['diff'],i,color=col,s=65 if p=='ALL' else 35,marker='D' if p=='ALL' else 'o')
        ax.set_title(f'集団 {n}  ｜  保存{e} − 保存4',pad=10)
        ax.set_xlabel('← 増員で改善　　Gap差（ポイント）　　増員で悪化 →')
        ax.set_yticks(range(len(problems)),problems[:-1]+['8問平均'])
        ax.grid(axis='y',visible=False)
    axes[0].invert_yaxis()
    lim=max(abs(t) for ax in axes for t in ax.get_xlim())
    for ax in axes: ax.set_xlim(-lim,lim)
    save(fig,out,'verify','全対Hで保存数を増やす効果は、問題によってどう変わるか',
         '確認  ｜  新しい5 seedの対応差。横線は問題内でseedを再標本化した95%区間。各パネルの帯幅は4。')
    fig,axes=plt.subplots(1,2,figsize=(11.8,4.7),sharey=True)
    for n,ax in zip(SIZES,axes):
        for k,col in zip(['H','R'],COLORS):
            ys=[rows[key(n,e,k,b)]['gap'] for e,b in [(4,20),(16,4),(31,2)]]
            ax.plot(range(3),ys,'o-',lw=2,color=col,label=LABELS[k])
            for i,y in enumerate(ys):
                ax.annotate(f'{y:.2f}',(i,y),xytext=(0,9 if k=='H' else -17),textcoords='offset points',ha='center',color=col)
        ax.set_xticks(range(3),['4個体\n幅20','16個体\n幅4','31個体\n幅2'])
        ax.set_title(f'集団 {n} 個体',pad=10)
        ax.margins(x=.13,y=.26)
        ax.grid(axis='x',visible=False)
    axes[0].set_ylabel('最終の平均最良 Gap（%） ↓')
    axes[1].legend(loc='best',fontsize=9)
    save(fig,out,'cutoff','候補を上位61位までにそろえた比較',
         '探索  ｜  4問 × 5 seed。保存数を増やすほど1枠あたりの選択肢が減る。横軸は3条件を等間隔で表示。')

def tab(head,lines):
    return ('<div class="scroll"><table><thead><tr>'+''.join(f'<th>{h}</th>' for h in head)+'</tr></thead><tbody>'
            +''.join('<tr>'+''.join(f'<td>{c}</td>' for c in line)+'</tr>' for line in lines)+'</tbody></table></div>')

def matrix(data):
    def method(x):
        return next(k for k in LABELS if '-'+k in x['name'])
    def row(x):
        return [x['N'],x['e'],f"{x['ratio']:g}%",LABELS[method(x)],x['b'],x['cutoff'],f"<b>{x['gap']:.3f}</b>",
                f"{x['H']:.4f}",f"{x['child_gap']:.2f}",f"{100*x['parent_win']:.2f}",f"{x['complete']:.0f}",
                f"{x['sa']:.0f}",f"{x['selection_seconds']:.3f}",f"{x['seconds']:.2f}"]
    return tab(['集団','保存','割合','選抜方法','幅','最下位候補','Gap %','集団H','子Gap %','親超え %','完了世代','SA評価','選抜秒','総秒'],
               [row(x) for x in sorted(index(data).values(),key=lambda r:(r['N'],r['e'],r['b'],method(r)))])

def pair_table(v):
    lines=[]
    for n in SIZES:
        e=v['chosen'][str(n)]
        a=key(n,e,'H')
        for k,c in [('H',4),('R',e),('Top',e)]:
            b=key(n,c,k)
            d=diff(v,a,b)
            lines.append([n,f'全対H {e} vs {LABELS[k]} {c}',f"{d['diff']:+.3f}",f"[{d['low']:+.3f}, {d['high']:+.3f}]",
                          f"{d['wins']} / {d['ties']} / {d['losses']}",
                          *[f"{diff(v,a,b,p)['diff']:+.3f}" for p in ('OLD','OTHER')]])
    return tab(['集団','前者 vs 後者','差','95%区間','勝 / 同 / 敗','探索と共通4問','残り4問'],lines)

def embed(path):
    return base64.b64encode(path.read_bytes()).decode('ascii')

def page(out,g,v):
    def image(file,alt):
        return f'<img src="data:image/png;base64,{embed(out/(file+".png"))}" alt="{alt}">'
    csvs=''.join(f'<a download="{stage}_{stem}.csv" href="data:text/csv;base64,{embed(DIR/("analysis_elite_"+stage)/(stem+".csv"))}">{name}・{label}</a>'
                for stage,name in [('grid','探索'),('verify','確認')]
                for stem,label in [('summary','条件別'),('trials','試行別'),('comparisons','対応差'),('pairs','全対応組')])
    times=[read(DIR/('elite_'+s)/'summary.json')['wall'] for s in ('grid','verify')]

    body=f"""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>大集団のエリート保存実験</title>
<style>body{{max-width:1100px;margin:auto;padding:32px 4%;font:16px/1.7 Meiryo,sans-serif;color:#183345}}h1,h2{{line-height:1.45}}img{{width:100%;height:auto}}.scroll{{overflow:auto}}table{{border-collapse:collapse;font-size:14px}}th,td{{padding:5px 9px;white-space:nowrap;text-align:right;border-bottom:1px solid #cfdae0}}th{{background:#eef4f7}}summary{{cursor:pointer;font-weight:bold;padding:12px 0}}a{{display:inline-block;margin:5px 16px 4px 0;color:#12689c}}</style>
<h1>集団サイズとエリートの保存数は、解品質にどう影響するか</h1>
<p>GA＋周期SAで4〜64個体を保存し、43条件を4問で比較した。各集団サイズで、全対H・帯幅4・保存数5以上の候補から平均Gapが最小になる条件を選ぶと、いずれも保存8になった。集団320の探索では保存4の方が良かったため、保存4も両集団で確認した。</p>
<h2>新しいseedによる8問での確認</h2><p>全対Hで保存数を4から8に増やしたとき、平均Gapの差は集団160で+0.129ポイント、集団320で−0.040ポイントだった。どちらの95%区間も0を含む。保存8で同じ候補帯を使うと、集団160で全対Hはランダムより平均0.546ポイント改善した。集団320ではランダムが平均0.226ポイント良く、区間は0を含む。</p>
{image('verify','8問それぞれの保存8と4の対応差と95%区間')}{pair_table(v)}
<p>Gapは既知最適メイクスパンを何%上回ったかを表す。低い方が良い。各問題で同じ5 seedを対応させ、8問を等重みで平均した。95%区間は問題を固定し、問題内の対応seedを2万回復元抽出したパーセンタイル区間。比較数による補正は行っていない。</p>
<h2>保存割合と集団の多様性</h2>{image('selection','保存割合と選抜法の探索比較')}
<p>集団320の全対Hで保存4から64に増やすと、集団Hは0.126から0.282へ上昇した。一方、生成した子の平均Gapは16.18%から24.30%へ、探索中の最良解の最終Gapは4.66%から7.90%へ上昇した。より異なる機械順序を残すほど、交叉・変異後の子の品質低下が負担になるという解釈と整合する。候補の順位、世代数、1世代の子数も同時に変わる。</p>
{image('cutoff','選抜候補を上位61位までにそろえた比較')}<p>全対Hでは上位61位にそろえても保存4より31の平均Gapが大きかった。最下位候補の順位を固定した場合にも差が残る。保存31では1枠で比較できる候補が2個体に減る。</p>
<h2>実験条件と記録</h2><p>最良1個体を保存し、残りはメイクスパン順に連続する帯から1個体ずつ選ぶ。全対Hは保存集団に追加したときに機械上の全作業対の順序エントロピーが最大になる個体を選ぶ。クリティカル辺は、候補のクリティカルパス上の機械辺のうち、既に保存した個体にない辺の割合で選ぶ。混合方式は帯内で正規化した両指標を等重みとした。上位順は帯幅1。同帯ランダムは各帯から一様に選ぶ。</p>
<p>1試行100,001評価。親は集団全体からトーナメント3で選び、交叉率0.9・変異率0.2。子が累積360個ずつ増えるたびに、世代交代後の最良個体に200評価のSAを適用する。探索860試行のうち120試行は設定・バイナリが一致する過去ログ。新規740試行の実行時間は{times[0]:.1f}秒、確認320試行は{times[1]:.1f}秒（各12並列）。各表の総秒は負荷を含むソルバー実測時間の平均。</p>
<details open><summary>確認8条件の集計</summary>{matrix(v)}</details><details><summary>探索43条件の集計</summary>{matrix(g)}</details>
<h2>データを保存</h2><p>試行別CSVには元バッチ名・実行ID・seed・計算時間・評価数別の途中Gapを収録。</p>{csvs}</html>"""
    (out/'index.html').write_text(body,encoding='utf8')

def main(argv=None):
    parser=JapaneseArgumentParser(description='エリート保存実験の図と集計を保存します。')
    parser.add_argument('--open',action='store_true',help='保存後にブラウザで開きます。')
    args=parser.parse_args(argv)
    grid=read(DIR/'analysis_elite_grid/analysis.json')
    confirm=read(DIR/'analysis_elite_verify/analysis.json')
    with dated_report(HERE/'output/elite_sensitivity','elite',first_export=False) as (out,target):
        plots(out,grid,confirm)
        page(out,grid,confirm)
    print(f'エリート保存実験の図と集計を保存しました。{target / "index.html"}')
    if args.open: webbrowser.open((target/'index.html').as_uri())
    return 0

if __name__=='__main__': sys.exit(main())
