"""研究の主要結果と実験の経緯をオフラインで読めるHTMLにする。"""

from __future__ import annotations

import base64
from datetime import date
from functools import lru_cache
from html import escape
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import quote
import webbrowser

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUTPUT = HERE / "output" / "research_overview"
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report

if __package__:
    from .critical_vs_all import render_section as render_critical_vs_all
    from .entropy_scale import render_section as render_entropy_scale
    from .gantt_example import render_section as render_gantt_example
    from .sa_vs_proposed import render_section as render_sa_vs_proposed
    from .research_overview_history import RECORDS as EARLY
    from .research_overview_nov24 import RECORDS as NOV24
    from .research_overview_observations import render_observations
    from .research_overview_performance import render_performance
else:
    from critical_vs_all import render_section as render_critical_vs_all
    from entropy_scale import render_section as render_entropy_scale
    from gantt_example import render_section as render_gantt_example
    from sa_vs_proposed import render_section as render_sa_vs_proposed
    from research_overview_history import RECORDS as EARLY
    from research_overview_nov24 import RECORDS as NOV24
    from research_overview_observations import render_observations
    from research_overview_performance import render_performance

DATA25 = "results/research_records/2026-11-25"
DATA26 = "results/research_records/2026-11-26/sa_100k_comparison"
DOC25 = "docs/research_records/2026-11-25"
MARKER = '<meta name="generator" content="JSSP research overview">'
ROOT_TOKEN = "@@RESEARCH_ROOT@@"
ZOOM_DIALOG = """<dialog id="zoom-view" aria-labelledby="zoom-title"><header><h2 id="zoom-title">図の拡大表示</h2>
<form method="dialog"><button>閉じる</button></form></header><div class="pan" tabindex="0" aria-label="拡大図をスクロール"><img alt=""></div></dialog>"""
NAV = [
    ("summary", "主要結果"), ("selection", "H選抜と再現性"), ("generations", "世代ごとの推移"),
    ("entropy-scale", "H＝0.0449の読み方"),
    ("gantt-example", "ガントチャートの例"),
    ("offspring", "親と子の品質"), ("sa-vs-proposed", "単独SAと提案手法"),
    ("performance", "5方式の性能"), ("budget", "評価予算と固定時間"),
    ("critical-vs-all", "全対Hと限定H"), ("critical", "クリティカルパス"), ("history", "実験の経緯"),
]


