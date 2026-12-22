"""順位帯実験のオフラインレポートと発表用の図。"""
from pathlib import Path
import base64
import csv
import json
import sys
import webbrowser
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE),str(HERE.parent/'scripts'),str(HERE.parent/'scripts/dec22')]
from dec17_figures import plt, save, dated_report, rows, BLUE, INK, GREY, TEAL, ORANGE
from cli_ja import JapaneseArgumentParser
from bands import DATA, SIZES, read, name
from variants import RULES
from compare import control

RULE_NAMES = {
    'quality':'H＋品質', 'near':'1%以内でH', 'mix':'各枠50%でH', 'early':'H → 無作為',
    'late':'無作為 → H', 'distance':'最小距離最大', 'unique':'重複回避',
    'tournament':'2者対戦', 'rank':'順位比例', 'cp':'クリティカル辺',
    'best':'各帯の先頭', 'worst':'各帯の末尾'
}
LAYOUT = {'asc':'上位を細かく','desc':'下位を細かく','fixed':'上位固定',
          'pool':'帯なし','shrink':'幅8 → 2','expand':'幅2 → 8'}

def title(k):
    method = k.split('-')[-1]
    if method=='top': return '上位順'
    if method in RULE_NAMES: return RULE_NAMES[method]
    if method[0] in 'HR':
        return ('全対H' if method[0]=='H' else '無作為')+'・幅'+method[1:]
    return LAYOUT[method[:-1]]+'・'+('H' if method[-1]=='H' else '無作為')

def layout(c):
    if 'bands' not in c:
        return '最良のみ' if c['e']==1 else f"幅{c['b']} × {c['e']-1}枠"
    b=c['bands']
    if b.get('pool'): return f"2〜{sum(b['widths'])+1}位から重複なし"
    if 'late' in b: return f"幅{b['widths'][0]} → 幅{b['late'][0]}"
    return '・'.join(map(str,b['widths']))

def matrix(out,screen):
    scores=rows(screen)
    variants=['top','H2','H4','H8','H16','H32','R2','R4','R8','R16','R32']
    labels=['上位順']+[('全対H' if k[0]=='H' else '無作為')+' '+k[1:] for k in variants[1:]]
    counts=[1,2,3,4,6,8,12,16]
    cmap=LinearSegmentedColormap.from_list('gap',['#107870','#d0ede5','#fff6e1','#e8b87d','#b65033'])
    cmap.set_bad('#f3f5f7')
    fig,axes=plt.subplots(1,2,figsize=(13.4,7.2))
    for ax,n in zip(axes,SIZES):
        values=np.array([[scores.get(name(n,e,k),{}).get('gap',np.nan) for e in counts] for k in variants])
        ax.grid(False)
        ax.imshow(values,cmap=cmap,vmin=4,vmax=10,aspect='auto')
        for (i,j),v in np.ndenumerate(values):
            if not np.isfinite(v): continue
            ax.text(j,i,f'{v:.2f}',ha='center',va='center',fontsize=10,color='white' if v<4.65 or v>9.35 else INK)
        ax.set_xticks(range(len(counts)),counts)
        ax.set_yticks(range(len(labels)),labels)
        ax.set_title(f'集団 {n} 個体',pad=12)
        ax.set_xlabel('保存個体数')
        ax.tick_params(length=0,pad=6)
    save(fig,out,'widths','保存数と順位帯の幅による最終Gapの変化（%）',
         '探索  ｜  4問 × 3 seed、100,001評価。緑ほど良い。行名の数値は帯幅。空欄は未計測または同一条件。')

def alternatives(out,screen):
    scores=rows(screen)
    methods=['H4','R4']+[a+k for a in LAYOUT for k in ['H','R']]+list(RULES)
    fig,axes=plt.subplots(1,2,figsize=(12.8,9.3),sharex=True,sharey=True)
    y=np.arange(len(methods))
    for ax,n in zip(axes,SIZES):
        for i in range(0,len(y),2): ax.axhspan(i-.5,i+.5,color='#f4f7f9',zorder=0)
        for e,color,offset,marker in [(4,BLUE,-.14,'o'),(8,ORANGE,.14,'D')]:
            gaps=[scores[name(n,e,m)]['gap'] for m in methods]
            ax.scatter(gaps,y+offset,color=color,s=32,marker=marker,label=f'保存{e}',zorder=3)
        ax.set_yticks(y,[title(name(n,4,m)) for m in methods],fontsize=10)
        ax.tick_params(axis='y',length=0,pad=10)
        ax.set_title(f'集団 {n} 個体',pad=10)
        ax.grid(axis='y',visible=False)
        ax.set_xlabel('平均最良 Gap（%）　← 小さいほど良い')
        ax.margins(y=.03)
    axes[0].invert_yaxis()
    axes[1].legend(loc='lower right',bbox_to_anchor=(1,1.005),ncol=2,fontsize=10)
    save(fig,out,'variants','順位帯の区切りと帯内の選び方を変えた比較',
         '探索  ｜  4問 × 3 seed。上位固定は保存4で上位3、保存8で上位4を確保する。各条件の候補範囲は一覧表に記載。')

