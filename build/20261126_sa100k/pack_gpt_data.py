"""卒論発表用の数表と図を外部で読める相対リンク付きのZIPにまとめる。"""
from pathlib import Path
import csv
import hashlib
import io
import json
import posixpath
import re
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "results/research_records/2026-11-26"
DOCS = ROOT / "docs/research_records/2026-11-26/sa_100k_comparison"
PLOTS = ROOT / "visualizer/output/sa_100k_comparison/2026-11-26"
OUT = DOCS / "2026-11-26_GPT用_単独SA_10万評価.zip"
BASE = DATA/"sa_100k_comparison"
M = DOCS/"results.md"
sha = lambda b: hashlib.sha256(b).hexdigest()
entry = {}
mapping = {}


def add(path, dest):
    entry[dest] = path.read_bytes()
    mapping[path.resolve()] = dest


for name, expected in {"problem_summary.csv":9,"paired_blocks.csv":120,"runs.csv":600,"curve_means.csv":2835}.items():
    source = (BASE if name!="curve_means.csv" else DATA/"sa_100k_figures")/name
    add(source,"data/"+name)
    rows = list(csv.DictReader(io.StringIO(entry["data/"+name].decode("utf-8-sig"))))
    assert len(rows)==expected
    if name=="paired_blocks.csv": assert len({(x["problem"],x["seed"]) for x in rows})==120
    if name=="runs.csv": assert len({(x["problem"],x["seed"],x["variant"]) for x in rows})==600
    if name=="curve_means.csv": assert {x["method"] for x in rows}=={"sa","entropy4","random4"}
add(BASE/"analysis.json","data/analysis.json")
add(DATA/"standalone_sa_100k/verification.json","checks/sa_verification.json")
add(DATA/"sa_100k_figures/figure_checks.json","checks/figure_checks.json")
checks=json.loads(entry["checks/figure_checks.json"])
assert sha(entry["data/curve_means.csv"])==checks["plot_csv_sha256"]
for name, sig in checks["figure_sha256"].items():
    assert name in {"endpoint_by_problem.png","endpoint_by_problem.svg","evaluation_trajectory.png","evaluation_trajectory.svg"}
    add(PLOTS/name,"figures/"+name)
    assert sha(entry["figures/"+name])==sig
omissions = {
    (DATA/"standalone_sa_100k/manifest.json").resolve():"SA計測",
    (ROOT/"results/research_records/2026-11-25/ga_sa_factorial/analysis.json").resolve():"元4条件",
    (ROOT/"scripts/analyze_sa_100k_comparison.py").resolve():"集計コード",
}
sources = {"説明":"元研究フォルダ内の出典IDとSHA-256。巨大JSONおよび実行コードは同梱していない。",
           "出典":{label:{"source_id":p.relative_to(ROOT).as_posix(),"sha256":sha(p.read_bytes())} for p,label in omissions.items()}}
entry["checks/source_ids.json"]=(json.dumps(sources,ensure_ascii=False,indent=2)+"\n").encode("utf8")
link_pattern=re.compile(r'(!?)\[([^\]]+)\]\(([^)]+)\)')
def rewrite(m):
    source=(M.parent/m[3]).resolve()
    if source in mapping: return f"{m[1]}[{m[2]}]({mapping[source]})"
    if source in omissions: return f"[{m[2]}（出典ID：{omissions[source]}）](checks/source_ids.json)"
    raise ValueError("出典または同梱先が未定義です "+str(source))

doc=link_pattern.sub(rewrite,M.read_text(encoding="utf8"))
doc += """
## スライドに使う図と元データ

8問×15 seed、初期解を含め100,001総評価の比較である。11月26日に単独SAを120回実測し、11月25日のGA系4条件の480試行と対応付けた。最終値は全5方式、探索推移は単独SA・全対H選抜GA＋周期SA・同順位帯ランダムGA＋周期SAの3方式である。全試行を100万評価まで回した別計測の途中値とは冷却速度が異なる。

- [問題別最終成績（SVG）](figures/endpoint_by_problem.svg) ／ [探索推移（SVG）](figures/evaluation_trajectory.svg)
- [3方式の推移を再作図するCSV（8問＋全体、各105評価地点）](data/curve_means.csv)
- [単独SA120試行の工程表・原本検証結果](checks/sa_verification.json) ／ [作図データ検証結果](checks/figure_checks.json)
"""
entry["README.md"]=doc.encode("utf8")
assert len(checks["checkpoints"])==105
for name,value in entry.items():
    if name.endswith((".md",".json",".csv")):
        s=value.decode("utf-8-sig")
        assert not re.search(r"[A-Z]:[\\/]|file://",s,re.IGNORECASE),name
    if name.endswith(".md"):
        for m in link_pattern.finditer(s):
            assert posixpath.normpath(posixpath.join(posixpath.dirname(name),m[3])) in entry,(name,m[3])
with io.BytesIO() as mem:
    with ZipFile(mem,"w",ZIP_DEFLATED,compresslevel=8) as z:
        for name in sorted(entry):
            z.writestr(name,entry[name])
    with ZipFile(mem) as z:
        assert z.testzip() is None and all(z.read(n)==v for n,v in entry.items())
    with OUT.open("xb") as dst:
        dst.write(mem.getvalue())
with ZipFile(OUT) as z: assert z.testzip() is None
print(OUT,len(entry),OUT.stat().st_size,sha(OUT.read_bytes()))
