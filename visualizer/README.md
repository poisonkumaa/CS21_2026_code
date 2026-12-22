# 結果の可視化

12月22日のエリート選抜208条件と新しいseedでの確認結果は `python visualizer/visualizer.py elite-bands --open` で再描画します。集団サイズ、保存数、問題を指定して比較でき、元の数値もCSVで保存できます。出力先は `visualizer/output/elite_bands/records/` 配下の日付別フォルダです。

12月17日のGA感度・継続SA・クリティカル交換の実験は `python visualizer/visualizer.py dec17 --open` で日付別の比較HTMLを再生成します。実験を選び、方式と対照を切り替えると問題別の対応差と設定を確認できます。生成には Python の matplotlib、numpy、Markdown と日本語フォントを使用します。

総合HTMLの「全対Hと限定H」では、GAのエリート選抜に使う順序対を変えたときの最終Gap、同じseedの対応差、共通尺度での集団H、探索時間を確認できます。`python visualizer/visualizer.py critical-vs-all --open` で12月8日の集計から再描画します。

総合HTMLの「単独SAと提案手法」では、100,001評価時の8問別の平均メイクスパン、公開最適値からのGap、対応差と15 seedの勝敗を確認できます。`python visualizer/visualizer.py sa-vs-proposed --open` で11月25～26日の試行を再集計し、図・表・CSVを日付別に保存します。

総合HTMLの「ガントチャートの例」では、ta20js の同一世代に共存する2個体を全15機械と1機械の拡大図で比較できます。`python visualizer/visualizer.py gantt-example --open` で保存した40個体の工程表から再生成します。

[研究結果の総合HTML](output/research_overview/index.html) には、初期の難易度別実験、11月26日の単独SA比較、11月30日の集団Hと順序不一致の分析を収録しています。表・図・主要な数値のCSVはHTMLだけをコピーしても閲覧できます。「研究フォルダ内の資料」へのリンクは元の場所から開いてください。

`python visualizer/visualizer.py entropy-scale --open` で、40個体の票数から世代交代後の順序不一致を集計し、2枚の図と解説を日付別に保存します。対象は追加8問・15 seed・2方式の第1,787世代です。

研究フォルダで `python visualizer/visualizer.py overview --open` を実行すると、保存済みの集計から再生成して開きます。内容を更新した際は `output/research_overview/records/` に日付版を追加し、固定の入口に最新版を表示します。

`visualizer.py` は保存済みの結果JSONから図と閲覧用レポートを生成します。ソルバーの再実行は不要です。2026年11月20日以降、従来の各ビューアを生成すると、その出力先の `records/YYYY-MM-DD/時刻_識別子_種類/` に新しい版を追加します。日付・時刻は日本時間です。`--open` は今回生成した版を開きます。

長時間試行で最良スコアがいつ更新されたかは `python visualizer/visualizer.py plateau --open` で確認できます。問題・seedを選ぶと、GA単独・単独SA・GA＋SAの更新を評価回数に沿って追えます。[長時間試行の結果](output/plateau_comparison/index.html)

エントロピーをエリート選択に使った11月20日の結果は `python visualizer/visualizer.py entropy-selection --open` で再描画できます。GA系各方式の全体集団H、最良Gap、難易度別の成績、停滞・近傍検査、計算時間を表示します。[実験記録と当日の保存版](../docs/research_records/2026-11-20/entropy_selection.md)

GA＋SAの定期型・エントロピー型2種類と単独SAを比較するには、研究フォルダで `python visualizer/visualizer.py hybrid-budget --open` を実行します。総評価回数を増やしたときと、探索時間を延ばしたときのGapを難易度別に確認できます。[GA＋SAの探索予算比較](output/hybrid_budget_comparison/index.html)

現在の単独SAの[冷却方式・探索予算の比較](output/sa_cooling_comparison/index.html)は、研究フォルダから `python visualizer/visualizer.py sa-cooling --open` で再生成できます。100万近傍までの結果と、時間制限ごとの実評価数およびスコアを確認できます。

以前の[再加熱するSA単独とGA系4方式の比較](output/sa_only_comparison/index.html)は `python visualizer/visualizer.py sa-only --open` で再生成できます。

Hの閾値0.35と0.025を直接比較する場合は、[閾値別の結果ビューア](output/sa_diagnostics/threshold_0025/index.html)を開きます。ページの最初の図は同じ問題・seedでの新旧差、その下は0.025と停滞・間隔のみの方式の発動記録です。研究フォルダから `python visualizer/threshold_comparison.py` で再生成できます。

SA発動条件の2手法比較は、研究フォルダから次のコマンドで開けます。

```powershell
python visualizer/visualizer.py sa-diagnostics --open
```

既定の入力は `results/sa_trigger_evaluations` です。全seedを集計し、各問題で最小の対応seedを発動時のグラフに表示します。`--seed 5` のように指定すると図の対象を切り替えられます。[診断ビューア](output/sa_diagnostics/index.html) では、図に表示したseedを含め、問題とseedを選んで個々のSA呼出しを確認できます。[実験条件と結果](../docs/sa_trigger_diagnostics.md)

