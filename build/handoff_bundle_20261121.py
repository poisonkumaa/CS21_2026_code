from pathlib import Path
import hashlib, html.parser, json, os, re, subprocess, sys, tempfile, zipfile
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
DOC=ROOT/'docs/research_records/2026-11-21/jssp_handoff_2026-11-21.md'
ZIP=DOC.with_suffix('.zip')
RAW=ROOT.parent/'results/research_records/2026-11-20'
EVID=ROOT/'visualizer/output/entropy_selection/records/2026-11-20/035128732383__3ci2sdx_entropy_selection'
hashdata=lambda b:hashlib.sha256(b).hexdigest()
def jbytes(item):
    return (json.dumps(item,ensure_ascii=False,indent=2)+'\n').encode('utf8')
def jfile(path):
    return json.loads(path.read_bytes())
def portable(value):
    assert isinstance(value,str)
    s=Path(value).relative_to(ROOT).as_posix()
    assert ':' not in s and not s.startswith('/') and '..' not in Path(s).parts
    return s
def prepare():
    payload={}
    def put(name, data):
        assert name not in payload and not Path(name).is_absolute() and '..' not in Path(name).parts
        payload[name]=data
    def source(path):
        p=ROOT/path
        put(p.relative_to(ROOT).as_posix(),p.read_bytes())
    for name in ['main.cpp','vendor/README.md','vendor/nlohmann/LICENSE.MIT','vendor/nlohmann/json.hpp',
                 'benchmarks-main/LICENSE','benchmarks-main/README.md','benchmarks-main/jobshop/README.md',
                 'benchmarks-main/jobshop/solutions/bks.json','configs/benchmarks/catalog.json',
                 'configs/ft06.json','configs/entropy_sa.json','scripts/check_local_neighborhood.cpp',
                 'tests/test_core.cpp']:
        source(name)
    for pattern in ['src/*.cpp','src/*.hpp','scripts/*.py','configs/2026-11-20_entropy_selection/*',
                    'visualizer/*.py','visualizer/*.js','visualizer/*.css','visualizer/requirements.txt']:
        for path in sorted(ROOT.glob(pattern)):
            if path.is_file(): source(path)
    for config in ['configs/ft06.json','configs/2026-11-20_entropy_selection/entropy_selection.json']:
        for item in jfile(ROOT/config)['instances']: source(item)
    records={}
    evidence=list(sorted(EVID.glob('*')))
    assert len(evidence)==11
    for file in [*evidence,RAW/'entropy_neighborhood/certificate_audit.json',ROOT/'build/independent_neighborhood_audit_20261120.py']:
        original=file.read_bytes()
        data=original
        changed={}
        if file.name in ['batch.json','local.json']:
            j=json.loads(original)
            orig=json.loads(original)
            if file.name=='batch.json':
                j['input_directory']=portable(j['input_directory'])
                for g in j['groups']: g['reference']['source']=portable(g['reference']['source'])
                changed={'input_directory':1,'groups[*].reference.source':len(j['groups'])}
                assert len(j['groups'])==len(orig['groups'])==84
            else:
                j['source']=portable(j['source'])
                changed={'source':1}
            data=jbytes(j)
        put('evidence/'+file.name,data)
        records[file.name]={'source_sha256':hashdata(original),'included_sha256':hashdata(data),'relative_path_fields':changed}
    audit=json.loads(payload['evidence/certificate_audit.json'])
    assert audit['local_report_sha256']==records['local.json']['source_sha256'] and audit['oracle_sha256']==records['independent_neighborhood_audit_20261120.py']['included_sha256']
    put('evidence/file_hashes.json',jbytes(records))
    note='''# 展開後の資料案内

最初に同じ階層の `jssp_handoff_2026-11-21.md` を開いてください。2026年11月20日の最終版グラフは `evidence/index.html` です。ページ、図、表とJSONの閲覧はオフラインでできます。ZIPは展開して使用してください。

## 実験を動かす

Python 3.10以降とC++17対応g++を用意し、展開先を作業フォルダとします。次のコマンドは追加のPythonパッケージを使いません。

```text
python scripts/build.py
python scripts/run_experiments.py --experiment configs/ft06.json --workers 1
```

11月20日の品質比較を再計測するコマンドは次のとおりです。1,680試行分の出力サイズと時間を確保してください。逐次計時は別の84試行です。同じ実行ファイルで両方を走らせると同一条件を照合できます。新しい実験結果は `results/research_records/実行日/` 配下に保存されます。

```text
python scripts/run_experiments.py --experiment configs/2026-11-20_entropy_selection/entropy_selection.json --workers 8
python scripts/run_experiments.py --experiment configs/2026-11-20_entropy_selection/serial_timing.json --workers 1
python scripts/analyze_elite_selection.py --input <新たな主実験出力先>
python scripts/check_local_neighborhood.py --input-dir <新たな主実験出力先> --workers 4
```

グラフの再描画には `visualizer/requirements.txt` のパッケージを使用します。収録済みの測定値・逐次計時表を参照する場合は `evidence/index.html` を開けます。再計測した品質・時間から描く場合は以下を使用し、山括弧の引数を各実行で表示されたパスで置き換えてください。

```text
python visualizer/visualizer.py entropy-selection --effects evidence/effects.json --analysis <新集計のanalysis.json> --local <新近傍検査のlocal.json> --batch <新主実験のsummary.json> --serial-dir <新逐次実験の出力先>
```

検証用12問と動作確認用ft06の入力、公開参照値、カタログ、ソルバー、実験スクリプト、可視化のソースを収録しました。ベンチマークとC++用JSONライブラリの出典とライセンスはそれぞれ `benchmarks-main/` と `vendor/` にあります。完全な歴史的な試行別ログや11月18日以前の設定など、この抜粋に含まれない資料も本文に記載しています。実装・OS・コンパイラ・標準ライブラリが異なる環境では、同じseedに対する乱数処理や計算時間に差が生じ得ます。

## 証拠の複製時の処理

`evidence/batch.json` の `input_directory` と `groups[*].reference.source`（84箇所）、`evidence/local.json` の `source` を、個人の端末名を含まない元プロジェクト基準の相対パスに変換しました。これら2ファイルはJSONを再整形しています。数値、実験条件、ローカルにある元記録はそのままです。証拠の原本と同梱ファイルのSHA-256は `evidence/file_hashes.json` に併記しました。監査証明の `local_report_sha256` は、パスを置換する前の原本のハッシュに対応します。`evidence/independent_neighborhood_audit_20261120.py` は当時の独立検証に使用したプログラムで、実行には当時の全試行の生データと所定の構成が必要です。
'''
    put('README_FIRST.md',note.encode('utf8'))
    return payload
