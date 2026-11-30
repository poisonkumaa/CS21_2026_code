"""金曜発表の要旨と実験図を、新しい日付版のローカルHTMLにまとめる。"""

from pathlib import Path
import base64
import mimetypes
import html
import os
import re
import sys
from urllib.parse import quote, unquote, urlsplit
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report

STYLE = """
*{box-sizing:border-box}
html{color:#172d35;background:#f4f6f6;font-family:"Yu Gothic","Meiryo",sans-serif}
body{margin:0}main{background:white;max-width:1040px;margin:24px auto;padding:46px 64px}
h1,h2,h3{line-height:1.32;letter-spacing:.015em}h1{font-size:clamp(26px,3.0vw,38px);text-wrap:balance;color:#104c4e}
h2{font-size:clamp(22px,2.3vw,29px);margin-top:1.55em;border-bottom:2px solid #bed6d1;padding-bottom:.23em}
h3{margin-top:1.4em;color:#14605d}p,li{line-height:1.75}p{margin:.65em 0}th,td{padding:.5em .75em;text-align:left;border-bottom:1px solid #c4d2d0;white-space:normal;font-variant-numeric:tabular-nums}
th{background:#e9f1ef}table{border-collapse:collapse;width:100%;margin:1em 0;font-size:.95em}
strong{color:#153e43}a{color:#126256}figure{margin:1.3em 0}img{max-width:100%;height:auto;display:block;margin:.9em auto}
blockquote{border-left:4px solid #377d75;padding:.3em 1em;margin:1.2em 0;background:#f1f6f5}
header{color:#426762;letter-spacing:.075em;font-size:.86em}aside{margin-top:1.5em}code{overflow-wrap:anywhere}
.nav{margin:1.6em 0;border-top:1px solid #b8ccc8;padding-top:.65em}.detail{margin-top:3em}ul,ol{padding-left:1.6em}
@media(max-width:650px){main{margin:0;padding:18px 14px}td,th{padding:.38em .25em}table{font-size:.81em}}
@page{size:A4;margin:14mm 16mm}
@media print{html{background:white;font-size:10.8pt}body,main{margin:0;padding:0;max-width:none}main{width:auto}h1{font-size:23pt;margin:.32em 0 .42em}h2{font-size:14pt;margin:.85em 0 .25em}p,li{line-height:1.55}strong{color:#123b3c}h3{font-size:12.2pt}p{margin:.4em 0}header{font-size:8.8pt}
table{font-size:9.8pt;margin:.5em 0}th,td{padding:.4em .5em}blockquote{margin:.7em 0;padding:.3em .8em}a{color:inherit;text-decoration:none}.nav,.detail,.no-print{display:none}ul{margin:.4em 0}}
"""


def resolve_links(fragment, source, dest):
    def replace(match):
        attr, value = match.groups()
        address = urlsplit(html.unescape(value))
        if address.scheme or address.netloc:
            raise ValueError(f'外部の読み込み先を指定できません。{value}')
        if not address.path:
            return match.group(0)
        target = (source.parent / unquote(address.path)).resolve()
        if not target.is_relative_to(ROOT) or not target.exists():
            raise ValueError(f'図または参照先を確認してください。{value}')
        if attr == 'src':
            kind, _ = mimetypes.guess_type(target.name)
            if kind not in ('image/png','image/jpeg','image/svg+xml'):
                raise ValueError(f'埋め込めない図の形式です。{value}')
            data = base64.b64encode(target.read_bytes()).decode('ascii')
            return f'src="data:{kind};base64,{data}"'
        url = quote(Path(os.path.relpath(target,dest)).as_posix(),safe='/_.-')
        if address.fragment:
            url += '#' + quote(address.fragment)
        return f'{attr}="{url}"'
    return re.sub(r'(href|src)="([^"]+)"',replace,fragment)


def print_pdf(page_html, target):
    from playwright.sync_api import sync_playwright, Error as BrowserError
    browser_paths = [Path(os.environ.get(k,''))/p for k,p in (
        ('ProgramFiles','Google/Chrome/Application/chrome.exe'),
        ('ProgramFiles(x86)','Microsoft/Edge/Application/msedge.exe'))]
    with sync_playwright() as p:
        exe = next((str(f) for f in browser_paths if f.is_file()),None)
        try:
            # Prefer the version installed alongside Playwright when it is available.
            bundled = Path(p.chromium.executable_path).is_file()
            browser = p.chromium.launch(executable_path=p.chromium.executable_path if bundled else exe,
                                        headless=True)
            try:
                page=browser.new_page()
                page.set_content(page_html)
                page.emulate_media(media='print')
                page.evaluate('document.fonts.ready')
                page.pdf(path=str(target),prefer_css_page_size=True,print_background=True)
            finally:
                browser.close()
        except BrowserError as error:
            raise ValueError('PDF印刷用ブラウザーを起動または操作できません。Playwright用ChromiumまたはChromeの設定を確認してください。') from error


def main(argv=None):
    p=JapaneseArgumentParser(description='発表要旨・比較図・実験原本を日付別に出力します。')
    p.add_argument('--open',action='store_true',help='作成したHTMLをブラウザーで開きます')
    p.add_argument('--pdf',action='store_true',help='最初の1ページをPDFにも出力します（PlaywrightとChromium系ブラウザーが必要）')
    args=p.parse_args(argv)
    source=ROOT/'docs/research_records/2026-11-24/friday_briefing/morning.md'
    try:
        import markdown
        brief, details=source.read_text(encoding='utf-8').split('<!-- 詳しい結果 -->')
        with dated_report(ROOT/'visualizer/output/friday_briefing','friday',first_export=False) as (stage,dest):
            def render(content):
                return resolve_links(markdown.markdown(content,extensions=['tables','fenced_code']),source,dest)
            header='<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>JSSPの機械順序エントロピーと解品質</title><style>'+STYLE+'</style></head><body><main><header>卒業研究　／　2026年11月24日　実験報告</header>'
            summary=render(brief)
            end='</main></body></html>'
            pdf_link=''
            if args.pdf:
                print_pdf(header+summary+end,stage/'one_page.pdf')
                pdf_link='<a href="one_page.pdf">1ページ要旨（PDF）</a>　'
            nav='<nav class="nav">'+pdf_link+'<a href="#detail">図・問題別成績・計算時間・再実行方法</a></nav>'
            (stage/'index.html').write_text(header+summary+nav+'<div class="detail" id="detail">'+render(details)+'</div>'+end,encoding='utf-8')
        print(dest/'index.html')
        if args.open:
            webbrowser.open((dest/'index.html').as_uri())
        return 0
    except ImportError as e:
        print('出力に必要なライブラリを読み込めません。'+format_error(e),file=sys.stderr)
        return 1
    except (OSError,ValueError,RuntimeError) as e:
        print('発表資料の出力に失敗しました。'+format_error(e),file=sys.stderr)
        return 1