## まず使う

プロジェクトのルート `CS21_2026_code` で実行します。

```powershell
python visualizer/visualizer.py --open
```

`results/difficulty_balanced_evaluations` と `results/difficulty_balanced_time` の両方で全試行が成功・集計済みなら、この難易度別実験を読み込み、日付別の `index.html` をブラウザで開きます。`--open` を外すと生成だけ行います。VS Codeの「タスクの実行 → JSSP: visualize results」からも実行できます。

新しい2条件がまだ完了していない場合は、旧比較の `results/comparison_evaluations` と `results/comparison_time` を使います。それもない場合は、`results/initial_verification`、`build/ft06_result.json` の順に入力を探します。別の実験を見たい場合は `--input` で指定してください。

```powershell
# 自分で実行した実験
python visualizer/visualizer.py --input results/my_experiment --open

# 複数の実験。予算・実験ごとに表示を切り替えます
python visualizer/visualizer.py --input results/comparison_evaluations results/comparison_time --open

# 単一の結果JSON（手法間の集計は行わず、履歴とスケジュールを表示）
python visualizer/visualizer.py --input build/ft06_result.json --output-dir visualizer/output/ft06 --open

# 詳細図をft10・la21に絞り、エントロピーとガント図にはseed=0を表示
python visualizer/visualizer.py --input results/comparison_evaluations --instance ft10 la21 --seed 0 --output-dir visualizer/output/selected --open
```

相対パスは、実行した場所によらずプロジェクトルートから解決します。`--output-dir` も `visualizer/output` またはその下のディレクトリを指定します。

`--instance` は詳細図だけを絞ります。比較表と全体比較図は入力実験の全問題を対象にします。`--seed` はエントロピー・ガント図の代表試行だけに作用し、比較表・改善推移は全対応seedの集計です。

## 出力

```text
visualizer/
  visualizer.py       # 実行入口
  data.py             # 検証済み結果の読み込み・履歴の集計
  difficulty.py       # 公開難易度の照合と分類別の再集計
  benchmark.py        # 公開基準値との比較
  plots.py            # matplotlibによる図の作成
  report.py           # 閲覧用HTMLの生成
  viewer.js           # 実験・問題・図の切り替え
  viewer.css          # レポートの表示
  requirements.txt
  output/
    index.html        # 最初に開くファイル
    report.json       # 集計値・採用条件・除外理由・図の一覧
    charts/           # 図ごとのPNG・SVG
```

`index.html` はダブルクリックで開けます。サーバー・ネット接続・外部CDNは不要です。他のPCに渡す場合は `output` フォルダごとコピーしてください。卒論に使う図は各図の **PNG / SVG** リンクから取り出せます。SVGは拡大しても文字・線が劣化しません。

以前の固定パス（例 `output/index.html`、`output/plateau_comparison/index.html`）にはその時点の記録が残ります。新しい保存先で最初のレポートを作成するときは、日付付きの版に加えて固定パスにも初回分を配置します。既存の途中生成物と名前が重なる場合は日付付きの版だけを保存します。同日中に複数回生成しても各版は別のフォルダです。コンソールに表示された版のフォルダにはHTML・図・閲覧用JSONが揃い、フォルダごとコピーして閲覧できます。出力はGit管理対象外です。

停滞比較の元データ `archive.json`・`extension.json` を再集計した場合も、それぞれ日時付きで保存します。`plateau` は種類ごとに直近の完了版（初回は従来の固定ファイル）を読み、そのときの2ファイルをレポートに同梱します。

## 図の読み方

「公開難易度」で `toy / easy / medium / hard / closed / open` を選ぶと、問題の一覧と図をその分類に絞れます。「手法比較」では、選択した分類内の問題だけで平均Gapを再計算します。分類の異なる問題の値を混ぜたまま見かけだけ絞る処理にはしていません。0問の分類は未実験・採用結果なしと表示します。

最新の比較対象は **toy・easy・medium・hardが各3問** です。各難易度で20×15の問題を2問、30×15の問題を1問測定しました。「手法比較」で公開難易度を「すべて」にすると、4難易度の平均Gapを並べた棒グラフが先頭に表示されます。各群の集計問題数を明記し、欠測を0%として描きません。[対象問題・数値表・条件](../docs/difficulty_comparison.md) を参照してください。旧比較はtoy 10問・easy 1問・hard 1問であり、新旧の試行は混ぜません。

分類は [catalog.json](../configs/benchmarks/catalog.json) に元READMEのSHA-256とともに保存しています。既存実験には、記録された問題のSHA-256と寸法が一致する場合に限り可視化時の注釈として付与し、元の実験記録は変更しません。分類を保存した新しい実験では、実験時のmanifestにある分類を優先します。問題のhashがない単一JSONや一致しない入力は推測で分類せず「未分類」にします。

別の分類カタログを指定する場合は `--difficulty-catalog PATH` を使います。これは分類のスナップショットがない過去の結果のための設定であり、実験時の分類を上書きしません。生の問題ファイルと最適値の参照スナップショットも書き換えません。

