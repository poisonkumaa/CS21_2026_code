"""12月17日実験の図、数表、考察と再現手順をオフラインで提供する。"""
from pathlib import Path
import base64, csv, json, html, sys, webbrowser
from statistics import mean
import markdown
from dec17_figures import (ga_figures,lineage,mechanism,gantt,rows,ROOT,DIR,CFG,OUT,read,dated_report)
from dec17_confirmation import comparison,by_problem,anytime,costs,SCENARIOS
from analyze import comparisons
from cli_ja import JapaneseArgumentParser

DOC=ROOT/'docs/research_records/2026-12-17/dec17_study'
TITLES={'screen':'予備4問・87条件',**SCENARIOS}
CHARTS={'confirmation':'確認実験の最終Gapと構成要素ごとの差','problems':'問題ごとの差と区間',
        'anytime':'評価数・時間に対する最良Gap','entropy':'確認実験の全対集団Hの推移',
        'population':'集団サイズと子の改善率','sensitivity':'1因子ごとの感度分析','allocation':'SA分割と配分',
        'lineages':'温度と現在解、個体の生存区間','mechanisms':'状態継続と構造利用','gantt':'実測したクリティカル機械辺と交換の例',
        'costs':'実測時間の内訳'}
def desc(r):
    return f"{r['diff']:+.3f} | [{r['low']:+.3f}, {r['high']:+.3f}] | {r['wins']}／{r['ties']}／{r['losses']}"

def diff(a,x,y):
    return next(r for r in a['comparisons'] if r['problem']=='ALL' and r['new']==x and r['base']==y)

def compare_table(a,pairs):
    lines=['| 新方式 − 対照 | 平均差（pt） | 95%区間 | 勝／分／敗 |','|---|---:|---:|---:|']
    for x,y in pairs:
        lines.append(f'| {x} − {y} | '+desc(diff(a,x,y))+' |')
    return '\n'.join(lines)

def value(x,n=3):
    return '—' if x is None else f'{x:.{n}f}'

def scores(a):
    lines=['| 方式 | 平均Gap（%） | 中央値 | 標準偏差 | 平均探索秒 | 平均評価数 | 平均集団H |',
           '|---|---:|---:|---:|---:|---:|---:|']
    for r in sorted(rows(a).values(),key=lambda x:x['gap']):
        lines.append(f"| {r['name']} | {r['gap']:.3f} | {r['median']:.3f} | {r['sd']:.3f} | {r['seconds']:.3f} | {r['evaluations']:,.0f} | {value(r['H'],5)} |")
    return '\n'.join(lines)

def parts(a,stage):
    pilot=read(DIR/'audit/audit.json')['pilot']
    with (DIR/'analysis_confirm/trials.csv').open(encoding='utf-8-sig') as f:
        trials=list(csv.DictReader(f))
    for x in trials:
        x['score']=int(x['score'])
        x['optimum']=int(x['optimum'])
    comparisons_list=[]
    for group in [True,False]:
        for k in ['H','TUNED','FULL-noH','SA']:
            subset=[x for x in trials if (x['problem'] in pilot)==group]
            compare,_=comparisons([x for x in subset if x['name']=='FULL'],[x for x in subset if x['name']==k])
            comparisons_list.append(dict(group='予備にも使用した4問' if group else '残る開発4問',**compare[-1]))
    (stage/'subsets.json').write_text(json.dumps(comparisons_list,ensure_ascii=False,indent=2),encoding='utf8')
    return '\n'.join(['| 対象 | FULLの比較先 | 差（pt） | 95%区間 | 勝／分／敗 |','|---|---|---:|---:|---:|']+
        [f"| {r['group']} | {r['base']} | {desc(r)} |" for r in comparisons_list])

def problem_table(a):
    data={(r['problem'],r['name']):r['gap'] for r in a['rows']}
    names=sorted({k for k,n in data if k!='ALL'})
    methods=['H','TUNED','FULL','FULL-noH','SA','SA-STRUCT']
    return '\n'.join(['| 問題 | '+' | '.join(methods)+' |','|---|'+'---:|'*len(methods)]+
        ['| '+p+' | '+' | '.join(f'{data[p,k]:.3f}' for k in methods)+' |' for p in names])

def percent(x):
    return '—' if x is None else f'{x*100:.2f}%'

