## 実装と再現手順

2026年12月17日。基点は1c6bf0cc309ace37931dc5695a32aee55cd1b8c4。Windows、MinGW g++ 8.1.0、論理CPU 16。gitの既存未コミット作業と保存済み実験を保護するため、新しいソルバーを scripts/dec17/ に置いた。旧CLIと既定値は従来どおり。今回の実験プログラムは標準入力に問題・全設定・seedを含むJSONを受け、JSONを出力する。既存POX・交換／挿入・変異・全対順序ビットを再利用。各評価は既存最早空き区間挿入と同じ規則で作業配列を再利用し、既存デコーダとPythonで最終解を再検査する。比較間で再利用した集計と、旧バイナリでの時間は混ぜない。

- 設定の原本は各バッチの manifest.json 内の configs、問題一覧 inputs、対応表 tasks。時刻・OS・ハッシュ・ビルド情報・ログ各列の定義 schema も同じ場所にある。絶対パスは元の実行環境のもの。後日の再実行では既存レコードを残し、別名で実行する。実験用スクリプトは新規出力先を要求する。
- 旧バイナリのソースハッシュは main.cpp、src/io.cpp、src/search.cpp、src/search.hpp で現行と異なった。11月25～26日の保存済み5方式の入力・設定・バイナリのハッシュ、評価配分、染色体復号を検証した。現行ソースを別ビルドした20件、専用ソルバーのla23での5方式と累積子数制御について、過去の全最良更新（評価番号・値）と最終染色体を照合した。旧実行時のコミット同一性は仮定しない。
- 集団をメイクスパンの昇順で安定ソート。最良を固定し、残りの保存枠ごとに順位帯を専用乱数器でシャッフル。Rは先頭、Hは追加後の機械順序の二値エントロピー平均を最大化する最初の候補。親は復元抽出トーナメント。二親のPOXか一親のコピーの後、独立に変異。コピーも新規ID。保存個体のみ系列を移し、圏外に出た系列を破棄。SA内で悪化を受理してもGA用の系列最良値を維持する。近傍・交叉・受理は旧版と同じ共有乱数器で、選抜同点と対象選択は別乱数器。同じseedでも方式間で乱数の消費順は変わる。
- 初期化、各子、各SA提案を1評価ずつ数える。開発版の単独SAでは初期化1＋近傍100,000、旧表示は合計100,001がSA側。全方式とも途中終了までの全候補で最良値を更新。固定時間時は初期化を含めた探索内部の壁時計3秒、開始済み処理の微小な超過を許す。ファイル入出力と最終検証を除く。運用上のタイムアウトは240秒。固定評価時12並列、時間固定時1並列。
- Hの式は各機械・各ジョブ対の処理順に関する二値エントロピー（底2）の平均。集団Hは評価予算を50等分した各境界を越えた最初の完了世代の観測平均。保存Hは同じ観測時に前世代から存続したe個体で算出。複数境界を飛び越えた場合は同一世代を重ねて数えない。平均ペア距離は順序の異なる組の割合を非復元の個体対で平均。curves.csvでは各時点までの最後の観測を使用する。集団Hの図は実際の観測評価番号ごとに集約したentropy_samples.csvを使う。単独SAの集団指標は空欄。探索時計と計測区間はプロセス開始からの時間とは異なる。
- 10世代ごと200近傍、初期温度10、旧冷却率0.98。L変更では0.98の200/L乗。Coldは200回で0.01。共通冷却は0.001の1/2000乗、最低温度維持。T1は保存枠を0から順に巡回、T2は一様、T4は最良と別の保存個体のうち全対ビットのハミング距離最大の1個体に100ずつ。Dでは前回末の温度と現在解を引き継ぐ。状態保持の単体試験はGAを止め同じ乱数列で実施する。
- クリティカル機械辺は最早開始表でメイクスパンに達する全終点から、待ちのないジョブ・機械先行辺を後ろ向きに辿って得る。旧版の前向き・後ろ向き最長路計算とランダム100工程表で照合。複数の最長経路の和集合を扱い、ブロックに併合しない。cp50は確率1/2、cp100は確率1で、該当辺から一様に選んだ工程対の染色体上の出現位置を交換する。該当辺が空なら通常近傍。交換後も挿入デコーダが機械順を決める。全提案が復号可能で、機械順序を直接操作する場合の閉路棄却は発生しない。SCPは候補に含まれる有向クリティカル機械辺のうち先に選んだ集合にない割合を最大化。Mixは帯内min-max正規化後のHと新規割合の平均。等値・空集合の寄与は0。MutCPは第1親の該当工程を子の出現位置に写して交換。
- 保存場所は results/research_records/2026-12-17/。バッチは first、ga、structure、extend、confirm、long、time、holdout。analysis_screen が4予備バッチをまとめた解析、analysis_各バッチ名が以後の解析。trials.csvに1実行ずつ、summary.csvに問題別と全体、comparisons.csvに対応区間、paired.csvに各対応差、curves.csvに推移、difficulty.csvに難易度別平均を収録。予備の analysis_first と analysis_pilot は途中の集計で重複標本に含めない。

### コマンド

以下は研究フォルダを起点とする。原記録が存在する場合は再生成用に別の作業コピーを使う。個別の再実行は例えば python scripts/dec17/run.py confirm:confirm_repeat とすると別の保存先を使う。集計の第1引数も固有の名前にする。描画は旧版を残して新規の時刻付きフォルダを作る。

```powershell
python -X utf8 scripts/dec17/audit.py
python -X utf8 scripts/build.py --output-dir build/dec17_regression
python -X utf8 scripts/dec17/regression.py
g++ -std=c++17 -O3 -march=native -ffp-contract=off -static -Wall -Wextra -Isrc -Ivendor -Iscripts/friday_critical_entropy scripts/dec17/solver.cpp src/evaluation.cpp -o build/dec17_regression/study.exe
python -X utf8 scripts/dec17/run.py check:check2
python -X utf8 scripts/dec17/verify.py
python -X utf8 scripts/dec17/run.py first ga structure extend
python -X utf8 scripts/dec17/analyze.py screen first ga structure extend
python -X utf8 scripts/dec17/neighborhood.py
python -X utf8 scripts/dec17/run.py confirm long time holdout
python -X utf8 scripts/dec17/analyze.py confirm confirm
python -X utf8 scripts/dec17/analyze.py long long
python -X utf8 scripts/dec17/analyze.py time time
python -X utf8 scripts/dec17/analyze.py holdout holdout
python -X utf8 visualizer/visualizer.py dec17
```
