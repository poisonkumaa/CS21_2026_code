"""総合HTML用の世代履歴と出生観測。11月25日の照合済み集計を読む。"""

FIGURES = "visualizer/output/generation_trajectories/2026-11-25"
GEN_DATA = "results/research_records/2026-11-25/generation_trajectories"
GEN_DOC = "docs/research_records/2026-11-25/generation_trajectories/results.md"
BIRTH_DOCS = "docs/research_records/2026-11-25/offspring"


def _generations(ui):
    findings = ui.json(f"{GEN_DATA}/curve_findings.json")
    overall = findings["groups"]["ALL"]
    rows = []
    for checkpoint in overall["checkpoints"]:
        generation = checkpoint["generation"]
        if generation in (0, 1, 16, 50, 894, 1787):
            entropy = checkpoint["entropy4"]
            random = checkpoint["random4"]
            rows.append((
                f"{generation:,}",
                f"{entropy['mean_best_gap_pct']:.3f}%",
                f"{random['mean_best_gap_pct']:.3f}%",
                f"{entropy['mean_population_h']:.5f}",
                f"{random['mean_population_h']:.5f}",
            ))

    return "".join([
        '<section id="generations"><h2>世代ごとの推移</h2>',
        '<p>GA＋周期SAで、同じ品質順位帯から全対Hまたは無作為でエリートを選んだ。'
        '追加8問の新規15 seed、各方式120試行を対象に、各問題で15 seedを平均してから8問を等重みで集計した。</p>',
        '<h3>集団Hは第1世代で開き、最良Gapは第16世代以降に差が続いた</h3>',
        '<p>横軸は完了世代数。第0世代は共通の初期集団40個体を表す。上段はそれまでの累積最良Gap、'
        '下段は現集団40個体のHで、いずれも世代交代と、その世代で予定したSAを終えた時点の値である。'
        'SAは第10世代から10世代ごとに200近傍ずつ実行した。</p>',
        ui.figure("8問平均の累積最良Gapと集団H。右列は最初の50世代の拡大。青が全対H、灰色が同帯ランダム。",
                  f"{FIGURES}/slide14_overall.png"),
        '<p>8問平均でH選抜の集団Hは第1～1,787世代で一貫して高かった。平均最良Gapは序盤に優劣が入れ替わり、'
        '第16世代から終了までH選抜が小さかった。第894世代以降にも更新したのはH選抜77/120試行、'
        'ランダム64/120試行で、平均最良Gapはそれぞれ0.806、0.554ポイント縮まった。</p>',
        '<details><summary>代表世代の数値、個別試行、終了時の扱い</summary>',
        ui.table(("完了世代", "最良Gap・全対H", "最良Gap・ランダム", "集団H・全対H", "集団H・ランダム"), rows),
        '<p>初期集団をそろえた120対応組のうち、第1世代でH選抜の集団Hが高かったのは102組、低かったのは18組。'
        '探索区間で評価回数加重平均を取ると120組すべてでHが高かった一方、各組の世代履歴にはHが下回る世代もあった。'
        '第16世代は今回の平均曲線で順序が定まった時点を指す。</p>',
        '<p>第1,787世代は99,972評価で完了した。残り29評価で次世代の子を生成した時点をCSVの「終了時」とし、'
        '曲線は最後の完了世代で止めた。この29評価中に最良値を更新した試行は0/240だった。'
        '最終完了世代の集団全体の平均GapはH選抜12.937%、ランダム12.554%。各試行の最良解ではH選抜9.561%、'
        'ランダム10.270%だった。集団平均Gapは元の240試行を観測付きで再生して補い、世代ごとのH・SA事象・最良値更新を原本と照合した。</p>',
        '</details>',
        '<h3>ta20jsとla23で、最良Gapの差はどう変わったか</h3>',
        ui.figure("最終成績が対照的なta20js（medium）とla23（toy）。各問題とも新規15 seedのすべてを平均した。",
                  f"{FIGURES}/slide15_examples.png"),
        '<p>ta20jsは第20世代以降、H選抜の平均最良Gapが小さく、終了時は11.830%対13.121%だった。'
        'la23は第50世代でH選抜3.928%、ランダム4.935%だったが、第519世代以降はランダムの方が小さく、'
        '終了時は1.034%対0.620%だった。両問とも最終集団HはH選抜が高い。この2問は最終成績の違いを示すために選んだ。</p>',
        '<details><summary>全8問の最良Gapと集団Hを見る</summary>',
        ui.figure("各問題の累積最良Gap。横軸は完了世代数。", f"{FIGURES}/appendix_all_gap.png"),
        ui.figure("各問題の40個体の集団H。横軸は完了世代数。", f"{FIGURES}/appendix_all_h.png"),
        '</details>',
        '<details><summary>GAのみとGA＋周期SAを同じ評価回数で比較する</summary>',
        '<p>100,001評価でGAのみは2,776世代、GA＋周期SAは1,787世代を完了した。'
        '世代の進み方が異なるため、4条件の軌跡を共通の総評価回数で比較した。'
        'GA＋周期SAの内訳はGA 64,401評価、SA 35,600評価である。</p>',
        ui.figure("総評価回数に対する4条件の累積最良Gap。", f"{FIGURES}/appendix_evaluation_budget.png"),
        '</details>',
        ui.download("代表世代の数値（CSV）", f"{GEN_DATA}/checkpoints.csv"),
        ui.links([("世代別検証の報告", GEN_DOC),
                  ("全試行・全世代の履歴（CSV.gz）", f"{GEN_DATA}/run_generation_history.csv.gz"),
                  ("世代履歴の照合", f"{GEN_DATA}/join_verification.json")]),
        '</section>',
    ])


