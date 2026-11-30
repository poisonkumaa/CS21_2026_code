# 実行環境とプログラム構成

2026-11-18時点の初版です。C++の探索、Pythonによる複数試行の実行・独立検証・集計まで実装しています。アルゴリズムとパラメータの詳細は [実装仕様](implementation.md)、探索の流れは [フローチャート](flowchart.md) を参照してください。

## 1. 使用環境

| 項目 | 現在の構成 |
| --- | --- |
| OS / シェル | Windows / Windows PowerShell 5.1 |
| エディター | VS Code。研究フォルダ内の `.vscode/` を使用 |
| C++コンパイラ | MinGW-w64 GCC 8.1.0、`C:/Users/dokuk/mingw64/bin/g++.exe` |
| C++規格 | C++17 |
| Python | 3.11.5、`C:/Users/dokuk/anaconda3/python.exe` |
| JSONライブラリ | nlohmann/json 3.12.0。`vendor/nlohmann/json.hpp` に同梱 |
| ビルド | `scripts/build.py` がg++を呼び出す。CMake・Ninjaは不要 |
| Python依存 | 標準ライブラリのみ。追加のpipインストールは不要 |

Windowsでは `-static` を付け、MinGWのランタイムを静的リンクします。AnacondaのPATHにある同名DLLとの競合による起動失敗を避けるためです。ユーザー全体のPATH変更は必要ありません。

## 2. ビルドと単一試行

以下のコマンドは `CS21_2026_code` をカレントディレクトリとして実行します。

```powershell
python scripts/build.py --mode release
.\build\jssp.exe --instance benchmarks-main/jobshop/instances/text/FisherThompson1963/ft06.txt --config configs/entropy_sa.json --seed 0 --output build/ft06_result.json
```

ビルド時に `build/` が作られます。`--compiler` でコンパイラを指定でき、省略時はPATHの `g++` を使います。Debugは `--mode debug`、コアテストのビルドは `--tests` です。

| ビルド | 主なフラグ | 出力 |
| --- | --- | --- |
| Release | `-std=c++17 -O2 -DNDEBUG` | `build/jssp.exe` |
| Debug | `-std=c++17 -O0 -g` | `build/jssp_debug.exe` |
| コアテスト | 指定したモードのフラグ | `build/test_core.exe` または `test_core_debug.exe` |

各構成に `-Wall -Wextra -Wshadow`、Windowsでは `-static` が加わります。計算実験はReleaseで揃えます。解の検証とコアテストは `assert` の有効・無効に依存しません。

```text
jssp --instance FILE [--config FILE] [--seed UINT32] [--output FILE] [--force]
```

- `--instance` は必須です。`--config` 省略時はコードの既定設定、seed省略時は0を使います。実験では設定ファイルを明示します。
- `--output` 省略時はJSONを標準出力に出します。ファイル出力では親ディレクトリをあらかじめ用意します。
- 既存結果の更新には `--force` が必要です。入力ファイルへの上書きは拒否します。
- JSONはUTF-8です。Windowsの日本語・空白を含むパスを扱い、Pythonからの起動には引数リストを使います。

### VS Codeタスク

| タスク | 動作 |
| --- | --- |
| `JSSP: build Release` | 既定。`Ctrl+Shift+B` からReleaseをビルド |
| `JSSP: build Debug` | PythonのビルドスクリプトでDebugを生成 |
| `JSSP: check syntax` | `main.cpp` と `src/` の3つの `.cpp` を構文確認 |
| `JSSP: run ft06` | Releaseビルド後、ft06を実行。`--force` 付きで `build/ft06_result.json` を更新 |

研究フォルダを開くか、複数フォルダのワークスペースでこのフォルダのタスクを選択します。ビルド対象は、エディターで開いているファイルに左右されません。

## 3. ソースの役割

| ファイル・ディレクトリ | 責務 |
| --- | --- |
| `main.cpp` | CLI、入力・探索・出力の接続、エラー処理 |
| `src/model.hpp` | 問題、個体、工程、スケジュールの共通表現 |
| `src/evaluation.hpp/.cpp` | 復号、制約検証、メイクスパン、下界、エントロピー |
| `src/search.hpp/.cpp` | GA・SA、予算、終了条件、最良解、世代履歴 |
| `src/io.hpp/.cpp` | 問題・設定の読込み、設定検証、JSON出力 |
| `scripts/build.py` | コンパイルとビルド情報の記録 |
| `scripts/run_experiments.py` | 実験の逐次実行、失敗記録、Pythonによる解の独立検証 |
| `scripts/aggregate.py` | 結果と参照値の読込み、統計・相対差の集計 |
| `scripts/common.py` | パス、hash、環境情報、JSON、独立検証の共通処理 |
| `configs/` | 手法ごとの設定、実験対象・seed一覧 |
| `tests/` | コア機能、ソルバーCLI、実験処理のテスト |
| `benchmarks-main/jobshop/` | ユーザーが配置したJSPLib原本。直接参照する |
| `vendor/` | 版を固定した外部ライブラリ |
| `build/`, `results/` | ビルド生成物と実験結果 |

