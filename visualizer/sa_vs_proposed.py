"""単独SAと全対H選抜＋周期SAを、同じ問題・seedの最終メイクスパンで比較する。"""
from __future__ import annotations

import csv
from html import escape
import json
from math import isclose
from pathlib import Path
from statistics import mean
import sys
import webbrowser

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT / "results/research_records/2026-11-26/sa_100k_comparison"
OUTPUT = HERE / "output" / "sa_vs_proposed"
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report, latest_file


def relative(path):
    return path.relative_to(ROOT).as_posix()


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def collect():
    analysis = json.loads((SOURCE / "analysis.json").read_text(encoding="utf-8-sig"))
    names, seeds = analysis["problems"], analysis["seeds"]
    raw = [r for r in read_csv(SOURCE / "runs.csv") if r["variant"] in ("sa", "entropy4")]
    lookup = {(r["problem"], int(r["seed"]), r["variant"]): r for r in raw}
    if len(raw) != len(lookup) or len(raw) != 2 * len(names) * len(seeds):
        raise ValueError("2方式の試行に欠落または重複があります。")

    paired = []
    for name in names:
        info = analysis["by_problem"][name]
        optimum = info["optimum"]
        for seed in seeds:
            row = dict(problem=name, difficulty=info["difficulty"], seed=seed, optimum=optimum)
            for prefix, method in (("sa", "sa"), ("h", "entropy4")):
                run = lookup[name, seed, method]
                if int(run["evaluations"]) != 100001 or int(run["optimum"]) != optimum:
                    raise ValueError(f"{name}・seed {seed} の評価予算または公開最適値が一致しません。")
                score = int(run["makespan"])
                gap = (score - optimum) * 100 / optimum
                if not isclose(gap, float(run["gap"]), abs_tol=1e-10):
                    raise ValueError(f"{name}・seed {seed} のGapがメイクスパンから求めた値と異なります。")
                row.update({f"{prefix}_makespan": score, f"{prefix}_gap": gap,
                            f"{prefix}_seconds": float(run["elapsed_seconds"]), f"{prefix}_run_id": run["run_id"]})
            row["diff"] = row["sa_gap"] - row["h_gap"]
            paired.append(row)

    records = []
    for name in [*names, "ALL"]:
        overall = name == "ALL"
        info = analysis["overall"] if overall else analysis["by_problem"][name]
        group = paired if overall else [row for row in paired if row["problem"] == name]
        contrast = info["contrasts"]["sa_minus_entropy4"]
        sa_wins = sum(r["sa_makespan"] < r["h_makespan"] for r in group)
        ties = sum(r["sa_makespan"] == r["h_makespan"] for r in group)
        h_wins = len(group) - sa_wins - ties
        diff = mean(r["diff"] for r in group)
        if [sa_wins, ties, h_wins] != contrast["lower_equal_higher_pairs"] or not isclose(diff, contrast["diff"], abs_tol=1e-10):
            raise ValueError(f"{name} の対応差または勝敗が保存済みの比較結果と一致しません。")
        record = dict(problem=name, difficulty=info.get("difficulty", ""), optimum=info.get("optimum"),
                      n=len(group), diff=diff, ci_low=contrast["ci95"][0], ci_high=contrast["ci95"][1],
                      sa_wins=sa_wins, ties=ties, h_wins=h_wins)
        for prefix in ("sa", "h"):
            record[f"{prefix}_makespan"] = None if overall else mean(r[f"{prefix}_makespan"] for r in group)
            record[f"{prefix}_gap"] = mean(r[f"{prefix}_gap"] for r in group)
            record[f"{prefix}_seconds"] = mean(r[f"{prefix}_seconds"] for r in group)
            record[f"{prefix}_optimal"] = sum(r[f"{prefix}_makespan"] == r["optimum"] for r in group)
        records.append(record)
    return records, paired


