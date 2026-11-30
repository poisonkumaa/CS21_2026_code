"""公開HTMLを単独コピー・オフライン・複数幅で確認する作業用検査。"""
import base64
import json
from pathlib import Path
import shutil
import sys
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

qa = Path(__file__).resolve().parent
doc = Path(sys.argv[1]).resolve()
scope = sys.argv[2] if len(sys.argv)>2 else 'body'
parsed = BeautifulSoup(doc.read_bytes(), 'html.parser')
assert parsed.select_one(scope), scope
for a in parsed.find_all('a',href=True):
    link = urlsplit(a['href'])
    if link.scheme or link.netloc:
        if link.scheme == 'data' and a.has_attr('download'):
            assert base64.b64decode(a['href'].split(',',1)[1],validate=True), a['download']
        continue
    if link.path:
        p = (doc.parent/unquote(link.path)).resolve()
        assert p.exists(), p
    elif link.fragment:
        assert parsed.find(id=unquote(link.fragment)), link.fragment

portable = qa / ('copy-' + doc.parent.name + '.html')
shutil.copyfile(doc, portable)
with sync_playwright() as playwright:
    chrome = playwright.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe', headless=True)
    for width,height in [(1440,900),(390,844),(320,750)]:
        context = chrome.new_context(viewport={'width':width, 'height':height}, offline=True)
        page = context.new_page()
        errors = []
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        page.on('requestfailed',lambda req:errors.append(req.url[:125]+' '+str(req.failure)))
        page.goto(portable.as_uri(),wait_until='load')
        container = page.locator(scope)
        container.scroll_into_view_if_needed() if scope!='body' else None
        container.locator('details').evaluate_all('items=>items.forEach(x=>x.open=true)')
        images = container.locator('img[src]').evaluate_all("""async items=>{await Promise.all(items.map(async x=>{x.loading="eager";await x.decode()}));return items.map(x=>[x.naturalWidth,x.naturalHeight,x.alt, x.getAttribute("src").slice(0,20)])}""")
        assert all(i[0] and i[1] and i[3].startswith('data:') for i in images), images
        scroll,client=page.evaluate('()=>[document.documentElement.scrollWidth,document.documentElement.clientWidth]')
        assert scroll <= client+1,(scroll,client)
        buttons=container.locator('figure .zoom:visible')
        if buttons.count():
            buttons.first.click()
            assert page.locator('dialog:modal img').is_visible()
            page.keyboard.press('Escape')
            assert page.locator('dialog:modal').count()==0
        for link in container.locator('a[download]').all():
            if width != 1440 or not link.is_visible():
                continue
            with page.expect_download(timeout=10000) as event:
                link.click()
            download=event.value
            assert not download.failure() and download.path().stat().st_size > 0
        assert not errors, errors
        if scope!='body':
            container.locator('h2').first.evaluate('e=>e.scrollIntoView({block:"start"})')
        page.screenshot(path=str(qa/f'{doc.parent.name}-{width}.png'))
        print(width, 'width',scroll,'figures',len(images),'tables',container.locator('table').count(),'svgs',container.locator('svg').count(),'js/network_errors',len(errors))
        context.close()
    chrome.close()
