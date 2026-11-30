"""共有用の小容量ZIPをメモリ上で組み、リンク・行数・ハッシュを検証してから新規保存する。"""
import csv
import hashlib
import io
import json
import os
import posixpath
import re
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
DOC = Path('docs/research_records/2026-11-25')
REC = Path('results/research_records/2026-11-25')
CONF = Path('configs')
VIS = Path('visualizer/output')
OUT = DOC/'all_pairs_followup/2026-11-25_GPT用_追加実験.zip'
if OUT.exists():
    raise FileExistsError('既存ZIPを保護するため停止します')
MAIN = DOC/'all_pairs_followup/results.md'
factor_graphs = sorted((VIS/'all_pairs_followup/records').glob('**/factorial_gap.png'), key=lambda x:x.stat().st_mtime)
if not MAIN.is_file() or not factor_graphs or not (REC/'equal_time_8_analysis/analysis.json').is_file():
    raise FileNotFoundError('統合本文、2つ目の図、または固定時間の集計が未完成です')
entries, locations, omitted, original_hashes = {}, {}, {}, {}
table_checks = {}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def register(source, dest):
    if not source.is_file():
        raise FileNotFoundError(f'収録原本がありません {source}')
    locations[source.resolve()] = dest
    original_hashes[dest] = sha(source.read_bytes())

def put(dest, data):
    assert dest not in entries, dest
    entries[dest] = data.encode('utf-8') if isinstance(data,str) else data

def clean(obj):
    if isinstance(obj, dict):
        return {k: clean(v) for k,v in obj.items()}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    if isinstance(obj,str) and re.match(r'^[A-Za-z]:[\\/]',obj):
        p=Path(obj)
        return '原本ID：' + (p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else p.name)
    return obj

def make_json(obj):
    return json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n'

def workbook_inputs(p):
    d=json.loads(p.read_text(encoding='utf-8-sig'))
    if 'executable' not in d: # 親子診断は専用の小型マニフェスト
        return clean(d)
    fields=('schema_version','created_at_jst','experiment','experiment_file','executable','instances','configs',
            'references','references_file','difficulty_catalog_file','workers','trial_order_seed','run_count','trial_plan')
    return clean({k:d[k] for k in fields if k in d})

register(MAIN,'results.md')
for sub, folder in [('all_pairs_extension','extension'),('paired_audit','audit'),('offspring','offspring'),('equal_time_8','fixed_time')]:
    register(DOC/sub/'results.md',f'{folder}/results.md')
for sub in ['friday_critical_transfer','friday_matched_band']:
    register(Path('docs/research_records/2026-11-24')/sub/'results.md',f'background/{sub}.md')
for d,folder,files in [
    (DOC/'paired_audit','audit',['paired_runs.csv','problem_distribution.csv','audit.json']),
    (REC/'all_pairs_extension','extension',['pairs.csv','analysis.json']),
    (REC/'ga_sa_factorial','factorial',['paired_blocks.csv','runs.csv','analysis.json']),
    (DOC/'offspring','offspring',['birth_counts.csv','by_instance.csv','paired_birth_metrics.csv','replay_verification.csv','summary.json']),
    (REC/'equal_time_8_analysis','fixed_time',['paired_blocks.csv','runs.csv','analysis.json'])]:
    for f in files: register(d/f,f'{folder}/{f}')
for sub,folder in [('all_pairs_extension','extension'),('ga_sa_factorial','factorial'),('offspring','offspring'),('equal_time_8','fixed_time')]:
    register(CONF/('2026-11-25_'+sub)/'protocol.md',f'{folder}/protocol.md')
for name in ['all_pairs_extension','ga_only_factorial','equal_time_8','offspring']:
    register(REC/name/'manifest.json',f'provenance/{name}_inputs.json')
register(VIS/'all_pairs_extension/2026-11-25/paired_gap.png','figures/paired_gap.png')
register(factor_graphs[-1], 'figures/factorial_gap.png')
register(VIS/'paired_audit/records/2026-11-25/fixed_instances/per_seed_gap.png','figures/historical_gap.png')

def rel(dest, other):
    return posixpath.relpath(other,posixpath.dirname(dest) or '.')