def render_section(ui, folder=None):
    if folder is None:
        summary_path = latest_file(OUTPUT, "sa_vs_proposed", "problem_scores.csv")
        if not summary_path.is_file():
            return ""
        folder = summary_path.parent
    summary = read_csv(folder / "problem_scores.csv")
    pairs = read_csv(folder / "paired_scores.csv")
    problem_rows, overall = summary[:-1], summary[-1]
    table = []
    details = []
    for row in problem_rows:
        name = row["problem"]
        table.append((name, row["difficulty"], f'{int(row["optimum"]):,}',
                      f'{float(row["sa_makespan"]):,.2f}', f'{float(row["h_makespan"]):,.2f}',
                      f'{float(row["sa_gap"]):.3f}', f'{float(row["h_gap"]):.3f}', f'{float(row["diff"]):+.3f}',
                      f'[{float(row["ci_low"]):+.3f}, {float(row["ci_high"]):+.3f}]',
                      f'{row["sa_wins"]}／{row["ties"]}／{row["h_wins"]}'))
        seed_rows = []
        for p in (p for p in pairs if p["problem"] == name):
            a, b = int(p["sa_makespan"]), int(p["h_makespan"])
            winner = "同点" if a == b else ("単独SA" if a < b else "提案手法")
            seed_rows.append((p["seed"], a, b, f'{float(p["sa_gap"]):.3f}', f'{float(p["h_gap"]):.3f}', winner))
        seed_table = ui.table(("seed", "SAの値", "提案の値", "SA Gap（%）", "提案 Gap（%）", "良かった方式"), seed_rows)
        details.append(f'<details><summary>{escape(name)} の{len(seed_rows)}組</summary>{seed_table}</details>')
    n_sa = sum(float(row["diff"]) < 0 for row in problem_rows)
    upper = max(problem_rows, key=lambda row: abs(float(row["diff"])))
    la = next(r for r in problem_rows if r["problem"] == "la23")
    yn = next(r for r in problem_rows if r["problem"] == "yn3")
    return f"""<section id="sa-vs-proposed"><h2>単独SAと提案手法の問題別スコア</h2>
<p>提案手法は全対Hでエリートを選ぶ世代交代型GA＋周期SA。どちらも初期化込み100,001評価で終了し、探索中に得た最良メイクスパンを比べた。各問題15 seed、同じ問題・seedで1対応組を作った。</p>
<p><strong>{len(problem_rows)}問中{n_sa}問で単独SAの平均Gapが小さかった。</strong>
8問を等重みで平均すると単独SAは{float(overall["sa_gap"]):.3f}%、提案手法は{float(overall["h_gap"]):.3f}%。
対応差（単独SA − 提案手法）は{float(overall["diff"]):+.3f}ポイント、95%区間は［{float(overall["ci_low"]):+.3f}, {float(overall["ci_high"]):+.3f}］。
{overall["n"]}組の内訳は単独SA {overall["sa_wins"]}勝、同点{overall["ties"]}、提案手法 {overall["h_wins"]}勝だった。</p>
{ui.figure("問題別の平均Gapと、同一seedでの対応差（単独SA − 提案手法）の95%区間。Gapは小さいほどよく、差の負値は単独SAが有利。",relative(folder/"sa_vs_proposed.png"))}
<p>平均差が最大の{escape(upper["problem"])}では単独SAが{abs(float(upper["diff"])):.3f}ポイント良かった。la23で公開最適値{la["optimum"]}に達した回数は単独SA {la["sa_optimal"]}/{la["n"]}、提案手法 {la["h_optimal"]}/{la["n"]}。
yn3は単独SA {yn["sa_wins"]}勝、提案手法 {yn["h_wins"]}勝で、対応差の95%区間は0を含んだ。</p>
<h3>平均メイクスパンと公開最適値</h3>
<p class="note">メイクスパンは全ジョブの処理が終了する時刻。Gap（%）＝100 ×（メイクスパン − 公開最適値）÷ 公開最適値。平均Gapは問題規模をまたいで比較できる。勝敗は各seedの丸める前のメイクスパンで数えた。</p>
{ui.table(("問題","難易度","公開最適値","単独SA 平均値","提案 平均値","SA Gap（%）","提案 Gap（%）","差（pt）","差の95%区間（pt）","SA勝／分／提案勝"),table)}
<details><summary>各seedのメイクスパンと勝敗を確認する</summary>{"".join(details)}</details>
<p class="note">95%区間は対象8問を固定し、問題ごとに対応するseedを20,000回復元抽出して計算したパーセンタイル区間。問題別区間は多重比較未調整。
平均探索時間は単独SA {float(overall["sa_seconds"]):.3f}秒、提案手法 {float(overall["h_seconds"]):.3f}秒（別バッチの参考値）。</p>
<p class="links">{ui.download("問題別の集計値（CSV）",relative(folder/"problem_scores.csv"))}
{ui.download("120組の試行データ（CSV）",relative(folder/"paired_scores.csv"))}</p>
{ui.links([("11月26日の原報告","docs/research_records/2026-11-26/sa_100k_comparison/results.md"),("解析条件と原集計",relative(SOURCE/"analysis.json"))])}</section>"""


def main(argv=None):
    parser = JapaneseArgumentParser(description="単独SAと全対H選抜＋周期SAの問題別スコアを可視化します。")
    parser.add_argument("--open", action="store_true", help="生成した比較図をブラウザーで開く")
    args = parser.parse_args(argv)
    if __package__:
        from . import research_overview as overview
        from .sa_vs_proposed_plot import plot_comparison
    else:
        import research_overview as overview
        from sa_vs_proposed_plot import plot_comparison
    try:
        records, pairs = collect()
        with dated_report(OUTPUT, "sa_vs_proposed", first_export=False) as (stage, target):
            write_csv(stage / "problem_scores.csv", records)
            write_csv(stage / "paired_scores.csv", pairs)
            plot_comparison(stage, records)
            ui = overview.Report()
            section = render_section(ui, stage)
            css = (HERE / "research_overview.css").read_text(encoding="utf-8")
            js = (HERE / "research_overview.js").read_text(encoding="utf-8")
            page = ('<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                    '<title>問題別の最終スコア｜単独SAと提案手法</title><style>' + css + '</style></head><body>'
                    '<main class="wrap">' + section + '</main>' + overview.ZOOM_DIALOG + '<script>' + js + '</script></body></html>')
            (stage / "index.html").write_text(overview.for_directory(page, target), encoding="utf-8")
            image = ui.data_url(relative(stage / "sa_vs_proposed.png"), "image/png")
            caption = "単独SAと全対H選抜＋周期SAの問題別最終Gapと対応差。追加8問の全てで単独SAの平均Gapが小さい。"
            (stage / "sa-by-problem.html").write_text(
                f'<div id="sa-by-problem"><img style="width:100%;height:auto;display:block" src="{image}" alt="{caption}"></div>\n',
                encoding="utf-8")
        overview.publish()
        print(f"問題別の比較：{target / 'index.html'}")
        if args.open:
            webbrowser.open((target / "index.html").as_uri())
    except (OSError, ValueError, KeyError) as error:
        print(f"問題別の比較を作成できませんでした。{format_error(error)}", file=sys.stderr)
        return 1
    return 0