def confirmation(out,data):
    stats=rows(data)
    diffs={(d['new'],d['base']):d for d in data['diffs'] if d['problem']=='ALL'}
    fig,axes=plt.subplots(1,2,figsize=(13.3,8.8),sharex=True)
    for ax,n in zip(axes,SIZES):
        base=name(n,4,'H4')
        methods=sorted([k for k,x in stats.items() if x['N']==n and k!=base],key=lambda k:stats[k]['gap'])
        ax.axvline(0,color=INK,lw=1)
        for i,k in enumerate(methods):
            d=diffs[k,base]
            color=TEAL if d['diff']<0 else ORANGE
            ax.plot([d['low'],d['high']],[i,i],color=color,lw=2)
            ax.scatter(d['diff'],i,color=color,s=48)
        ax.set_title(f'集団 {n} 個体　基準のGap {stats[base]["gap"]:.3f}%',pad=12)
        ax.set_yticks(range(len(methods)),[f"保存{stats[k]['e']}　{title(k)}" for k in methods],fontsize=10)
        ax.invert_yaxis()
        ax.grid(axis='y',visible=False)
        ax.margins(y=.14)
        ax.set_xlabel('← 改善　　Gap差（ポイント）　　悪化 →')
    save(fig,out,'confirm','従来の全対H（保存4・幅4）からの変化',
         '確認  ｜  8問 × 新しい5 seed。横線は問題を固定し、問題内で対応seedを復元抽出した95%区間。')

def embedded(path):
    return base64.b64encode(path.read_bytes()).decode('ascii')

def matched(out,data):
    stats=rows(data)
    fig,axes=plt.subplots(1,2,figsize=(12.8,5.2),sharey=True)
    for ax,n in zip(axes,SIZES):
        for code,label,color,marker in [('H','全対H',BLUE,'o'),('R','無作為',GREY,'s')]:
            keys=[name(n,4,code+width) for width in ['2','4','8']]+[name(n,4,'desc'+code)]
            values=[stats[k]['gap'] for k in keys]
            ax.plot(range(3),values[:3],lw=2,color=color)
            ax.scatter(range(4),values,marker=marker,label=label,color=color,s=58,zorder=3)
            for i,v in enumerate(values):
                other=keys[i].replace(code,'R' if code=='H' else 'H')
                above=(v,code)>(stats[other]['gap'],'R' if code=='H' else 'H')
                ax.annotate(f'{v:.2f}',(i,v),xytext=(-5 if code=='H' else 5,9 if above else -18),
                            textcoords='offset points',color=color,ha='center',fontsize=10)
        ax.axhline(stats[name(n,4,'top')]['gap'],ls='--',lw=1.5,color=ORANGE,label='上位4個体')
        ax.axvline(2.5,color='#c7d2df',lw=1)
        ax.set_title(f'集団 {n} 個体',pad=12)
        ax.set_xticks(range(4),['幅2\n上位7位','幅4\n上位13位','幅8\n上位25位','幅7・3・2\n上位13位'])
        ax.grid(axis='x',visible=False)
        ax.margins(y=.18,x=.12)
    axes[0].set_ylabel('最終の平均最良 Gap（%） ↓')
    axes[1].legend(loc='upper right',ncol=3,fontsize=9)
    save(fig,out,'matched','保存4で、候補の順位帯と選抜基準を変えた比較',
         '確認  ｜  8問 × 5 seed。幅7・3・2は2〜8位、9〜11位、12〜13位から各1個体。破線は上位4個体をそのまま保存。')

