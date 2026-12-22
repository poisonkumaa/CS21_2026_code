"""現行版に旧設定を渡し、基準5方式の全更新と最終染色体を比較する。"""
from concurrent.futures import ThreadPoolExecutor
from audit import ROOT, read, verify, file_hash
import subprocess,json

base=ROOT/'results/research_records/2026-12-17/audit'
data=read(base/'audit.json')
exe=ROOT/'build/dec17_regression/jssp.exe'
def compare(row):
    past=read(ROOT/row['path'])
    cmd=[str(exe),'--config',past['run_metadata']['config_path'],'--instance',
         past['run_metadata']['instance_path'],'--seed',str(row['seed'])]
    result=json.loads(subprocess.run(cmd,cwd=ROOT,capture_output=True,check=True,timeout=240).stdout)
    def best(r):
        return [(v['evaluations'],v['makespan']) for v in r['best_improvements']]
    verify(best(result)==best(past) and result['chromosome']==past['chromosome']
           and result['result']==past['result'],f"現行版と旧版で差が出ました {row['path']}")
    return [row['method'],row['problem'],row['score'],len(best(result))]

with ThreadPoolExecutor(6) as pool:
    checks=list(pool.map(compare,[r for r in data['rows'] if r['problem'] in data['pilot'] and r['seed']==2026113000]))
with (base/'regression.json').open('x') as stream:
    json.dump(dict(executable=file_hash(exe),checks=checks),stream)
print('新旧の更新履歴・最終染色体の一致',len(checks))
