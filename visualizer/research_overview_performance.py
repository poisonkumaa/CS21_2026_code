"""単独SA、同評価回数の4条件、固定時間比較のHTMLを保存済み集計から作る。"""

import csv


NOV25 = "results/research_records/2026-11-25"
NOV26 = "results/research_records/2026-11-26"
SA = f"{NOV26}/sa_100k_comparison"
FIGURES = "visualizer/output/sa_100k_comparison/2026-11-26"
CURVES = f"{NOV26}/sa_100k_figures/curve_means.csv"
REPORT = "docs/research_records/2026-11-26/sa_100k_comparison"
AUDIT = "docs/research_records/2026-11-25/paired_audit"
NAMES = {
    "sa": "単独SA", "entropy4": "GA＋周期SA＋全対H", "random4": "GA＋周期SA＋同帯ランダム",
    "ga_entropy4": "GAのみ＋全対H", "ga_random4": "GAのみ＋同帯ランダム",
}


def interval(bounds):
    return f"［{bounds[0]:+.3f}, {bounds[1]:+.3f}］"


def record(counts):
    return "／".join(map(str, counts))


def crossing_description(ui):
    series = {}
    with ui.path(CURVES).open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            tick = int(row["evaluations"])
            if row["scope"] == "overall" and tick >= 40:
                series.setdefault(tick, {})[row["method"]] = float(row["mean_best_gap_pct"])
    points = sorted(series)
    descriptions = []
    for rival, label in (("random4", "同帯ランダム"), ("entropy4", "全対H")):
        for a, b in zip(points, points[1:]):
            if series[a]["sa"] >= series[a][rival] and series[b]["sa"] < series[b][rival]:
                descriptions.append(f"{label}に対しては{a:,}〜{b:,}評価の間に初めて下回った")
                break
        else:
            descriptions.append(f"{label}に対しては観測点間での逆転を確認できなかった")
    return "。".join(descriptions) + "。"


