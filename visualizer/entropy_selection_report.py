"""11月20日のエントロピー実験を日付付きの独立したページに保存する。"""

from html import escape
from pathlib import Path
import shutil
from statistics import mean, median
import sys
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import file_hash, read_json, resolve_path, write_json
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report

if __package__:
    from .plots import STYLE
    from .sa_only_comparison import table
else:
    from plots import STYLE
    from sa_only_comparison import table
import matplotlib.pyplot as plt

SOURCE = ROOT / "results/research_records/2026-11-20"
NAMES = {"entropy4": "順位帯・エントロピー選択", "random4": "順位帯・無作為選択",
         "fitness4": "上位4個体を保存", "periodic2": "定期型・上位2個体",
         "trigger035": "停滞＋H ≤ 0.35・上位2個体", "ga": "GA単独", "sa": "単独SA"}
MATCHED = ("entropy4", "random4", "fitness4")


def charts(data, old, out):
    stats = data["groups"]["all"]["methods"]
    colors = {"entropy4": "#007766", "random4": "#a55625", "fitness4": "#535a93", "sa": "#222222"}
    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(1, 2, figsize=(12, 4.4), layout="constrained")
        for ax, metric, methods, ylabel in zip(axes, ("mean_h_curve", "mean_gap_curve"),
                (MATCHED, (*MATCHED, "sa")), ("集団全体の平均エントロピー H", "最良解の平均Gap（%）")):
            for m in methods:
                pairs = [(x, y) for x, y in zip(data["checkpoints"], stats[m][metric]) if x >= 5001]
                ax.plot([x / 10000 for x, _ in pairs], [y for _, y in pairs], marker="o",
                        ms=3, color=colors[m], linestyle="--" if m == "sa" else "-", label=NAMES[m])
            ax.set(xlabel="総評価回数（万回）", ylabel=ylabel)
            ax.legend(fontsize=8)
            ax.grid(axis="y", alpha=.2)
        for ext in ("png", "svg"):
            fig.savefig(out / ("selection." + ext), dpi=160)
        plt.close(fig)
        generations = old["h_generations"]
        prior = old["cohorts"]["holdout"]["groups"]["all"]["methods"]
        fig, axes = plt.subplots(1, 2, figsize=(12, 3.9), layout="constrained")
        for ax, lo, hi in zip(axes, (0, 100), (100, 500)):
            for m, name, color in (("h035", "H ≤ 0.35（停滞のみと一致）", "#95572c"),
                                   ("h0025", "H ≤ 0.025", "#007766"), ("ga", "GA単独", "#535a93")):
                points = [(g, h) for g, h in zip(generations, prior[m]["mean_h_by_generation"]) if lo <= g <= hi]
                ax.plot([g for g, _ in points], [h for _, h in points], color=color, label=name, lw=1.6)
            ax.set(xlabel="世代", ylabel="集団全体の平均エントロピー H", title=f"{lo}〜{hi}世代")
            ax.legend(fontsize=8)
            ax.grid(axis="y", alpha=.2)
        for ext in ("png", "svg"):
            fig.savefig(out / ("trigger_history." + ext), dpi=160)
        plt.close(fig)


def serial_timing(serial_dir, primary_dir):
    manifest = read_json(serial_dir / "manifest.json")
    summary = read_json(serial_dir / "summary.json")
    primary = read_json(primary_dir / "manifest.json")
    if (manifest["workers"] != 1 or not (manifest["run_count"] == summary["successful_runs"] == 84)
            or summary["failed_runs"] != 0 or manifest["experiment"]["seeds"] != [20]):
        raise ValueError("逐次計測の84試行を照合できません")
    def identity(trial):
        return (trial["instance"], trial["config"], trial["seed"])
    originals = {identity(t): t["run_id"] for t in primary["trial_plan"] if t["seed"] == 20}
    if set(map(identity, manifest["trial_plan"])) != set(originals):
        raise ValueError("逐次計測と主実験の問題・設定・seedが一致しません")
    seconds = {m: [] for m in NAMES}
    for trial in manifest["trial_plan"]:
        raw = read_json(serial_dir / (trial["run_id"] + ".json"))
        before = read_json(primary_dir / (originals[identity(trial)] + ".json"))
        if (not raw["validation"]["valid"] or raw["result"] != before["result"]
                or raw["best_improvements"] != before["best_improvements"]
                or raw["run_metadata"]["binary_sha256"] != before["run_metadata"]["binary_sha256"]
                or raw["config"] != before["config"]):
            raise ValueError("逐次計測のソルバー・設定・更新履歴・最終解が主実験と一致しません")
        seconds[Path(trial["config"].replace("\\", "/")).stem].append(raw["budget"]["elapsed_seconds"])
    return {"matched_runs": 84, "workers": 1, "batch_wall_seconds": summary["timing"]["batch_wall_seconds"],
            "manifest_sha256": file_hash(serial_dir / "manifest.json"),
            "methods": {m: {"runs": len(s), "mean_seconds": mean(s), "median_seconds": median(s)}
                        for m, s in seconds.items()}}