def progress(out):
    with (DATA/'confirm_curves.csv').open(encoding='utf-8-sig') as stream:
        points=list(csv.DictReader(stream))
    fig,axes=plt.subplots(3,2,figsize=(12.6,9.7),sharex=True,sharey='row')
    labels=['平均最良 Gap（%）','集団H','機械順序の種類数 / 集団（%）']
    for col,n in enumerate(SIZES):
        axes[0,col].set_title(f'集団 {n} 個体',pad=10)
        for e,k,color,style in [(4,'H4',BLUE,'-'),(4,'R4',GREY,'--'),(2,'top',TEAL,'-.'),(4,'top',ORANGE,'-')]:
            key=name(n,e,k)
            series=[x for x in points if x['name']==key]
            for ax,field in zip(axes[:,col],['gap','H','distinct_pct']):
                times=[float(x['evaluations' if field=='gap' else 'mean_snapshot_eval'])/10000 for x in series]
                ax.plot(times,[float(x[field]) for x in series],label=f'{title(key)}・保存{e}',
                        lw=2,color=color,linestyle=style)
        axes[2,col].set_xlabel('総評価回数（万）')
        axes[2,col].set_xticks(range(0,11,2))
    for ax,label in zip(axes[:,0],labels): ax.set_ylabel(label)
    axes[0,1].legend(fontsize=9,loc='upper right',ncol=2)
    save(fig,out,'progress','上位順と順位帯選抜で、集団と最良解はどう変わるか',
         '確認  ｜  8問 × 5 seed。Gapは評価時点の最良値。集団指標は各時点で直近の保存記録を使い、平均観測時点に表示。')
def compact(data):
    out=[]
    fields=['name','problem','N','e','gap','H','parent_gap','child_gap','parent_win','seconds',
            'gap_10000','gap_50000','complete','sa','selection_seconds']
    for r in data['rows']:
        k=r['name']
        c=data['configs'][k]
        out.append({**{f:r[f] for f in fields},'label':title(k),'layout':layout(c)})
    return out

def comparisons_html(data):
    stats=rows(data)
    diffs={(d['new'],d['base']):d for d in data['diffs'] if d['problem']=='ALL'}
    body=''
    for n in SIZES:
        for k in sorted((k for k,x in stats.items() if x['N']==n),key=lambda k:stats[k]['gap']):
            row=stats[k]
            baseline=name(n,4,'H4')
            d=diffs.get((k,baseline))
            if d:
                delta=f"{d['diff']:+.3f} ［{d['low']:+.3f}, {d['high']:+.3f}］"
                wins=f"{d['wins']} / {d['ties']} / {d['losses']}"
            else:
                delta='基準'
                wins='—'
            rand=control(k,data['configs'])
            other=diffs.get((k,rand))
            random_delta=f"{other['diff']:+.3f} ［{other['low']:+.3f}, {other['high']:+.3f}］" if other else '—'
            body+=f"""<tr><td>{n}</td><td>{row['e']}</td><td>{title(k)}</td>
<td><b>{row['gap']:.3f}</b></td><td>{delta}</td><td>{wins}</td><td>{random_delta}</td></tr>"""
    return f"""<div class="scroll"><table><thead><tr><th>集団</th><th>保存</th><th>選抜</th><th>Gap %</th>
<th>基準との差［95%区間］</th><th>勝 / 同 / 敗</th><th>同じ候補の無作為との差［95%区間］</th>
</tr></thead><tbody>{body}</tbody></table></div>"""

