"""原世代履歴と40票の組合せから、公開予定の全数値を別経路で検算。"""
import csv
import gzip
import itertools
import json
import math
from pathlib import Path
from statistics import mean
import sys

root = Path(__file__).resolve().parents[2]
reference_path = root/'results/research_records/2026-11-25/generation_trajectories/run_generation_history.csv.gz'
replay_path = root/'results/research_records/2026-11-30/entropy_scale_replay/runs.csv'
out = Path(sys.argv[1])
expected = json.loads((out/'metrics.json').read_text('utf-8-sig'))
cell = {}
with gzip.open(reference_path,'rt',encoding='utf-8-sig') as source:
    for row in csv.DictReader(source):
        if row['phase']=='post_generation' and int(row['completed_generations'])==1787:
            key=(row['problem'],int(row['seed']),row['method'])
            assert key not in cell
            cell[key]=float(row['population_h'])
assert len(cell)==240, (len(cell),'点の種別（phase）を再確認')

pair_indices = list(itertools.combinations(range(40), 2))
disagree = [sum((i<k)!=(j<k) for i,j in pair_indices)/len(pair_indices) for k in range(21)]
h2 = [sum(-part/40*math.log2(part/40) for part in (k,40-k) if part) for k in range(21)]
answers={}
with replay_path.open('r',encoding='utf-8-sig') as source:
    for row in csv.DictReader(source):
        n=row['problem']; seed=int(row['seed']); m=row['method']
        hist=[int(row[f'minority_{k}']) for k in range(21)]
        features=sum(hist)
        assert features==int(row['features'])==expected['features'][n]
        probability=sum(a*b for a,b in zip(hist,disagree))/features
        h=sum(a*b for a,b in zip(hist,h2))/features
        assert abs(cell[n,seed,m]-h)<1e-8 and abs(h-float(row['entropy']))<1e-8
        answers[n,seed,m]=[h,probability*1000,probability*features,(features-hist[0])/features*100]
assert len(answers)==240
for problem, methods in expected['rows'].items():
    for m,v in methods.items():
        selected=[row for (n,seed,method),row in answers.items() if method==m and (problem=='ALL' or n==problem)]
        cols=list(zip(*selected))
        actual=dict(zip(['h','per_1000','pairs_per_schedule','variable_pct'],map(mean,cols)))
        assert all(abs(v[k]-val)<1e-8 for k,val in actual.items()), (m,problem,actual,v)
        if problem=='ALL':print(m,actual)
print('Verified 240 matched H records, 780 explicit individual pairs, overall and all 8 problem tables.')