def render_performance(ui):
    data = ui.json(f"{SA}/analysis.json")
    conditions = data["overall"]["conditions"]
    contrast = data["overall"]["contrasts"]["sa_minus_entropy4"]
    methods = data["methods"]
    ranks = []
    for method in methods:
        c = conditions[method]
        ranks.append((NAMES[method], f'{c["gap"]:.3f}%', f'{c["ga_evaluations"]:,.0f}',
                      f'{c["sa_evaluations"]:,.0f}', f'{c["sa_calls"]:.0f}', f'{c["elapsed_seconds"]:.3f}'))

    problems = []
    for name in data["problems"]:
        p = data["by_problem"][name]
        row = p["contrasts"]["sa_minus_entropy4"]
        problems.append((name, p["difficulty"], f'{p["optimum"]:,}',
                         *[f'{p["conditions"][method]["gap"]:.3f}' for method in methods],
                         f'{row["diff"]:+.3f} {interval(row["ci95"])}', record(row["lower_equal_higher_pairs"])))
    html = [
        '<section id="performance"><h2>単独SAとGA系の性能</h2>',
        f'<p>11月26日、追加8問の各15 seedに単独SAを{data["new_sa_runs"]}試行追加し、11月25日のGA系'
        f'{data["reused_ga_runs"]}試行と比較した。全5方式は初期化を含む100,001評価で終了した。</p>',
        f'<p><strong>単独SAの平均Gapは{conditions["sa"]["gap"]:.3f}%、GA＋周期SA＋全対Hは'
        f'{conditions["entropy4"]["gap"]:.3f}%だった。</strong>単独SAから全対H併用を引いた対応差は'
        f'{contrast["diff"]:+.3f}ポイント、95%区間は{interval(contrast["ci95"])}。'
        f'単独SAの勝／分／敗は問題・seed別で{record(contrast["lower_equal_higher_pairs"])}、'
        f'問題平均で{record(contrast["lower_equal_higher_problems"])}だった。</p>',
        ui.table(("方式", "平均Gap", "GA評価数", "SA評価数", "SA呼出回数", "平均探索秒"),
                 ranks),
        '<p class="note">単独SAは初期解1回＋100,000近傍で総予算を使い、温度を10から0.01まで下げた。'
        'GA＋SAは40個体の集団から4個体を残し、10世代ごとに最良個体に最大200近傍のSAを適用した。'
        '探索秒は別日・別バッチで記録された参考値。評価計数には初期化を含む。</p>',
        '<h3>8問それぞれの最終Gap</h3><p>方式の列は各問題の15 seed平均（%）。右端は単独SAとGA＋SA＋全対Hの比較で、'
        '差の単位はポイント、負なら単独SAのGapが小さい。</p>',
        ui.figure("最終平均Gapを問題ごとに比較。単独SA、GA＋SA＋全対H、GA＋SA＋同帯ランダムの3方式。", f"{FIGURES}/endpoint_by_problem.png"),
        ui.table(("問題", "難易度", "公開最適値", "単独SA", "GA＋SA＋H", "GA＋SA＋ランダム",
                  "GAのみ＋H", "GAのみ＋ランダム", "SA − GA＋SA＋H［95%区間］", "SA 勝／分／敗"), problems),
        f'<p class="note">8問を等重みで平均した。区間は問題を固定し、各問内で5方式の対応を保ったseedを復元抽出して'
        f'{data["bootstrap"]["resamples"]:,}回集計した2.5・97.5パーセンタイル。個別問題の区間は多重比較未調整。'
        'yn3では差の区間に0を含む。</p>',
        '<h3>探索のどこで順位が変わったか</h3>',
        f'<p>横軸を総評価回数に揃え、単独SAとGA＋周期SAの平均Gapを追った。{crossing_description(ui)}'
        'この範囲は8問の平均曲線の観測点から読んだもので、各試行が逆転した評価番号は示していない。</p>',
        ui.figure("8問等重みの最良Gap。単独SAの温度は100,001評価で下限に到達する。", f"{FIGURES}/evaluation_trajectory.png"),
        '<div class="links">' + ui.download("5方式の問題別成績（CSV）", f"{SA}/problem_summary.csv")
        + ui.download("120組の原スコア・対応差（CSV）", f"{SA}/paired_blocks.csv")
        + ui.download("総評価回数別の曲線（CSV）", CURVES) + '</div>',
        ui.links([("比較データ（Excel）", f"{REPORT}/outputs/20261126_sa100k/単独SA_10万評価_比較データ.xlsx"),
                  ("単独SAの実験報告", f"{REPORT}/results.md"),
                  ("600試行の成績・探索秒", f"{SA}/runs.csv")]),
        '</section>',
        budget_section(ui),
    ]
    return "".join(html)


