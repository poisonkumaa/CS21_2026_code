"""ローカル実験台帳。1プロセスが投入を管理し、SQLiteトランザクションで試行を確定する。"""
from trials import *
from concurrent.futures import wait,FIRST_COMPLETED
from contextlib import contextmanager
from datetime import datetime
import psutil

DB=OUT/'trials.sqlite'
def connect():
    db=sqlite3.connect(DB,timeout=90)
    db.execute('pragma journal_mode=WAL')
    db.execute('pragma synchronous=FULL')
    db.execute('pragma cache_size=-8192')
    db.executescript("""
    CREATE TABLE IF NOT EXISTS config(id TEXT PRIMARY KEY, params TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS jobs(stage TEXT,budget INTEGER,id TEXT,p TEXT,seed INTEGER,seconds INTEGER,
        state TEXT DEFAULT 'pending',attempts INTEGER DEFAULT 0,score INTEGER,elapsed REAL,log BLOB,
        PRIMARY KEY(stage,budget,id,p,seed,seconds));
    CREATE INDEX IF NOT EXISTS nextjob ON jobs(stage,state);
    CREATE TABLE IF NOT EXISTS failures(job INTEGER,attempt INTEGER,when_ REAL,error TEXT);
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);
    """)
    db.execute("INSERT OR IGNORE INTO meta VALUES('binary',?)",(BINARY,))
    verify(db.execute("select v from meta where k='binary'").fetchone()[0]==BINARY,'バイナリの違う再開は禁止しています')
    db.commit()
    return db
@contextmanager
def manager():
    import msvcrt
    f=(OUT/'driver.lock').open('a+b')
    try:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        yield
    finally: f.close()

def post(db,stage,chunks):
    with db:
        for b,ids,configs,count,seconds in chunks:
            db.executemany("INSERT OR IGNORE INTO config VALUES (?,?)",((i,json.dumps(configs[i])) for i in ids))
            sequence=[(stage,b,i,p,SEEDS[stage]+j,seconds) for i in ids for j in range(count) for p in PROBLEMS]
            if stage=='time': random.Random(20304+seconds).shuffle(sequence)
            db.executemany("INSERT OR IGNORE INTO jobs(stage,budget,id,p,seed,seconds) VALUES (?,?,?,?,?,?)",sequence)

def prepare(db):
    plan=read(OUT/'plan.json')
    verify(read(OUT/'checks.json')['binary']==BINARY,'実行ファイルが検証版と一致しません')
    if db.execute("select count(*) from jobs where stage='screen'").fetchone()[0]:return
    groups=plan['groups']
    chunks=[]
    for b in [S,L]:
        g=groups[str(b)]
        ids=list(dict.fromkeys(g['G0']+g['base']))
        chunks.append((b,ids,plan['cfg'],3,0))
    # 両予算の全系列を登録する。先頭は要求された6条件、次に基準群。
    for b in [S,L]:
        g=groups[str(b)]
        ids=sorted(set().union(*g.values()))
        random.Random(12122).shuffle(ids)
        chunks.append((b,ids,plan['cfg'],3,0))
    post(db,'screen',chunks)
    status(db)

def status(db):
    counts=db.execute('select stage,budget,seconds,state,count(*) from jobs group by stage,budget,seconds,state').fetchall()
    result=dict(time=datetime.now().isoformat(),binary=BINARY,counts=counts,
                errors=db.execute('select count(*) from failures').fetchone()[0],
                space=shutil.disk_usage(OUT).free)
    if (OUT/'driver.pid').exists():result['driver']=(OUT/'driver.pid').read_text()
    return result
def log(db):
    info=status(db)
    print(info['time'],info['counts'],flush=True)
    with (OUT/'progress.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(info)+'\n')
def execute(db,stage,workers=WORKERS):
    with db:
        db.execute("update jobs set state='pending' where stage=? and state='running'",(stage,))
    last=time.monotonic()
    futures={}
    assigned=0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            memory=psutil.virtual_memory().available
            slots=workers if memory>350_000_000 else min(workers,5 if memory>190_000_000 else 2)
            paused=(OUT/'pause').exists() or shutil.disk_usage(OUT).free<8_000_000_000
            if not paused and len(futures)<slots:
                with db:
                    jobs=db.execute("""select j.rowid,j.id,j.budget,j.p,j.seed,j.seconds,j.attempts,c.params
                       from jobs j indexed by nextjob join config c on c.id=j.id
                       where stage=? and state='pending' order by j.rowid limit ?""",(stage,slots-len(futures))).fetchall()
                    for z,i,b,p,s,seconds,attempt,c in jobs:
                        db.execute("update jobs set state='running',attempts=attempts+1 where rowid=?",(z,))
                        assigned+=1
                        futures[pool.submit(invoke,json.loads(c),p,s,b,seconds)]=(z,attempt+1)
            if not futures: break
            done,_=wait(futures,timeout=15,return_when=FIRST_COMPLETED)
            with db:
                for future in done:
                    z,attempt=futures.pop(future)
                    try:
                        x=future.result()
                        db.execute("update jobs set state='done',score=?,elapsed=?,log=? where rowid=?",(x['score'],x['seconds'],packed(x),z))
                    except Exception as exc:
                        db.execute('insert into failures values(?,?,?,?)',(z,attempt,time.time(),str(exc)))
                        db.execute("update jobs set state=? where rowid=?",('failed' if attempt>=3 else 'pending',z))
                        print('実行失敗',z,attempt,exc,flush=True)
            if time.monotonic()-last>60:
                log(db)
                last=time.monotonic()
    log(db)
    verify(not db.execute("select 1 from jobs where stage=? and state!='done' limit 1",(stage,)).fetchone(),
           '一時停止、容量不足、または3回失敗した試行があります。台帳を確認してください。')
def driver():
    with manager():
        db=connect()
        (OUT/'driver.pid').write_text(str(os.getpid()))
        prepare(db)
        log(db)
        execute(db,'screen')
        from pipeline import finish
        finish(db)

if __name__=='__main__':
    action=sys.argv[1]
    if action=='run':driver()
    elif action=='status':print(status(connect()))
    elif action=='init':
        with manager():
            db=connect()
            prepare(db)
            print(status(db))
    elif action=='retry':
        with manager():
            db=connect()
            with db:db.execute("update jobs set state='pending',attempts=0 where state='failed'")
    else:raise ValueError('run、status、init、retry のいずれかを指定してください')
