"""世代推移の資料・表・検証値を、研究フォルダへの依存のない配布用ZIPにする。"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from collections import Counter
from hashlib import sha256
from xml.etree import ElementTree as ET
from io import BytesIO, StringIO, TextIOWrapper
from urllib.parse import unquote
import csv
import gzip
import json
import posixpath
import re
import struct
import markdown

ROOT=Path(__file__).resolve().parents[2]
DAY=ROOT/"results/research_records/2026-11-25"
DOC=ROOT/"docs/research_records/2026-11-25/generation_trajectories"
DATA=DAY/"generation_trajectories"
REPLAY=DAY/"generation_population_replay"
FIG=ROOT/"visualizer/output/generation_trajectories/2026-11-25"
DECK=DOC/"世代別の探索推移_スライド14-15.pptx"
OUT=DOC/"2026-11-25_GPT用_世代別推移.zip"
EXPECTED={"run_generation_history.csv":429360,"population_gap_curves.csv":32184,
          "generation_means.csv":32184,"checkpoints.csv":324,"paired_generation_signs.csv":16092,
          "evaluation_budget_means.csv":3744,"replay_verification.csv":240}
HEX=re.compile(r"^[0-9a-f]{64}$")
LINK=re.compile(r"(!?)\[([^\]]*)\]\((?:<([^>]+)>|([^\s)]+))\)")
entries={}
sources={}
def add(p,dest):
    p=p.resolve()
    if not p.is_file(): raise ValueError(f"資料が揃っていません {p}")
    assert dest not in entries and p not in sources
    blob=p.read_bytes()
    entries[dest]=gzip.decompress(blob) if p.name.endswith(".gz") and not dest.endswith(".gz") else blob
    sources[p]=dest
def emit(name,body):
    assert name not in entries
    entries[name]=body.encode("utf-8")
def getj(name):
    return json.loads(entries[name])
def rows(name):
    return csv.DictReader(TextIOWrapper(BytesIO(entries[name]),encoding="utf-8-sig",newline=""))
def validate_links(name):
    s=entries[name].decode("utf8")
    refs=[m.group(3) or m.group(4) for m in LINK.finditer(s)] if name.endswith(".md") else re.findall(r'(?:href|src)="([^"]+)"',s)
    for ref in refs:
        ref=unquote(ref).partition("#")[0]
        if ref:
            actual=posixpath.normpath(posixpath.join(posixpath.dirname(name),ref))
            if actual not in entries: raise ValueError(f"解決できないリンク {name} {ref}")
    return len(refs)
def confirm_pptx(curves):
    ns={"c":"http://schemas.openxmlformats.org/drawingml/2006/chart"}
    specs=[("ALL","mean_best_gap_pct"),("ALL","mean_population_h"),("ta20js","mean_best_gap_pct"),
           ("la23","mean_best_gap_pct"),("ta20js","mean_population_h"),("la23","mean_population_h")]
    with ZipFile(BytesIO(entries[DECK.name])) as deck:
        assert deck.testzip() is None
        assert len([n for n in deck.namelist() if re.fullmatch(r"ppt/slides/slide[0-9]+.xml",n)])==2
        assert len([n for n in deck.namelist() if n.endswith(".xlsx")])==6
        for i,(problem,field) in enumerate(specs,1):
            part=next(n for n in deck.namelist() if n.endswith(f"/charts/chart{i}.xml"))
            chart=ET.fromstring(deck.read(part))
            series=chart.findall(".//c:ser",ns)
            assert len(series)==2
            for ser,m in zip(series,("entropy4","random4")):
                cat=ser.findall("./c:cat//c:pt/c:v",ns) or ser.findall("./c:xVal//c:pt/c:v",ns)
                val=ser.findall("./c:val//c:pt/c:v",ns) or ser.findall("./c:yVal//c:pt/c:v",ns)
                assert len(cat)==len(val)==1788
                for ix,(x,y) in enumerate(zip(cat,val)):
                    assert int(x.text)==ix and abs(float(y.text)-curves[problem,m,ix][field]) < 5.1e-10
            assert chart.find("c:externalData",ns) is not None
        return len(specs)*2*1788

def collect():
    # Markdownや図の指紋はパッケージ作成時点の完成したものを保存する。
    add(DECK,DECK.name)
    for label in ("slide14_overall","slide15_examples","appendix_all_gap","appendix_all_h","appendix_evaluation_budget"):
        for ext in ("png","svg"):
            p=FIG/(label+"."+ext); add(p,"figures/"+p.name)
            b=entries[sources[p.resolve()]]
            if ext=="png": assert b[:8]==b"\x89PNG\r\n\x1a\n" and min(struct.unpack(">II",b[16:24]))>=500
            else: assert ET.fromstring(b).tag.endswith("svg")
    for p in [*(DATA/(k+".gz") for k in ("run_generation_history.csv","population_gap_curves.csv","generation_means.csv","paired_generation_signs.csv")),
              DATA/"checkpoints.csv",DATA/"evaluation_budget_means.csv"]:
        add(p,"data/"+p.name.removesuffix(".gz"))
    add(REPLAY/"replay_verification.csv","verification/replay_verification.csv")
    for p,dest in [(DATA/"base_verification.json","base_sources.json"),(DATA/"join_verification.json","join.json"),
                   (DATA/"curve_findings.json","curve_findings.json"),(REPLAY/"verification.json","population_replay.json"),
                   (DATA/"evaluation_budget_verification.json","evaluation_budget.json")]:
        add(p,"verification/"+dest)
    # マニフェストはPPTXやCSVの確認に必要な情報に限り、端末の絶対パスを付与しない。
    raw_meta=getj("verification/base_sources.json")
    fingerprints={r["run_id"]:r for r in raw_meta["run_fingerprints"]}
    assert len(fingerprints)==240 and all(HEX.match(r["raw_sha256"]) for r in fingerprints.values())
    verify_rows={r["run_id"]:r for r in rows("verification/replay_verification.csv")}
    assert all(verify_rows[k]["original_raw_sha256"]==v["raw_sha256"] for k,v in fingerprints.items())
    assert getj("verification/population_replay.json")["verified_runs"]==240
    assert getj("verification/join.json")["unique_runs"]==240
    methods=Counter()
    phases=Counter()
    run_c=Counter()
    for row in rows("data/run_generation_history.csv"):
        r=fingerprints[row["run_id"]]
        assert (row["method"],row["problem"],int(row["seed"]))==(r["method"],r["problem"],r["seed"])
        assert int(row["generation"])==run_c[row["run_id"]]
        run_c[row["run_id"]]+=1
        phase=row["phase"];phases[phase]+=1;methods[row["method"]]+=1
        assert int(row["ga_evaluations"])+int(row["sa_evaluations"])==int(row["evaluations"])
        assert int(row["population_size"])==40
    assert len(run_c)==240 and set(run_c.values())=={1789} and phases=={"initial":240,"post_generation":428880,"terminal_partial":240}
    assert methods=={"entropy4":214680,"random4":214680}
    for p,expected in EXPECTED.items():
        loc="verification/" if p=="replay_verification.csv" else "data/"
        actual=sum(run_c.values()) if p=="run_generation_history.csv" else sum(1 for _ in rows(loc+p))
        assert expected==actual,(p,expected,actual)
    curves={(r["problem"],r["method"],int(r["completed_generations"])):{k:float(r[k]) for k in ("mean_population_h","mean_best_gap_pct")}
            for r in rows("data/generation_means.csv")}
    pptx_values=confirm_pptx(curves)
    return raw_meta, pptx_values

def materials():
    dictionary="""# 世代推移データの読み方

