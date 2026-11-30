"""11/24の凍結した条件をチェック→予備→主→逐次時間の順で実行する。"""
import hashlib,json,os,subprocess,sys,time
from datetime import datetime,timedelta,timezone
from pathlib import Path

exe=Path('build/2026-11-24_entropy_elite_sa/experiment/jssp.exe').resolve()
logs=Path('build/2026-11-24_entropy_elite_sa/pipeline')
logs.mkdir(exist_ok=False)
cfg=Path('configs/2026-11-24_entropy_elite_sa')
base=Path('results/research_records/2026-11-24')
env=dict(os.environ,JSSP_EXE=str(exe),PYTHONIOENCODING='utf-8',PYTHONUTF8='1')
def step(name,args):
    print(datetime.now().isoformat(timespec='seconds'),name,flush=True)
    t=time.perf_counter()
    with (logs/(name+'.log')).open('x',encoding='utf-8') as f:
        proc=subprocess.run([str(x) for x in args],stdout=f,stderr=subprocess.STDOUT,env=env)
    with (logs/'events.jsonl').open('a',encoding='utf8') as f:
        print(json.dumps(dict(stage=name,finish_jst=datetime.now(timezone(timedelta(hours=9))).isoformat(),seconds=time.perf_counter()-t,returncode=proc.returncode),ensure_ascii=False),file=f)
    if proc.returncode:
        print((logs/(name+'.log')).read_text(encoding='utf8',errors='replace')[-5500:],flush=True)
        raise SystemExit(proc.returncode)
def exp(name,manifest,workers):
    step(name,[sys.executable,'scripts/run_experiments.py','--experiment',cfg/manifest,'--executable',exe,'--workers',workers,'--output-dir',base/('elite_sa_'+name)])
for _ in range(150):
    if exe.with_suffix('.build.json').is_file(): break
    time.sleep(2)
meta=json.loads(exe.with_suffix('.build.json').read_bytes())
assert meta['binary_sha256']==hashlib.sha256(exe.read_bytes()).hexdigest()
for p,h in meta['source_sha256'].items():assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==h,p
step('core',[Path('build/2026-11-24_entropy_elite_sa/core-tests/test_core.exe').resolve()])
step('regression',[sys.executable,'build/2026-11-24_verify_regression.py',exe])
step('tests',[sys.executable,'-m','unittest','discover','-s','tests','-p','test_*.py'])
exp('pilot','pilot.json',1)
step('freeze_time',[sys.executable,'scripts/prepare_elite_sa_time.py','--pilot',base/'elite_sa_pilot'])
exp('main','main.json',8)
exp('time','time/time_validation.json',1)
print('研究の全3段階の試行が完了しました。',flush=True)