def writeup(data,stage,interpretation):
    a=data['confirm']
    p=data['screen']
    d=rows(a)
    u=rows(p)
    trial_count=0
    times=[]
    for k in ('first','ga','structure','extend','confirm','long','time','holdout'):
        s=read(DIR/k/'summary.json')
        trial_count+=s['runs']
        times.append(f"| {k} | {s['runs']} | {len(s['errors'])} | {s['wall']:.2f} |")
    audits=read(DIR/'audit/audit.json')
    post=read(DIR/'posthoc/summary.json')
    screen_pairs=[('GA-H','GA-R'),('GA-H160','GA-R160'),('H160','H'),('H160','R160'),('H320','H'),
                  ('H160-e8','H160'),('H160-e16','H160'),('H-tournament2','H'),('H-mutation0.8','H'),('H-cross0','H'),
                  ('D','A'),('D','B'),('D','C'),('R-D','R-A'),('D-T1','D'),('D-T2','D'),('D-T4','D'),('D-T4','R-T4'),
                  ('SCP','H'),('Mix','H'),('MutCP','H'),('SA-cp50','SA'),('SA-cp100','SA'),('H160-cp50','H160')]
    main_pairs=[('FULL','H'),('FULL','SA'),('FULL','SA-STRUCT'),('TUNED','H'),('TUNED','R160'),('FULL','TUNED'),
                ('FULL','FULL-noH'),('H','R'),('D','A'),('CONT','RESET'),('SA-STRUCT','SA')]
    sub=parts(a,stage)
    base='\n'.join(f"| {k} | {v[0]:.4f} | {v[1]:.4f} |" for k,v in audits['means'].items())
    state='\n'.join(f"| {k} | {u[k]['gap']:.3f} | {percent(u[k]['revisit'])} | {percent(u[k]['current_diff'])} | {percent(u[k]['floor'])} | {percent(u[k]['gain_calls'])} | {u[k]['mean_chain']:.1f} |" for k in ['H','A','B','C','D','D-T1','D-T2','D-T4'])
    locality='\n'.join(f"| {r['name']} | {r['group']} | {r['trials']} | {r['improved']} | {r['equal']} | {r['worse']} | {r['positive']} |" for r in post['rows'])
    allocation='\n'.join(f"| {k} | {u[k]['gap']:.3f} | {u[k]['complete']:.0f} | {u[k]['sa']:,.0f} | {percent(u[k]['sa_fraction'])} | {u[k]['calls']:.0f} | {u[k]['ga_records']:.1f} | {u[k]['sa_records']:.1f} |" for k in ['GA-H','L100','H','L500','L1000','L2000','P360','P840','P3240','SA'])
    mechanisms='\n'.join(f"| {k} | {value(d[k]['H'],5)} | {value(d[k]['distance'],5)} | {percent(d[k]['parent_win'])} | {percent(d[k]['sa_improve'])} | {percent(d[k]['uphill_rate'])} | {percent(d[k]['flip'])} | {d[k]['sa_records']:.1f} | {d[k]['late_gain']:.3f} |" for k in d)
    bench='\n'.join(f"| {k} | {v['difficulty']} | {v['jobs']} × {v['machines']} | {v['lower_bound']} |" for k,v in audits['instances'].items() if k!='ft06')
    extra=''
    for key in ('long','time','holdout'):
        x=data[key]
        extra+='\n\n### '+SCENARIOS[key]+'\n\n'+scores(x)+'\n\n'+compare_table(x,main_pairs[:3]+[('FULL','TUNED'),('FULL','FULL-noH')])+'\n\n'+problem_table(x)
    return f"""# JSSPの世代交代型GAとSA　2026年12月17日

{interpretation}

## 確認実験　8問・新規15 seed

100,001評価で各問題のseed平均を求め、8問を同じ重みで集計した。Gapは100 ×（探索中の最良メイクスパン − 公開最適値）÷ 公開最適値。小さいほど良い。中央値・標準偏差は問題を含む個々の試行の分布で、平均の推定誤差とは異なる。

{scores(a)}

HとRは従来の集団40、周期SAを使う全対Hと同帯ランダム。TUNEDは集団160、子360評価を超えるごとに次の完成世代で200近傍。R160はそのランダム対照。FULLはTUNEDのSA近傍を通常とクリティカル染色体交換で半々にしたもの。FULL-noHは同じ構成で同帯ランダム。SAは単独SA、SA-STRUCTは同じ混合近傍を使う単独SA。AとDは集団40、RESETとCONTは160で、どちらの組も同じ緩い冷却を用いた初期化と完全継続の対照。

{compare_table(a,main_pairs)}

各問内で同じseedの2方式を1組として復元抽出し、平均差を問題間等重みで集約。乱数種1217、20,000反復の2.5・97.5百分位。勝敗は丸め前の整数メイクスパンによる。対象問題は固定で区間は多重比較未調整。区間が0を含む比較では方向を確定できない。

### 問題ごとの平均Gap（%）

{problem_table(a)}

{sub}

### 探索中の機構

{mechanisms_header()}

{mechanisms}

距離は無作為な異なる2個体で順序が食い違う機械・ジョブ対の平均割合。親越えは生成した全子のうち良い方の親より厳密に良かった割合。SA改善は直前の現在解を改善した提案数を全近傍評価数で割った値。改悪受理率の分母は改悪提案だけ。反転率はクリティカル交換を試みた提案のうち、復号後に対象工程の順序が実際に逆になった割合。SA更新は全体最良を更新した回数。終盤改善は評価数75%時から終了までに下がったGap（pt）。

## 補足　長期、固定時間、未使用問題

長期と3秒は開発4問・各2 seedの小標本。留保問題は実行履歴と旧除外記録を照合し、公開最適値が確定した問題を難易度ごとに工程数、次いで問題名の順に1問ずつ選んだ。この4問はパラメータ探索に使っていない。

{extra}

## Phase 0　基準の照合

11月25～26日の旧ログ600件を検証した。右列は同じ記録から抽出した予備4問・先頭5 seed。旧結果を今回の新しいseedに足していない。

| 旧方式 | 8問・各15 seedの平均Gap（%） | 4問・各5 seed（%） |
|---|---:|---:|
{base}

旧版はft06とla23でも検証。現行版の再ビルドでは20試行が一致。実験専用版の初回動作確認で22件中1件が失敗した。自然に現在解と最良解が異なる時点がチャンク境界にあることまで要求していたため、入力依存の条件を分離し、必要なら異なる現在解を明示して検査するよう修正。初回は失敗理由ごとcheckに保存し、check2の再試験22件が合格。連続2,000近傍と200×10回の全受理履歴、最終現在解、最良解、温度が一致。保存・淘汰されたID、子の生成、予算途中の終了、新旧クリティカル辺計算、複数最長経路・該当辺なし・閉路も検査した。

## Phase 1　感度と継続SA

開発4問はla23、dmu08、ta20js、ta22js。新規5 seed、評価上限100,001。Nの検査はe=4・b=4のまま。Hを計る集団サイズが変わるため、機械順序距離と親越え率も使用。N40から160へ増やすと、総評価数が同じでも完了世代数は1,787から411へ減り、保存率は10%から2.5%になる。全対Hで親越え率は{percent(u['H']['parent_win'])}から{percent(u['H160']['parent_win'])}、平均順序距離は{u['H']['distance']:.4f}から{u['H160']['distance']:.4f}へ増えた。N160のe=16では平均集団Hが{u['H160-e16']['H']:.4f}と高いが、最終Gapは{u['H160-e16']['gap']:.3f}%でe=4より大きい。Hを高めるだけでは品質を説明しきれない。

トーナメントを3人から2人へ減らす、変異率を0.2から0.8へ高める、交叉率を1にする変更も予備平均を改善した。交叉を止めると悪化した。これらを組み合わせたときの効果は未確認。N320と保存率を変えた追加条件は最初の620件を見た後の追加検討。全87条件の設定と値は集計表に収録した。

### 周期SAの分割と配分

| 方式 | Gap（%） | 完了世代 | SA近傍 | 実測配分 | 呼出数 | GA更新 | SA更新 |
|---|---:|---:|---:|---:|---:|---:|---:|
{allocation}

Lは1回の近傍数、周期はL/20世代で終了温度をそろえた。HがL200。Pは周期10固定で数値が近傍数。終端に未完了の呼出しがある。配分を約90%にするとGapは改善したが、1回の長さも増える。独立した配分の効果には分解できない。

### 個体IDを再訪したときの挙動

| 方式 | Gap（%） | 再訪 | 再訪時の現在値と最良値の不一致 | 終温が下限 | 系列最良を改善した呼出し | 平均系列長 |
|---|---:|---:|---:|---:|---:|---:|
{state}

Aは両方を初期化、Bは温度だけ、Cは現在解だけ、Dは両方を引き継ぐ。DではSA呼出しの{percent(u['D']['revisit'])}が同一IDへの再訪で、引継ぎが実際に起きた。Bでは改悪提案の受理率が{percent(u['B']['uphill_rate'])}まで低下した。低温のまま毎回最良解から再開すると違う状態を経由する機会が減るという解釈と整合する。保存枠の巡回・無作為配分は生存する同じIDを再訪しにくく、最良個体に集中するDより平均系列長が短かった。

## Phase 2　クリティカル構造

SCPの選ばれた候補の平均新規辺割合は{u['SCP']['selected_fresh']:.3f}、同じ帯の候補平均は{u['SCP']['fresh']:.3f}。指標が実際に選択に作用したかを評価できる。予備のSCP、Mix、Hの平均Gapは順に{u['SCP']['gap']:.3f}%、{u['Mix']['gap']:.3f}%、{u['H']['gap']:.3f}%。過去の世代最良だけを基準とした限定Hとは別の指標である。

### 事後診断　最終最良解に残った1交換での改善余地

各方式20工程表。criticalは最長経路上の機械辺、otherはそれ以外の機械隣接辺。染色体の対応位置を入れ替えて復号し直した。計35,550回の追加復号は探索結果に反映していない。

| 方式 | 対象 | 評価 | 改善 | 同値 | 悪化 | 改善が残った工程表数 |
|---|---|---:|---:|---:|---:|---:|
{locality}

旧30工程表の隣接機械順を直接反転した9,300件では、改善36件が全てクリティカル機械辺に含まれていた。その旧観測を再現した。一方、今回は染色体の出現位置を交換するため、再デコードにより他の機械順序も動く。単独SAをクリティカル交換に限定すると、対象外の交換に改善余地が6試行で13件残った。初期の選択肢の狭さや同じ状態への回帰も考えられるが、全探索過程の循環を検出した結果ではない。

### 予備試験の主要な対応差

{compare_table(p,screen_pairs)}

## 実行記録

性能比較は{trial_count:,}試行。基準照合、動作確認、探索後の追加復号を含めていない。各表の秒数はソルバー内部の探索時間、以下は各バッチの実経過。ソルバーの起動時間や並列化を含むため両者は異なる。

| バッチ | 実行数 | 失敗 | 実経過（秒） |
|---|---:|---:|---:|
{chr(10).join(times)}

| 問題 | 公開分類 | ジョブ × 機械 | 公開最適値 |
|---|---|---:|---:|
{bench}

{(CFG/'reproduction.md').read_text(encoding='utf8')}"""

