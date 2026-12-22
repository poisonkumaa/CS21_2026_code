"""機械順序DAGを独立に計算し、継続・継承・旧観測の回帰を検証する。"""
from run import DIR, ROOT, read, write, verify, SCHEMA
from friday_critical_paths.analyze import evaluate, inspect, total, SOURCE, VARIANTS

def main():
    checks=DIR/'check2'
    rows=[read(p) for p in checks.glob('run_*.json')]
    verify(len(rows)==22 and all(r['ok'] for r in rows),'試験が未完了です')
    for r in rows:
        if r['name']=='copy':
            verify(r['crosses']==r['mutants']==0 and r['revisits']>0,'コピー検査失敗')
        if r['name']=='split':
            verify(any(x[2]>0 for x in r['lives']) and any(x[2]<0 for x in r['lives'])
                   and len({x[0] for x in r['lives'] if x[1]>0})>1,'出生・保存・淘汰の検査失敗')
        if r['name']=='partial':
            verify(r['partial'] and r['sa']==1,'途中終了検査失敗')
        if r['name']=='cumulative':
            base=next(x for x in rows if x['problem']==r['problem'] and x['name']=='H')
            verify(r['chromosome']==base['chromosome'] and r['events']==base['events'],'累積子数と周期制御が不一致です')
        if r['name']=='mixed':
            verify(0<r['cp_flipped']<=r['cp_trials']<r['sa'],'混合近傍の検査失敗')
    verify(evaluate([[1],[],[3],[]],[[3,0],[1,2]],[1,1,1,1]) is None,'閉路検査失敗')
    observations=[]
    for trial in read(SOURCE/'manifest.json')['trial_plan']:
        if trial['variant'] in VARIANTS:
            observations.append(inspect(read(SOURCE/(trial['run_id']+'.json'))))
    a,b=total(observations,'critical'),total(observations,'other')
    verify(len(observations)==30 and sum(a.values())==569 and a['improved']==36 and b['improved']==0
           and sum(b.values())==8731,'旧観測と不一致です')
    write(DIR/'audit/validation.json',dict(tests=len(rows),observations=len(observations),critical=a,other=b))
    print('動作・旧観測照合完了',a,b)
if __name__=='__main__':
    main()
