from trials import *
bench=read(OUT/'benchmark.json')
mean=bench['wall']/len(bench['rows'])
size=statistics.mean(r['size'] for r in bench['rows'])
lines=['# 手元PCの測定と見積り','8問の112試行を10並列で計測。1試行あたりの壁時計換算は%.3f秒。100万評価を10倍、固定時間は逐次、CPU時間は並列枠数×経過時間で近似した。容量は台帳込みで短期6KB・長期12KBを仮定。実際の時間と容量は設定に依存する。'%mean,
'','|段階|10万|100万|経過h|CPU枠h|容量GB|','|---|---:|---:|---:|---:|---:|']
for label,a,b in [('初回',164040,66504),('追加2回',49152,12288),('選定（各180設定の例）',14400,14400),('確認（各80設定の例、G0含む）',19200,19200)]:
    h=mean*(a+10*b)/3600
    lines.append(f'|{label}|{a}|{b}|{h:.1f}|{10*h:.1f}|{(a*6000+b*12000)/1e9:.2f}|')
lines+=['|逐次（80設定の例。3秒と30秒）|6400|6400|58.7|58.7|0.12|','','初回以外の実効件数は候補の重複、適応対照、追加対照で変わる。詳細再生・計画表は別途必要。G0最終は両予算合計23040件。台帳の途中経過は progress.jsonl。']
(OUT/'capacity.md').open('x',encoding='utf8').write('\n'.join(lines))
print('\n'.join(lines))