class Report:
    @staticmethod
    def path(relative: str) -> Path:
        path = (ROOT / relative).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            raise ValueError(f"研究フォルダ内の出典ファイルを確認してください：{relative}")
        return path

    def json(self, relative: str):
        return json.loads(self.path(relative).read_text(encoding="utf-8-sig"))

    def links(self, items):
        links = []
        for label, relative in items:
            path = self.path(relative)
            url = ROOT_TOKEN + "/" + quote(path.relative_to(ROOT).as_posix())
            links.append(f'<a href="{url}">{escape(label)}</a>')
        return '<p class="links"><span>研究フォルダ内の資料</span>' + "".join(links) + "</p>"

    @lru_cache(maxsize=None)
    def data_url(self, relative, mime):
        payload = base64.b64encode(self.path(relative).read_bytes()).decode("ascii")
        return f"data:{mime};base64,{payload}"

    def figure(self, caption, relative):
        url = self.data_url(relative, "image/png")
        return (f'<figure><img src="{url}" alt="{escape(caption, quote=True)}" loading="lazy">'
                f'<figcaption>{escape(caption)} <button hidden type="button" class="zoom">図を拡大</button></figcaption></figure>')

    def download(self, label, relative):
        url = self.data_url(relative, "text/csv;charset=utf-8")
        name = escape(Path(relative).name, quote=True)
        return f'<a href="{url}" download="{name}">{escape(label)}</a>'

    @staticmethod
    def table(headers, rows):
        head = "".join(f'<th scope="col">{escape(str(cell))}</th>' for cell in headers)
        body = []
        for label, *cells in rows:
            values = "".join(f"<td>{escape(str(cell))}</td>" for cell in cells)
            body.append(f'<tr><th scope="row">{escape(str(label))}</th>{values}</tr>')
        return ('<div class="scroll" tabindex="0" role="region" aria-label="比較表">'
                f'<table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def interval(values):
    return " ～ ".join(f"{n:+.3f}" for n in values)


def wins(values):
    return "／".join(str(v) for v in values)


def summary(ui, extension, baseline):
    new = extension["cohorts"]["new15"]["overall"]
    gap, h_value = (new["pairs"]["random4"][key] for key in ("gap_pct", "mean_h"))
    sa = baseline["overall"]["conditions"]["sa"]["gap"]
    kpis = [
        ("H選抜 − 同帯ランダム", f'{gap["difference"]:+.3f} pt', "GA＋周期SAの平均Gap差"),
        ("探索中の平均Hが上昇", f'{h_value["lower_equal_higher"][-1]}／120 組', "同じ問題・seedで比較"),
        ("単独SAの平均Gap", f"{sa:.3f}%", "同じ評価予算の5方式で最小"),
    ]
    cards = "".join(f'<div class="kpi"><small>{a}</small><b>{b}</b><span>{c}</span></div>'
                    for a, b, c in kpis)
    return f"""<section id="summary"><h2>主要結果</h2>
<p>次世代に残す個体を機械上の処理順序の多様性で選ぶと、同じ順位帯から無作為に選ぶ場合より、
GA＋周期SAが得た最良解の平均Gapは小さくなった。一方、同じ評価回数を単独SAに配分すると、さらに小さいGapに到達した。</p>
<div class="kpis">{cards}</div>
<p class="note">追加8問（toy・easy・medium・hard各2問）× 新規15 seed。1試行100,001評価、初期化込み。
メイクスパンは全ジョブの処理が終わる時刻。Gapは 100 ×（得られたメイクスパン − 公開最適値）÷ 公開最適値。0%で最適値に一致し、小さいほどよい。差の単位はパーセントポイント（pt）。</p>
{ui.links([("追加実験の総括", DOC25 + "/all_pairs_followup/results.md"), ("5方式比較の報告書", "docs/research_records/2026-11-26/sa_100k_comparison/results.md"), ("難易度の出典・定義", "docs/benchmark_difficulty.md")])}</section>"""


def selection(ui, data):
    cohort_names = [("old5", "従来5 seed"), ("new15", "新規15 seed"), ("pooled20", "統合20 seed")]
    cohort_rows, detail_tables = [], []
    for key, label in cohort_names:
        group = data["cohorts"][key]
        overall = group["overall"]
        methods = overall["methods"]
        gap = overall["pairs"]["random4"]["gap_pct"]
        cohort_rows.append([label, f'{methods["entropy4"]["gap_pct"]:.3f}', f'{methods["random4"]["gap_pct"]:.3f}',
                            f'{gap["difference"]:+.3f}', interval(gap["ci95"]), wins(gap["lower_equal_higher"])])
        rows = []
        for problem in data["instances"]:
            item = group["by_problem"][problem]
            delta = item["pairs"]["random4"]["gap_pct"]
            h, rand = [item["methods"][m] for m in ("entropy4", "random4")]
            rows.append([problem, item["difficulty"], f'{h["gap_pct"]:.3f}', f'{rand["gap_pct"]:.3f}',
                         f'{delta["difference"]:+.3f}', interval(delta["ci95"]), wins(delta["lower_equal_higher"])])
        table = ui.table(["問題", "難易度", "H選抜 (%)", "ランダム (%)", "差 (pt)", "差の95%区間 (pt)", "H勝／分／敗"], rows)
        detail_tables.append(f'<details><summary>{label}の問題別成績を表示</summary>{table}</details>')
    comparison = ui.table(["追加8問", "H選抜 (%)", "ランダム (%)", "差 (pt)", "差の95%区間 (pt)", "H勝／分／敗"], cohort_rows)
    pooled = data["cohorts"]["pooled20"]["overall"]["methods"]
    return f"""<section id="selection"><h2>全対Hによる選抜は再現したか</h2>
<p>40個体をメイクスパン順に並べ、1位を残す。続いて2～5位、6～9位、10～13位から各1個体を選び、残り36個体を子で埋める。
H選抜では、すでに選んだ個体に加えたときに機械上の処理順序が最も多様になる候補を選ぶ。対照は同じ各順位帯からの一様ランダム選抜。どちらも10世代ごとに最良個体に対してSAを1回実行し、近傍を200回評価する。</p>
<p class="note">全対Hは、各機械・各ジョブ対について、どちらが先かという集団内の比率から求めた二値エントロピーの平均。
全個体の順序が一致すると0、各順序が半々のとき最大の1となる。</p>
{comparison}
<p>新規15 seedでは8問中7問でH選抜の平均Gapが改善した。統合20 seedでは、探索中の平均Hは
{pooled["entropy4"]["mean_h"]:.5f}（H選抜）と{pooled["random4"]["mean_h"]:.5f}（ランダム）。la23ではH選抜の平均Gapが悪化し、ta20jsでは改善幅が最大だった。</p>
{ui.figure("各点は同一問題・seedの最終Gap差。左がH選抜有利。8問を分けて従来5 seedと新規15 seedの散らばりを見る。", "visualizer/output/all_pairs_extension/2026-11-25/paired_gap.png")}
{"".join(detail_tables)}
<p class="note">差は H選抜 − 同帯ランダム。95%区間は対象8問を固定し、各問題内で対応するseedを復元抽出して問題を等重み平均した20,000回のブートストラップ区間。統合20 seedは上の2行を合わせた値。未知の問題へ広げた場合の不確かさはこの区間の対象外。</p>
<p class="links">{ui.download("問題・seedごとの対応差をCSVで保存", DATA25 + "/all_pairs_extension/pairs.csv")}</p>
{ui.links([("問題別の数値と集計条件", DOC25 + "/all_pairs_extension/results.md"), ("原ログの対応照合", DOC25 + "/paired_audit/results.md")])}
</section>"""


def history_entry(ui, item):
    title, question, design, finding = (escape(item[k]) for k in ("title", "question", "design", "finding"))
    fig = ui.figure(*item["figure"]) if item["figure"] else ""
    return f"""<article class="history-entry"><h3>{title}</h3><p>{finding}</p>
<details><summary>問い・実験条件・出典</summary><p><b>問い</b>{question}</p><p><b>条件</b>{design}</p>
{fig}{ui.links(item["sources"])}</details></article>"""


def archive(ui):
    critical = [r for r in NOV24 if r["title"].startswith("クリティカルパス")]
    branches = [r for r in NOV24 if r not in critical]
    critical_entries = "".join(history_entry(ui, r) for r in critical)
    example = ui.links([("機械上の順序と最長経路を図で見る", "visualizer/output/critical-path-example/records/2026-11-24/critical-path-order.html")])
    groups = [("初期実験 ～ 11月20日", EARLY), ("11月24日　保存集団型と世代交代型の追試", branches)]
    history = "".join(f'<div class="era"><h3>{label}</h3>' + "".join(history_entry(ui, r) for r in records) + '</div>' for label, records in groups)
    return f"""<section id="critical"><h2>クリティカルパスに絞ると改善するか</h2>
<p>工程の先行関係と機械上の処理順を固定したとき、合計処理時間が最長になる経路をクリティカルパスと呼ぶ。複数の最長経路が存在し得る。</p>
{critical_entries}{example}</section>
<section id="history"><h2>実験の経緯</h2>
<p>最初は集団HをSAの発動判定に使い、その後、次世代に残す個体や交叉の親を選ぶ方法を調べた。各項目に、当時の問題・seed・予算と出典を収録した。</p>
{history}
<p class="note">11月24日の7実験・830実行には対照の再現照合を含む。日ごとの実行数、世代履歴の再生、子の出生件数は、独立した性能標本として足し合わせていない。</p>
{ui.links([("11月21日時点の引継ぎ", "docs/research_records/2026-11-21/jssp_handoff_2026-11-21.md"), ("11月24日の実験一覧", "docs/research_records/2026-11-24/friday_briefing/morning.md")])}</section>"""


def render():
    ui = Report()
    extension = ui.json(DATA25 + "/all_pairs_extension/analysis.json")
    baseline = ui.json(DATA26 + "/analysis.json")
    scale = render_entropy_scale(ui)
    gantt = render_gantt_example(ui)
    comparison = render_sa_vs_proposed(ui)
    critical = render_critical_vs_all(ui)
    cutoff = date(2026, 11, 30) if scale or gantt or comparison else date(2026, 11, 26)
    if critical:
        cutoff = date(2026, 12, 8)
    optional = {"entropy-scale": scale, "gantt-example": gantt, "sa-vs-proposed": comparison, "critical-vs-all": critical}
    nav = "".join(f'<a href="#{anchor}">{title}</a>' for anchor, title in NAV if optional.get(anchor, True))
    css = (HERE / "research_overview.css").read_text(encoding="utf-8")
    js = (HERE / "research_overview.js").read_text(encoding="utf-8")
    body = "".join([summary(ui, extension, baseline), selection(ui, extension), render_observations(ui, scale + gantt),
                    comparison, render_performance(ui), critical, archive(ui)])
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">{MARKER}<meta name="viewport" content="width=device-width, initial-scale=1">
<title>順序エントロピーとGA＋SAの実験結果｜JSSP研究記録</title><style>{css}</style></head>
<body id="top"><a class="skip" href="#summary">本文へ移動</a>
<header class="cover"><div class="wrap"><p class="dateline">卒業研究 ／ 実験記録　<time datetime="{cutoff}">{cutoff.year}年{cutoff.month}月{cutoff.day}日まで</time></p>
<h1>順序エントロピーとGA＋SAの実験結果</h1>
<p class="intro">ジョブショップスケジューリング問題で、遺伝的アルゴリズム（GA）と焼きなまし法（SA）を比較した。集団に異なる処理順序を残すことは、得られる最良解にどう影響したか。</p></div></header>
<div class="wrap layout"><nav aria-label="目次"><strong>目次</strong>{nav}</nav>
<main>{body}<footer><p>本文・図表とCSVのダウンロードはこのHTMLだけで利用できます。「研究フォルダ内の資料」は、研究フォルダの元の位置から参照できます。</p><a href="#top">ページの先頭へ戻る</a></footer></main></div>
{ZOOM_DIALOG}
<script>{js}</script>
</body></html>"""


def for_directory(html, directory):
    relative = Path(os.path.relpath(ROOT, directory)).as_posix()
    return html.replace(ROOT_TOKEN, quote(relative))


def publish(output=OUTPUT):
    html = render()
    output.mkdir(parents=True, exist_ok=True)
    index = output / "index.html"
    if index.is_symlink() or (index.exists() and MARKER not in index.read_text(encoding="utf-8")[:500]):
        raise ValueError(f"既存の別ファイルがあるため、総合HTMLの最新版を保存できません：{index}")
    latest = for_directory(html, output).encode("utf-8")
    if index.is_file() and index.read_bytes() == latest:
        return index
    with dated_report(output, "overview", first_export=False) as (stage, destination):
        (stage / "index.html").write_bytes(for_directory(html, destination).encode("utf-8"))
    # 完成した日付版を保存した後に、固定の入口だけを原子的に更新する。
    with NamedTemporaryFile(dir=output, delete=False, suffix=".tmp") as tmp:
        temporary_path = Path(tmp.name)
        try:
            tmp.write(latest)
            tmp.flush()
        except BaseException:
            tmp.close()
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary_path, index)
    finally:
        temporary_path.unlink(missing_ok=True)
    return index


def main(argv=None):
    parser = JapaneseArgumentParser(description="保存済みのJSSP実験を一つの総合HTMLに集約します。")
    parser.add_argument("--open", action="store_true", help="生成したHTMLをブラウザーで開く")
    args = parser.parse_args(argv)
    try:
        index = publish()
        print(f"総合HTML：{index}")
        if args.open:
            webbrowser.open(index.as_uri())
    except (OSError, ValueError, KeyError) as error:
        message = f"集計に必要な項目がありません：{error}" if isinstance(error, KeyError) else format_error(error)
        print(f"総合HTMLを作成できませんでした。{message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

