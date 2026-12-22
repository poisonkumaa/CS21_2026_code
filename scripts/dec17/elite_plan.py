"""大集団の保存数実験。既存バッチには書き込まない。"""
from run import CFG, DIR, EXE, DEFAULT, read, write, file_hash, verify, ROOT, read_instance, validate
import subprocess
import json

def key(n,e,kind,b=4):
    return f'N{n}-{kind}{e}-b{1 if kind=="Top" else b}'

def design():
    grid={}
    def add(n,e,k,b=4):
        c=dict(N=n,e=e,b=1 if k=='Top' else b,every_children=360,
               selection={'Top':'R','Mix':'CP'}.get(k,k),weight={'CP':1.,'Mix':.5}.get(k,0.))
        verify(1+(e-1)*c['b']<=n,'順位帯が集団を超えます')
        grid[key(n,e,k,b)]=c
    for n in (160,320):
        for e in (4,8,16,32,64):
            if e>n//5: continue
            for k in ['H','R','Top']+(['CP','Mix'] if e in (8,16) else []): add(n,e,k)
        for e,b in [(4,20),(31,2)]:
            for k in ('H','R'): add(n,e,k,b)
    return grid

def plan():
    a=read(DIR/'audit/audit.json')
    data=read_instance(ROOT/a['instances']['la23']['path'])
    grid=design()
    old={}
    for batch in ['first','extend']:
        m=read(DIR/batch/'manifest.json')
        verify(m['executable']==file_hash(EXE) and not read(DIR/batch/'summary.json')['errors'],'過去ログが不一致です')
        for name,c in grid.items():
            for label,x in m['configs'].items():
                if x=={**DEFAULT,**c}: old[name]=[batch,label]
    for c in grid.values():
        cfg={**DEFAULT,**c,'budget':1801}
        req=dict(seed=119,config=cfg,ops=data['operations'])
        p=subprocess.run([str(EXE)],input=json.dumps(req).encode(),capture_output=True,check=True)
        validate(json.loads(p.stdout),cfg,data)
    print('動作確認済',len(grid),'再利用',old,flush=True)
    write(CFG/'elite_sources.json',old)
    write(CFG/'elite_grid.json',{k:v for k,v in grid.items() if k not in old})

if __name__=='__main__': plan()
