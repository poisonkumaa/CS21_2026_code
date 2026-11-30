"""100万評価の3系列のリテラルをネイティブグラフの埋込ブックに結び直す。"""
from pathlib import Path
from io import BytesIO
from copy import deepcopy
import hashlib
import json
import math
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as ET
from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from assemble import NS, encode, load, ordered, q, relative, resolve, relpart, reachable, verify_xml_links

C = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
c = lambda local: '{%s}%s'%(C, local)
base = Path(__file__).resolve().parent
src = base/'combined.pptx'
out = next(base / f'portable{"" if i==1 else i}.pptx' for i in range(1,100) if not (base / f'portable{"" if i==1 else i}.pptx').exists())
old = load(src)
parts = dict(old)
chart_part = 'ppt/slides/charts/chart1.xml'
book_part = 'ppt/embeddings/Microsoft_Excel_Worksheet1.xlsx'
rels_name = relpart(chart_part)
assert book_part not in old and rels_name not in old
doc = ET.fromstring(old[chart_part])
series = doc.findall('.//'+c('ser'))
curves = json.loads((base/'score_curves.json').read_bytes())
labels = [('H選抜','entropy4'),('同順位帯無作為','random4'),('単独SA','sa')]
categories = list(range(10,101,10))
assert len(series)==len(labels)
book = Workbook()
ws = book.active
ws.title = 'ChartData'
ws.append(['予算（万評価）',*(name for name,_ in labels)])
for i,n in enumerate(categories):
    ws.append([n,*(curves[key][i] for _,key in labels)])
ws.column_dimensions['A'].width = 22
for col in 'BCD':
    ws.column_dimensions[col].width = 20
    for n in range(2,12):
        ws[f'{col}{n}'].number_format='0.000'
for i,(s,(name,key)) in enumerate(zip(series,labels),2):
    column=get_column_letter(i)
    tx=s.find(c('tx'));v=tx.find(c('v'));assert v.text==name
    tx.remove(v)
    ref=ET.SubElement(tx,c('strRef'))
    ET.SubElement(ref,c('f')).text=f'ChartData!${column}$1'
    scache=ET.SubElement(ref,c('strCache'))
    ET.SubElement(scache,c('ptCount'),val='1')
    ET.SubElement(ET.SubElement(scache,c('pt'),idx='0'),c('v')).text=name
    for field,col,expected in [('cat','A',categories),('val',column,curves[key])]:
        node=s.find(c(field));lit=node.find(c('numLit'))
        assert [float(t.text) for t in lit.findall(c('pt')+'/'+c('v'))]==list(expected)
        node.remove(lit);ref=ET.SubElement(node,c('numRef'))
        ET.SubElement(ref,c('f')).text=f'ChartData!${col}$2:${col}$11'
        lit.tag=c('numCache');ref.append(lit)
ext=ET.SubElement(doc,c('externalData'),{q('r','id'):'rId1'})
ET.SubElement(ext,c('autoUpdate'),val='0')
relationships=ET.Element(q('rel','Relationships'),nsmap={None:NS['rel']})
ET.SubElement(relationships,q('rel','Relationship'),Id='rId1',Type=NS['r']+'/package',Target=relative(chart_part,book_part))
types=ET.fromstring(parts['[Content_Types].xml'])
ctype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
ET.SubElement(types,q('ct','Override'), PartName='/'+book_part,ContentType=ctype)
mem=BytesIO();book.save(mem)
parts.update({chart_part:encode(doc),rels_name:encode(relationships),book_part:mem.getvalue(),'[Content_Types].xml':encode(types)})
assert {n for n in old if parts[n]!=old[n]}=={chart_part,'[Content_Types].xml'}
assert reachable(parts)==set(parts) and ordered(parts)==ordered(old)
verify_xml_links(parts,chart_part,parts[chart_part])
assert resolve(chart_part,relationships[0].get('Target'))==book_part
with ZipFile(out,'x',compression=ZIP_DEFLATED,compresslevel=6) as z:
    for n,data in parts.items():z.writestr(n,data)
# Reopen both the container and its embedded package; use the actual formula
# ranges to re-read categories and all 30 numeric values, plus the text labels.
with ZipFile(out) as z:
    assert z.testzip() is None
    chart=ET.fromstring(z.read(chart_part))
    reopened=load_workbook(BytesIO(z.read(book_part)),data_only=True,read_only=True)
    for s,(name,key) in zip(chart.findall('.//'+c('ser')),labels):
        for field,reftype,expected in [('tx','strRef',[name]),('cat','numRef',categories),('val','numRef',curves[key])]:
            ref=s.find(c(field)+'/'+c(reftype))
            sheet,rng=ref.find(c('f')).text.split('!')
            rng=rng.replace('$','')
            if ':' in rng:
                vals=[cell.value for row in reopened[sheet][rng] for cell in row]
            else:
                vals=[reopened[sheet][rng].value]
            cache=ref.find(c('strCache' if field=='tx' else 'numCache'))
            cv=[v.text for v in cache.findall(c('pt')+'/'+c('v'))]
            if field=='tx':assert vals==expected==cv
            else:
                assert [float(v) for v in cv]==list(expected)
                assert len(vals)==len(expected) and all(math.isclose(x,y,rel_tol=1.e-14) for x,y in zip(vals,expected))
info={'file':str(out),'sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'source':str(src),
      'slides':len(ordered(parts)),'series':3,'verified_values':30,'chart_part':chart_part,'embedded_workbook':book_part,
      'unchanged_original_parts':len(old)-2,'added_parts':[rels_name,book_part]}
out.with_name(out.stem+'-audit.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
print(out)
