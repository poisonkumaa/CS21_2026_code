# 2026年11月24日　保存集団と継続するSA系統の設計

目的は、一定の品質ゲートを通った候補から次の保存集団を選ぶ時に、機械上のジョブ対順序のエントロピーを使う効果を、同じ品質帯から無作為に選ぶ方式と比較すること。元の指示はリポジトリ直下の [11月24日の仕様書](../../../1124_from_GPT_to_CODEX_JSSP_ENTROPY_EXPERIMENT.md)、入力・予算・seedの事前計画は [protocol.md](../../../configs/2026-11-24_entropy_elite_sa/protocol.md) にある。以下は実装の読み方である。

## 以前の実装からの変更

11月20日の `entropy4` は、一世代ごとに40個体から4エリートを残し、10世代ごとに最良個体を起点として短いSAを行った。今回の `elite_pool_sa` は、次の親を選ぶための保存集団Eと、SAで実際に動き続ける系統を別々に持つ。今回の `elite_multistart_sa` は初期化まで共通で、選んだ初期系統を残予算に合わせて冷却する。単独SAは既存の `sa` をそのまま使用し、今回の設定で最良値更新時刻を追加記録する。実験上の識別子と設定は次の対応になる。

| 設定ファイル名と識別子 | ソルバーのmethod | 初期選抜 | 探索中のE更新 | SAの継続 |
| --- | --- | --- | --- | --- |
| elite_sa_entropy | elite_pool_sa | band_entropy | band_entropy | 寿命終了時に子に交代 |
| elite_sa_random | elite_pool_sa | band_entropy | band_random | 寿命終了時に子に交代 |
| elite_multistart_continuous | elite_multistart_sa | band_entropy | 初期のまま | 同じ系統を全予算まで継続 |
| single_sa | sa | 単一初期解 | 対象外 | 同一の現在解から全体冷却 |

ジョブの出現回数を保持する染色体・機械の空き区間挿入デコーダ・独立なスケジュール検証を再利用した。親1の選んだジョブの位置を維持して親2の順序で補うPOXは1個の子を作る。交換突然変異、交換／挿入を1/2ずつ提案する近傍は既存GA/SAと共用する。Hは全機械・全ジョブ対について各処理順の二値Shannonエントロピーを平均した値（0〜1）。単独SAの集団Hは該当なし。

## 状態と1回の更新

| 状態 | 保持する値と更新時点 |
| --- | --- |
| E | 保存解の染色体・復号済み工程表・makespan・出所系統ID・機械順序ビットのコピー。初期化時と一巡の終了時に再選抜し、親選択中は固定する。 |
| 系統 | 枠と系統ID、受理済みcurrent、系統best、累積近傍数n、専用の乱数生成器。bestとcurrentは別の個体として保持。 |
| Q | 各枠を一度進めた時点の系統bestのコピー。一巡で使い切り、選抜結果によって系統を書き換えない。 |
| global_best | 初期解、子、近傍を評価し次第、厳密な改善だけを保存する。未完の一巡の更新も取りこぼさない。 |

