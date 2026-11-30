"""元のスライドを保存し、新規PPTXのスライドとその依存パーツを結合する。"""

import argparse
import copy
import hashlib
import json
import posixpath
import re
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as ET


HERE = Path(__file__).resolve().parent
ORIGINAL = Path("C:/Users/dokuk/Documents/研究室/班ミーティング/10_27発表資料/2026_10_27班MTG_yoshioka.pptx")
NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
    "vt": "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes",
}
PRES = "ppt/presentation.xml"
TYPES = "[Content_Types].xml"
ORIGINAL_MAIN = tuple(range(1, 15))
ORIGINAL_APPENDIX = tuple(range(16, 23))
NEW_COUNT = 12


def q(prefix, local):
    return "{%s}%s" % (NS[prefix], local)


def parse(data):
    return ET.fromstring(data)


def encode(element):
    return ET.tostring(element, encoding="UTF-8", xml_declaration=True, standalone=True)


def load(path):
    with ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}


def relpart(owner):
    if not owner:
        return "_rels/.rels"
    folder, name = posixpath.split(owner)
    return posixpath.join(folder, "_rels", name + ".rels")


def resolve(owner, target):
    target = unquote(target.split("#")[0])
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(owner), target))


def relative(owner, target):
    return posixpath.relpath(target, posixpath.dirname(owner) or ".")


def kind(link):
    return link.get("Type").rsplit("/", 1)[-1]


def ordered(pkg):
    pres, links = parse(pkg[PRES]), parse(pkg[relpart(PRES)])
    lookup = {item.get("Id"): item for item in links}
    ids = pres.find(q("p", "sldIdLst"))
    return [resolve(PRES, lookup[e.get(q("r", "id"))].get("Target")) for e in ids]


def related(pkg, part, relation_type):
    return [resolve(part, e.get("Target")) for e in parse(pkg[relpart(part)]) if kind(e) == relation_type]


def slide_text(xml):
    return "".join(parse(xml).xpath("//a:t/text()", namespaces=NS))


def title(xml):
    slide = parse(xml)
    shapes = slide.xpath("//p:sp[p:nvSpPr/p:nvPr/p:ph[@type='title' or @type='ctrTitle']]", namespaces=NS)
    if not shapes:
        shapes = slide.xpath("//p:sp[p:txBody/a:p/a:r/a:t]", namespaces=NS)
    # Newly drawn titles may have the page-number shape first.
    for shape in shapes:
        value = "".join(shape.xpath(".//a:t/text()", namespaces=NS)).strip()
        if value and not value.isnumeric():
            return value
    return "スライド"


def content_type(types, part):
    for e in types:
        if e.tag == q("ct", "Override") and e.get("PartName") == "/" + part:
            return e.get("ContentType")
    ext = posixpath.splitext(part)[1][1:].lower()
    for e in types:
        if e.tag == q("ct", "Default") and e.get("Extension").lower() == ext:
            return e.get("ContentType")
    return None


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace_runs(pkg, slide, old, new_runs):
    root = parse(pkg[slide])
    found = []
    for p in root.xpath("//p:sp/p:txBody/a:p", namespaces=NS):
        texts = p.xpath("./a:r/a:t", namespaces=NS)
        if "".join(t.text or "" for t in texts) == old:
            found.append(texts)
    if len(found) != 1 or len(found[0]) != len(new_runs):
        raise ValueError(f"原本の段落を照合できません: {slide} / {old}")
    for t, replacement in zip(found[0], new_runs):
        t.text = replacement
    pkg[slide] = encode(root)


def update_existing(pkg, original):
    replace_runs(pkg, original[0], "2026/10/27  班ミーティング",
                 ["2026/11/24 時点　", "班ミーティング"])
    replace_runs(pkg, original[7], "将来的に標準ベンチマークで評価", ["標準ベンチマークで評価"])
    replace_runs(pkg, original[12], "固定周期でSAを実行するのではなく，探索状態を判定してSAの適用を切り替える．",
                 ["前回は，", "", "探索状態を判定して", "SA", "の適用を切り替える手法を検討した．"])


def paginate(pkg, part, number):
    root = parse(pkg[part])
    values = root.xpath("//p:sp[p:nvSpPr/p:nvPr/p:ph[@type='sldNum']]//a:fld/a:t", namespaces=NS)
    if not values and "/slides/" in part:
        raise ValueError(f"元スライドの頁番号が見つかりません: {part}")
    if values:
        for t in values:
            t.text = str(number)
        pkg[part] = encode(root)


def reserve(pkg, preferred, taken):
    folder, basename = posixpath.split(preferred)
    stem, ext = posixpath.splitext(basename)
    if preferred not in pkg and preferred not in taken:
        return preferred
    short = re.sub(r"\d+$", "", stem)
    i = 1
    while True:
        name = posixpath.join(folder, f"{short}{i}{ext}")
        if name not in pkg and name not in taken:
            return name
        i += 1


