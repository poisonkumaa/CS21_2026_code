"""同一の探索軌跡をたどり、最良値の更新と停滞を比較する。"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from html import escape
import json
from pathlib import Path
from statistics import mean, median
import sys
import shutil
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from common import read_json
from report_records import dated_report, latest_file

if __package__:
    from .hybrid_budget_comparison import METHODS
    from .plots import STYLE
    from .sa_only_comparison import DIFFICULTIES, table
else:
    from hybrid_budget_comparison import METHODS
    from plots import STYLE
    from sa_only_comparison import DIFFICULTIES, table

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

OUT = ROOT / "visualizer" / "output" / "plateau_comparison"
NAMES = {**METHODS, "ga": "GA単独"}
COLORS = {"sa": "#64529b", "periodic": "#00759a", "h035": "#ad5422", "h0025": "#19815f", "ga": "#784c5d"}
MARKERS = {"sa": "D", "periodic": "o", "h035": "s", "h0025": "^", "ga": "x"}
CSS = """*{box-sizing:border-box}html{color:#1c2e37;background:#fff;font:16px/1.7 system-ui,sans-serif}
body{max-width:1120px;margin:auto;padding:24px clamp(14px,4vw,42px) 48px}h1,h2,h3{line-height:1.4;color:#162e3b}
h1{font-size:clamp(1.6rem,4vw,2.5rem);margin:.4em 0}h2{margin-top:2.1em;border-bottom:2px solid #b5ccd2}
h3{margin-top:1.6em}figure{margin:1.2em 0}img{display:block;width:100%;height:auto}figcaption{font-size:.9rem;color:#405863}
a{color:#005f75}table{border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:.93rem;width:100%}
th,td{white-space:nowrap;text-align:right;border-bottom:1px solid #d1dce1;padding:.4em .7em}th{background:#ebf3f5}
tr>:first-child{text-align:left}.scroll{overflow:auto}summary{cursor:pointer;font-weight:600}
details{margin:1.25em 0}nav,.controls{display:flex;flex-wrap:wrap;gap:.35em 1.2em;margin:1em 0}
select{font:inherit;color:inherit}#trace{display:block;width:100%;height:auto}#trace line{vector-effect:non-scaling-stroke}
#trace text{font:13px system-ui,sans-serif;fill:#2b4654}.swatch{display:inline-block;width:1em;height:.23em;margin-right:.4em;
vertical-align:middle}.trace-legend{display:flex;flex-wrap:wrap;gap:.25em 1em;font-size:.88rem}"""


def evaluation_ticks(value, _position):
    if value >= 10000:
        return f"{value / 10000:g}万"
    return f"{value:,.0f}"


def save_figure(fig, path):
    for ext in (".svg", ".png"):
        fig.savefig(path.with_suffix(ext), dpi=160)
    plt.close(fig)


def figure(name, alt):
    return (f'<figure><img src="{name}.svg" alt="{escape(alt)}">'
            f'<figcaption><a href="{name}.png" download>PNGを保存</a> ・ '
            f'<a href="{name}.svg" download>SVGを保存</a></figcaption></figure>')


def archive_curve(ax, checkpoints, stats, methods, *, start=0):
    index = next(i for i, n in enumerate(checkpoints) if n >= start)
    x = checkpoints[index:]
    for method in methods:
        row = stats[method]
        values = row["mean_gap_pct"][index:]
        ax.fill_between(x, row["mean_gap_lower_pct"][index:], values, color=COLORS[method], alpha=.14)
        ax.plot(x, values, marker=MARKERS[method], color=COLORS[method], markersize=4,
                label=METHODS[method], linestyle="--" if method == "sa" else "-")
    ax.xaxis.set_major_formatter(FuncFormatter(evaluation_ticks))
    ax.grid(axis="y", alpha=.22)


def archive_charts(archive, out):
    x, methods = archive["checkpoints"], archive["methods"]
    groups = archive["groups"]
    with plt.rc_context(STYLE):
        fig, (overview, tail) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
        overview.set(xscale="log", title="全12問の平均")
        archive_curve(overview, x, groups["all"], methods)
        overview.set_ylim(bottom=0)
        overview.set_xticks([1000, 10000, 100000, 1000000])
        overview.set_xlabel("総評価回数（対数目盛）")
        overview.set_ylabel("最良解の平均Gap（%）")
        overview.legend(fontsize=8)
        archive_curve(tail, x, groups["all"], methods, start=700000)
        tail.set_xticks([700000, 800000, 900000, 1000000])
        tail.set(title="終盤の拡大（70万～100万評価）", xlabel="総評価回数", ylabel="最良解の平均Gap（%）")
        save_figure(fig, out / "archive")

        fig, axes = plt.subplots(2, 2, figsize=(9.5, 6), layout="constrained")
        for ax, difficulty in zip(axes.flat, DIFFICULTIES):
            ax.set(xscale="log", title=difficulty)
            archive_curve(ax, x, groups[difficulty], methods)
            ax.set_ylim(bottom=0)
            ax.set_xticks([1000, 10000, 100000, 1000000])
        axes[0, 0].legend(fontsize=8)
        fig.supylabel("最良解の平均Gap（%）")
        fig.supxlabel("総評価回数（対数目盛）")
        save_figure(fig, out / "difficulty")


def count_bounds(lo, hi):
    return str(lo) if lo == hi else f"{lo}～{hi}"


def archive_section(archive):
    methods = archive["methods"]

    def rows_for(group):
        rows = []
        for m in methods:
            r = archive["groups"][group][m]
            changes = count_bounds(r["late_improved_min"], r["late_improved_max"])
            rows.append([METHODS[m], f'{r["mean_gap_pct"][-1]:.3f}%', f'{changes} / {r["runs"]}',
                         f'{r["optimum_hits"]} / {r["runs"]}'])
        return rows

    headers = ["手法", "終了時の平均Gap", "90万評価を超えて改善した試行", "公開最適値に達した試行"]
    detail = "".join(f"<h3>{name}</h3>" + table(headers, rows_for(name)) for name in DIFFICULTIES)
    return ('<section id="archive"><h2>12問・各20 seedの100万評価までの軌跡</h2>'
            '<p>各線は、上限を1,000,001評価に固定した試行の途中経過です。'
            '右の図では同じ試行の70万評価以降を拡大しています。'
            '最良Gapは、その時点までの最良makespanが公開最適値を何%上回るかを表します。'
            'Gapが0%に達した試行は公開最適値と一致しています。</p>'
            + figure("archive", "全12問題の平均Gapの推移と、終盤70万～100万評価の拡大図")
            + '<p>各点には指定評価回数までに記録された最新の最良値を用い、点を線で結びました。'
            '薄い帯は、その直前・直後の記録から求めた平均Gapの範囲です。'
            '90万評価付近の記録間隔により改善件数を一意に決められない場合は、表に下限と上限を示します。</p>'
            + table(headers, rows_for("all")) + '<details><summary>難易度別の推移と最適値到達数</summary>'
            + figure("difficulty", "toy、easy、medium、hard各3問の最良Gapの推移") + detail + '</details></section>')


def summarize_extension(data):
    methods = data["methods"]
    records = defaultdict(list)
    for run in data["runs"]:
        records[run["method"]].append(run)
    cohorts = [{(r["instance"], r["seed"]) for r in records[m]} for m in methods]
    if not cohorts or not cohorts[0] or any(cohort != cohorts[0] for cohort in cohorts):
        raise ValueError("延長実験の手法間で問題とseedの組が揃っていません。")
    limit = data["minimum_evaluations"]
    early = [1001, 3001, 10001, 30001, 100001, 300001, 500001]
    checkpoints = sorted({n for n in early + list(range(1000001, limit, 250000)) + [limit] if n <= limit})
    stats = {}
    for method in methods:
        runs = records[method]
        if len(runs) != len(cohorts[0]) or any(r["evaluations"] < limit for r in runs):
            raise ValueError("延長実験の共通評価回数または試行の重複を確認してください。")
        series = []
        resumed = []
        difficulty_gaps = defaultdict(list)
        for r in runs:
            events = r["best_improvements"]
            x = [e["evaluations"] for e in events]
            if not x or x[0] > checkpoints[0]:
                raise ValueError("延長実験の最初のチェックポイントに最良値の記録がありません。")
            optimum = r["optimum"]
            series.append([(events[bisect_right(x, point) - 1]["makespan"] - optimum) * 100 / optimum
                           for point in checkpoints])
            stop_gap = (r["makespan"] - optimum) * 100 / optimum
            difficulty_gaps[r["difficulty"]].append((series[-1][-1], stop_gap))
            resumed.append(max((b - a - 1 for a, b in zip(x, x[1:])), default=0))
        stats[method] = {
            "curve": [mean(values) for values in zip(*series)],
            "stop_gap": mean(stop for pairs in difficulty_gaps.values() for _, stop in pairs),
            "difficulty_gaps": {name: [mean(column) for column in zip(*pairs)]
                                for name, pairs in difficulty_gaps.items()},
            "stop_median": median(r["evaluations"] for r in runs),
            "optimum": sum(r["optimal"] for r in runs),
            "plateau": sum(r["plateau"] for r in runs),
            "capped": sum(r["termination_reason"] == "evaluation_limit" for r in runs),
            "resumed": sum(n >= data["patience_evaluations"] for n in resumed),
            "count": len(runs),
        }
    return checkpoints, stats


def extension_chart(data, checkpoints, stats, out):
    with plt.rc_context(STYLE):
        fig, (overview, tail) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
        for ax, start in ((overview, 0), (tail, next((i for i, n in enumerate(checkpoints)
                                                    if n >= 1000000), 0))):
            xs = checkpoints[start:]
            for method in data["methods"]:
                ys = stats[method]["curve"][start:]
                ax.plot(xs, ys, color=COLORS[method], label=NAMES[method], marker=MARKERS[method],
                        markevery=max(1, len(xs) // 8), markersize=4, linestyle="--" if method == "sa" else "-")
            ax.grid(axis="y", alpha=.22)
            ax.set_ylabel("最良解の平均Gap（%）")
        overview.set(xscale="log", title="共通予算までの推移", xlabel="総評価回数（対数目盛）", ylim=(0, None))
        overview.set_xticks([n for n in (1000, 10000, 100000, 1000000) if n < checkpoints[-1]]
                            + [checkpoints[-1] // 1000000 * 1000000])
        overview.legend(fontsize=8)
        tail.set(title="100万評価以降の拡大", xlabel="総評価回数")
        for ax in (overview, tail):
            ax.xaxis.set_major_formatter(FuncFormatter(evaluation_ticks))
        save_figure(fig, out / "extension")


def extension_section(data, stats):
    limit = data["minimum_evaluations"]
    patience = data["patience_evaluations"]
    problems = {r["instance"] for r in data["runs"]}
    seeds = sorted({r["seed"] for r in data["runs"]})
    rows = []
    for m in data["methods"]:
        r = stats[m]
        rows.append([NAMES[m], f'{r["curve"][-1]:.3f}%', f'{r["stop_gap"]:.3f}%', f'{r["stop_median"]:,.0f}',
                     f'{r["plateau"]} / {r["count"]}', f'{r["optimum"]} / {r["count"]}', r["capped"],
                     f'{r["resumed"]} / {r["count"]}'])
    difficulty_rows = []
    for difficulty in DIFFICULTIES:
        for i, label in enumerate((f"{limit:,}評価", "停止時")):
            difficulty_rows.append([difficulty, label, *[
                f'{stats[m]["difficulty_gaps"][difficulty][i]:.3f}%' for m in data["methods"]
            ]])
    return ('<section id="extension"><h2>探索を延長したときのスコア</h2>'
            f'<p>同じ{len(problems)}問を各{len(seeds)} seedで測定しました。'
            f'全試行を少なくとも{limit:,}評価まで進め、その後は最良値の更新が連続{patience:,}評価なければ'
            f'停滞と判定します。単独SAは{data["sa_cooling_evaluations"]:,}評価の予算に合わせて冷却し、'
            'その後も探索する場合は下限温度を使います。従来の100万評価で冷却を完了した試行とは冷却速度が異なります。</p>'
            + figure("extension", "延長実験の同一軌跡を、全手法で共通する評価回数まで比較した平均Gap")
            + '<p>図は全試行の記録が揃う範囲で、各時点までの最良値を厳密な更新記録から取り出しています。'
            '表の「停止時」は各試行が実際に終了した時点なので、使った評価回数は試行ごとに異なります。</p>'
            + table(["手法", f"{limit:,}評価の平均Gap", "停止時の平均Gap", "停止評価回数（中央値）",
                     "停滞基準を満たした試行", "公開最適値に到達", "上限で打切り", "長い停滞後に再改善"], rows)
            + f'<p>「長い停滞後に再改善」は、連続{patience:,}評価以上更新がなかった後で、'
            '同じ試行中にさらに良い解を記録した試行数です。停滞基準の成立と最適値への到達は重なることがあります。</p>'
            + '<details><summary>延長実験の難易度別平均Gap</summary>'
            f'<p>各難易度の3問を各{len(seeds)} seedで測定した平均です。小さいほど公開最適値に近い解を示します。</p>'
            + table(["難易度", "評価時点", *[NAMES[m] for m in data["methods"]]], difficulty_rows)
            + '</details></section>')


# Embed the small exact update traces so the interactive chart works in a local HTML file.
TRACE_JS = r"""
const traceData = JSON.parse(document.getElementById("trace-data").textContent);
const {runs, methods, instances} = traceData;
const fmt = x => x.toLocaleString("ja-JP");
const field = id => document.getElementById(id);
function choices(select, items) {
    select.replaceChildren(...items.map(v => new Option(v, v)));
}
choices(field("instance"), instances);
field("instance").value = traceData.initial[0];
function seeds(preferred) {
    const options = [...new Set(runs.filter(r => r.name === field("instance").value).map(r => r.seed))];
    choices(field("seed"), options.sort((a,b) => a-b));
    if (options.includes(Number(preferred))) field("seed").value = preferred;
}
seeds(traceData.initial[1]);
function draw() {
    const svg = field("trace");
    svg.replaceChildren();
    const rows = runs.filter(r => r.name === field("instance").value && r.seed === Number(field("seed").value));
    const end = Math.max(...rows.map(r => r.end));
    const start = field("range").value === "tail" ? Math.min(1000000, end - 1) : 1;
    const optimum = rows[0].optimum;
    const plots = rows.map(r => {
        const previous = r.points.filter(p => p[0] <= start).at(-1);
        const points = r.points.filter(p => p[0] > start);
        if (previous) points.unshift([start, previous[1]]);
        points.push([r.end, r.points.at(-1)[1]]);
        return {r, points};
    });
    const width = Math.max(420, Math.min(1050, svg.clientWidth || 720));
    svg.setAttribute("viewBox", "0 0 " + width + " 300");
    const left = 64, right = width - 20, top = 30, bottom = 238;
    const high = Math.max(optimum+1, ...plots.map(p => p.points[0][1]));
    const x = n => left + (right-left)*(n-start)/(end-start);
    const y = score => bottom - (bottom-top)*(score-optimum)/(high-optimum);
    const shape = (tag, attrs, text) => {
        const obj = document.createElementNS("http://www.w3.org/2000/svg", tag);
        Object.entries(attrs).forEach(([k,v]) => obj.setAttribute(k,v));
        if (text !== undefined) obj.textContent = text;
        svg.append(obj);
        return obj;
    };
    shape("title", {}, field("instance").value + "・seed " + field("seed").value + "の最良makespan");
    for (let i=0; i<=4; i++) {
        const level = Math.round(optimum+i*(high-optimum)/4);
        shape("line",{x1:left, x2:right, y1:y(level), y2:y(level), stroke:i===0?"#708998":"#e1e7e9"});
        shape("text",{x:left-6,y:y(level)+4,"text-anchor":"end"},fmt(level));
    }
    for (let i=0; i<=4; i++) {
        const n = start+(end-start)*i/4;
        const label = n < 10000 ? fmt(Math.round(n)) : (n/10000).toFixed(1).replace(/\.0$/,"")+"万";
        shape("text",{x:x(n),y:bottom+24,"text-anchor":i===4?"end":"middle"},label);
    }
    shape("text",{x:left,y:16},"最良makespan");
    shape("text",{x:(left+right)/2,y:bottom+52,"text-anchor":"middle"},"総評価回数");
    const tbody = field("trace-table");
    tbody.replaceChildren();
    let longest = null;
    for (const {r,points} of plots) {
        const style = methods[r.method];
        let path = "M"+x(points[0][0])+" "+y(points[0][1]);
        for (const [n,score] of points.slice(1)) path += " H"+x(n)+" V"+y(score);
        shape("path",{d:path,stroke:style.color,"stroke-width":2,fill:"none",
                      "stroke-dasharray":r.method==="sa"?"5 2":"none"});
        shape("circle",{cx:x(r.end),cy:y(r.points.at(-1)[1]),r:3.5,fill:style.color});
        for (let i=1; i<r.points.length; i++) {
            const [prev, next] = [r.points[i-1], r.points[i]];
            const span = next[0]-prev[0]-1;
            if (!longest || span>longest.span) longest={method:r.method, span, prev, next};
        }
        const tr = tbody.insertRow();
        for (const value of [style.name, fmt(r.points.at(-1)[1]), fmt(r.points.at(-1)[0]), fmt(r.end),
                            r.status]) tr.insertCell().textContent=value;
    }
    field("trace-note").textContent = longest
        ? "この問題・seedで最も長い停滞の後に更新したのは"+methods[longest.method].name
          +"です。"+fmt(longest.span)+"評価にわたり最良値が"+fmt(longest.prev[1])+"を保ち、"
          +fmt(longest.next[0])+"評価目に"+fmt(longest.next[1])+"まで改善しました。"
        : "観測期間中に初期解以降の最良値更新はありませんでした。";
    field("instance-info").textContent = rows[0].difficulty+" ／ 公開最適makespan "+fmt(optimum);
}
field("instance").addEventListener("change",() => {seeds(field("seed").value); draw();});
field("seed").addEventListener("change",draw);
field("range").addEventListener("change",draw);
window.addEventListener("resize",draw);
draw();
"""


def trace_section(data):
    runs = []
    longest = -1
    initial = None
    for r in data["runs"]:
        points = [[e["evaluations"], e["makespan"]] for e in r["best_improvements"]]
        longest_gap = max((b[0] - a[0] - 1 for a, b in zip(points, points[1:])), default=-1)
        if initial is None or longest_gap > longest:
            longest, initial = longest_gap, (r["instance"], r["seed"])
        status = ("公開最適値に到達" if r["optimal"] else
                  "停滞基準に到達" if r["plateau"] else "評価上限で打切り")
        runs.append({"name": r["instance"], "difficulty": r["difficulty"], "seed": r["seed"],
                     "optimum": r["optimum"], "method": r["method"], "end": r["evaluations"],
                     "status": status, "points": points})
    styles = {m: {"name": NAMES[m], "color": COLORS[m]} for m in data["methods"]}
    js_data = json.dumps({"runs": runs, "methods": styles, "initial": initial,
                          "instances": sorted({r["name"] for r in runs})}, ensure_ascii=False,
                         separators=(",", ":")).replace("<", "\\u003c")
    legend = "".join(f'<span><i class="swatch" style="background:{s["color"]}"></i>{escape(s["name"])}</span>'
                     for s in styles.values())
    return ('<section id="individual"><h2>問題・seed別の最良makespan</h2>'
            '<p>各段差が新しい最良値を得た評価です。右端の点がその試行の実際の終了位置です。'
            '初期表示には、最良値が最も長く横ばいになった後、再び改善した例を選びました。</p>'
            '<div class="controls"><label>問題 <select id="instance"></select></label>'
            '<label>seed <select id="seed"></select></label><label>横軸 <select id="range">'
            '<option value="tail">100万評価以降</option><option value="all">探索全体</option></select></label></div>'
            '<p id="instance-info"></p><svg id="trace" role="img" aria-label="個別試行の最良makespanの階段グラフ"></svg>'
            f'<div class="trace-legend">{legend}</div><p id="trace-note" aria-live="polite"></p>'
            '<div class="scroll"><table><thead><tr><th>手法</th><th>終了時の最良makespan</th>'
            '<th>最後に改善した評価</th><th>終了した評価</th><th>観測結果</th></tr></thead>'
            '<tbody id="trace-table"></tbody></table></div>'
            '<noscript>問題・seed別の切替にはJavaScriptを有効にしてください。全試行の値は延長記録JSONで確認できます。</noscript>'
            f'<script type="application/json" id="trace-data">{js_data}</script><script>{TRACE_JS}</script></section>')


def confirmation_section(data):
    check = data["confirmation"]
    by_method = defaultdict(list)
    for r in check["runs"]:
        by_method[r["method"]].append(r)
    rows, details = [], []
    for method in data["methods"]:
        runs = by_method[method]
        if not runs:
            raise ValueError("停滞後の再確認に手法別の試行が揃っていません。")
        before = mean(100 * (r["initial_stop_makespan"] - r["optimum"]) / r["optimum"] for r in runs)
        after = mean(100 * (r["makespan"] - r["optimum"]) / r["optimum"] for r in runs)
        rows.append([NAMES[method], f"{before:.3f}%", f"{after:.3f}%",
                     f'{sum(r["makespan"] < r["initial_stop_makespan"] for r in runs)} / {len(runs)}',
                     f'{median(r["evaluations"] - r["initial_stop_evaluations"] for r in runs):,.0f}'])
        for r in sorted(runs, key=lambda x: x["instance"]):
            details.append([NAMES[method], r["instance"], r["seed"], r["optimum"], r["initial_stop_makespan"],
                            r["makespan"], f'{r["initial_stop_evaluations"]:,}', f'{r["evaluations"]:,}'])
    names = "、".join(sorted({r["instance"] for r in check["runs"]}))
    return ('<section id="confirmation"><h2>停滞と判定した後の再確認</h2>'
            f'<p>各難易度から事前に選んだ{escape(names)}のseed 0について、'
            f'同じ探索軌跡を最低{check["minimum_evaluations"]:,}評価まで追い、停滞の基準を'
            f'{check["patience_evaluations"]:,}評価連続で更新なしに延ばしました。'
            '同じ問題・seedの最初の停止位置と再確認の終了位置を対応づけています。</p>'
            + table(["手法", "最初の停止時の平均Gap", "再確認後の平均Gap", "再改善した試行", "追加評価数（中央値）"], rows)
            + '<details><summary>各問題のmakespanと評価回数</summary>'
            + table(["手法", "問題", "seed", "公開最適値", "最初の停止時", "再確認後", "最初の停止評価", "再確認の終了評価"],
                    details) + '</details></section>')


def render(archive, extension, out):
    checkpoints, stats = summarize_extension(extension)
    archive_charts(archive, out)
    extension_chart(extension, checkpoints, stats, out)
    html = ('<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>JSSP探索の停滞と最良スコア</title><style>{CSS}</style></head><body><main>'
            '<h1>JSSP探索の停滞と最良スコア</h1>'
            '<p>同じ試行を追い、最良解がいつ、どこまで改善したかを示します。'
            '探索中の最良値を保持するため、どの手法でも曲線は下がるか横ばいになります。'
            '横ばいの長さは探索の停滞を測る指標で、集団の多様性や局所最適性は別途検証が必要です。</p>'
            '<nav aria-label="レポート内の移動"><a href="#extension">延長実験の成績</a>'
            '<a href="#confirmation">停滞後の再確認</a><a href="#individual">問題・seedを選ぶ</a>'
            '<a href="#archive">従来の100万評価の軌跡</a></nav>'
            + extension_section(extension, stats) + confirmation_section(extension) + trace_section(extension)
            + archive_section(archive)
            + '<p>数値のダウンロード　<a href="extension.json" download>延長実験の全改善記録</a> ・ '
            '<a href="archive.json" download>従来の100万評価の集計</a></p></main></body></html>')
    (out / "index.html").write_text(html, encoding="utf-8")


def main(argv=None):
    parser = JapaneseArgumentParser(description="同じ探索軌跡の最良値の推移と停滞を比較します。")
    parser.add_argument("--open", action="store_true", help="生成したレポートをブラウザで開きます")
    args = parser.parse_args(argv)
    try:
        inputs = [latest_file(OUT, kind + "-data", kind + ".json") for kind in ("archive", "extension")]
        missing = [p.name for p in inputs if not p.is_file()]
        if missing:
            raise ValueError("描画に必要な集計JSONがありません。" + "、".join(missing))
        archive, extension = (read_json(p) for p in inputs)
        with dated_report(OUT, "plateau") as (staging, published):
            for source in inputs:
                shutil.copyfile(source, staging / source.name)
            render(archive, extension, staging)
        report = published / "index.html"
        print(f"停滞と最良スコアの比較を保存しました。{report}")
        if args.open:
            webbrowser.open(report.as_uri())
        return 0
    except (OSError, ValueError, TypeError, KeyError, IndexError) as error:
        print(f"探索軌跡を表示できませんでした。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