1. 初期候補40個（最初はジョブ番号順、残りはシャッフル）を1回ずつ評価し、それぞれ100近傍だけ進める。合計4,040評価。各系統の育成後bestと全体の最良解からEに最大8個を選ぶ。全体最良を出した系統を確保し、残りはEに対応する系統から重複なしで選ぶ。各系統は育成後のcurrent、best、n、乱数状態から再開する。
2. 主2方式は4枠を固定順で訪ね、1回に最大100近傍を評価する。近傍の評価前のnから T(n)=10×(0.01/10)^(n/1999) を計算し、currentと比較して改善・同値は受理、悪化は exp(−Δ/T) の確率で受理する。棄却でもnは増える。育成も寿命2,000回の内数。
3. n=2,000の枠を次に訪れたら、固定したEから一様に2個の別々の親解を選んでPOX交叉し、確率0.2で突然変異する。子の初回評価1回を計上し、新しい系統ID・n=0から探索する。親が1個ならコピーに変異を試みる。子が保存対象から漏れても稼働系統は寿命まで続く。
4. 一巡後、旧Eの最悪makespan以下のQだけを通す。候補群は旧E、通過Q、全体最良。染色体の完全一致だけを除く。全体最良の出所を優先し、同値スコアでも順序の異なる候補を保持できる。候補数が8以下なら全て採用する。
5. 候補が多いときは全体最良を確保し、残りをmakespan順に並べる。同値順位は専用乱数で並べ、残り候補uと残り枠rに対し先頭 min(4,u−r+1) 個を一つの帯とする。**選ぶのは1個、消費するのは帯全体。** H更新では選択済み＋候補のHが真の最大値から1e−12以内のものを帯のシャッフル順に1個採り、無作為更新では同じ順の先頭を採る。個体数ごとの二値H表と選択済みの1ビット数を用いて計算する。
6. 予算到達時は評価済み最良解を返す。次のE選抜に入る前に上限に到達していれば、一巡の確定・集団更新をせず終了する。1ジョブで近傍が作れないときは評価済みの解と `no_neighbor` を返す。

多始点参照の固定評価では、残り95,960評価を「4枠を100近傍ずつ巡回した時に各枠で実行される回数」に分ける。各枠は育成後の次の温度から自分の最後の近傍で0.01になるよう幾何冷却する。途中で新しい子を作らない。固定時間では初期化後の残秒数で冷却する。単独SAは初期1評価＋99,999近傍で、現在解を保ち全体で温度を下げる。

## 再現性、ログ、コード対応

- 乱数は `std::mt19937`。新方式の各系列は `std::seed_seq{seed, 用途番号, ID下位32bit, ID上位32bit}` で初期化する。1は初期候補、2は選抜、3は初期稼働枠、4は親選択と子、5は各系統のSA。3方式の初期状態は初期E・current・best・n・SA乱数の診断用フィンガープリントで照合する。実行ファイル・入力・設定の照合にはSHA-256を使う。
- `src/elite_pool.cpp` が新しい探索本体、`src/search_operators.hpp` が既存のGA/SAと共通の交叉・変異・近傍、`src/evaluation.cpp` が復号と機械順序特徴、`src/search.cpp` が旧経路と新モードへの分岐、`src/search.hpp` と `src/io.cpp` が型・設定・JSON入出力の実装。`main.cpp` がCLI。リポジトリに専用のAGENTS.mdは見つからなかった。
- 新方式のJSONは `elite_pool.initial_state/chunks/rounds/children/improvements` を持つ。round 0 は初期選抜直後。roundは旧GAの世代数とは別で、各系統の100近傍の一区切りがchunk。初期費用、子評価、SA近傍は別々に数え、互換用 `budget.ga_evaluations` は初期候補＋子、`sa_evaluations` は全近傍（単独SAの既存JSONでは初期1評価を含むため内訳を利用）。`archive_h` と `current_h` は別指標。悪化受理は現在解のmakespanとの比較で計上。親の出所IDに加え染色体ハッシュを記録する。異なる親解でも同じ出所系統に由来する場合がある。
- 短い検査設定の `pool_debug_snapshots=true` のみ、各状態の染色体と選抜帯を出力する。通常計測は全近傍を保存せず、最良値更新・非空区間・一巡単位の要約と最終工程表を保存する。`log_interval=100` は単独SAの履歴間隔で、新方式は各区間と各一巡を記録する。
- ランナーは元スケジュールの独立検証と方式別の評価内訳を検査し、manifestの計画と設定名で両主方式を区別する。再開は `python scripts/run_experiments.py --experiment <元計画> --executable <元バイナリ> --workers <元並列数> --resume-dir <中断したフォルダ>`。ハッシュと試行の内容が合う成功だけを新しい再開版に反映し、不足・失敗だけ再実行する。
- `scripts/prepare_elite_sa_time.py` は予備の成功・予算・初期状態を検査し、品質値を使わずに時間条件を固定する。`scripts/analyze_entropy_elite_sa.py` は今回の4方式・3つの実験を集計する。11月20日の100,001評価の集計には専用の別スクリプトがある。

