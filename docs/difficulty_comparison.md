# 規模を揃えた難易度別比較

2026-11-18。toy・easy・medium・hardの各3問題について、GA、GA＋定期SA、GA＋エントロピー条件SAの1,440試行を測定し、すべて成功しました。旧実験のtoy 10問題・easy 1問題・hard 1問題から対象を選び直し、各難易度の問題規模の分布を揃えました。旧結果と新しい試行を混ぜずに集計しています。

## 事前に固定した対象

各難易度に20ジョブ×15機械を2問題、30ジョブ×15機械を1問題選び、工程数を **300・300・450** に統一しました。分類はローカルJSPLib READMEのType欄に従います。最適値は同梱の [bks.json](../benchmarks-main/jobshop/solutions/bks.json) の上下界が一致する値です。すべて現ソルバーが扱える標準JSSPです。

| 難易度 | 問題 | 問題群 | ジョブ×機械 | 工程数 | 既知最適値 |
| --- | --- | --- | --- | --- | --- |
| toy | ta14js | Taillard | 20×15 | 300 | 1345 |
| toy | ta17js | Taillard | 20×15 | 300 | 1462 |
| toy | dmu14 | Demirkol–Mehta–Uzsoy | 30×15 | 450 | 3394 |
| easy | abz7 | Adams–Balas–Zawack | 20×15 | 300 | 656 |
| easy | dmu02 | Demirkol–Mehta–Uzsoy | 20×15 | 300 | 2706 |
| easy | ta31js | Taillard | 30×15 | 450 | 1764 |
| medium | abz9 | Adams–Balas–Zawack | 20×15 | 300 | 678 |
| medium | dmu01 | Demirkol–Mehta–Uzsoy | 20×15 | 300 | 2563 |
| medium | ta34js | Taillard | 30×15 | 450 | 1828 |
| hard | abz8 | Adams–Balas–Zawack | 20×15 | 300 | 667 |
| hard | dmu43 | Demirkol–Mehta–Uzsoy | 20×15 | 300 | 3441 |
| hard | ta33js | Taillard | 30×15 | 450 | 1791 |