発表図を再現する際は [全体・問題別の世代平均](data/generation_means.csv) を使用する。スライド14は `scope=overall`、スライド15は `problem=ta20js` と `problem=la23`。両方とも0～1,787世代まで全世代の2方式を表示する。

## 各試行・各世代

[全429,360行の履歴](data/run_generation_history.csv) の一意キーは `run_id, generation`。問題・seed・方式で同じ原本を追跡できる。データ行はUTF-8の通常CSV。両方式を対にするときは `problem,seed,phase,generation` で照合する。

| 列 | 意味 |
|---|---|
| problem, seed, method, run_id | 問題識別子、両方式共通の乱数seed、選抜法、11月25日のソルバー原本ID。entropy4は全対H選抜、random4は同順位帯ランダム。 |
| optimum | 公開上下界が一致する問題の既知最適メイクスパン。Gap（%）＝100 ×（メイクスパン − optimum）÷ optimum。 |
| phase, generation, completed_generations, generation_complete | initialは40個体の初期集団。post_generationは交代と必要なSAが完了した世代。terminal_partialは1,788世代目の途中で終了し、完了世代数は1,787。世代曲線では別扱い。 |
| evaluations, ga_evaluations, sa_evaluations | 観測までの総評価数とGA・SAの内訳。総評価数は両者の和。初期化の40回はGAに含まれる。 |
| best_makespan, best_gap_pct | 観測時点までに見つけた最良のメイクスパンと最良Gap。 |
| population_h, entropy_before_sa | 現役40個体の機械順序のH（その世代のSA適用後）と、同世代のSA適用前のH。SA未実行なら一致する。 |
| sa_applied | その世代でSAを実行した場合は1、実行しなかった場合は0。 |
| elapsed_seconds | 元の11月25日のソルバー探索開始からの経過秒。 |
| population_size, population_makespan_sum, population_mean_gap_pct | 現役個体数（40）、メイクスパンの整数和、40個体の平均Gap。元ログの探索を観測付きで再生し、時刻などを除いた原出力との一致を照合して結合。途中終了では最後に確定した集団を表す。 |