## 実行コマンド（リポジトリ直下、PowerShell）

11月24日に実際に使ったパスを示す。再実行時は、同じバイナリを使うならビルドを省略し、再ビルドするなら `$build` とコアテストの出力先に新しい名前を使う。ランナーは `--output-dir` を省略すると新しい日付版を採番する。明示する場合は空いている新しい名前を選ぶ。下記の `$base` は実際に使った結果保存先の親である。

```powershell
$cfg = 'configs/2026-11-24_entropy_elite_sa'
$base = 'results/research_records/2026-11-24'
$build = 'build/2026-11-24_entropy_elite_sa/experiment'
$exe = "$build/jssp.exe"
python scripts/build.py --mode release --output-dir $build
python scripts/build.py --tests --output-dir build/2026-11-24_entropy_elite_sa/core-tests
.\build\2026-11-24_entropy_elite_sa\core-tests\test_core.exe
$env:JSSP_EXE = (Resolve-Path $exe).Path
python -m unittest discover -s tests -p 'test_*.py'
python scripts/run_experiments.py --experiment "$cfg/pilot.json" --executable $exe --workers 1 --output-dir "$base/elite_sa_pilot"
python scripts/prepare_elite_sa_time.py --pilot "$base/elite_sa_pilot"
python scripts/run_experiments.py --experiment "$cfg/main.json" --executable $exe --workers 8 --output-dir "$base/elite_sa_main"
python scripts/run_experiments.py --experiment "$cfg/time/time_validation.json" --executable $exe --workers 1 --output-dir "$base/elite_sa_time"
python scripts/analyze_entropy_elite_sa.py --pilot "$base/elite_sa_pilot" --main "$base/elite_sa_main" --time "$base/elite_sa_time"
```

既存の予備結果を読み直すだけのときは `python scripts/analyze_entropy_elite_sa.py --pilot "$base/elite_sa_pilot" --check-pilot`。別の予備計測から再び時間条件を作る場合は `prepare_elite_sa_time.py --output-dir <新規設定フォルダ>` を指定し、生成されたtime_validation.jsonで時間試行を行う。

## 動作検証の結果

本番の実行ファイルのSHA-256は `aebd003ddf682bcd0ce1338b206dbe52a93d3191f1bbe4a2eb965294a1608f32`。C++の1,680通りの染色体による全列挙テスト、Pythonの115テスト（31.445秒）が成功した。追加テストでは、別の復号器で保存Hとcurrent群Hを再計算し、選抜帯内の最大H、同値時の先頭選択、ゲート、稼働状態が更新で変化しないこと、評価の境界と寿命を照合した。

- 同一のft06・seed 3で、製品が区間に分けて進めたSAと、一続きに進めた独立オラクルの696近傍・70区間を照合した。端点のcurrentとbestの染色体、乱数状態、温度、受理と最良更新が一致し、currentがbestより悪いまま継続した区切りが7件あった。検証はオラクルのコンパイル込みで11.97秒。[継続性の監査](continuity/audit.json)
- 短い試行の2,835帯で独立に計算したH最大選択と一致し、同値最大23帯も規則どおりだった。全候補がゲートで落ちた107巡で旧Eを保持。出所系統が同じで親染色体が異なる実例も確認した。極小の時間上限で評価0回のときは3モードとも解なしでmakespanをnullとした。[境界条件の監査](boundaries.json)
- 改修前の実行ファイルを残し、la37・seed 20・100,001評価で従来の7設定を改修後と比較した。最終makespan、染色体、工程表、全最良値更新列、時間値を除く履歴とSAイベント、予算の内訳がすべて一致した。[従来7設定の回帰結果](legacy_regression.json)