def budget_section(ui):
    factorial = ui.json(f"{NOV25}/ga_sa_factorial/analysis.json")
    factors = factorial["overall"]["contrasts"]
    factorial_rows = []
    for key, name in (("h_without_sa", "GAのみで全対H − 同帯ランダム"),
                      ("h_with_sa", "GA＋周期SAで全対H − 同帯ランダム"),
                      ("sa_with_h", "全対Hで周期SAあり − なし"),
                      ("sa_with_random", "同帯ランダムで周期SAあり − なし"),
                      ("interaction", "交互作用（周期SAありのH差 − なしのH差）")):
        v = factors[key]
        factorial_rows.append((name, f'{v["diff"]:+.3f}', interval(v["ci95"])))

    equal = ui.json(f"{NOV25}/equal_time_8_analysis/analysis.json")["overall"]
    h, random = (equal["conditions"][m] for m in ("entropy4", "random4"))
    delta = equal["contrasts"]["h_with_sa"]
    audit = ui.json(f"{AUDIT}/audit.json")
    time = audit["cohorts"]["timed"]["all"]
    million = audit["cohorts"]["million"]["all"]
    excluded = audit["without_swv06"]
    budget_rows = [("追加8問・3秒", f'{h["gap"]:.3f}', f'{random["gap"]:.3f}',
                    f'{delta["diff"]:+.3f}', interval(delta["ci95"]), record(delta["lower_equal_higher_pairs"]),
                    record(delta["lower_equal_higher_problems"]))]
    for title, row in (("既存4問・3秒", time), ("既存4問・1,000,001評価", million),
                       ("同じ100万評価・swv06除外後の3問", excluded)):
        budget_rows.append((title, f'{row["h_gap"]:.3f}', f'{row["random_gap"]:.3f}', f'{row["delta_gap_pp"]:+.3f}',
                            interval(row["delta_gap_pp_ci95"]), record([row["wins"], row["ties"], row["losses"]]),
                            record(row["problem_wtl"])))
    return "".join([
        '<section id="budget"><h2>評価予算と固定時間</h2><h3>GAにH選抜と周期SAを加えた効果</h3>',
        '<p>11月25日の追加8問×15 seed。上の5方式のうちGA系4方式を使い、同じ100,001評価の中で、'
        'H選抜とSAそれぞれの効果を調べた。</p>',
        ui.table(("比較", "平均Gap差（pt）", "対応95%区間（pt）"), factorial_rows),
        f'<p>4条件で最良だったのは全対Hと周期SAを併用した方式。H選抜の改善幅はGAのみで'
        f'{abs(factors["h_without_sa"]["diff"]):.3f}ポイント、周期SA併用で{abs(factors["h_with_sa"]["diff"]):.3f}ポイントだった。'
        f'交互作用は{factors["interaction"]["diff"]:+.3f}ポイントで、Hの改善幅が小さくなる方向は8問すべてで共通した。'
        'SAに35,600評価を配分するとGAが完了できる世代は2,776から1,787に減り、Hで選抜する回数も変わる。</p>',
        '<h3>各方式に3秒を与えた場合と、100万評価での再比較</h3>',
        '<p>全対Hと同帯ランダムは同じ10世代周期でSAを呼ぶ。固定時間では到達する世代数・評価数も方式ごとに異なる。'
        '表の3秒比較は各問5 seedを1試行ずつ逐次計測した。</p>',
        ui.table(("条件", "全対H Gap（%）", "ランダム Gap（%）", "H − ランダム（pt）", "95%区間（pt）",
                  "H 勝／分／敗（seed組）", "H 勝／分／敗（問題平均）"), budget_rows),
        f'<p>追加8問の3秒では、1試行で行えた総評価数は平均で全対H {h["evaluations"]:,.1f}、'
        f'ランダム {random["evaluations"]:,.1f}、SAの平均呼出回数は{h["sa_calls"]:.1f}回と{random["sa_calls"]:.1f}回だった。'
        'この固定時間比較の対象はGA＋周期SAの2方式。別に測った既存4問では、Hは負け越したが、'
        f'勝った組の改善が平均{abs(time["win_mean_pp"]):.3f}ポイント、負けた組の悪化が平均'
        f'{time["loss_mean_pp"]:.3f}ポイントで、全組の平均差はH側に傾いた。</p>',
        f'<p>既存4問の1,000,001評価では、swv06でのHの改善幅が'
        f'{abs(audit["swv06_contribution"]) * len(audit["cohorts"]["million"]["instances"]):.3f}ポイントと大きかった。'
        'この1問を除くと平均差の符号が反転する。除外は結果を見た後の感度分析である。</p>',
        ui.links([("4条件の設計と結果", "docs/research_records/2026-11-25/all_pairs_followup/results.md"),
                  ("追加8問の固定3秒の実験報告", "docs/research_records/2026-11-25/equal_time_8/results.md"),
                  ("従来4問の勝敗・100万評価の感度分析", f"{AUDIT}/results.md")]),
        '</section>',
    ])