## 集約表

- [主要世代の抜粋](data/checkpoints.csv) と [全世代の最良Gap・H・平均集団Gap](data/population_gap_curves.csv) は、各問題内の15 seedを平均し、全体では8問を等重みとする。 `mean_population_gap_pct` は各試行の40個体平均Gapを集約した値。
- [対応差と符号](data/paired_generation_signs.csv) の `n_gap_lower/equal/higher` は、H選抜の最良Gapが同帯ランダムより小さい／同じ／大きい組数で、 `n_h_lower/equal/higher` は同じ方向で集団Hを比較した組数。差の単位はGapがパーセントポイント、Hが機械順序エントロピー単位。
- [GA単体とGA＋周期SAを同じ評価数で比べる表](data/evaluation_budget_means.csv) では ga_entropy4 と ga_random4 がGA単体。104評価地点で、評価番号までの最後の最良更新を参照した。

## 照合の記録

[各試行の原本指紋](verification/base_sources.json) ／ [観測再生との240試行の照合票](verification/replay_verification.csv) ／ [観測再生の計時](verification/population_replay.json) ／ [結合時の検証](verification/join.json) ／ [世代差・時期の集計](verification/curve_findings.json) ／ [4条件の評価数・最終値検証](verification/evaluation_budget.json)

個別JSON工程表・実行ファイル・ソルバー本体は研究フォルダで保管されている。照合票のSHA-256は当時のファイルを識別する。再生240回は既存240試行に集団平均の観測を追加する用途で、性能比較の独立な試行数に加えない。"""
    emit("data_dictionary.md",dictionary+"\n")
    aliases={}
    references=[]
    def map_link(match):
        image, label = match.group(1,2)
        label=label.replace('（gzip）','')
        href=unquote(match.group(3) or match.group(4))
        if href.startswith("#"): return match.group()
        path,_,anchor=href.partition("#")
        src=(DOC/path).resolve()
        if src in sources:
            target=sources[src]
        elif src.name==OUT.name:
            target="data_dictionary.md"
        elif src==DOC/"results.md": target="README.md"
        elif src.is_file():
            if src not in aliases:
                aliases[src]=len(aliases)+1
                # 生ログ等は研究フォルダ内原本が存在したこととその指紋を保持する。
                references.append((aliases[src],src.relative_to(ROOT).as_posix(),sha256(src.read_bytes()).hexdigest()))
            target=f"source_notes.md#ref{aliases[src]}"
            anchor=""
        else: raise ValueError(f"本文に未解決の元リンクがあります {href}")
        return f"{image}[{label}]({target}"+(f"#{anchor}" if anchor else "")+")"
    body=LINK.sub(map_link,(DOC/"results.md").read_text(encoding="utf-8"))
    # 日本語ファイル名でスライドを明示し、短い入口を作る。
    intro=f"\n[発表用PowerPoint（2枚）]({DECK.name}) ／ [数表・列・検証方法](data_dictionary.md) ／ [ブラウザーで読む](index.html)\n"
    h,sep,tail=body.partition("\n")
    emit("README.md", h+sep+intro+"\n"+tail.rstrip()+"\n")
    if references:
        lines=["# 原本の識別情報","", "研究フォルダで記録した原本の指紋。グラフと対応数表はすべて本ZIP内に収録した。",""]
        for i,path,digest in references:
            lines.extend([f'<a id="ref{i}"></a>',f"- `{path}`　SHA-256 `{digest}`"])
        emit("source_notes.md","\n".join(lines)+"\n")
    # 外部のフォント・CSS・画像を読み込まない。
    html=markdown.markdown(entries["README.md"].decode(),extensions=["tables","fenced_code"])
    emit("index.html",'<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>世代ごとの探索推移</title><style>body{max-width:1000px;margin:2rem auto;padding:0 1.2rem;font:17px/1.65 "Yu Gothic",Meiryo,sans-serif;color:#25343e}img{display:block;max-width:100%;height:auto}table{border-collapse:collapse}td,th{border-bottom:1px solid #c2ced5;padding:.4em .6em;text-align:left}a{color:#14568a}</style><main>'+html+'</main></html>')
    for n in list(entries):
        if n.endswith((".md",".html")):
            validate_links(n)
            assert not re.search(r'[A-Z]:[\\/]|file://',entries[n].decode(),re.I),n

def publish():
    if OUT.exists(): raise FileExistsError("同名のZIPがすでにあります")
    raw, points=collect()
    materials()
    audit={"counts":EXPECTED,"runs":240,"complete_generations_including_initial":1788,"raw_files_with_sha256":len(raw["run_fingerprints"]),
           "pptx_pages":2,"pptx_charts":6,"pptx_embedded_workbooks":6,"pptx_y_values_verified":points,
           "checks":"各グラフ2系列の0～1787世代を集約CSVに照合。軸・系列の値、全Markdown・HTMLのリンク、PNG/SVG、全ファイルCRCを検証。",
           "entry_sha256":{n:sha256(d).hexdigest() for n,d in sorted(entries.items())}}
    emit("verification/bundle_checks.json",json.dumps(audit,indent=2,ensure_ascii=False)+"\n")
    sink=BytesIO()
    with ZipFile(sink,"w",ZIP_DEFLATED,compresslevel=6) as z:
        for name in sorted(entries):
            z.writestr(name,entries[name])
    payload=sink.getvalue()
    with ZipFile(BytesIO(payload)) as z:
        assert z.testzip() is None and len(z.namelist())==len(entries)
        assert all(sha256(z.read(k)).digest()==sha256(v).digest() for k,v in entries.items())
    with OUT.open("xb") as f: f.write(payload)
    with ZipFile(OUT) as z: assert z.testzip() is None
    print(OUT, len(payload),len(entries),points,sha256(payload).hexdigest(),flush=True)

if __name__=="__main__":
    publish()
