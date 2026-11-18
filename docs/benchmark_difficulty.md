# ベンチマークの難易度と今回の対象

新しい4区分の実験は [規模を揃えた難易度別比較](difficulty_comparison.md) にまとめています。以下の「今回の12問題」は旧実験の対象を指します。分類の定義は新旧で共通ですが、新実験では各難易度3問題に揃え、mediumを含む1,440試行の測定を完了しました。

今回の比較に使った12問題は、同梱JSPLibの分類では **toyが10問題、easyが1問題、hardが1問題** です。初回の動作確認に使った `ft06` と `la01` はどちらもtoyです。問題の大きさと問題群を考えて選んだ集合であり、難易度ごとの問題数を揃えて選んだ集合ではありません。

分類の出典は、ローカルの [JSPLib READMEの分類定義](../benchmarks-main/jobshop/README.md#classification-of-the-jobshop-instances) と [問題別のType欄](../benchmarks-main/jobshop/README.md#best-known-solutions-per-instance-family) です。現在の自作ソルバーの結果から、難易度を推定し直してはいません。

## JSPLibでの分類の意味

ここでの時間は、JSPLibが参照するソルバーの少なくとも1つが、**最適解を求め、最適性を証明するまでの時間**を基準にしています。参照ソルバーはCplex、CP Optimizer、CP-SAT、OptalCPです。

| 分類 | ローカルREADMEの定義 |
| --- | --- |
| `toy` | 参照ソルバーの少なくとも1つが1分以内に最適性を証明 |
| `easy` | 参照ソルバーの少なくとも1つが10分以内に最適性を証明 |
| `medium` | 参照ソルバーの少なくとも1つが1時間以内に最適性を証明 |
| `hard` | 参照ソルバーの少なくとも1つによる最適性の証明に1時間を超える時間を要した |
| `closed` | 最適値が報告されているが、参照ソルバーによる再現をもとに上の4分類へ移されていない。出典では、別の方法で得た上界と下界の一致によって最適値が知られている場合が多いと説明されている |
| `open` | 最適性が証明されていない |

各問題へのラベルは問題別表のType欄をそのまま使います。上の時間条件だけからラベルを再計算したり、保存された概算時間の丸め方から境界を推定したりはしません。`closed` と `open` は最適性・再現の状態を含む分類であり、`hard` より難しい段階を表す数値的な序列ではありません。

この分類は、すべてのアルゴリズムに共通する難しさや問題サイズの順位ではありません。`toy` であっても、現在のGAとSAが30,000評価や0.5秒で最適値へ到達するとは限りません。また、自作ソルバーが既知最適値と一致したことと、自力で最適性を証明したことも区別します。

## `bks.json` の `status` との違い

[bks.json](../benchmarks-main/jobshop/solutions/bks.json) の `status: "closed"` は、READMEの難易度欄にある `closed` と同じ分類フィールドではありません。今回の12問題は、すべてBKSデータでは上下界が一致して `status: "closed"` ですが、難易度はtoy・easy・hardに分かれます。

例えば `ft06` は最適値55が知られたtoy、`yn1` は最適値884が知られたhardです。既知最適値があることだけで、難易度をtoyやclosedに置き換えないようにします。

## 既に測定した12問題

規模は「ジョブ数 × 機械数」です。最適値は同梱BKSの上界と下界が一致する値で、既存の比較実験のmanifestに保存された参照値とも一致しています。

| 問題 | 規模 | 難易度 | 既知最適makespan | 初回2問題にも含む |
| --- | --- | --- | ---: | --- |
| ft06 | 6 × 6 | toy | 55 | はい |
| la01 | 10 × 5 | toy | 666 | はい |
| ft10 | 10 × 10 | toy | 930 | いいえ |
| ft20 | 20 × 5 | toy | 1165 | いいえ |
| la16 | 10 × 10 | toy | 945 | いいえ |
| la21 | 15 × 10 | toy | 1046 | いいえ |
| la26 | 20 × 10 | toy | 1218 | いいえ |
| la36 | 15 × 15 | toy | 1268 | いいえ |
| abz5 | 10 × 10 | toy | 1234 | いいえ |
| abz7 | 20 × 15 | easy | 656 | いいえ |
| orb01 | 10 × 10 | toy | 1059 | いいえ |
| yn1 | 20 × 20 | hard | 884 | いいえ |

medium・難易度closed・openの問題は、この12問題の実験には含まれていません。easyとhardはそれぞれ1問題なので、その問題で20seedを測定していても「easyの20問題」「hardの20問題」を調べたことにはなりません。カテゴリ全体での手法の優劣を、この結果だけから一般化しないようにします。

既存の [固定評価の実験](../results/comparison_evaluations/manifest.json) と [固定時間の実験](../results/comparison_time/manifest.json) は、そのまま保存しています。ビューアで難易度を選ぶと、既存結果を対応する問題だけに絞って確認できます。分類別の全体Gapは、その分類に含まれる問題の平均Gapを等重みで集約します。toyは10問題の平均、easyとhardはそれぞれ1問題の結果です。分類の追加や表示の絞り込みによって、新しい測定結果が増えるわけではありません。

既存実験は難易度カタログを実行時に保存していないため、分類は可視化時の注釈（`annotation_at_visualization`）として記録します。保存済みの入力SHA-256と問題の規模がカタログに一致した場合だけ分類を付け、元の実験ファイルは変更しません。照合できない記録は`unknown`に残します。これは確認できなかった記録の表示用ラベルで、JSPLibの6分類に加わる難易度ではありません。

## カタログと分類別の再測定用設定

[configs/benchmarks/catalog.json](../configs/benchmarks/catalog.json) は、ローカルREADMEにある全376問題の分類と出典を記録したカタログです。`source` にREADMEのパスとhash、`instances[問題名]` に難易度、規模、入力パス、出典行などを持ちます。これは問題一覧であり、376問題を実験済みという意味ではありません。

このスナップショットの分類数はtoy 215、easy 15、medium 26、hard 29、closed 0、open 91です。一方、**現状のファイル配置とソルバーで直接入力できるのは241問題**です。残る135問題は、未展開ZIP内の114問題、現在の標準JSSPモデルに合わないbel系列20問題、処理時間0を含むorb07です。orb07は現実装の「正の処理時間」という制約に合わないため対象外としており、公開データが不正であると判断したものではありません。ベンチマーク原本は変更していません。

現在のソルバーへ直接入力できるかは `supported_standard_jssp`、対象外の理由は `support_reason` で確認します。分類が分かっていることと、そのまま実行できることを分けて扱います。今回の12問題はすべて直接入力できる対象です。

次の6設定は、現在の12問題を難易度で分割して**今後再測定するための設定**です。対象の問題数が変わるだけで、対応する元の比較設定の3手法・seed・予算を引き継ぎます。これらの設定の作成自体は新しい実験の実施を意味しません。

この設定による今後の実験では、カタログとその出典ファイル情報をmanifestの`difficulty_catalog`・`difficulty_catalog_file`へ保存します。分類が実行時に保存された実験と、既存結果に可視化時の注釈を加えた実験を区別できます。

| 対象 | 問題数 | 30,000評価 | 0.5秒 |
| --- | ---: | --- | --- |
| toy | 10 | [固定評価の設定](../configs/comparison/by_difficulty/experiment_evaluations_toy.json) | [固定時間の設定](../configs/comparison/by_difficulty/experiment_time_toy.json) |
| easy | 1（abz7） | [固定評価の設定](../configs/comparison/by_difficulty/experiment_evaluations_easy.json) | [固定時間の設定](../configs/comparison/by_difficulty/experiment_time_easy.json) |
| hard | 1（yn1） | [固定評価の設定](../configs/comparison/by_difficulty/experiment_evaluations_hard.json) | [固定時間の設定](../configs/comparison/by_difficulty/experiment_time_hard.json) |

再測定する場合はプロジェクトルートで実行します。以下は6設定を順番に実行する例です。出力先が既にある場合は、新しい名前に変えて既存の測定を残してください。

```powershell
python scripts/build.py --mode release
foreach ($budget in @('evaluations', 'time')) {
    foreach ($difficulty in @('toy', 'easy', 'hard')) {
        python scripts/run_experiments.py --experiment "configs/comparison/by_difficulty/experiment_${budget}_${difficulty}.json" --output-dir "results/by_difficulty_${budget}_${difficulty}"
        if ($LASTEXITCODE -ne 0) { throw "実験に失敗しました: $budget / $difficulty" }
    }
}
```

分類だけを確認したい場合、再測定は不要です。既存の結果を表示します。

```powershell
python visualizer/visualizer.py --input results/comparison_evaluations results/comparison_time --open
```

## 今後mediumなどを追加する場合

全体をより広く評価するには、分類ごとに複数問題を選び、問題群や規模も確認したうえで別の実験計画を作ります。結果を見て都合のよい問題だけを追加・除外せず、選定理由と固定した対象一覧を記録します。公開された分類と、このソルバーが対応できる入力形式の両方を確認してください。

例えば `abz9` はローカル表ではmedium、20 × 15、既知最適値678です。標準JSSPの [入力ファイル](../benchmarks-main/jobshop/instances/text/AdamsBalasZawack1988/abz9.txt) もありますが、**現在の12問題の測定には含まれておらず、自作手法の結果はまだありません**。候補の例であって、今回の実験結果として扱いません。

カタログから、現在のソルバーが直接扱えるmedium候補を確認する例です。この操作は一覧を読むだけで、実験を開始しません。

```powershell
$catalog = Get-Content -LiteralPath configs/benchmarks/catalog.json -Encoding UTF8 -Raw | ConvertFrom-Json
$catalog.instances.PSObject.Properties |
    Where-Object { $_.Value.difficulty -eq 'medium' -and $_.Value.supported_standard_jssp } |
    ForEach-Object {
        [PSCustomObject]@{
            Instance = $_.Name
            Jobs = $_.Value.jobs
            Machines = $_.Value.machines
            Path = $_.Value.path
        }
    }
```

追加実験でも固定評価と固定時間を分け、同じ問題・seed・予算で3手法を比較します。設定と評価指標の詳細は [比較実験の条件](comparison_protocol.md)、現在の入力制約は [初期実装の仕様](implementation.md#1-入力と解の表現) に記載しています。
