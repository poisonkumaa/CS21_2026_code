from pathlib import Path
from collections import Counter
from statistics import mean
import json,sys,time,xml.etree.ElementTree as ET
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from PIL import Image
root=Path.cwd()
out=root/'visualizer/output/entropy_selection/records'
while True:
    matches=sorted(out.glob('*/*_entropy_selection/index.html'))
    if matches:break
    time.sleep(15)
pagefile=matches[-1]; folder=pagefile.parent
html=pagefile.read_text(encoding='utf-8')
soup=BeautifulSoup(html,'html.parser')
assert soup.html.get('lang')=='ja'
for attr,val in [('a','href'),('img','src')]:
    for el in soup.find_all(attr):
        raw=el.get(val)
        if raw.startswith('#'):continue
        assert (folder/raw).is_file(), (attr,raw)
data,local,effects=[json.loads((folder/name).read_bytes()) for name in ('analysis.json','local.json','effects.json')]
labels=('entropy4','random4','fitness4','periodic2','trigger035','ga','sa')
raw={m:[r for r in data['runs'] if r['method']==m] for m in labels}
tabs=soup.select('table')
tables=[[[x.get_text(strip=True) for x in tr.find_all('td')] for tr in tab.select('tbody tr')] for tab in tabs]
assert len(tables) in (4, 5), list(map(len,tables))
assert [len(t) for t in tables[:4]]==[7,4,4,6]
for row,m in zip(tables[0],labels):
    runs=raw[m];assert len(runs)==240
    assert row[1]==f"{mean(r['gap_pct'] for r in runs):.3f}%"
    if m!='sa':assert row[2]==f"{mean(r['mean_h'] for r in runs):.5f}"
    assert int(row[3])==sum(r['late_stagnation'] for r in runs)
    assert int(row[4])==sum(r['recovery'] for r in runs)
    assert row[5]==f"{local['methods'][m]['local_optima']} / {len(runs)}"
    assert row[6]==f"{mean(r['elapsed_seconds'] for r in runs):.2f}"
for row,ctrl in zip(tables[1],('random4','fitness4','periodic2','trigger035')):
    trialkey=lambda r:(r['instance'],r['seed'])
    x={trialkey(r):r for r in raw['entropy4']}; y={trialkey(r):r for r in raw[ctrl]}
    ds=[x[k]['gap_pct']-y[k]['gap_pct'] for k in x]
    hs=[x[k]['mean_h']-y[k]['mean_h'] for k in x]
    assert row[1]==f"{mean(ds):+.3f}" and row[2]==f"{mean(hs):+.5f}"
    assert row[3]==" / ".join(str(n) for n in (sum(v<0 for v in ds),sum(v==0 for v in ds),sum(v>0 for v in ds)))
for row in tables[2]:
    group=row[0]
    for idx,m in enumerate(labels):
        runs=[r for r in raw[m] if data['instances'][r['instance']]['difficulty']==group]
        assert len(runs)==60 and row[idx+1]==f"{mean(r['gap_pct'] for r in runs):.3f}%"
for i,cohort in enumerate(('original','holdout')):
    for j,m in enumerate(('stagnation','h035','h0025')):
        v=effects['cohorts'][cohort]['groups']['all']['methods'][m]
        assert tables[3][3*i+j][2:]==[f"{v['gap_pct']:.3f}%",f"{v['mean_h_100_500']:.5f}",f"{v['final_h']:.5f}",f"{v['sa_calls']:.2f}"]
if len(tables)>4:
    timing=json.loads((folder/'serial_timing.json').read_bytes())
    for m,row in zip(labels,tables[4],strict=True):
        assert row[1:]==[format(timing['methods'][m][metric],'.3f') for metric in ('mean_seconds','median_seconds')]
assert 'bordellapse' not in html
ET.parse(folder/'selection.svg')
with Image.open(folder/'selection.png') as img:
    assert img.size[0]>=1000 and img.size[1]>=500
    dims=img.size
errors=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True)
    for width in (1280,390):
        page=browser.new_page(viewport={'width':width,'height':800})
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(pagefile.resolve().as_uri(),wait_until='load')
        assert page.locator('img').evaluate_all('(imgs) => imgs.length == 2 && imgs.every(img => img.complete && img.naturalWidth > 0)')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),width
        page.locator('details summary').first.click()
        assert page.locator('details').first.evaluate('(d)=>d.open')
        page.screenshot(path=str(Path(__file__).parent/('report-'+str(width)+'.png')))
        page.close()
    browser.close()
assert not errors,errors
print(str(pagefile),dims,'7 method rows, 4 comparisons, 28 difficulty scores, 6 historical rows, internal links and Edge 1280/390 all verified',flush=True)