def render(data, old, local, out, wall, serial=None):
    groups = data["groups"]
    measured = groups["all"]["methods"]["entropy4"]
    main_pair = groups["all"]["pairs"]["entropy4-random4"]
    higher_h = main_pair["mean_h"]["problem_mean_lower_equal_higher"][2]
    better_gap = main_pair["gap_pct"]["problem_mean_lower_equal_higher"][0]
    summary = (f'無作為選択に対し、エントロピー選択で集団全体の平均Hが高くなったのは12問中{higher_h}問、'
               f'最終平均Gapが小さくなったのは{better_gap}問でした。いずれも問題内の20 seed平均で比較しています。')
    rows = []
    for m, name in NAMES.items():
        s = groups["all"]["methods"][m]
        h = "対象外" if m == "sa" else f"{s['mean_h']:.5f}"
        n = local["methods"][m]
        rows.append([name, f"{s['gap_pct']:.3f}%", h, s["late_stagnation_count"], s["recovery_count"],
                     f"{n['local_optima']} / {n['runs']}", f"{s['elapsed_seconds']:.2f}"])
    localinfo = table(["方式", "最終平均Gap", "平均 H", "終了前1万評価で無更新",
                       "1万評価以上の無更新後に再改善", "一手で改善不能", "平均探索秒"], rows)
    differences = []
    for m in ("random4", "fitness4", "periodic2", "trigger035"):
        pair = groups["all"]["pairs"]["entropy4-" + m]
        g, h = pair["gap_pct"], pair["mean_h"]
        differences.append([NAMES[m], f"{g['mean_difference']:+.3f}", f"{h['mean_difference']:+.5f}",
                            " / ".join(map(str, g["lower_equal_higher"])),
                            " / ".join(map(str, g["problem_mean_lower_equal_higher"]))])
    old_rows = []
    for cohort, title in (("original", "閾値を決めた12問"), ("holdout", "検証用12問")):
        for m, name in (("stagnation", "停滞のみ"), ("h035", "H ≤ 0.35"), ("h0025", "H ≤ 0.025")):
            s = old["cohorts"][cohort]["groups"]["all"]["methods"][m]
            old_rows.append([title, name, f"{s['gap_pct']:.3f}%", f"{s['mean_h_100_500']:.5f}",
                             f"{s['final_h']:.5f}", f"{s['sa_calls']:.2f}"])
    difficulty = [[d, *[f"{groups[d]['methods'][m]['gap_pct']:.3f}%" for m in NAMES]]
                  for d in ("toy", "easy", "medium", "hard")]
    serial_html = ""
    if serial:
        serial_html = ('<p>別に、同じ12問・seed 20を1本ずつ再計測しました。84試行の実経過は'
                       f'{serial["batch_wall_seconds"]/60:.2f}分で、全試行が主実験と同じ最良値更新列を再現しました。</p>'
                       + table(["方式", "逐次探索時間の平均（秒）", "中央値（秒）"],
                               [[name, f"{serial['methods'][m]['mean_seconds']:.3f}",
                                 f"{serial['methods'][m]['median_seconds']:.3f}"] for m, name in NAMES.items()])
                       + '<p><a href="serial_timing.json">逐次計測の数値</a></p>')
    css = """body{color:#182e31;max-width:1150px;margin:2em auto;padding:0 1.1em;font:16px/1.65 system-ui,sans-serif}
    h1,h2{line-height:1.4}h2{margin-top:2em;border-bottom:2px solid #c8dbd6}img{width:100%;height:auto}
    .scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
    th,td{border-bottom:1px solid #d6e1df;padding:.35em .55em;text-align:right;white-space:nowrap}
    tr>:first-child{text-align:left}th{background:#edf5f1}a{color:#00695b}figure{margin:1em 0}"""
    return (f'<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>エントロピーとGA＋SAの比較実験</title><style>{css}</style><main><h1>エントロピーとGA＋SAの比較実験</h1>'
            f'<p>研究日 2026-11-20 ／ この版の保存日 {escape(out.parent.name)}。検証用12問、各20 seed（20〜39）、'
            '各試行100,001評価。Gapは公開最適値を超えた割合で、小さいほど良い値です。</p>'
            f'<p><strong>{summary}</strong></p>'
            '<h2>次世代に残す個体をエントロピーで選ぶ</h2>'
            '<p>主要3方式はエリート4個体、10世代ごとのSA、1回200近傍の設定を共通にしました。順位帯を使う2方式は最良個体を残し、'
            '2〜5位、6〜9位、10〜13位から1個体ずつ選びます。緑の方式は、すでに選んだ個体と候補を合わせたときに、機械上のジョブ対順序の'
            '平均二値エントロピーが最大になる個体を採用します。図のHは次世代の集団40個体全体で測った値です。</p>'
            f'<p>主要3方式のSA発動数は各試行{measured["sa_calls"]:,.0f}回、SA評価数は{measured["sa_evaluations"]:,.0f}回。'
            f'エントロピー選択は順位帯内の選択の{100 * measured["strict_gain_fraction"]:.1f}%で、その帯の無作為な先頭候補より'
            '保存個体のエントロピーが厳密に高い候補を選びました。</p>'
            '<figure><img src="selection.svg" alt="評価回数に沿った集団の平均Hと平均Gap"><figcaption>'
            '<a href="selection.png">PNG</a> ／ <a href="selection.svg">SVG</a>。各点は同じ試行を追った平均です。</figcaption></figure>'
            + localinfo + '<p>Hは10,001〜100,001評価で、直近に完成した世代の集団全体のHを評価回数で重み付けした平均です。'
            '停滞の2列は各240試行中の件数です。「一手で改善不能」は最終染色体に対する位置交換・1記号挿入で厳密な改善が見つからない件数です。'
            '最良値が横ばいの間にも、現在解や集団内の個体は変わり得ます。</p>'
            '<h2>同じ問題・seedでの差</h2><p>差はエントロピー選択から対照の値を引きました。Gap差の単位はパーセントポイントです。</p>'
            + table(["対照", "平均Gap差", "平均H差", "勝 / 同点 / 負（240組）", "問題平均で勝 / 同点 / 負（12問）"], differences)
            + '<details><summary>難易度別の平均Gap</summary>' + table(["難易度", *NAMES.values()], difficulty) + '</details>'
            '<h2>SAの発動条件にHを使った旧実験</h2><p>30,000総評価、各問題20 seed（0〜19）。中盤Hは100〜500世代を10世代ごとに測った平均です。</p>'
            + table(["集合", "発動条件", "平均Gap", "中盤H", "終了H", "平均SA発動数"], old_rows)
            + '<figure><img src="trigger_history.svg" alt="検証用12問で世代別に見た旧方式の平均H"><figcaption>'
            '検証用12問の世代推移。右図は中盤の差を見られるよう縦軸を拡大しています。'
            '<a href="trigger_history.png">PNG</a> ／ <a href="trigger_history.svg">SVG</a></figcaption></figure>'
            + f'<h2>計算時間と記録</h2><p>探索秒はソルバー内部の壁時計時間です。新規1,680試行は8並列で'
            f'{wall/60:.2f}分かかりました。終了解の近傍検査は別プロセスで実行し、主実験の後半と重なっています。</p>'
            + serial_html + '<p><a href="analysis.json">新実験の手法・問題・seed別数値</a> ／ <a href="local.json">近傍検査と計時</a> ／ '
            '<a href="effects.json">旧実験の再集計</a> ／ <a href="batch.json">一括実行の計時</a> ／ <a href="protocol.md">事前計画</a></p>'
            '</main></html>')