def import_slides(pkg, update, old_slides, new_slides, types):
    source_types = parse(update[TYPES])
    layout = related(pkg, old_slides[1], "slideLayout")[0]
    base_notes = next(part for part in pkg if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", part))
    notes_master = related(pkg, base_notes, "notesMaster")[0]
    last = max(int(m.group(1)) for name in pkg if (m:=re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name)))
    mapping = {name: f"ppt/slides/slide{n}.xml" for n, name in enumerate(new_slides, start=last+1)}
    if any(n in pkg for n in mapping.values()):
        raise ValueError("追加するスライドの部品名が既存部品と重複しています")
    done = set()

    def import_part(src):
        if src in done:
            return mapping[src]
        dst = mapping.setdefault(src, reserve(pkg, src, set(mapping.values())))
        done.add(src)
        if src not in update:
            raise ValueError(f"新規PPTXで参照パーツが見つかりません: {src}")
        pkg[dst] = update[src]
        declared = content_type(source_types, src)
        if not declared:
            raise ValueError(f"新規パーツの内容型を解決できません: {src}")
        if content_type(types, dst) != declared:
            ET.SubElement(types, q("ct","Override"), PartName="/"+dst, ContentType=declared)
        if src in new_slides:
            node = parse(pkg[dst])
            node.set("showMasterSp", "0")
            pkg[dst] = encode(node)
        if relpart(src) in update:
            links = parse(update[relpart(src)])
            for e in links:
                if e.get("TargetMode") == "External":
                    continue
                target = resolve(src, e.get("Target"))
                k = kind(e)
                if k == "slideLayout":
                    actual = layout
                elif k == "notesMaster":
                    actual = notes_master
                else:
                    actual = import_part(target)
                e.set("Target", relative(dst, actual))
            pkg[relpart(dst)] = encode(links)
        return dst

    for source in new_slides:
        import_part(source)
    return [mapping[source] for source in new_slides]


def merge_table_styles(pkg, update):
    name = "ppt/tableStyles.xml"
    if name not in update or name not in pkg:
        return
    old, new = parse(pkg[name]), parse(update[name])
    existing = {e.get("styleId") for e in old}
    added = 0
    for e in new:
        if e.get("styleId") not in existing:
            old.append(copy.deepcopy(e))
            existing.add(e.get("styleId"))
            added += 1
    if added:
        pkg[name] = encode(old)


def reorder(pkg, original, imported):
    pp, links = parse(pkg[PRES]), parse(pkg[relpart(PRES)])
    ids = pp.find(q("p", "sldIdLst"))
    byrid = {e.get("Id"): e for e in links}
    old_ids = {resolve(PRES, byrid[e.get(q("r","id"))].get("Target")): e for e in ids}
    old_numbers = [int(e.get("id")) for e in ids]
    greatest_rid = max(int(r[3:]) for r in byrid if re.fullmatch(r"rId\d+",r))
    desired = [original[n-1] for n in ORIGINAL_MAIN] + imported + [original[n-1] for n in ORIGINAL_APPENDIX]
    for link in list(links):
        if kind(link) == "slide" and resolve(PRES, link.get("Target")) not in desired:
            links.remove(link)
    for sid in list(ids):
        ids.remove(sid)
    for n, new in enumerate(imported,1):
        rid = f"rId{greatest_rid+n}"
        ET.SubElement(links,q("rel","Relationship"), Id=rid, Type=NS["r"]+"/slide", Target=relative(PRES,new))
        old_ids[new] = ET.Element(q("p","sldId"), {"id": str(max(old_numbers)+n), q("r","id"): rid})
    for slide in desired:
        ids.append(old_ids[slide])
    pkg[PRES], pkg[relpart(PRES)] = encode(pp), encode(links)
    return desired


def reachable(pkg):
    reachable_parts = {TYPES}
    done = set()
    def visit(owner):
        if owner in done:
            return
        done.add(owner)
        if owner:
            if owner not in pkg:
                raise ValueError("PPTX内の参照切れ: " + owner)
            reachable_parts.add(owner)
        rp = relpart(owner)
        if rp not in pkg:
            return
        reachable_parts.add(rp)
        for link in parse(pkg[rp]):
            if link.get("TargetMode") != "External":
                visit(resolve(owner,link.get("Target")))
    visit("")
    return reachable_parts


def verify_xml_links(pkg, name, data):
    doc = parse(data)
    if name.endswith(".rels"):
        keys = [rel.get("Id") for rel in doc]
        if len(keys) != len(set(keys)):
            raise ValueError(f"同じパーツ内でリレーションIDが重複しています: {name}")
        return
    used = {val for element in doc.iter() for key,val in element.attrib.items()
            if key.startswith("{" + NS["r"] + "}") and val}
    if used:
        links = pkg.get(relpart(name))
        assigned = {rel.get("Id") for rel in parse(links)} if links else set()
        if used - assigned:
            raise ValueError(f"定義されていないリレーションIDがあります: {name} / {used-assigned}")


