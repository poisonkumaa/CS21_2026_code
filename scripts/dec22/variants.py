"""帯の区切り方、選抜基準、選抜時期を変える追加条件。"""
import json
import subprocess
from bands import (AUDIT, ROOT, OLD, NEW, DATA, SIZES, name, config, execute_batch, verify,
                   read_instance, run, write, file_hash)

USES_H = {'H','quality','near','mix','early','late'}
RULES = {
    'quality':'全対Hと品質を帯内で正規化して等重み',
    'near':'帯内最良から1%以内で全対H最大',
    'mix':'各枠で全対Hかランダムを等確率で選択',
    'early':'前半は全対H、後半はランダム',
    'late':'前半はランダム、後半は全対H',
    'distance':'保存済み個体への最小機械順序距離を最大化',
    'unique':'機械順序の重複を避けて最上位',
    'tournament':'帯から重複なく2個体を引き上位を保存',
    'rank':'帯内の上位ほど大きな線形重みで抽選',
    'cp':'未保存のクリティカル機械辺の割合を最大化',
    'best':'各帯の最上位を保存',
    'worst':'各帯の最下位を保存',
}

def extra():
    grid = {}
    for n in SIZES:
        for e in (4,8):
            base = [4]*(e-1)
            ascending = [2,3,7] if e==4 else [2,2,3,3,4,6,8]
            fixed = [1,1,10] if e==4 else [1,1,1,6,6,6,7]
            layouts = {'asc':ascending,'desc':ascending[::-1],'fixed':fixed,
                       'pool':base,'shrink':[8]*(e-1),'expand':[2]*(e-1)}
            for layout,widths in layouts.items():
                for how in ('H','R'):
                    params = dict(widths=widths,criterion=how)
                    if layout=='pool': params['pool']=True
                    if layout in ('shrink','expand'): params['late']=[2 if layout=='shrink' else 8]*(e-1)
                    grid[name(n,e,layout+how)] = config(n,e,bands=params)
            for rule in RULES:
                grid[name(n,e,rule)] = config(n,e,bands=dict(widths=base,criterion=rule))
    return grid

def checks():
    problem=read_instance(ROOT/AUDIT['instances']['la23']['path'])
    def solve(exe,c):
        cfg=dict(c,budget=2201)
        req=dict(config=cfg,ops=problem['operations'],seed=2201)
        p=subprocess.run([str(exe)],input=json.dumps(req).encode(),capture_output=True)
        verify(p.returncode==0,p.stderr.decode(errors='replace'))
        r=json.loads(p.stdout)
        run.validate(r,cfg,problem)
        return r['chromosome'],[x[:2] for x in r['updates']], [x[:1]+x[2:] for x in r['history']]
    for e in [4,8]:
        for how in ['R','H']:
            legacy=config(160,e,how,4)
            expected=solve(OLD,legacy)
            check=config(160,e,bands=dict(widths=[4]*(e-1),criterion=how))
            verify(solve(NEW,check)==expected==solve(NEW,legacy),'固定幅で選抜結果が一致しません')
    for c in extra().values(): solve(NEW,c)
    print('旧版4条件の更新・染色体・集団履歴が一致。全追加条件の復号検査を通過。',flush=True)
    write(DATA/'checks.json',dict(executable=file_hash(NEW),old=file_hash(OLD),variants=len(extra()),legacy=4,
          build='g++ -std=c++17 -O3 -march=native -ffp-contract=off -static -Wall -Wextra -DJSSP_BAND_STUDY -Isrc -Ivendor -Iscripts/friday_critical_entropy scripts/dec17/solver.cpp src/evaluation.cpp -o build/bands22.exe'))

if __name__=='__main__':
    checks()
