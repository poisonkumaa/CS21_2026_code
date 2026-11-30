"""Verify the portable research report without modifying measured data."""
import argparse
import base64
import csv
import shutil
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

QA = Path(__file__).resolve().parent
ROOT = QA.parents[1]
DEFAULT = ROOT / "visualizer/output/research_overview/index.html"
CHROME = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")


def static_checks(report):
    doc = BeautifulSoup(report.read_text(encoding="utf-8-sig"), "html.parser")
    dup = [key for key, count in Counter(el["id"] for el in doc.select("[id]")).items() if count > 1]
    problems = [f"Duplicate ID {key}" for key in dup]
    resources = []
    local_links = set()
    for tag in doc.select("img[src], script[src], link[href], source[src], iframe[src], a[href]"):
        href = tag.get("src", tag.get("href", ""))
        if href.startswith("data:"):
            if tag.name == "a" and tag.has_attr("download"):
                name = tag["download"]
                data = base64.b64decode(href.split(",", 1)[1], validate=True)
                reader = csv.reader(data.decode("utf-8-sig").splitlines())
                header = next(reader)
                count = sum(1 for row in reader if len(row) == len(header))
                if count == 0:
                    problems.append(f"No valid CSV data for {name}")
                print("CSV:", name, len(header), "columns", count, "rows")
            continue
        url = urlsplit(href)
        if tag.name == "a":
            if href.startswith("#"):
                if url.fragment and doc.find(id=unquote(url.fragment)) is None:
                    problems.append(f"Broken same-page destination {href}")
            elif not url.scheme and not url.netloc:
                target = (report.parent / unquote(url.path)).resolve()
                local_links.add(target)
                if not target.exists():
                    problems.append(f"Broken file link {href}")
        else:
            resources.append(f"{tag.name}: {href}")
    print("Headings:", [h.get_text(" ",strip=True) for h in doc.select("h1,h2")])
    print("Static:", len(doc.select("img")), "images,", len(doc.select("svg")), "SVGs,",
          len(doc.find_all("table")), "tables,", len(doc.select("details")), "details,",
          len(local_links), "relative links. Required non-embedded resources:", resources)
    return problems


def run(report, smoke=False):
    problems = []
    if not smoke:
        problems.extend(static_checks(report))
    standalone = QA / "standalone"
    standalone.mkdir(exist_ok=True)
    if smoke:
        copied = standalone / "smoke.html"
        copied.write_text('<html lang="ja"><meta charset="UTF-8"><main>ジョブショップ</main></html>',
                          encoding="utf-8")
    else:
        copied = standalone / report.name
        shutil.copyfile(report, copied)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=str(CHROME))
        for name, width, height in [("desktop",1440,900), ("mobile",390,844), ("narrow",320,750)]:
            context = browser.new_context(viewport={"width":width, "height":height}, offline=True)
            page = context.new_page()
            failures = []
            page.on("pageerror", lambda e: failures.append(str(e)))
            page.on("requestfailed", lambda request: failures.append(request.url[:150] + " " + str(request.failure)))
            page.goto(copied.as_uri(),wait_until="load")
            page.screenshot(path=str(QA / f"{name}.png"),animations="disabled")
            details = page.locator("details")
            if not smoke:
                for anchor in page.locator("nav a[href^='#']").all():
                    target = anchor.get_attribute("href")
                    anchor.click()
                    location = page.evaluate("() => location.hash")
                    if unquote(location) != unquote(target):
                        failures.append(f"Navigation did not reach {target}")
                    if page.locator("h2"+target).count():
                        if not page.locator("h2"+target).is_visible():
                            failures.append(f"Navigation reached hidden heading {target}")
                if details.count():
                    detail = details.first
                    summary = detail.locator(":scope > summary")
                    prior = detail.get_attribute("open")
                    summary.click()
                    if (detail.get_attribute("open") is None) == (prior is None):
                        failures.append("Detail toggle did not change state")
                    summary.click()
                if name == "desktop":
                    for download in page.locator("a[download]").all():
                        expected_file = download.get_attribute("download")
                        expected_data = base64.b64decode(download.get_attribute("href").split(",",1)[1])
                        with page.expect_download(timeout=5000) as event:
                            download.evaluate("el => el.click()")
                        handle = event.value
                        if handle.suggested_filename != expected_file or handle.path().read_bytes() != expected_data:
                            failures.append(f"CSV download error {expected_file}")
                first_figure = page.locator("section:has(figure) figure").first
                if first_figure.count() and first_figure.is_visible():
                    first_figure.scroll_into_view_if_needed()
                    first_figure.screenshot(path=str(QA / f"{name}_figure.png"),animations="disabled")
                    zoom = first_figure.locator("button.zoom")
                    if zoom.count():
                        zoom.click()
                        dialog = page.locator("dialog:modal")
                        if not dialog.count():
                            failures.append("Zoom did not open modal")
                        else:
                            if dialog.locator("img").get_attribute("src") != first_figure.locator("img").get_attribute("src"):
                                failures.append("Zoom image does not match figure")
                            page.keyboard.press("Escape")
                            if dialog.count():
                                failures.append("Escape did not close figure")
                before = page.locator("details:not([open])").count()
                page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
                during = page.locator("details:not([open])").count()
                page.evaluate("window.dispatchEvent(new Event('afterprint'))")
                after = page.locator("details:not([open])").count()
                if before != after or during != 0:
                    failures.append(f"Print visibility {before=}, {during=}, {after=}")
            if details.count():
                details.evaluate_all("items => items.forEach(el => el.open = true)")
            image_stats = page.locator("figure img").evaluate_all("""async imgs => {
                await Promise.all(imgs.map(async img => {
                    img.loading = "eager";
                    try {await img.decode()} catch {}
                }));
                return imgs.map(img => [img.naturalWidth, img.naturalHeight, img.alt]);
            }""")
            for natural_width, natural_height, alt in image_stats:
                if natural_width <= 0 or natural_height <= 0:
                    failures.append(f"Broken image {alt}")
                if not alt:
                    failures.append("Missing image alt")
            scroll_width,client_width, overflow = page.evaluate("""() => {
                const doc = document.documentElement;
                const out = [...document.body.querySelectorAll('*')].filter(el => {
                    const box = el.getBoundingClientRect();
                    return (box.right > doc.clientWidth+1 || box.left < -1) && box.width && !el.closest('svg');
                }).slice(0,10).map(el=> [el.tagName,el.className,el.textContent.slice(0,35)]);
                return [doc.scrollWidth,doc.clientWidth,out];
            }""")
            if scroll_width > client_width + 1:
                failures.append(f"Horizontal scroll {scroll_width} / {client_width}; {overflow!r}")
            print(name, f"width {scroll_width}/{client_width}", "decoded",len(image_stats),
                  "images; title", page.title(), "errors",len(failures))
            problems.extend(f"{name}: {failure}" for failure in failures)
            context.close()
            if smoke:
                break
        browser.close()
    return problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("html",type=Path,nargs="?",default=DEFAULT)
    parser.add_argument("--smoke",action="store_true")
    args = parser.parse_args()
    issues = run(args.html,args.smoke)
    if issues:
        print("\n".join(issues))
        raise SystemExit(1)
