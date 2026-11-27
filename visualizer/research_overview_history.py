"""初期の比較実験から2026年11月20日のH選抜までの記録。"""

RECORDS = [
    dict(
        title="GAにSAを加えた効果と、難易度ごとの違い",
        question="GA、10世代ごとの定期SA、停滞と低いHで起動する条件付きSAで、最終Gapはどう変わるか。",
        design=(
            "11月18日。最初の12問はtoyが10問、easyとhardが各1問。次にtoy・easy・medium・hardを各3問に揃えた。"
            "後者では各難易度に20ジョブ×15機械を2問、30ジョブ×15機械を1問含む。各問20 seedで、"
            "30,000評価と0.5秒を別々に比較した。難易度は同梱JSPLibの分類、Gapの基準は公開最適値。"
        ),
        finding=(
            "最初の12問の30,000評価で、平均GapはGA 7.338%、定期SA併用5.838%、条件付きSA併用5.819%。"
            "規模を揃えた12問では、両予算とも4難易度すべてでSA併用がGA単独を上回った。"
            "SAを併用した2方式のうち、toy・hardは条件付き、easy・mediumは定期型が良かった。"
            "30,000評価ではhardの平均Gapは定期16.711%・条件付き16.094%、easyでは13.417%・13.428%だった。"
        ),
        sources=[
            ("初回12問の実験結果", "docs/comparison_results.md"),
            ("難易度別の対象・条件・結果", "docs/difficulty_comparison.md"),
            ("難易度別の問題ごとの数値", "visualizer/output/difficulty_comparison/comparison.md"),
            ("JSPLibの分類と既知最適値", "docs/benchmark_difficulty.md"),
        ],
        figure=None,
    ),
    dict(
        title="HはSAの発動時期を変えたか",
        question="SAが効果を示したとき、発動判断のどの部分にHが寄与していたか。",
        design=(
            "各試行30,000評価。「10世代改善なし」「前回SAから10世代経過」を共通にし、Hの条件の有無を比較した。"
            "4難易度各3問・各20 seedで発動候補のHを記録し、その中央値0.02478を基に閾値0.025を選んだ。"
            "同じ12問に加え、別の検証用12問でも閾値を比較した。"
        ),
        finding=(
            "閾値を決めた12問の発動候補11,510回はすべてH ≤ 0.35で、H条件を加えても全240組で発動世代と最終解が一致した。"
            "検証用12問で閾値を0.35から0.025に下げると、1試行の平均SA発動数は47.97回から36.30回に減り、"
            "平均Gapは13.552%から13.897%へ悪化した。閾値変更ではSAの発動時期と回数が同時に変わる。"
        ),
        sources=[
            ("発動条件を外した対照実験", "docs/sa_trigger_diagnostics.md"),
            ("閾値0.025の選定と別問題での検証", "docs/sa_threshold_0025.md"),
            ("閾値別の集計データ", "visualizer/output/sa_diagnostics/threshold_0025/threshold_comparison.json"),
        ],
        figure=None,
    ),
    dict(
        title="単独SAの順位を変えた冷却・再開方法",
        question="予算をすべて単独SAに使い、最後まで一つの現在解を引き継ぐとどうなるか。",
        design=(
            "元の12問と検証用12問・各20 seed。初期解を含む30,000評価で、200近傍ごとに最良解から再加熱する方式と、"
            "現在解を引き継ぎ、試行全体で温度を10から0.01まで下げる方式を比較した。"
        ),
        finding=(
            "検証用12問では平均Gapが15.444%から12.760%へ改善し、12問すべてで現行方式の問題平均が小さくなった。"
            "同じ予算のGA＋条件付きSAは13.552%だった。冷却と現在解の引き継ぎ方を同時に変えたため、"
            "それぞれがどれだけ寄与したかは、この実験からは切り分けられない。"
        ),
        sources=[
            ("200近傍ごとに再加熱する旧版", "docs/sa_only_comparison.md"),
            ("全体冷却による再比較と時間・近傍数の実験", "docs/sa_cooling_comparison.md"),
            ("冷却方法・予算別の集計データ", "visualizer/output/sa_cooling_comparison/comparison.json"),
        ],
        figure=None,
    ),
    dict(
        title="計算予算を増やしたときの単独SAとGA＋SA",
        question="約100万評価まで探索を延ばすと、単独SAと初期のGA＋SAはどこまで改善するか。",
        design=(
            "検証用12問・各20 seed。30,000、100,001、1,000,001評価の固定回数比較と、"
            "0.25、0.5、1秒の固定時間比較を行った。各予算で独立に探索を開始し、単独SAは各予算の終了まで冷却した。"
        ),
        finding=(
            "H ≤ 0.35でSAを起動するGA＋SAの平均Gapは13.552% → 12.177% → 10.477%、"
            "単独SAは12.760% → 9.820% → 5.995%と改善した。4方式を同時に比較した1秒条件ではGA＋SAが12.836%、"
            "単独SAが9.451%。単独SAの平均総評価数は136,012で、GA＋SAの54,937の約2.48倍だった。"
        ),
        sources=[
            ("予算・計時・SA評価配分・問題別結果", "docs/hybrid_budget_comparison.md"),
            ("評価回数・時間別の集計データ", "visualizer/output/hybrid_budget_comparison/comparison.json"),
        ],
        figure=(
            "総評価回数を増やしたときの平均Gap。全12問と4難易度別の比較。",
            "visualizer/output/hybrid_budget_comparison/evaluations.png",
        ),
    ),
    dict(
        title="800万評価を超えても横ばいの後に改善するか",
        question="長い停滞の後に再び改善する試行があるか。同じ800万評価で比べた順位はどうか。",
        design=(
            "検証用12問・各3 seed・5方式、計180試行。最低8,000,001評価を行い、最良値が直近200万評価で"
            "更新されなくなった時点で停止した。代表4問・各1 seedでは5方式の計20軌跡をさらに200万評価追跡した。"
        ),
        finding=(
            "共通の800万評価時の平均Gapは単独SA 3.964%、GA単独12.915%、定期型GA＋SA 9.236%、"
            "H ≤ 0.35型8.968%、H ≤ 0.025型9.188%。180試行のうち69試行で、途中に200万評価以上の停滞を挟んで改善した。"
            "停止後に追跡した20軌跡には追加改善がなかった。停止条件は観測した無更新期間を表す。"
        ),
        sources=[
            ("長時間実験の結果と停止条件", "docs/plateau_comparison.md"),
            ("問題・seedごとの更新履歴", "visualizer/output/plateau_comparison/extension.json"),
        ],
        figure=None,
    ),
    dict(
        title="世代交代で残す個体をHで選ぶ",
        question="同じ順位帯から代表を残すとき、機械順序の多様性を高める選び方は次世代にも効くか。",
        design=(
            "11月20日。検証用12問・新規seed 20〜39、7方式、各試行100,001評価。集団40個体から最良個体を残し、"
            "順位2〜5、6〜9、10〜13の各帯から1個体ずつをH最大化または一様ランダムで選んだ。"
            "両方式は10世代ごとにSAを実施し、GAに64,401評価、SAに35,600評価を配分した。"
        ),
        finding=(
            "H選抜と同帯ランダムの最終平均Gapは11.693%と12.403%で、H選抜が12問中11問で改善した。"
            "探索中の平均Hは0.04840と0.03110。終了時の最良解を交換・挿入の一手で改善できなかった試行は"
            "209/240と224/240だった。探索途中の局所解からの脱出件数は未測定。単独SAの平均Gapは9.839%。"
            "12問のseed 20を逐次再計時した平均はH選抜2.530秒、同帯ランダム2.216秒、単独SA 0.853秒だった。"
        ),
        sources=[
            ("11月20日の結果・計時・局所最適性の検査", "docs/research_records/2026-11-20/entropy_selection.md"),
            ("問題・seed別の結果と集計", "results/research_records/2026-11-20/entropy_elite_analysis/analysis.json"),
            ("11月21日時点の研究引き継ぎ", "docs/research_records/2026-11-21/jssp_handoff_2026-11-21.md"),
        ],
        figure=(
            "総評価回数に対する集団Hと最良Gap。集団を持つ3方式に加え、右図で単独SAのGapを比較する。",
            "visualizer/output/entropy_selection/records/2026-11-20/"
            "035128732383__3ci2sdx_entropy_selection/selection.png",
        ),
    ),
]