def app_metadata(pkg, desired, original_count):
    part = "docProps/app.xml"
    app = parse(pkg[part])
    app.find(q("ep","Slides")).text = str(len(desired))
    app.find(q("ep","Notes")).text = str(sum(bool(related(pkg,n,"notesSlide")) for n in desired))
    # Original app metadata groups font/theme names first, then the slide titles.
    counts = app.xpath("//ep:HeadingPairs/vt:vector/vt:variant/vt:i4", namespaces=NS)
    if counts and counts[-1].text == str(original_count):
        preceding = sum(int(c.text) for c in counts[:-1])
        counts[-1].text = str(len(desired))
        vector = app.find("ep:TitlesOfParts/vt:vector",NS)
        for e in list(vector)[preceding:]:
            vector.remove(e)
        for n in desired:
            ET.SubElement(vector,q("vt","lpstr")).text = title(pkg[n])
        vector.set("size",str(len(vector)))
    pkg[part] = encode(app)


def assemble(original_path, update_path, out):
    old, update = load(original_path), load(update_path)
    original, fresh = ordered(old), ordered(update)
    if (len(original),len(fresh)) != (22,NEW_COUNT):
        raise ValueError(f"スライドは原本22枚・追加{NEW_COUNT}枚が必要です。現在は{len(original)}枚・{len(fresh)}枚です")
    old_size = parse(old[PRES]).find(q("p","sldSz"))
    new_size = parse(update[PRES]).find(q("p","sldSz"))
    if any(old_size.get(dim) != new_size.get(dim) for dim in ["cx","cy"]):
        raise ValueError(f"新旧PPTXのスライド寸法が異なります: {old_size.attrib} / {new_size.attrib}")
    pkg = dict(old)
    types = parse(pkg[TYPES])
    update_existing(pkg, original)
    imported = import_slides(pkg, update, original, fresh, types)
    merge_table_styles(pkg, update)
    desired = reorder(pkg,original,imported)
    for n,slide in enumerate(desired,1):
        if n > len(ORIGINAL_MAIN) + len(imported):
            paginate(pkg,slide,n)
        if n > len(ORIGINAL_MAIN):
            for note in related(pkg,slide,"notesSlide"):
                paginate(pkg,note,n)
    app_metadata(pkg,desired,len(original))
    keep = reachable(pkg)
    for element in list(types):
        if element.tag == q("ct","Override") and element.get("PartName").lstrip("/") not in keep:
            types.remove(element)
    pkg[TYPES] = encode(types)
    result = {n:data for n,data in pkg.items() if n in keep}
    assert ordered(result)==desired and len(reachable(result))==len(result)
    for n,data in result.items():
        if n != TYPES and not n.endswith(".rels"):
            if not content_type(types,n):
                raise ValueError(f"PPTXパーツの内容型がありません: {n}")
        if n.endswith((".xml",".rels")):
            verify_xml_links(result, n, data)
    if len([n for n in result if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]) != len(desired):
        raise ValueError("プレゼンテーション順に含まれないスライドがあります")
    stable_slides = [i for i in ORIGINAL_MAIN if i not in (1,8,13)]
    for i in stable_slides:
        n = original[i-1]
        assert old[n] == result[n] and old[relpart(n)] == result[relpart(n)]
    unchanged = [n for n in old if n.startswith(("ppt/slideMasters/","ppt/slideLayouts/","ppt/theme/"))]
    assert all(result[n]==old[n] for n in unchanged)
    notes = {}
    for i,slide in enumerate(imported,len(ORIGINAL_MAIN)+1):
        parts = related(result,slide,"notesSlide")
        if len(parts)!=1:
            raise ValueError(f"{i}枚目で発表者ノートが見つかりません")
        note = parse(result[parts[0]])
        body = "".join(note.xpath("//p:sp[p:nvSpPr/p:nvPr/p:ph[@type='body']]//a:t/text()",namespaces=NS))
        if not body.strip():
            raise ValueError(f"{i}枚目の発表者ノートが空です")
        notes[i] = len(body)
    out.parent.mkdir(parents=True,exist_ok=True)
    stage = out.with_suffix(".assembling")
    with ZipFile(stage,"w",compression=ZIP_DEFLATED,compresslevel=6) as archive:
        for n,data in result.items():
            archive.writestr(n,data)
    with ZipFile(stage) as z:
        assert z.testzip() is None
    stage.replace(out)
    audit = {
        "output":str(out),"sha256":sha(out.read_bytes()),"source_sha256":sha(original_path.read_bytes()),
        "new_content_sha256":sha(update_path.read_bytes()),"slide_count":len(desired),
        "old_slides_byte_identical":stable_slides,"old_master_layout_theme_byte_identical":unchanged,
        "reachable_parts":len(result),"internal_relationships_ok":True,"speaker_note_lengths":notes,
        "ordered_slides":[{"page":i,"part":n,"title":title(result[n])} for i,n in enumerate(desired,1)],
    }
    out.with_name(out.stem+"-audit.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf-8")
    return audit


if __name__ == "__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--original", type=Path, default=ORIGINAL)
    ap.add_argument("--new", type=Path, default=HERE/"new_content.pptx")
    ap.add_argument("--output", type=Path, default=HERE/"combined.pptx")
    args=ap.parse_args()
    audit=assemble(args.original,args.new,args.output)
    print(f'{audit["slide_count"]}枚の検証が完了しました: {audit["output"]}')
