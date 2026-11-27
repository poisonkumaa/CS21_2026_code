# JSSP 卒業研究

11月26日までの主要結果、世代推移、単独SAとの比較、過去の実験は[研究結果の総合HTML](visualizer/output/research_overview/index.html)で閲覧できます。

11月18日の基準実験では、toy・easy・medium・hardを各3問題とし、問題規模を揃えて1,440試行を測定しました。[3手法の結果ビューア](visualizer/output/index.html) と [難易度別の実験記録](docs/difficulty_comparison.md) で確認できます。このREADMEや既存資料にある「toy 10問・easy 1問・hard 1問」の12問題は、旧実験の説明です。

続く実験では、同じ12問題で「停滞時のSAに、エントロピー条件を加える効果」を調べました。[SA発動条件の比較結果](docs/sa_trigger_diagnostics.md) と [全SAイベントを閲覧できる診断ビューア](visualizer/output/sa_diagnostics/index.html) を参照してください。

閾値を0.35から0.025に下げた結果は、[エントロピー閾値の比較](docs/sa_threshold_0025.md)にまとめています。元の12問題と、条件の選定に使っていない検証用12問題の両方で比較しました。

同じ24問題で再加熱するSA単独、GA単独、GA＋SAを比較した結果は[単独SAの実験記録](docs/sa_only_comparison.md)と[5方式の比較ビューア](visualizer/output/sa_only_comparison/index.html)にまとめています。

現在の単独SAは、1本の現在解を保ち、試行全体を使って温度を10から0.01へ下げます。100万近傍までの回数比較と、0.25・0.5・1秒の時間比較を[冷却方式・探索予算の実験記録](docs/sa_cooling_comparison.md)と[結果ビューア](visualizer/output/sa_cooling_comparison/index.html)で確認できます。

GA＋SAの探索予算を増やした実験では、定期型とエントロピー型2種類を単独SAと同じ総評価回数・同じ時間上限で比較しています。[実験記録](docs/hybrid_budget_comparison.md)・[難易度別の結果ビューア](visualizer/output/hybrid_budget_comparison/index.html)

各手法を長く走らせたときの頭打ちを調べる実験では、同じ試行を最低800万評価まで追い、最良値が連続200万評価更新されなかった時点のスコアを比較しています。[停止規則と結果](docs/plateau_comparison.md)・[問題・seed別の探索曲線](visualizer/output/plateau_comparison/index.html)

GA・エントロピーによる個体群評価・SAを組み合わせる、C++17の初期実装です。Pythonで複数試行を実行・検証・集計します。元の研究メモは `issue.txt` に保持しています。

2026年11月20日は、エントロピーを次世代のエリート選択に使うGA＋SAを、同じ順位帯で無作為に選ぶ対照と比較しました。集団の多様性、停滞後の再改善、終了解の近傍、計算時間を[日付付きの実験記録](docs/research_records/2026-11-20/entropy_selection.md)にまとめています。

2026年11月24日は、8個体の保存集団と継続する4本のSA系統を別々に管理し、保存集団を更新する規則を比較しました。予備・10万評価・2秒制限の計1,080試行の結果、グラフ、再実行手順は[11月24日の実験記録](docs/research_records/2026-11-24/results.md)で確認できます。

## まず実行する

PowerShellで研究フォルダに移動し、ビルドします。既存のPythonとMinGW g++を使用し、追加パッケージやネット接続は不要です。

```powershell
cd 'C:\Users\dokuk\Documents\研究室\CS21_2026_code'
python scripts/build.py --mode release
```

ユーザー配置の `benchmarks-main` にあるft06を実行します。

```powershell
python scripts/run_experiments.py --experiment configs/ft06.json
```

結果は `results/research_records/YYYY-MM-DD/ft06/` に保存されます。日付は日本時間です。同日の再実行には `ft06-002` のように連番が付きます。`run_*.json` には試行ごとの探索秒数、`summary.json` の `timing` には一括実行の実経過秒数・並列数と、試行の探索時間・プロセス時間の集計があります。並列実行では、試行時間の合計と一括の実経過時間は異なります。

VS Codeでは `Ctrl+Shift+B` がReleaseビルドです。`タスクの実行 → JSSP: run ft06` でも同じ問題を実行できます。

ソルバー・実験スクリプト・可視化のエラー、警告、コマンドのヘルプは日本語で表示します。JSONのキーや終了理由の識別子（`evaluation_limit`など）は集計との互換性のため保持します。保存済みの実験記録と外部コマンドの生ログは、実行時の内容を保持します。

## 自動実験と集計

研究メモは `docs/research_records/YYYY-MM-DD/` に実験ごとに新しいファイルを作成し、`issue.txt` に日付と要点を追記します。同じ実験の再解析や訂正も新しい版に記録し、元の版への参照を残します。各記録には問題・seed・評価予算、使用した方式、並列数、1試行の探索時間と一括実行の実経過時間を添えます。

```powershell
python scripts/run_experiments.py --experiment configs/experiment.json
```