class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__();self.targets=[]
    def handle_starttag(self,tag,attrs):
        for k,v in attrs:
            if k in ('href','src'):self.targets.append(v)
def verify_files(items):
    links=Links();links.feed(items['evidence/index.html'].decode('utf8'))
    for v in links.targets:assert 'evidence/'+v in items,v
    for n,d in items.items():
        if Path(n).suffix in ('.png',):continue
        if n=='jssp_handoff_2026-11-21.md':continue # May document host paths explicitly, inspect in finalize().
        s=d.decode('utf8')
        assert re.search(r'(?i)\b[A-Z]:[\\/](?:Users|Documents and Settings)|/mnt/c/users|/home/dokuk|\bdokuk\b',s) is None, n
    assert sum(x.endswith('.txt') and '/instances/' in x for x in items)==13
    analysis=json.loads(items['evidence/analysis.json'])
    reference=analysis['source']
    configdir='configs/2026-11-20_entropy_selection/'
    for file, expected in [(configdir+'entropy_selection.json',reference['experiment_sha256']),
                           (configdir+'protocol.md',reference['protocol_sha256']),
                           ('configs/benchmarks/catalog.json',reference['difficulty_catalog_sha256']),
                           ('benchmarks-main/jobshop/solutions/bks.json',reference['references_sha256']),
                           *[(configdir+m+'.json',digest) for m,digest in reference['config_sha256'].items()]]:
        assert hashdata(items[file])==expected,file
    for label in ('entropy_selection.json','serial_timing.json'):
        cfg=json.loads(items[configdir+label])
        assert all(path in items for path in [*cfg['instances'],*cfg['configs'],cfg['references'],cfg['difficulty_catalog']])
        for path in cfg['instances']:
            assert hashdata(items[path])==analysis['instances'][Path(path).stem]['instance_sha256']
    assert hashdata(items['scripts/analyze_elite_selection.py'])==analysis['analysis_script_sha256']
