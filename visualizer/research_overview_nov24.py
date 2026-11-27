"""11月24日の保存集団型・世代交代型の実験とクリティカルパス検証。"""

DOCS = "docs/research_records/2026-11-24"
DATA = "results/research_records/2026-11-24"
FIG = "visualizer/output"
CRITICAL_PATHS = f"{FIG}/friday_critical_paths/records/2026-11-24/201725932646"
LONG_SA = f"{FIG}/long_sa_v2/records/2026-11-24/162129892435_9ptex93c_long_sa_v2"
MATCHED = f"{FIG}/friday_matched_band/records/2026-11-24/203155969672_wyvhq8i1_matched_band"
SCHEDULE = f"{FIG}/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule"

RECORDS = [
    dict(
        title="保存集団型のGA＋継続SA",
        question="交叉の親になる保存集団に多様な機械順序を残すと、最良解は改善するか。",
        design="4難易度各3問・各20 seed・100,000評価。保存8個体から子を作り、4系統のSAを動かした。"
               "更新時に同じ品質帯からHまたは無作為で選び、多始点継続SA・単独SAとも比較した。",
        finding="保存集団の平均Hは0.28537から0.30021へ上がり、12問すべてで増加した。"
                "平均GapはH更新14.3843%、無作為更新14.3809%、多始点継続SA 11.354%、単独SA 9.700%だった。",
        sources=[("本実験と2秒条件", f"{DOCS}/results.md"), ("保存集団の設計", f"{DOCS}/design.md")],
        figure=None,
    ),
    dict(
        title="保存集団の更新規則を修正",
        question="品質順位帯の使い方が集団の最悪値を固定していないか。",
        design="旧規則は1個体を採ると帯全体を候補から外した。修正版は採った個体だけを外す。"
               "la37・dmu03・dmu13の各5 seed・100,000評価で、旧規則と修正版のH選抜・無作為選抜を比較した。",
        finding="集団の最悪値は旧規則で15組すべて初期値のまま、修正版で15組すべて改善した。"
                "修正版の保存平均HはH選抜0.27767・無作為0.14747、最終平均Gapは11.9166%・10.7077%だった。",
        sources=[("新旧4条件の比較", f"{DOCS}/archive_update_v2/results.md"),
                 ("旧規則の全巡照合", f"{DOCS}/archive_update_v2/prior_audit.json")],
        figure=None,
    ),
    dict(
        title="単独SAと保存集団型を800万評価まで延長",
        question="計算量を増やすと保存集団型GA＋SAは単独SAに追いつくか。",
        design="同じ3問・各5 seedで、総評価数を10万・100万・800万とした。単独SAは各予算全体で温度を10から0.01まで下げ、"
               "保存集団型はSAの各系統を2,000近傍ごとに新しい子へ交代させた。",
        finding="平均Gapは単独SAで8.7861%→5.4527%→3.3889%、保存集団型のH選抜で11.9166%→9.9430%→8.1386%、"
                "無作為選抜で10.7077%→8.1522%→6.6172%。800万評価の15組すべてで単独SAが両方式を上回った。",
        sources=[("予算ごとの結果と探索時間", f"{DOCS}/long_sa_v2/results.md"),
                 ("試行別データ", f"{LONG_SA}/trials.csv")],
        figure=("各予算の終了時における3方式の最良Gap", f"{LONG_SA}/budget.png"),
    ),
    dict(
        title="探索後半でH選抜の確率を下げる",
        question="前半に多様性を求め、後半に解の品質を優先すると良いか。",
        design="保存集団型の3問・各5 seed・100万評価。H選抜と品質上位8個の選抜を、常時H、常時品質、"
               "固定50%、H確率を1から0へ線形減少、の4条件で切り替えた。",
        finding="最終平均Gapは常時H 9.9430%、常時品質8.3568%、固定50% 8.3122%、線形減少8.2663%。"
                "線形減少の保存平均Hは予算の最初の25%で0.2414、最後の25%で0.1374だった。固定50%との勝敗は8勝7敗だった。",
        sources=[("確率と区間別の集計", f"{DOCS}/entropy_schedule/results.md"),
                 ("全対応差", f"{SCHEDULE}/pairs.csv")],
        figure=None,
    ),
    dict(
        title="H選抜を使う更新巡をそろえた対照実験",
        question="保存集団で高めた多様性は、交叉の子や稼働中のSAにも伝わるか。",
        design="保存集団型の3問・100万評価。帯から選ぶ巡は同じ乱数で決め、その巡だけH選抜と無作為を比較した。"
               "新規10 seedの30組を主解析とし、既存5 seedは別に照合した。",
        finding="新規30組すべてで保存8解と稼働SA 4解の区間平均Hが上がった。"
                "子の出生時平均GapはH選抜24.515%・無作為22.106%、2,000近傍のSA後は13.683%・13.000%、試行全体の最終平均Gapは8.431%・8.231%だった。",
        sources=[("親・子とSA後の比較", f"{DOCS}/friday_matched_band/results.md"),
                 ("45組の対応集計", f"{DOCS}/friday_matched_band/analysis.json")],
        figure=("保存集団と稼働SAの多様性、親と子の品質", f"{MATCHED}/diversity_parent_child.png"),
    ),
    dict(
        title="世代交代型の全対Hを既存12問で再検証",
        question="GAの世代交代でエリートを選ぶ場合、Hを使う効果は新しいseedでも現れるか。",
        design="4難易度各3問・各10個の新規seed・100,001評価。40個体の最良1個を残し、順位2～5・6～9・10～13位から"
               "各1個を全対Hまたは無作為で選んだ。上位4個そのままの対照も加え、3方式に10世代ごと200近傍のSAを適用した。",
        finding="平均Gapは全対H 11.711%、同帯ランダム12.465%、上位4個12.909%。"
                "Hと同帯ランダムの対応差は−0.754ポイント（固定12問での95%区間 −1.171～−0.336）。"
                "Hは問題平均で11/12問のGapを改善し、12問すべてで探索中の集団平均Hを高めた。",
        sources=[("360試行の結果", f"{DOCS}/friday_generational/results.md"),
                 ("問題・seed別集計", f"{DATA}/friday_generational/analysis.json")],
        figure=None,
    ),
    dict(
        title="世代交代型を別の8問に移す",
        question="過去に使っていない問題でも、全対Hと同帯ランダムに差が出るか。",
        design="既知最適値のある未使用問題から各難易度2問を成績によらず選定。各5 seed・100,001評価、"
               "既存12問と同じGA＋周期SAを2方式で計80試行実行した。",
        finding="平均Gapは全対H 9.639%、同帯ランダム10.336%で、Hが問題平均で6/8問で改善した。"
                "差は−0.697ポイント（問題内でseedを再標本化した探索的95%区間 −1.410～+0.026）。探索中の集団平均Hは40対応組すべてで上がった。",
        sources=[("追加8問・初回5 seedの結果", f"{DOCS}/friday_new_instances/results.md"),
                 ("8問の抽出記録", "configs/2026-11-24_friday_new_instances/selection.json")],
        figure=None,
    ),
    dict(
        title="世代交代型と単独SAを100万評価で比較",
        question="世代交代型のH選抜は、長い予算でどの問題に効くか。",
        design="la37・dmu03・dmu04・swv06の各5 seedを1,000,001評価。"
               "GA＋周期SAの全対H・同帯ランダムと、全予算で1本の解を冷却する単独SAを対応比較した。",
        finding="平均Gapは全対H 9.618%、同帯ランダム10.235%、単独SA 6.073%。"
                "H対ランダムは問題平均で2勝2敗。4問の差は−0.617ポイント、最大の改善を示したswv06を外すと残る3問では+0.069ポイントだった。",
        sources=[("予算別推移とswv06の感度分析", f"{DOCS}/friday_generational_long/results.md"),
                 ("60試行の実験条件", f"{DATA}/friday_generational_long/manifest.json")],
        figure=None,
    ),
    dict(
        title="計算時間を3秒にそろえた比較",
        question="Hを計算する時間も含めたとき、何回評価でき、どの方式が良いか。",
        design="100万評価の比較と同じ4問・各5 seed・3方式。ソルバー内部の壁時計で各3秒とし、"
               "60試行を1本ずつ実行した。単独SAは実時間で冷却した。",
        finding="平均Gapは全対H 11.927%、同帯ランダム12.226%、単独SA 7.822%。"
                "H対ランダムは平均差−0.299ポイント、個別には9勝11敗。平均評価数は順に約13.2万、15.7万、37.6万回だった。",
        sources=[("3秒条件の全結果", f"{DOCS}/friday_equal_time/results.md"),
                 ("60試行の評価数", f"{DATA}/friday_equal_time_analysis/analysis.json")],
        figure=None,
    ),
    dict(
        title="クリティカルパス上の隣接交換",
        question="機械上の順序を1か所だけ入れ替えて工程表を短縮できるのはどの位置か。",
        design="クリティカルパスは工程の先行関係をたどった処理時間の最長経路で、その長さがメイクスパンになる。"
               "保存集団型の3問・2方式・各5 seedで100万評価後に得た30工程表について、同じ機械上の隣接交換9,300通りを全数評価した。",
        finding="改善した36交換はすべて、いずれかの最長経路上にある569個の機械辺に含まれた。"
                "この569交換でも427件は悪化し、106件は同値だった。元の工程表を短縮できたのは30枚中17枚だった。",
        sources=[("交換の内訳と最長経路の定義", f"{CRITICAL_PATHS}/results.md"),
                 ("30工程表の集計", f"{CRITICAL_PATHS}/analysis.json")],
        figure=("最長経路に含まれる機械辺とその他の機械辺を交換した結果", f"{CRITICAL_PATHS}/critical_swaps.png"),
    ),
    dict(
        title="クリティカルパスに限定したH選抜",
        question="全機械・全仕事対の代わりに、メイクスパンを決める順序対だけでHを計算するとよいか。",
        design="世代最良の工程表で、少なくとも1本の最長経路に含まれる機械隣接辺をすべて集め、その集合でHを測ってエリートを選んだ。"
               "予備4問で設計後、設定を固定して別8問へ移した。各5 seed・100,001評価で、全対Hと同帯ランダムを対照とした。",
        finding="平均Gapは予備4問で限定H 11.651%、全対H 12.083%、同帯ランダム12.323%。"
                "別8問では順に9.7566%、9.6393%、10.3365%で、限定Hと全対Hの平均差は−0.433から+0.117ポイントへ変わった。"
                "別8問の対照80試行は従来結果を再現するための実行だった。",
        sources=[("予備4問", f"{DOCS}/friday_critical_entropy/results.md"),
                 ("設定を固定した別8問", f"{DOCS}/friday_critical_transfer/results.md"),
                 ("830実行の内訳", f"{DOCS}/friday_briefing/morning.md")],
        figure=None,
    ),
]