[configs/experiment.json](configs/experiment.json) は、ft06・la01に対して3手法 × 3seed、合計18試行を指定しています。試行ごとにGAとSAを合計10000評価まで実行します。問題パス、設定ファイル、seedの一覧を編集すれば実験条件を変更できます。

日付別の保存先が表示されます。`--output-dir` で新しいフォルダを指定することもできます。各試行の生JSON・独立検証済みJSON・入力と設定のhash・実行環境・参照値・集計JSONを保存します。異常終了した試行も記録して続行します。

集計だけを作り直す場合：

```powershell
python scripts/aggregate.py --input-dir results/my_experiment --references benchmarks-main/jobshop/solutions/bks.json
```

## 実装した方式

| 設定ファイル | 手法 |
| --- | --- |
| [ga.json](configs/ga.json) | GAのみ |
| [eval_30000.json](configs/sa_cooling/eval_30000.json) ／ [moves_1000000.json](configs/sa_cooling/moves_1000000.json) | SAのみ。初期解を含む30,000評価、または初期解1評価＋100万近傍。予算全体で冷却 |
| [periodic_sa.json](configs/periodic_sa.json) | GA＋定期的SA |
| [entropy_sa.json](configs/entropy_sa.json) | GA＋低エントロピー・停滞・適用間隔を条件にしたSA |
| [stagnation_sa.json](configs/sa_trigger/stagnation_sa.json) | GA＋停滞・適用間隔を条件にしたSA（30,000評価の比較用） |
| [entropy4.json](configs/2026-11-20_entropy_selection/entropy4.json) | GA＋定期的SA。上位個体を順位帯に分け、機械上のジョブ対順序のエントロピーを使って次世代のエリートを選択 |

ジョブ番号列と空き時間挿入による復号、トーナメント選択、POX交叉、交換突然変異、エリート保持を使います。SAは交換・挿入近傍です。エントロピーには「機械とジョブ対を固定した個体間の前後関係」を使います。

これは未確定だった設計の仮採用です。クリティカルパス近傍、適応的な温度、熱力学的な選択式は今後の検討事項です。対象は標準的なJSSPのテキスト入力で、各ジョブが各機械を1回ずつ使う問題に限定しています。

## 設計資料とコード

- [初期実装の仕様・パラメータ・確認結果](docs/implementation.md)
- [実行環境とプログラム構成](docs/environment.md)
- [探索全体とSAのフローチャート](docs/flowchart.md)
- [使用問題と公開難易度・分類別の実験設定](docs/benchmark_difficulty.md)
- `main.cpp`：CLI、`src/io.cpp`：入力・JSON、`src/evaluation.cpp`：復号・制約検証・エントロピー、`src/search.cpp`：GA・SA・予算制御。

JSON入出力には同梱のnlohmann/json 3.12.0を使用します。[取得元とライセンス](vendor/README.md) を記録しています。ベンチマークはローカルの `benchmarks-main` を直接参照し、取得元の説明・ライセンスはそのフォルダ内にあります。

## 3手法の比較

最新の比較は、toy・easy・medium・hard各3問題、各20seed、30,000評価と0.5秒の2予算です。[難易度別の結果・実験条件・再実行手順](docs/difficulty_comparison.md) を参照してください。以下は、難易度の問題数を揃える前の旧12問題による比較結果です。

- [比較結果の要約と解釈](docs/comparison_results.md)
- [比較レポート（詳細数値）](results/comparison_report/comparison.md)
- [比較図 PNG](results/comparison_report/comparison.png) / [SVG](results/comparison_report/comparison.svg)
- [比較の集計JSON](results/comparison_report/comparison.json)

## 結果の可視化

```powershell
python visualizer/visualizer.py --open
```

[visualizer/visualizer.py](visualizer/visualizer.py) は今回生成した日付版をブラウザで開きます。従来の[固定ページ](visualizer/output/index.html)も参照できます。公開最適値・既知最良値との比較、手法比較・改善推移・エントロピー・ガントチャートを実験条件と問題で切り替えられます。図は `visualizer/output/` 内にPNG・SVGで保存します。

別の実験には `--input results/my_experiment`、単一結果には `--input build/ft06_result.json` を指定します。[使い方・図の読み方](visualizer/README.md) を参照してください。

「手法比較」では4難易度を並べたグラフ、「公開難易度」では分類別の再集計を確認できます。既定表示はtoy・easy・medium・hardが各3問の新実験です。再実行用設定は `configs/difficulty_comparison/`、分類ごとの設定はその中の `by_difficulty/` にあります。旧実験を見る場合は `--input results/comparison_evaluations results/comparison_time` を指定します。

## 検証

```powershell
python scripts/build.py --tests
.\build\test_core.exe
python -m unittest discover -s tests -p "test_*.py" -v
```

コアテスト（1680通りのジョブ列を含む）と、日本語エラー表示・単独SAの冷却・発動条件・可視化を含むPythonの96テストが通過しています。[5方式の比較](docs/sa_only_comparison.md)に使った2,400件はすべてスケジュールの実行可能性検証に通過しました。