def mechanisms_header():
    return '| 方式 | 集団H | 距離 | 親越え | SA改善 | 改悪受理 | 反転 | SA更新 | 終盤改善 |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|'

def page(stage,data,report):
    def image(stem):
        payload=base64.b64encode((stage/(stem+'.png')).read_bytes()).decode()
        return f'<figure><a href="data:image/png;base64,{payload}" download="{stem}.png"><img loading="lazy" alt="{CHARTS[stem]}" src="data:image/png;base64,{payload}"></a><figcaption>{CHARTS[stem]}　図をクリックするとPNGを保存</figcaption></figure>'
    def downloads():
        blocks=[]
        for key,label in TITLES.items():
            links=[]
            for table,title in [('summary','問題別統計'),('comparisons','対応差と95%区間'),('trials','試行別'),('paired','対応組'),('curves','推移'),('difficulty','難易度別')]:
                blob=base64.b64encode((DIR/('analysis_'+key)/(table+'.csv')).read_bytes()).decode()
                links.append(f'<a href="data:text/csv;base64,{blob}" download="{key}_{table}.csv">{title}</a>')
            blocks.append('<p><b>'+label+'</b><br>'+'　'.join(links)+'</p>')
        extra=[]
        for p,label in [(stage/'entropy_samples.csv','集団Hの実観測点'),(stage/'gap_intervals.csv','感度分析の区間'),
                        (DIR/'posthoc/neighbors.csv','最終解の追加交換'),(stage/'lineage.json','継続系列の例'),
                        (stage/'gantt.json','ガントチャートの工程表'),(stage/'subsets.json','開発4問ずつの対応差')]:
            blob=base64.b64encode(p.read_bytes()).decode()
            extra.append(f'<a href="data:application/octet-stream;base64,{blob}" download="{p.name}">{label}</a>')
        blocks.append('<p><b>図と事後検査のデータ</b><br>'+'　'.join(extra)+'</p>')
        return ''.join(blocks)
    body=markdown.markdown(report,extensions=['tables','fenced_code'])
    body=body.replace('<table>','<div class="scroll"><table>').replace('</table>','</table></div>')
    body=body.split('</h1>',1)[1]
    inserts=[('確認実験　8問・新規15 seed',['confirmation']),('問題ごとの平均Gap（%）',['problems']),
        ('探索中の機構',['entropy']),('補足　長期、固定時間、未使用問題',['anytime','costs']),
        ('Phase 1　感度と継続SA',['population','sensitivity']),('周期SAの分割と配分',['allocation']),
        ('個体IDを再訪したときの挙動',['lineages']),('Phase 2　クリティカル構造',['mechanisms','gantt'])]
    nav=[]
    for i,(title,items) in enumerate(inserts):
        tag='h3' if i in (1,2,5,6) else 'h2'
        mark=f'<{tag}>{title}</{tag}>'
        if mark not in body: raise ValueError(f'見出しが見つかりません {title}')
        body=body.replace(mark,f'<{tag} id="sec{i}">{title}</{tag}>'+''.join(image(stem) for stem in items))
        nav.append(f'<a href="#sec{i}">{title}</a>')
    blocks={}
    for k,a in data.items():
        blocks[k]=dict(label=TITLES[k],rows=a['rows'],comparisons=a['comparisons'],configs=a['configs'])
    payload=json.dumps(blocks,ensure_ascii=False).replace('</','<\\/')
    css=(Path(__file__).with_name('dec17.css')).read_text(encoding='utf8')
    script=(Path(__file__).with_name('dec17.js')).read_text(encoding='utf8')
    explorer="""<section id="explore"><h2>条件を選んで比較する</h2>
<div class="pick"><label>実験<select id="phase"></select></label><label>方式<select id="new"></select></label>
<label>対照<select id="base"></select></label></div>
<p id="message" aria-live="polite"></p><div class="scroll"><table id="result"></table></div>
<details><summary>両方式のパラメータ</summary><div class="scroll"><table id="config"></table></div></details></section>"""
    body=body.replace('<h2 id="sec0">',explorer+'<h2 id="sec0">')
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>JSSPの集団サイズ・継続SA・クリティカル機械辺</title>
<style>{css}</style></head><body><header><div><small>卒業研究　／　2026年12月17日</small>
<h1>JSSPの世代交代型GAとSA</h1><p>集団サイズ、個体ごとの継続探索、クリティカル機械辺の効果</p></div></header>
<div class="layout"><nav><a href="#explore">条件別に比較</a>{''.join(nav)}<a href="#csv">集計CSV</a></nav>
<main>{body}<section id="csv"><h2>集計CSV</h2>{downloads()}</section></main></div>
<script type="application/json" id="experiment">{payload}</script><script>{script}</script></body></html>"""

def main(argv=None):
    parser=JapaneseArgumentParser(description='12月17日の実験結果を日付付きで可視化します。')
    parser.add_argument('--open',action='store_true',help='生成したHTMLを開く')
    args=parser.parse_args(argv)
    try:
        data={k:read(DIR/('analysis_'+k)/'analysis.json') for k in TITLES}
        with dated_report(OUT,'study',first_export=False) as (stage,target):
            for plot in [ga_figures,lineage,mechanism,gantt]:
                plot(data['screen'],stage)
            comparison(data['confirm'],stage)
            by_problem(data['confirm'],stage)
            anytime(data,stage)
            costs(data,stage)
            report=writeup(data,stage,(DOC/'interpretation.md').read_text(encoding='utf8'))
            (stage/'index.md').write_text(report,encoding='utf8')
            (stage/'index.html').write_text(page(stage,data,report),encoding='utf8')
        path=target/'index.html'
        print('日付付きの研究報告',path)
        if args.open: webbrowser.open(path.as_uri())
    except (ValueError,KeyError,OSError) as exc:
        print(f'実験報告を生成できませんでした。{exc}',file=sys.stderr)
        return 1
    return 0

if __name__=='__main__':
    sys.exit(main())