def _offspring(ui):
    summary = ui.json(f"{BIRTH_DOCS}/summary.json")
    effects = summary["equal_problem_weight_effects"]["全子"]
    metrics = [
        ("良い方の親のGap", "parent_gap"),
        ("子全体の平均出生時Gap", "child_gap"),
        ("子のGap − 良い方の親のGap（ポイント）", "cost"),
        ("良い方の親を厳密に超えた子の割合", "better"),
        ("各世代で最良の子の平均Gap", "top_child_gap"),
    ]
    rows = []
    for label, key in metrics:
        metric = effects[key]
        low, high = metric["ci"]
        unit = "" if key == "cost" else "%"
        rows.append((label, f"{metric['H']:.3f}{unit}", f"{metric['random']:.3f}{unit}",
                     f"{metric['diff']:+.3f}", f"[{low:+.3f}, {high:+.3f}]"))

    return "".join([
        '<section id="offspring"><h2>どのような子が生まれたか</h2>',
        '<p>追加8問の新規15 seedのうち、計測前に決めた先頭5 seedを使用した。'
        '同じ問題・seedを2方式で再生した40対応組において、各方式2,574,440件の出生を観測した。</p>',
        '<p>各世代で4個体をコピーし、40個体から3者トーナメントで選んだ親から36個体を新しく作る。'
        '出生時のGapは交叉・突然変異の後、その世代の周期SAをかける前に記録した。'
        '以前の世代でSAにより改善した個体も親になり得る。</p>',
        '<h3>親を超える子は増え、全子の平均Gap差の区間は0を含んだ</h3>',
        ui.table(("指標", "全対H", "同帯ランダム", "差（ポイント）", "差の95%区間（ポイント）"), rows),
        '<p>良い方の親を超えた割合は8問すべてで上がった。'
        '各世代の36個体のうち最良の子に絞ると平均Gap差は−0.698ポイントだったが、'
        '子全体では+0.152ポイントだった。H選抜では当たりの子が増える一方で、良い方の親から見た子の平均悪化幅も大きかった。</p>',
        '<details><summary>出生の数え方と95%区間</summary>',
        '<p>交叉した子は2親の良い方、交叉しなかった子はその親と比較した。コピーされたエリート4個体は出生に含めず、'
        '新しく生成したクローンと親に同点の子は全子の分母に含めた。'
        '最良子の集計は36個体がそろった1,787世代を用い、全子の集計には終了直前の29個体を加えた。</p>',
        '<p>各試行で率または平均を計算してから同一問題・seedの対応差を求め、問題内の5 seedを平均し8問を等重みとした。'
        '95%区間は固定8問の各問題内で対応seedを20,000回復元抽出したパーセンタイル区間で、指標間の多重比較補正は行っていない。'
        '区間の再標本化単位は問題内の対応seed。観測付き80回は元の決定的な実行を再現したものである。</p>',
        '</details>',
        ui.download("問題・seed別の出生指標（CSV）", f"{BIRTH_DOCS}/paired_birth_metrics.csv"),
        ui.links([("出生観測の報告", f"{BIRTH_DOCS}/results.md"), ("事前の観測計画", "configs/2026-11-25_offspring/protocol.md"),
                  ("再生の照合", f"{BIRTH_DOCS}/replay_verification.csv")]),
        '</section>',
    ])


def render_observations(ui, entropy_scale=""):
    return _generations(ui) + entropy_scale + _offspring(ui)