| 表示 | 内容 |
| --- | --- |
| 既知のスコアと比較 | 公開最適値・既知最良値と各手法の平均／最良makespan・超過率・到達回数を問題ごとに比較 |
| 手法比較 | 4難易度の比較棒グラフ、問題別の平均Gapとばらつき、問題ごとに等重みで平均した全体Gap、比較表 |
| 改善推移 | 評価回数・探索時間を横軸にした最良解の中央値と四分位範囲（25–75%） |
| エントロピー | 代表試行の個体群の多様性、SA前後の値、記録されたSA適用点 |
| ガントチャート | 代表試行で保存された最良スケジュール。横軸は処理時間、縦軸は機械、色はジョブ |

小さいmakespan・Gapほど良い結果です。`Gap (%) = 100 × (makespan / 参照値 − 1)` とします。参照値は実験の `manifest.json` に保存されたものだけを使い、現在のBKSファイルを読み直しません。参照値のない場合はGapを計算しません。単一JSONの表示ではmakespanをそのまま使います。

最初に表示される「既知のスコアと比較」では、問題を選ぶと公開基準値を大きく表示し、その値を縦線で図に示します。各手法の点は20seedなどの平均と最良値、横のエラーバーは標本標準偏差です。数値表には平均・最良makespan、両方の超過率、基準値への到達回数を載せます。`--seed` はこの比較にも作用せず、採用された全対応seedを使います。

手元の `benchmarks-main/jobshop/solutions/bks.json` には公開の下界・上界があります。最新の12問題は両者が一致し、基準値はすべて最適値です。たとえばta14jsは1345、abz9は678、ta33jsは1791です。上界だけが最良記録で下界と一致していない問題は「既知最良値（最適性は未証明）」と表示し、その値との差を真の最適値との差とは呼びません。最適値に到達した回数は完全一致を数え、最適値を下回る記録は整合性の警告を出します。既知最良値の場合は、その値以下になった回数を表示します。

これは**解の品質**の比較です。公開基準値が得られた計算時間・ハードウェア・ソルバー設定は自分たちの実験と同一ではないため、そのまま処理速度の優劣を示すものではありません。ダウンロード後の最新記録の追跡ではなく、実験時に固定した公開値との比較です。保存済みの参照値がない単一JSONでは、この比較タブを無効にします。

実験フォルダの比較には同じ問題・seedの3手法がすべて正常で、一意に存在し、設定・予算などが整合する組だけを使います。欠損・失敗・重複は「集計対象・読み方・除外理由」と `report.json` で確認できます。3手法がそろわない実験の個々の結果を確認したい場合は、対象の `run_*.json` を直接 `--input` に指定してください。

改善推移は各記録点から次の記録点の直前まで直前の値を保持し、表示手法・seedすべてに観測がある共通区間だけを集計します。未来の値の先取りや、実際の終了後への延長はしません。ログの間の正確な改善時刻は分からないため、曲線は記録に基づく近似です。特に時間制限の実験では、この共通区間の終点と、各試行が実際に終了した時点の値を使う比較表は一致しない場合があります。

エントロピーとガント図は、既定では手法ごとに最小makespanの試行を選び、同率なら最小seedを選びます。各手法でseedが異なることがあります。これは良い解の事例であり、平均的な挙動を示す選び方ではありません。エントロピーは同じ試行の**個体群全体**の値で、ガント図の単一の最良解のエントロピーではありません。

`log_interval` によってSA適用点が省略されるため、図中の印は全SA呼び出しを表しません。SA前後の値は同じログ時点に対応し、SA前の正確な時刻は復元しません。未計測値 `null` や不完了世代のエントロピーは観測値として補完しません。SAの適用条件にはエントロピー閾値のほかに停滞・適用間隔もあります。

標準偏差と四分位範囲は試行のばらつきであり、信頼区間ではありません。この表示自体は有意差・同等性を検定するものではありません。表は**平均**、改善推移は**中央値**なので、統計量も異なります。

## 必要環境と検証

Python 3.10以上、matplotlib、NumPyを使用します。現在のAnaconda環境には導入済みです。別環境で不足する場合だけ次を実行します。

```powershell
python -m pip install -r visualizer/requirements.txt
python -m unittest discover -s tests -p "test_*visualizer*.py" -v
```

生成時のPython・ライブラリのバージョン、可視化コードのSHA-256、入力のmanifestまたは単一JSONのSHA-256を `report.json` に保存します。


## 2026年11月24日の発表用比較

研究フォルダで `python visualizer/visualizer.py friday --open` を実行すると、世代交代型の再現試験、未使用問題、時間・評価回数別比較、保存集団型の親と子の診断をまとめて読める。図表と文章はローカルで開ける。先頭の要旨をPDFにも出す場合は `--pdf` を追加する。更新版は `visualizer/output/friday_briefing/records/` に日付別で保存する。

100万評価の世代交代型の生ログは `python visualizer/visualizer.py friday-long --open`、保存集団型の親子の図は `python visualizer/visualizer.py friday-matched-band` で再描画できる。