GA・SAはファイルを読み書きせず、共通の評価処理を使います。PythonはCLIと結果JSONを通してC++を扱います。初版では責務ごとのファイル分割にとどめ、`src/ga/` などの細かい階層は設けていません。

## 4. ベンチマークと自動実験

配置済みの `benchmarks-main` を直接使います。問題の複製や再ダウンロードは行いません。

- 問題：`benchmarks-main/jobshop/instances/text/` 以下の標準JSSPテキスト。
- 参照値：`benchmarks-main/jobshop/solutions/bks.json`。

問題テキストは先頭にジョブ数・機械数、その後に各ジョブの「機械番号・処理時間」の組を並べます。機械番号は0始まり、処理時間は正の整数、各ジョブが全機械を1回ずつ使う形式が対象です。

```powershell
python scripts/run_experiments.py --experiment configs/experiment.json --output-dir results/demo
```

サンプル実験はft06・la01、3手法、seed 0・1・2の計18試行です。手法は `ga`、`ga_periodic_sa`、`ga_entropy_sa`。各設定は総評価回数10,000、最大世代数100,000、内部時間制限なしに揃えています。初期化とSAの評価も総評価予算に含めます。外側のランナーには1試行30秒のタイムアウトがあります。

実験JSONの問題・設定・seed一覧を変更すると別の比較を実行できます。`--executable` では別のビルドを指定できます。Pythonスクリプトと実験JSON内の相対パスはすべてプロジェクトルート基準です。

`--output-dir` は新しいパスを指定します。空でも既存ディレクトリは拒否するため、再実験は `results/demo_02` など別の名前にします。起動失敗、タイムアウト、異常終了、不正JSON、制約違反があっても後続試行を続け、最後に集計します。失敗を含む場合のランナーの終了コードは1です。

## 5. 記録と集計

```text
results/demo/
  manifest.json          実験条件、入力・設定・実行ファイルのhash、使用した参照値
  environment.json       Python・OS・CPU・Git、ビルド情報
  raw/run_000001.json     ソルバーの元出力（起動失敗等では存在しない）
  run_000001.json         元出力に検証結果・再現性情報・実行情報を追加
  ...
  summary.json           問題・手法・設定hashごとの集計
```

単一試行JSONには `instance`、既定値を展開した `config`、`seed`、`result`、`budget`、最良解の `schedule`・`chromosome`、世代ごとの `history`、コンパイラ等の `environment` を含めます。ランナーは `run_id`、`run_metadata`、`execution`、`validation` を付けます。実行情報にはプロセス全体の時間、終了コード、標準出力・標準エラーも記録します。

`build/jssp.build.json` 等にはコンパイラ・フラグ、ソースとヘッダーのSHA-256、実行ファイルのSHA-256、Gitの版と変更有無を保存します。実験側はこの情報を取り込み、実行ファイルのhashとの一致も記録します。

```powershell
python scripts/aggregate.py --input-dir results/demo --output results/demo/summary.json --references benchmarks-main/jobshop/solutions/bks.json
```

集計は指定ディレクトリ直下の `run_*.json` のみを対象とし、元出力を二重に数えません。明示した集計先は更新できますが、試行ファイル名 `run_*.json` は指定できません。

- 問題・手法・設定ファイルhashごとに成功数・失敗数を残し、成功試行のメイクスパンと探索時間の最良・平均・中央値・標本標準偏差を出します。成功が1件の場合、標本標準偏差は `null` です。
- `bks.json` の上界を比較値とし、上下界が一致する場合は `optimal`、それ以外は `best_known` として記録します。相対差は `100 × (makespan / reference − 1)` です。
- 参照値がなければ相対差は `null`。壊れたJSONも失敗数に残します。異なる問題の生のメイクスパンを全体平均しません。

## 6. 初版の範囲

標準テキスト問題を対象とした単一プロセス・単一スレッドの研究用実装です。JSPLibのJSON問題入力、再入型、柔軟ジョブショップ、クリティカルパスに基づく近傍は未対応です。巨大インスタンス向けの計算量・メモリ最適化や並列実験も未対応です。

固定評価回数では同じバイナリ・設定・入力・seedで探索結果を再現することを想定します。時間制限を使う場合は実行回数が変わるため完全一致を前提にしません。サンプル設定と実験集合は比較の出発点であり、卒論での評価に向けて問題集合・試行数・予算を改めて設計します。