linkre = re.compile(r'(!?)\[([^]\n]*)\]\(([^)\n]+)\)')
def rewrite_markdown(path,dest):
    def replace(match):
        image,text,raw=match.groups()
        target,_,anchor=unquote(raw.strip('<>')).partition('#')
        if not target:
            return match.group()
        p=(path.parent/target).resolve()
        if p in locations:
            target=rel(dest,locations[p])+('#'+anchor if anchor else '')
            return f'{image}[{text}]({target})'
        if p.is_file() and p.name=='index.html' and 'all_pairs_followup' in str(p):
            return f'[{text}]({rel(dest,"figures/index.html")})'
        if p.is_file() and p.name=='factorial_gap.png' and 'all_pairs_followup' in str(p):
            return f'{image}[{text}]({rel(dest,"figures/factorial_gap.png")})'
        if not p.exists() or not p.is_relative_to(ROOT):
            raise ValueError(f'リンク元の実体がありません {path} → {target}')
        key=p.relative_to(ROOT).as_posix()
        identifier=omitted.setdefault(key,'input-'+str(len(omitted)+1))
        reference=rel(dest,'provenance/references.md')+'#'+identifier
        return f'[{text}（原本の識別情報）]({reference})'
    body=linkre.sub(replace,path.read_text(encoding='utf-8-sig'))
    return body

for path,dest in locations.items():
    raw=path.read_bytes()
    if path.name=='manifest.json':
        put(dest,make_json(workbook_inputs(path)))
    elif path.suffix=='.md':
        article=rewrite_markdown(path,dest)
        if dest=='results.md' and '](figures/factorial_gap.png)' not in article:
            section='## 3．選抜後、どのような子が生まれたか'
            assert section in article
            article=article.replace(section,'![各問題で比較した4方式の評価結果](figures/factorial_gap.png)\n\n'+section)
        put(dest,article)
    elif path.suffix=='.json':
        obj=json.loads(raw.decode('utf-8-sig'))
        if dest=='audit/audit.json':
            obj['figure']='../figures/historical_gap.png'
        put(dest,make_json(clean(obj)))
    else: put(dest,raw)

put('figures/index.html','<!doctype html><html lang="ja"><meta charset="utf-8"><title>追加実験の2図</title><h1>追加実験の2図</h1><h2>固定8問の対応差</h2><img src="paired_gap.png" style="max-width:100%" alt="問題別の対応差"><h2>GAのみ・周期SAありの比較</h2><img src="factorial_gap.png" style="max-width:100%" alt="4条件の比較"><p><a href="../results.md">統合報告へ戻る</a></p></html>')
catalog=['# 識別情報と計時','',
         '下記は出典の識別子。ここに記載した元コード・巨大生ログ・過去実験原本の一部は研究フォルダに保管している。判断に用いた対応差、指標ごとの詳細、入力の識別情報、再標本化条件はこのZIPに含む。', '',
         '同梱の各 inputs.json は実験順と入力のSHA-256を含むマニフェストの抜粋で、端末固有の場所は原本IDに置き換えた。原データ加工前の各ファイルとZIP内ファイルのSHA-256を [検査情報](archive_checks.json) で確認できる。', '']
for key,identifier in omitted.items():
    path=Path(key)
    catalog.extend([f'<a id="{identifier}"></a>',f'### {identifier}', '',f'原本ID `{key}`', '',
                    (f'SHA-256 `{sha(path.read_bytes())}`' if path.is_file() else '試行ごとの原ログが格納されたディレクトリ。対応差と検証記録は同梱。'),''])
put('provenance/references.md','\n'.join(catalog))

