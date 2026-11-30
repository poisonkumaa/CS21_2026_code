"""PowerPointの読み取り専用プレビューを、指定した新しいフォルダへ書き出す。"""
import argparse
from pathlib import Path
import pythoncom
import win32com.client

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("presentation", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    deck = args.presentation.resolve(strict=True)
    out = args.output.resolve()
    out.mkdir(exist_ok=False, parents=True)
    pythoncom.CoInitialize()
    app = win32com.client.DispatchEx("PowerPoint.Application")
    presentation = None
    try:
        app.DisplayAlerts = 1
        presentation = app.Presentations.Open(str(deck), ReadOnly=True, Untitled=False, WithWindow=False)
        width, height = presentation.PageSetup.SlideWidth, presentation.PageSetup.SlideHeight
        for i in range(1, presentation.Slides.Count + 1):
            presentation.Slides.Item(i).Export(str(out / f"slide-{i:02}.png"), "PNG", 1100, round(1100 * height/width))
        presentation.SaveAs(str(out / "render.pdf"), 32)
        print(presentation.Slides.Count, width, height, out, flush=True)
    finally:
        if presentation is not None:
            presentation.Close()
        if app.Presentations.Count == 0:
            app.Quit()
        pythoncom.CoUninitialize()

if __name__ == "__main__":
    main()