def main(argv=None):
    parser = JapaneseArgumentParser(description="エントロピー選択の比較を新しい日付別の版に保存します。")
    parser.add_argument("--effects", default=SOURCE / "entropy_effects/analysis.json", help="旧方式の再集計JSON")
    parser.add_argument("--analysis", default=SOURCE / "entropy_elite_analysis/analysis.json", help="エリート選択の集計JSON")
    parser.add_argument("--local", default=SOURCE / "entropy_neighborhood/local.json", help="終了解の近傍検査JSON")
    parser.add_argument("--batch", default=SOURCE / "entropy_elite_100k/summary.json", help="主実験のsummary.json（一括実行の計時）")
    parser.add_argument("--serial-dir", help="同じ入力とseed 20で再計測した逐次実験の保存先")
    parser.add_argument("--open", action="store_true", help="保存後にブラウザで開きます")
    args = parser.parse_args(argv)
    try:
        inputs = {name: resolve_path(getattr(args, name)) for name in ("effects", "analysis", "local", "batch")}
        values = {name: read_json(p) for name, p in inputs.items()}
        primary_dir = inputs["batch"].parent
        serial = None
        if args.serial_dir:
            serial = serial_timing(resolve_path(args.serial_dir), primary_dir)
        elif primary_dir == SOURCE / "entropy_elite_100k":
            recorded = SOURCE / "entropy_elite_serial"
            if (recorded / "summary.json").is_file():
                serial = serial_timing(recorded, primary_dir)
        with dated_report(ROOT / "visualizer/output/entropy_selection", "entropy_selection") as (stage, target):
            charts(values["analysis"], values["effects"], stage)
            batch = values["batch"]
            wall = batch["timing"]["batch_wall_seconds"] if "timing" in batch else batch["wall_seconds"]
            html = render(values["analysis"], values["effects"], values["local"], target, wall, serial)
            for name, src in inputs.items():
                shutil.copyfile(src, stage / (name + ".json"))
            shutil.copyfile(ROOT / "configs/2026-11-20_entropy_selection/protocol.md", stage / "protocol.md")
            if serial:
                write_json(stage / "serial_timing.json", serial)
            (stage / "index.html").write_text(html, encoding="utf-8")
        page = target / "index.html"
        print(f"日付付きの比較結果を保存しました。{page}")
        if args.open:
            webbrowser.open(page.as_uri())
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"エントロピー実験の可視化に失敗しました。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