def directory(root,payload):
    for n,data in payload.items():
        path=root/n;path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as f:f.write(data)
def run(working,args):
    result=subprocess.run(args,cwd=working,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    if result.returncode!=0:raise ValueError(result.stdout.decode('utf8',errors='replace')[-3000:])
def smoke(pkg):
    run(pkg,[sys.executable,'scripts/build.py'])
    run(pkg,[sys.executable,'scripts/run_experiments.py','--experiment','configs/ft06.json','--workers','1'])
    ft=next((pkg/'results/research_records').glob('*/*/summary.json'))
    assert (jfile(ft)['successful_runs'], jfile(ft)['failed_runs'])==(1,0)
    run(pkg,[sys.executable,'scripts/build.py','--tests'])
    run(pkg,[str(pkg/'build'/('test_core.exe' if os.name=='nt' else 'test_core'))])
    data=jfile(pkg/'evidence/analysis.json')
    exe=pkg/'build'/('jssp.exe' if os.name=='nt' else 'jssp')
    out={}
    for method in ['entropy4','random4','sa']:
        p=next(x for x in data['runs'] if x['instance']=='la37' and x['method']==method and x['seed']==20)
        ref=jfile(RAW/'entropy_elite_100k'/(p['run_id']+'.json'))
        run(pkg,[str(exe),'--instance','benchmarks-main/jobshop/instances/text/Lawrence1984/la37.txt','--seed','20','--config','configs/2026-11-20_entropy_selection/'+method+'.json','--output','build/probe_'+method+'.json'])
        result=jfile(pkg/'build'/('probe_'+method+'.json'))
        assert result['result']==ref['result'] and result['result']['makespan']==p['makespan']
        for field in ['chromosome','best_improvements','schedule']: assert result[field]==ref[field],(method,field)
        out[method]=(p['makespan'],len(result['best_improvements']))
    print('Validated ft06, C++ core test and full la37 checks:',out,flush=True)
def finalize(items):
    if ZIP.exists():raise FileExistsError(ZIP)
    doc=DOC.read_bytes()
    assert doc
    # Real ZIP root document must also be portable. If the repository copy mentions
    # the local root, rewrite only absolute workspace prefixes in the attached copy.
    text=doc.decode('utf8')
    root=str(ROOT)
    for prefix,repl in [(root+'\\',''),(root+'/',''),(root,'.'),(ROOT.as_posix()+'/',''),(ROOT.as_posix(),'.')]:
        text=text.replace(prefix,repl)
    if re.search(r'(?i)\b[A-Z]:[\\/](?:Users|Documents and Settings)|/mnt/c/users|/home/dokuk|\bdokuk\b',text):
        raise ValueError('本文に端末固有のパスが残っています。ZIP版の置換方針を確認してください。')
    assert text==doc.decode('utf8'),'本文にはローカルパスがあります。原本と同一の外部文書の確保が必要です。'
    items[DOC.name]=doc
    verify_files(items)
    # Build and CRC-test in a temporary sibling. Non-replacing hardlink is the publication point.
    with tempfile.TemporaryDirectory(dir=ROOT/'build',prefix='handoff_final_') as temp:
        dest=Path(temp)/'package.zip'
        with zipfile.ZipFile(dest,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=8) as z:
            for n,b in sorted(items.items()):z.writestr(n,b)
        with zipfile.ZipFile(dest) as z:
            assert not z.testzip() and len(z.namelist())==len(set(z.namelist()))==len(items)
            expanded=Path(temp)/'extracted'
            z.extractall(expanded)
            assert all((expanded/n).read_bytes()==b for n,b in items.items())
            smoke(expanded)
            print('Zip entries:',len(items),'ZIP bytes',dest.stat().st_size,'SHA256',hashdata(dest.read_bytes()),flush=True)
        os.link(dest,ZIP)
if __name__=='__main__':
    items=prepare();verify_files(items)
    if sys.argv[1:] == ['build']:finalize(items)
    elif sys.argv[1:]==['prepare']:
        print('Portable source files and evidence ready:',len(items),flush=True)
    else:raise SystemExit('use build or prepare')

