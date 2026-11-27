"""保存済みの世代推移図とデータを日付付きのHTMLにまとめる。"""
from pathlib import Path
import sys
import webbrowser

if __package__:
    from .friday_briefing import ROOT, STYLE, resolve_links
else:
    from friday_briefing import ROOT, STYLE, resolve_links

from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report


def main(argv=None):
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="出力した世代推移をブラウザーで開く")
    args = parser.parse_args(argv)
    source = ROOT / "docs/research_records/2026-11-25/generation_trajectories/results.md"
    try:
        import markdown
        content = markdown.markdown(source.read_text(encoding="utf-8"), extensions=["tables", "fenced_code"])
        with dated_report(ROOT/"visualizer/output/generation_trajectories","generations",first_export=False) as (stage,dest):
            body = resolve_links(content,source,dest)
            page = ('<!doctype html><html lang="ja"><head><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<title>世代ごとの多様性と最良解の推移</title><style>'+STYLE+'</style></head><body><main>'
                    +body+'</main></body></html>')
            (stage/"index.html").write_text(page,encoding="utf-8")
        target = dest/"index.html"
        print(target)
        if args.open:
            webbrowser.open(target.as_uri())
        return 0
    except (ImportError,OSError,ValueError) as exc:
        print("世代推移の表示に失敗しました。"+format_error(exc),file=sys.stderr)
        return 1
