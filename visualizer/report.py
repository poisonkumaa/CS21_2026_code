"""Create an offline viewer: all navigation works when opened with file://."""

from __future__ import annotations

from html import escape
import json
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent


def render_html(report: dict[str, Any]) -> str:
    # User-controlled instance names must never become HTML or executable script.
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False)
    payload = (payload.replace("&", "\\u0026").replace("<", "\\u003c")
               .replace(">", "\\u003e").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    css = (HERE / "viewer.css").read_text(encoding="utf-8")
    script = (HERE / "viewer.js").read_text(encoding="utf-8")
    stamp = escape(report["generated_at"])
    return f'''<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>JSSP 実験結果ビューア</title>
  <style>{css}</style>
</head>
<body>
  <header class="masthead"><span>JSSP / 卒業研究</span><a href="report.json" download>集計データ JSON ↓</a></header>
  <main>
    <div class="heading"><p class="eyebrow">EXPERIMENT RESULTS</p><h1>手法の差を、結果と過程から見る。</h1>
      <p>公開ベンチマークの最適値・既知最良値と比較し、探索の改善推移とスケジュールを確認できます。</p></div>
    <div class="controls">
      <label>実験条件<select id="experiment" aria-label="実験条件"></select></label>
      <label>公開難易度<select id="difficulty" aria-label="公開難易度"></select></label>
      <label>問題<select id="instance" aria-label="問題"></select></label>
      <p id="selection-note" class="muted"></p>
    </div>
    <nav class="tabs" aria-label="表示内容">
      <button type="button" data-view="benchmark" aria-pressed="true">既知のスコアと比較</button>
      <button type="button" data-view="overview" aria-pressed="false">手法比較</button>
      <button type="button" data-view="convergence" aria-pressed="false">改善推移</button>
      <button type="button" data-view="entropy" aria-pressed="false">エントロピー</button>
      <button type="button" data-view="schedule" aria-pressed="false">ガントチャート</button>
    </nav>
    <section id="summary" aria-label="集計結果"></section>
    <p id="view-note" class="view-note"></p>
    <section id="gallery" aria-label="結果の図"></section>
    <section id="detail-table" aria-label="問題別の数値"></section>
    <details class="quality"><summary>集計対象・読み方・除外理由</summary><div id="quality"></div></details>
    <footer>生成日時（UTC）: {stamp}<br>図の PNG・SVG は各図のリンクから保存できます。このレポートはネット接続なしで閲覧できます。</footer>
  </main>
  <noscript>図の切り替えにはJavaScriptを有効にしてください。PNG・SVG は charts フォルダ、集計値は report.json にあります。</noscript>
  <script id="report-data" type="application/json">{payload}</script>
  <script>{script}</script>
</body>
</html>
'''