分類の定義と出典は [ベンチマークの難易度](benchmark_difficulty.md#jsplibでの分類の意味)、全問題の情報は [カタログ](../configs/benchmarks/catalog.json) を参照してください。`bks.json` の `status=closed` は最適性に関する状態であり、この難易度分類とは別です。

## 実験条件と記録

| 条件 | 内容 |
| --- | --- |
| seed | 各問題・各手法で0〜19の20個。同じseedを3手法で対応付ける |
| 評価回数による比較 | 初期化・GA・SAの合計30,000評価、時間上限なし |
| 時間による比較 | 探索時間0.5秒、評価回数上限なし |
| 共通設定 | 個体数40、エリート2、世代上限1,000,000、下界での早期終了なし。探索パラメータは旧実験と同じ |
| 実行順 | `trial_order_seed=20261118` でシャッフルし、逐次実行。2予算は同時実行しない |
| 試行数 | 12問題×3手法×20 seed＝各予算720試行、合計1,440新規試行 |
| 起動監視 | 各プロセスのタイムアウト30秒。探索時間の予算とは別 |

設定は [評価回数実験](../configs/difficulty_comparison/experiment_evaluations.json) と [時間実験](../configs/difficulty_comparison/experiment_time.json) にあります。問題の入力パスも両ファイルに列挙しています。手法別の設定は既存の `configs/comparison/evaluations/` と `configs/comparison/time/` をそのまま使用します。

[plan.json](../configs/difficulty_comparison/plan.json) に、事前固定日時（2026-11-18 12:12:12 JST）、問題選定、実験設定・カタログ・ソルバー・手法設定のSHA-256を保存しています。実際の試行順、入力・設定・バイナリの識別情報、参照値は各結果ディレクトリのmanifest等にも保存します。測定結果を見て問題や設定を入れ替えません。

## 実行と出力

現在の出力先は `results/difficulty_balanced_evaluations/` と `results/difficulty_balanced_time/` です。再実行では既存結果を保持するため、新しい出力先を指定します。研究フォルダで次のコマンドを1つずつ実行してください。

```powershell
python scripts/run_experiments.py --experiment configs/difficulty_comparison/experiment_evaluations.json --output-dir results/difficulty_balanced_evaluations_rerun
python scripts/run_experiments.py --experiment configs/difficulty_comparison/experiment_time.json --output-dir results/difficulty_balanced_time_rerun
```

出力先がすでに存在する場合は、さらに別名を使ってください。再ビルドなどでバイナリが変わった試行は、今回の事前固定条件とは別の実験として扱います。

[visualizer/output/index.html](../visualizer/output/index.html) の「手法比較」で、4難易度の比較棒グラフを確認できます。「実験条件」で30,000評価と0.5秒を切り替え、「公開難易度」を選ぶとその分類の問題別比較に絞れます。両条件の全試行が成功して集計済みの場合、この新実験が引数省略時の既定入力になります。更新コマンドは次のとおりです。

```powershell
python visualizer/visualizer.py --input results/difficulty_balanced_evaluations results/difficulty_balanced_time --open
```

## 集計の読み方と限界

評価回数実験と時間実験は分けて読みます。問題間の比較には最適値からの超過率 `100 × (makespan − 最適値) / 最適値` を使い、各問題のseed平均を求めてから難易度内の3問題を等しい重みで平均します。規模や処理時間の異なる問題のmakespanを、そのまま全体平均しません。

- 難易度は参照ソルバーが最適性を証明するまでの時間等に基づきます。GA・SAにも同じ難しさの順序が成立するとは限りません。
- 規模の分布は揃えましたが、加工時間や機械の順序の分布までは一致していません。easy・medium・hardは3問題群を含み、toyはTaillardの2問題とDemirkol–Mehta–Uzsoyの1問題で、問題群の偏りが残ります。
- 各難易度は3問題だけです。20 seedは同じ問題での探索の反復であり、難易度ごとに独立した60問題を調べたことにはなりません。結論はこの事前選定集合に限定します。
- 0.5秒という短い時間予算は実行環境の影響を受けます。順序のシャッフルと逐次実行で偏りを抑えますが、固定評価回数の結果も併せて確認します。

## 結果

各予算720試行、合計1,440試行が成功しました。失敗・重複・除外は0件です。各予算で3手法が揃う対応組は240/240組、各難易度では60/60組（3問題×20 seed）です。すべてのスケジュールについて入力との一致、工程順序、機械の同時使用制約、makespanを検証しました。

以下は最適値からの平均Gap（%）です。問題ごとの20 seed平均を計算し、難易度内の3問題を等重みで平均しています。小さいほど良く、太字は行内の最小値です。

### 30,000評価

| 難易度 | GA | GA＋定期SA | GA＋エントロピー条件SA |
| --- | ---: | ---: | ---: |
| toy | 13.250 | 11.533 | **11.341** |
| easy | 15.082 | **13.417** | 13.428 |
| medium | 17.289 | **14.762** | 15.170 |
| hard | 17.885 | 16.711 | **16.094** |

全720試行が合計30,000評価で終了し、終了理由は`evaluation_limit`でした。探索時間の平均は0.721058秒、範囲は0.458040〜1.535482秒です。こちらの比較基準は評価回数であり、時間は固定していません。

### 探索時間0.5秒

| 難易度 | GA | GA＋定期SA | GA＋エントロピー条件SA |
| --- | ---: | ---: | ---: |
| toy | 13.604 | 11.817 | **11.593** |
| easy | 15.326 | **13.655** | 13.694 |
| medium | 17.630 | **14.964** | 15.413 |
| hard | 18.309 | 16.899 | **16.441** |

全720試行の終了理由は`time_limit`でした。実測探索時間は平均0.500126秒、範囲0.5000004〜0.5013502秒です。評価回数は11,079〜31,248回で、時間予算に達するまでに実行できた回数を記録しています。

両条件とも、この選定集合では全4難易度でSA併用の平均GapがGA単独より小さくなりました。SA同士ではtoy・hardでエントロピー条件SA、easy・mediumで定期SAの平均が小さい結果です。easyの差は30,000評価で約0.010ポイント、0.5秒で約0.039ポイントと小さいため、平均の順位だけで優越を断定しません。各分類3問題についての記述的比較であり、統計的有意差や分類全体への一般化を示すものではありません。

### 保存した結果

- [固定評価のmanifest](../results/difficulty_balanced_evaluations/manifest.json) / [固定時間のmanifest](../results/difficulty_balanced_time/manifest.json)：固定した入力・設定・参照値・難易度カタログと試行順。
- [比較集計JSON](../visualizer/output/difficulty_comparison/comparison.json) / [問題別の数値表](../visualizer/output/difficulty_comparison/comparison.md)：各問題の平均・標準偏差・最良値・手法間の対応比較。
- [固定評価の検証記録](../visualizer/output/difficulty_comparison/verification_evaluations.json) / [固定時間の検証記録](../visualizer/output/difficulty_comparison/verification_time.json)：試行数、終了条件、実測時間、分類別Gapの再集計。
- [結果ビューア](../visualizer/output/index.html)：難易度別比較、ベンチマーク比較、改善推移、エントロピー、ガントチャート。各図はPNG・SVGでも保存しています。