put('README.md','''# 2026年11月25日　全対順序エントロピーの追加実験

最初に [統合報告](results.md) を読む。日本語本文の表と図だけで研究の問い、固定条件、効果量、適用範囲を理解できる。研究フォルダへのアクセスは不要。

| 検討 | 内容と明細 |
|---|---|
| 11月24日までの原本再集計 | [説明](audit/results.md)・[5条件の440対応差](audit/paired_runs.csv)・[問題別の分布](audit/problem_distribution.csv)・[区間とswv06依存](audit/audit.json) |
| 追加8問・各20 seed | [問題別結果](extension/results.md)・[旧5と新15の計160対応差](extension/pairs.csv)・[全数値](extension/analysis.json)・[分布図](figures/paired_gap.png) |
| SAの有無とH選抜 | [測定前の仕様](factorial/protocol.md)・[120組の4条件](factorial/paired_blocks.csv)・[480試行の時間と配分](factorial/runs.csv)・[問題別推定・再標本化](factorial/analysis.json)・[比較図](figures/factorial_gap.png) |
| 親と子 | [定義・限界・計時](offspring/results.md)・[親と子の件数](offspring/birth_counts.csv)・[対応指標](offspring/paired_birth_metrics.csv)・[問題別集計](offspring/by_instance.csv)・[原実行との再現照合80件](offspring/replay_verification.csv) |
| 追加8問で各方式3秒 | [3秒の結果](fixed_time/results.md)・[測定前の仕様](fixed_time/protocol.md)・[40対応差](fixed_time/paired_blocks.csv)・[80試行の実測](fixed_time/runs.csv)・[固定8問の区間と計時](fixed_time/analysis.json) |

Gap = 100 ×（最良メイクスパン − 公開最適値）/ 公開最適値。差の主な向きはH選抜 − 同順位帯ランダム。負がH選抜の改善方向。差の差は「SAありのH差 − GAのみのH差」で、正ならSAありでHによる改善幅が小さい方向。問題を固定し、同じ問題・seedで方式を対応させている。

11月24日の830は再現照合を含む実行数。旧5 seedは追試の統合20 seedにも含まれる。新15 seedのSAありは4条件比較にも再利用し、出生観測はそのうち5 seedを再生した。異なるCSVに同じ試行が現れるため足し合わせて独立標本数としない。

[識別情報・原本照合](provenance/references.md) ／ [ZIP内ファイルの行数とSHA-256](provenance/archive_checks.json)
''')
expected={'audit/paired_runs.csv':440,'audit/problem_distribution.csv':40,'extension/pairs.csv':160,
          'factorial/paired_blocks.csv':120,'factorial/runs.csv':480,'fixed_time/paired_blocks.csv':40,
          'fixed_time/runs.csv':80,'offspring/birth_counts.csv':1920,'offspring/paired_birth_metrics.csv':4000,
          'offspring/by_instance.csv':800,'offspring/replay_verification.csv':80}
for n,count in expected.items():
    data=list(csv.DictReader(io.StringIO(entries[n].decode('utf-8-sig'))))
    assert len(data)==count,(n,len(data))
    table_checks[n]=count
    if n in ('factorial/paired_blocks.csv','fixed_time/paired_blocks.csv','extension/pairs.csv'):
        assert len({(r.get('problem',r.get('instance')),r['seed']) for r in data})==count
    if n=='extension/pairs.csv':
        assert Counter(r['cohort'] for r in data)=={'old5':40,'new15':120}
    if n=='audit/paired_runs.csv':
        assert Counter(r['cohort'] for r in data)=={'discovery':240,'repeat':120,'heldout':40,'million':20,'timed':20}
put('provenance/archive_checks.json',make_json({'data_rows_excluding_header':table_checks,
    'archive_member_sha256_excluding_self':{n:sha(data) for n,data in sorted(entries.items())},
    'source_file_sha256_before_link_and_path_normalization':original_hashes}))

for n,data in entries.items():
    if n.endswith('.png'):
        assert data.startswith(b'\x89PNG'),n
        continue
    body=data.decode('utf-8-sig')
    assert not re.search(r'[A-Z]:[\\/]|file://|\.\./\.\./\.\./\.\./',body,re.I),n
    if n.endswith('.md') or n.endswith('.html'):
        links=[m.group(3) for m in linkre.finditer(body)] if n.endswith('.md') else re.findall(r'(?:src|href)="([^"]+)"',body)
        for t in links:
            target,_,anchor=t.partition('#')
            if target:
                dest=posixpath.normpath(posixpath.join(posixpath.dirname(n),target))
                assert dest in entries,(n,t,dest)
                if anchor and dest=='provenance/references.md':
                    assert f'id="{anchor}"' in entries[dest].decode(),anchor
archive=io.BytesIO()
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=8) as z:
    for n in sorted(entries):
        z.writestr(n,entries[n])
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None and len(z.namelist())==len(entries)
    assert all(z.read(n)==data for n,data in entries.items())
with OUT.open('xb') as out: out.write(archive.getvalue())
with zipfile.ZipFile(OUT) as z: assert z.testzip() is None
print(len(entries),'files',OUT.stat().st_size,'bytes',sha(OUT.read_bytes()))
print(table_checks)
