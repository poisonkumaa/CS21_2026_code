"""Compare the fixed entry, dated entry and portable downloads to original records."""
import base64
import csv
import json
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup

QA = Path(__file__).resolve().parent
ROOT = QA.parents[1]
DATA = ROOT / "results/research_records"
DOCS = ROOT / "docs/research_records"
OUTPUT = ROOT / "visualizer/output/research_overview"

def read(path):
    return list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))

def parsed(path):
    return BeautifulSoup(path.read_text(encoding="utf-8"),"html.parser")

def body_rows(el):
    return [[cell.get_text(strip=True) for cell in row.select("th,td")] for row in el.select("tbody tr")]

def normal_links(doc, folder):
    links = []
    for a in doc.select("a[href]"):
        value = a["href"]
        if value.startswith(("data:","#")):
            continue
        path = (folder / unquote(value)).resolve()
        assert path.is_file() and path.is_relative_to(ROOT), path
        links.append(path)
    return links

main = parsed(OUTPUT/"index.html")
version = sorted(OUTPUT.glob("records/*/*/index.html"))[-1]
dated = parsed(version)
assert main.get_text() == dated.get_text()
assert normal_links(main, OUTPUT) == normal_links(dated, version.parent)

files = [DATA/"2026-11-25/all_pairs_extension/pairs.csv",
         DATA/"2026-11-25/generation_trajectories/checkpoints.csv",
         DOCS/"2026-11-25/offspring/paired_birth_metrics.csv",
         DATA/"2026-11-26/sa_100k_comparison/problem_summary.csv",
         DATA/"2026-11-26/sa_100k_comparison/paired_blocks.csv",
         DATA/"2026-11-26/sa_100k_figures/curve_means.csv"]
matches = []
for a in main.select("a[download]"):
    source = next(f for f in files if f.name == a["download"])
    assert base64.b64decode(a["href"].split(",",1)[1]) == source.read_bytes()
    matches.append(source)
assert set(matches) == set(files)

raw = read(files[3])
oracle = json.loads((QA/"oracle.json").read_text(encoding="utf-8"))
primary, problem = main.select("#performance table")
method_order = ["sa","entropy4","random4","ga_entropy4","ga_random4"]
for row, key in zip(body_rows(primary), method_order,strict=True):
    assert float(row[1].rstrip("%")) == oracle["100k_gap_pct_from_600_runs"][key], (row,key)
for row, source in zip(body_rows(problem),raw[1:],strict=True):
    assert row[:3] == [source["problem"],source["difficulty"],f'{int(source["optimum"]):,}']
    assert row[3:8] == [f'{float(source[m]):.3f}' for m in method_order]
    assert row[-1] == "／".join(source[x] for x in ("sa_wins","ties","sa_losses"))
for row, key in zip(body_rows(main.select_one("#selection table")),("old5","new15","combined"),strict=True):
    reference = oracle["cohorts"][key]
    assert float(row[3]) == reference["diff_pp"]
    assert row[-1] == "／".join(str(reference["wins"][k]) for k in ("H","tie","random"))
for row in body_rows(main.select_one("#generations table")):
    generation = row[0].replace(",","")
    if generation in oracle["generation_curves"]:
        pair = oracle["generation_curves"][generation]
        assert [float(x.rstrip("%")) for x in row[1:]] == [pair["entropy4"][0],pair["random4"][0],pair["entropy4"][1],pair["random4"][1]]
print("Validated 2 versions, 6 raw CSV bytes, 5 overall methods, 8 problems x 5 methods, 3 paired cohorts, and 4 sample checkpoints.")
