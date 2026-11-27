"""全対Hの追試・SA有無の解析・原記録へのリンクを日付版HTMLで表示する。"""
from __future__ import annotations

from pathlib import Path
import sys
import webbrowser

if __package__:
    from .friday_briefing import ROOT, STYLE, resolve_links
else:
    from friday_briefing import ROOT, STYLE, resolve_links
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report


def effect_plot(analysis, path):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib import font_manager
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    font = next((f for f in ("BIZ UDPGothic", "Yu Gothic", "Meiryo", "Noto Sans CJK JP")
                 if f in fonts), "sans-serif")
    import numpy as np
    methods = (("h_without_sa", "GAのみ"), ("h_with_sa", "GA＋周期SA"))
    colors = ("#327587", "#9c551c")
    groups = [*analysis["problems"], "8問平均"]
    fig, ax = plt.subplots(figsize=(8.2, 5.75), layout="constrained")
    with plt.rc_context({"font.family": font, "axes.unicode_minus": False}):
        for j, (metric, label) in enumerate(methods):
            vals = [(analysis["overall"] if g == groups[-1] else analysis["by_problem"][g])["contrasts"][metric]
                    for g in groups]
            y = np.arange(len(groups)) + (j-0.5)*0.28
            for pos, item in zip(y, vals):
                ax.plot(item["ci95"], [pos, pos], color=colors[j], lw=1.5)
            ax.plot([val["diff"] for val in vals], y, "o" if j == 0 else "s", color=colors[j], label=label)
        ax.axvline(0, color="#566169", linewidth=0.85)
        ax.axhline(7.5, color="#b3bec3", linewidth=0.9)
        ax.set_yticks(np.arange(len(groups)), groups, fontfamily=font)
        ax.invert_yaxis()
        ax.set_xlabel("平均Gapの対応差（全対H − 同帯ランダム、ポイント）", fontfamily=font)
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="x", alpha=.16)
        ax.legend(loc="upper center", bbox_to_anchor=(.5, 1.13), ncol=2, frameon=False)
        fig.savefig(path, dpi=160)
    plt.close(fig)


def main(argv=None):
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="生成したHTMLを開く")
    args = parser.parse_args(argv)
    try:
        import base64
        import json
        import markdown
        source = ROOT/"docs/research_records/2026-11-25/all_pairs_followup/results.md"
        result = ROOT/"results/research_records/2026-11-25/ga_sa_factorial/analysis.json"
        with dated_report(ROOT/"visualizer/output/all_pairs_followup", "all_pairs", first_export=False) as (stage, dest):
            image_file = stage/"factorial_gap.png"
            effect_plot(json.loads(result.read_text(encoding="utf-8")), image_file)
            content = markdown.markdown(source.read_text(encoding="utf-8"), extensions=["tables", "fenced_code"])
            content = resolve_links(content, source, dest)
            figure = '<figure><img alt="問題別のH選抜の対応効果と95%区間" src="data:image/png;base64,' + base64.b64encode(image_file.read_bytes()).decode("ascii") + '"><figcaption>点は各問題15 seedの平均差、線分は問題内対応seedの95%区間。左側はH選抜のGapが小さい。</figcaption></figure>'
            body = content.replace("<!-- 4条件の図 -->",figure)
            if body == content:
                raise ValueError("要旨内に4条件の図の挿入位置がありません")
            head = '<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>全対H選抜の追試とSAの効果</title><style>' + STYLE + '</style></head><body><main>'
            (stage/"index.html").write_text(head + body + "</main></body></html>", encoding="utf-8")
        print(dest/"index.html")
        if args.open:
            webbrowser.open((dest/"index.html").as_uri())
        return 0
    except (ImportError, OSError, KeyError, ValueError, RuntimeError) as exc:
        print("追試結果の表示に失敗しました。"+format_error(exc), file=sys.stderr)
        return 1