def publish(out,screen,confirm,notes):
    info={stage:read(DATA/stage/'summary.json') for stage in ['standard','variants','confirm','matched']}
    runs=sum(x['new'] for x in info.values())
    wall=sum(x['wall'] for x in info.values())
    def image(stem,alt):
        return f'<img src="data:image/png;base64,{embedded(out/(stem+".png"))}" alt="{alt}">'
    links=''.join(f'<a download="{stage}_{key}.csv" href="data:text/csv;base64,{embedded(DATA/(stage+"_results")/(key+".csv"))}">{s}・{label}</a>'
                  for stage,s in [('screen','探索'),('confirm','確認')]
                  for key,label in [('summary','条件別'),('trials','試行別'),('differences','対応差'),('pairs','対応組')])
    rules=''.join(f'<li><b>{RULE_NAMES[k]}</b>　{v}</li>' for k,v in RULES.items())
    links+=f'<a download="confirm_curves.csv" href="data:text/csv;base64,{embedded(DATA/"confirm_curves.csv")}">確認・推移</a>'
    links+=f'<a download="matched_curves.csv" href="data:text/csv;base64,{embedded(DATA/"matched_curves.csv")}">追加対照・推移</a>'
    payload=json.dumps([compact(confirm),compact(screen)],ensure_ascii=False)
    page=f"""<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>エリートの順位帯と選抜方法｜JSSP</title>
<style>
body{{font:16px/1.75 Meiryo,sans-serif;color:#182f43;max-width:1120px;margin:auto;padding:2% 4% 5%}}
h1,h2{{line-height:1.45}}h2{{margin-top:2em;border-top:2px solid #d6e1e6;padding-top:.8em}}
a,summary{{color:#12689c;cursor:pointer}}a{{display:inline-block;margin-right:1.2em}}
img{{display:block;width:100%;margin-top:1em}}.scroll{{overflow:auto;max-height:620px}}
table{{border-spacing:0;font-size:14px;font-variant-numeric:tabular-nums;width:100%}}
th,td{{padding:.5em .7em;text-align:right;white-space:nowrap;border-bottom:1px solid #dce6e9}}
th{{background:#eaf2f6;position:sticky;top:0}}td:nth-child(3){{text-align:left}}
tr:hover{{background:#edf8f4}}select{{font:inherit;background:white;color:inherit;border:1px solid #aebfc9;padding:4px 8px;border-radius:4px}}
label{{display:inline-block;margin:0 .8em .7em 0}}.note{{font-size:14px;color:#51667a}}
details{{margin:1em 0}}.lead{{font-size:18px}}b{{color:#075e61}}
</style><body>
<p class="note">JSSP　／　2026年12月22日　／　GA＋周期SA　／　100,001評価</p>
<h1>どの順位から、どの個体を残すか</h1>
<p class="lead">{notes['lead']}</p>
<nav><a href="#test">確認結果</a><a href="#width">固定幅</a><a href="#strategy">追加手法</a><a href="#data">問題別の比較</a><a href="#files">CSV</a></nav>
<h2 id="test">新しい乱数で8問を再確認</h2>
<p>各問題で5 seedを平均し、8問を等重みで集計した。Gap は最良メイクスパンが既知最適値を何%上回るかを表す。基準は各集団の全対H・保存4・幅4。差は表中の各手法から比較先を引いた値で、負なら改善。</p>
{image('matched','保存4に固定した順位帯の比較')}
<p>{notes['matched']}</p>
{image('confirm','従来の全対Hとの差')}{comparisons_html(confirm)}
<p>{notes['test']}</p>
{image('progress','上位順と順位帯選抜の最良Gap・集団H・機械順序の種類数の推移')}
<p>{notes['progress']}</p>
<p class="note">勝敗は基準に対する40組。95%区間は問題を固定し、問題ごとに対応するseedを復元抽出して平均差を求めたもの。乱数種1217、2万反復、パーセンタイル法、多重性未調整。探索と共通の4問を含む。</p>
<h2 id="width">上位順と固定幅の選抜</h2>
<p>最良の1個体を必ず残す。保存4・幅4では2〜5位、6〜9位、10〜13位から1個体ずつ選ぶ。全対Hはその個体を加えたときの機械上の作業対の順序エントロピーを最大化する。上位順では1〜4位をそのまま残す。いずれも同じメイクスパンの個体は並べ替え前の順序を保つ。</p>
{image('widths','全112条件のGap比較')}
<p>{notes['width']}</p>
<h2 id="strategy">順位帯を不均等にした場合と、帯内の選び方を変えた場合</h2>
{image('variants','追加96条件と従来の2方式の比較')}
<p>{notes['strategy']}</p>
<details><summary>順位帯・選抜基準の定義</summary>
<p>保存4では上位13位、保存8では上位29位までを候補とした不均等帯を比較。上位を細かくする幅は順に［2,3,7］と［2,2,3,3,4,6,8］。下位を細かくする場合はその逆。上位固定は［1,1,10］と［1,1,1,6,6,6,7］。帯なしは最良以外をひとまとめにした候補から重複なく逐次選択。幅の切替条件では予算の半分に到達した後の次の選抜で切り替えた。</p>
<p>以下は幅4のまま選び方を変えた条件。</p><ul>{rules}</ul></details>
<h2 id="data">条件別・問題別に比較する</h2>
<label>試行 <select id="phase"><option value="0">確認</option><option value="1">探索</option></select></label>
<label>問題 <select id="problem"></select></label>
<label>集団 <select id="size"><option value="">両方</option><option>160</option><option>320</option></select></label>
<label>保存数 <select id="count"></select></label>
<label>並び順 <select id="sort"><option value="gap">最終Gap昇順</option><option value="gap_10000">1万Gap昇順</option>
<option value="H">集団H降順</option><option value="child_gap">子Gap昇順</option><option value="seconds">時間昇順</option></select></label>
<div class="scroll"><table><thead><tr><th>集団</th><th>保存</th><th>手法</th><th>最良以外の帯幅</th>
<th>最終Gap %</th><th>1万Gap %</th><th>5万Gap %</th><th>集団H</th><th>親Gap %</th><th>子Gap %</th>
<th>親超え %</th><th>完了世代</th><th>SA評価</th><th>選抜秒</th><th>総秒</th><th>条件ID</th></tr></thead><tbody id="list"></tbody></table></div>
<p class="note">親は交叉時に良い方を採用して集計。親超えは子がその親より短いメイクスパンを達成した割合。集団Hは初期集団を除く保存時点の平均。時間は12並列下でのソルバー実測値で、旧ログの再利用分も含む。</p>
<h2 id="files">実験設計とデータ</h2>
<p>探索後に選んだ21条件に、保存4の幅2・4・8と不均等帯の全対Hと無作為を両集団でそろえるための11条件を追加した。全条件で確認用の問題・seed・予算を統一した。</p>
<p>探索は4問（la23、dmu08、ta20js、ta22js）× 3 seed、計208条件。集団ごとに固定幅H、追加手法のH使用・不使用で平均Gapが最小の条件を選び、対応する無作為選抜と基準条件を加えた。固定幅の探索後に、固定幅ランダムの最良条件、同じ幅・保存数の全対H、上位2個体の保存を追加した。確認は{len(confirm['configs'])}条件、各8問 × 5 seed。乱数種は探索が2026121700〜02、確認が2026122250〜54。全体で新規{runs:,}試行、既存{info['standard']['reuse']}試行、追加計算は合計{wall:.1f}秒。</p>
<p>親は集団全体からトーナメント3で選抜。交叉率0.9、変異率0.2。子の累積評価数が360増えるごとに世代交代後の最良個体に200評価のSAを実施し、末尾は予算で打ち切る。保存数を変えると1世代の子数と世代数も変化する。</p>
{links}
<script>
const samples={payload};
""" + """
const el=id=>document.getElementById(id);
function showRows(){
 const rows=samples[el('phase').value];
 const field=el('sort').value;
 const data=rows.filter(x=>x.problem===el('problem').value &&
    (!el('size').value||x.N==el('size').value) && (!el('count').value||x.e==el('count').value));
 data.sort((a,b)=>(a[field]-b[field])*(field=='H'?-1:1));
 el('list').replaceChildren();
 for(const x of data){
   const tr=document.createElement('tr');
   const values=[x.N,x.e,x.label,x.layout,x.gap.toFixed(3),x.gap_10000.toFixed(2),
     x.gap_50000.toFixed(2),x.H.toFixed(4),x.parent_gap.toFixed(2),x.child_gap.toFixed(2),
     (100*x.parent_win).toFixed(2),x.complete.toFixed(0),x.sa.toFixed(0),
     x.selection_seconds.toFixed(3),x.seconds.toFixed(2),x.name];
   for(const value of values) tr.insertCell().textContent=value;
   el('list').appendChild(tr);
 }
}
function refresh(){
 const rows=samples[el('phase').value];
 el('problem').replaceChildren(...[...new Set(rows.map(x=>x.problem))].map(p=>new Option(p=='ALL'?'全問':p,p)));
 el('count').replaceChildren(new Option('全部',''),...[...new Set(rows.map(x=>x.e))].sort((a,b)=>a-b).map(x=>new Option(x,x)));
 showRows();
}
el('phase').onchange=refresh;
for(const id of ['size','count','sort','problem']) el(id).onchange=showRows;
refresh();
</script></body></html>"""
    (out/'index.html').write_text(page,encoding='utf8')

def main(argv=None):
    parser=JapaneseArgumentParser(description='順位帯とエリート選抜の比較を出力します。')
    parser.add_argument('--open',action='store_true',help='作成したページを開きます。')
    args=parser.parse_args(argv)
    try:
        screen=read(DATA/'screen_results/analysis.json')
        confirm=read(DATA/'confirm_results/analysis.json')
        notes=read(DATA/'notes.json')
        with dated_report(HERE/'output/elite_bands','bands',first_export=False) as (out,target):
            matrix(out,screen)
            alternatives(out,screen)
            confirmation(out,confirm)
            matched(out,confirm)
            progress(out)
            publish(out,screen,confirm,notes)
        print(f'比較結果を保存しました。{target/"index.html"}')
        if args.open: webbrowser.open((target/'index.html').as_uri())
    except (OSError,ValueError,KeyError) as error:
        print(f'順位帯の比較を出力できませんでした。{error}',file=sys.stderr)
        return 1
    return 0

if __name__=='__main__': sys.exit(main())
