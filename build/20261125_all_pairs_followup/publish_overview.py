from pathlib import Path
import json
from datetime import datetime
import sys

base = Path(__file__).resolve().parents[2]
results = base / 'results/research_records/2026-11-25'
docs = base / 'docs/research_records/2026-11-25'
def load(p): return json.loads(p.read_bytes())
def signed(v): return f"{v:+.3f}".replace("-", "−")
def interval(d): return "［" + ", ".join(signed(x) for x in d) + "］"

original = (Path(__file__).parent/'overview.md.in').read_text(encoding='utf-8')
m = load(docs/'offspring/summary.json')['equal_problem_weight_effects']['全子']['parent_gap']
original = original.replace('PARENTDIFF',signed(m['diff'])+interval(m['ci']))
extension = load(results/'all_pairs_extension/analysis.json')
cohort = extension['cohorts']['pooled20']['by_problem']
header = ["| 難易度 | 問題 | 20 seedの平均Gap差［95%区間］（ポイント） | H勝／分／敗 |", "|---|---|---:|---:|"]
for name,v in cohort.items():
    r=v['pairs']['random4']['gap_pct']
    data = signed(r['difference']) + interval(r['ci95'])
    signs = '／'.join(map(str,r['lower_equal_higher']))
    header.append(f"| {v['difficulty']} | {name} | {data} | {signs} |")
original = original.replace('![追加8問', '\n'.join(header)+'\n\n![追加8問')
time = load(results/'equal_time_8_analysis/analysis.json')
assert time['trials'] == 80 and time['blocks']==40
o=time['overall']
h,r=[o['conditions'][v] for v in ('entropy4','random4')]
c=o['contrasts']['h_with_sa']
t=time['sources']['equal_time_8']['timing']
para=f"""**追加8問でも1試行3秒を与え、Hの計算時間を含めて測定した。** 固定評価・出生観測のバッチが終了した後に、Hとランダムの計80回を事前にシャッフルした順に1本ずつ実行した。全対Hの平均Gapは{h['gap']:.3f}%、ランダムは{r['gap']:.3f}%、対応差は{signed(c['diff'])}ポイント{interval(c['ci95'])}。40組でHが{c['lower_equal_higher_pairs'][0]}勝{c['lower_equal_higher_pairs'][1]}分{c['lower_equal_higher_pairs'][2]}敗、問題平均では{c['lower_equal_higher_problems'][0]}勝{c['lower_equal_higher_problems'][1]}分{c['lower_equal_higher_problems'][2]}敗だった。\n\n同じ3秒で行えた評価数はH平均{h['evaluations']:,.0f}回、ランダム平均{r['evaluations']:,.0f}回。バッチの実時間は{t['batch_wall_seconds']:.2f}秒。この時間比較は今回の計算機・8問・各5 seedの測定である。[8問の3秒比較と計時の詳細](../equal_time_8/results.md) ／ [40対応組の原スコア](../../../../results/research_records/2026-11-25/equal_time_8_analysis/paired_blocks.csv)"""
original=original.replace('TIMEPARA',para)
out=docs/'all_pairs_followup'
out.mkdir(parents=True, exist_ok=True)
with (out/'results.md').open('x',encoding='utf-8',newline='\n') as f: f.write(original)
print(out/'results.md')
