# JSSP 卒業研究

新しい実験では、toy・easy・medium・hardを各3問題とし、問題規模を揃えて1,440試行を測定しました。すべて成功しています。[結果ビューア](visualizer/output/index.html) の「手法比較」で難易度別グラフを確認できます。対象・設定・数値表は [規模を揃えた難易度別比較](docs/difficulty_comparison.md) を参照してください。このREADMEや既存資料にある「toy 10問・easy 1問・hard 1問」の12問題は、旧実験の説明です。

GA・エントロピーによる個体群評価・SAを組み合わせる、C++17の初期実装です。Pythonで複数試行を実行・検証・集計します。元の研究メモは `issue.txt` に保持しています。

## まず実行する

PowerShellで研究フォルダに移動し、ビルドします。既存のPythonとMinGW g++を使用し、追加パッケージやネット接続は不要です。

```powershell
cd 'C:\Users\dokuk\Documents\研究室\CS21_2026_code'
python scripts/build.py --mode release
```

ユーザー配置の `benchmarks-main` にあるft06を実行します。

```powershell
.\build\jssp.exe --instance benchmarks-main/jobshop/instances/text/FisherThompson1963/ft06.txt --config configs/entropy_sa.json --seed 0 --output build/ft06_result.json --force
```

結果は [build/ft06_result.json](build/ft06_result.json) に出ます。`--force` は、この結果ファイルを再実行時に更新するために付けています。既存の結果を保持する場合は別名を指定して外してください。出力先の親ディレクトリは事前に必要です。`--output` を省略するとJSONを標準出力へ返します。

VS Codeでは `Ctrl+Shift+B` がReleaseビルドです。`タスクの実行 → JSSP: run ft06` でも同じ問題を実行できます。

ソルバー・実験スクリプト・可視化のエラー、警告、コマンドのヘルプは日本語で表示します。JSONのキーや終了理由の識別子（`evaluation_limit`など）は集計との互換性のため保持します。保存済みの実験記録と外部コマンドの生ログは、実行時の内容を保持します。

## 自動実験と集計

```powershell
python scripts/run_experiments.py --experiment configs/experiment.json --output-dir results/my_experiment
```

[configs/experiment.json](configs/experiment.json) は、ft06・la01に対して3手法 × 3seed、合計18試行を指定しています。試行ごとにGAとSAを合計10000評価まで実行します。問題パス、設定ファイル、seedの一覧を編集すれば実験条件を変更できます。

`results/my_experiment` は新規ディレクトリ名を指定してください。既存の実験フォルダへの上書きは拒否します。各試行の生JSON・独立検証済みJSON・入力と設定のhash・実行環境・参照値・集計JSONを保存します。異常終了した試行も記録して続行します。

集計だけを作り直す場合：

```powershell
python scripts/aggregate.py --input-dir results/my_experiment --output results/my_experiment/summary.json --references benchmarks-main/jobshop/solutions/bks.json
```

## 実装した方式

| 設定ファイル | 手法 |
| --- | --- |
| [ga.json](configs/ga.json) | GAのみ |
| [periodic_sa.json](configs/periodic_sa.json) | GA＋定期的SA |
| [entropy_sa.json](configs/entropy_sa.json) | GA＋低エントロピー・停滞・適用間隔を条件にしたSA |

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

[visualizer/visualizer.py](visualizer/visualizer.py) で既存の比較実験を可視化し、[visualizer/output/index.html](visualizer/output/index.html) をブラウザで開きます。公開最適値・既知最良値との比較、手法比較・改善推移・エントロピー・ガントチャートを実験条件と問題で切り替えられます。公開値との比較では各手法の平均・最良makespan、超過率、到達回数を確認できます。図は `visualizer/output/` 内にPNG・SVGで保存します。

別の実験には `--input results/my_experiment`、単一結果には `--input build/ft06_result.json` を指定します。[使い方・図の読み方](visualizer/README.md) を参照してください。

「手法比較」では4難易度を並べたグラフ、「公開難易度」では分類別の再集計を確認できます。既定表示はtoy・easy・medium・hardが各3問の新実験です。再実行用設定は `configs/difficulty_comparison/`、分類ごとの設定はその中の `by_difficulty/` にあります。旧実験を見る場合は `--input results/comparison_evaluations results/comparison_time` を指定します。

## 検証

```powershell
python scripts/build.py --tests
.\build\test_core.exe
python -m unittest discover -s tests -p "test_*.py" -v
```

コアテスト（1680通りのジョブ列を含む）と、日本語エラー表示を含むPythonの71テストが通過しています。今回の難易度比較グラフ・完了済み入力の選択については、新規3件を含む可視化関連16テストが通過しました。[最新の1,440試行](docs/difficulty_comparison.md) はすべて実行可能性検証に通過し、固定評価回数・時間終了条件、問題別から再計算した難易度平均の一致も確認しました。
