# 探索の進行に合わせてエントロピー選抜の確率を下げた結果

2026年11月24日。**100万評価でH選抜を前半に多く配分すると、保存集団の平均Hは第1四分位の0.2414から第4四分位の0.1374まで低下した。線形減少の最終平均Gapは4条件中最小の8.2663%。現行の常時Hには14勝1敗だったが、固定50%には8勝7敗で、時間配分による解品質の優位性はまだ判定できない。**

[図表を開く](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/index.html) · [詳細レポート（Markdown）](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/index.md) · [全対応差](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/pairs.csv)

## 比較と最終成績

前回と同じla37（toy、最適値1,397）、dmu03（easy、2,731）、dmu13（hard、3,681）、各5 seed（100～104）で計測した。全方式で初期候補40個・初期化4,040評価・初期H選抜・保存8個体・稼働SA 4本・寿命2,000近傍を共通にした。実験全体の予算に対する初期化後の進行率をuとし、一巡に一度H選抜か品質選抜を決める。品質選抜は旧最悪値以下の候補を染色体で重複除去し、全体最良を保護してmakespan上位8個を残す。CとDは同じ問題・seed・巡で同じ一様乱数を使用し、閾値だけが異なる。SAの温度は各系統内で従来通り冷却する。[事前に固定した計画](../../../../configs/2026-11-24_entropy_schedule/protocol.md)

| 条件 | 最終平均Gap | la37 | dmu03 | dmu13 | 1試行の平均探索秒 |
|---|---:|---:|---:|---:|---:|
| A 常時H | 9.9430% | 4.8676% | 11.6661% | 13.2953% | 15.31 |
| B 常時品質上位8個 | 8.3568% | 3.5934% | **9.3226%** | 12.1543% | 14.91 |
| C 固定50% | 8.3122% | **3.5361%** | 9.4471% | 11.9533% | 15.02 |
| D 線形減少（H選抜確率1 − u） | **8.2663%** | 3.6793% | 9.4544% | **11.6653%** | 14.81 |

Gapは最適値に対する最終最良makespanの超過率。各問題でseed平均を取り、3問を等重みで平均した。今回の標本では最小Gapとなる方針が3問それぞれで異なった。線形減少と固定50%の対応差は、la37で＋0.1432、dmu03で＋0.0073、dmu13で−0.2880ポイント。全体の平均差は−0.0458ポイント、個々の対応差の標本標準偏差は1.2489ポイントだった。常時品質に対しても平均差は−0.0904ポイントだったが、6勝9敗で対応差の中央値は＋0.1358ポイント。常時Hに対しては全3問の平均で改善した。[問題別分布](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/stats.csv) · [対応差の分布](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/contrasts.csv)

## 選抜の時期を変えて何が動いたか

| 初期化後の評価区間 | DでHを引いた割合 | Dの保存H | Cの保存H | Dの親集団平均Gap | Cの親集団平均Gap |
|---|---:|---:|---:|---:|---:|
| 最初の25% | 88.0% | 0.2414 | 0.1752 | 13.914% | 12.625% |
| 25～50% | 62.3% | 0.1927 | 0.1552 | 10.878% | 10.362% |
| 50～75% | 37.2% | 0.1647 | 0.1446 | 9.871% | 9.534% |
| 最後の25% | 12.2% | 0.1374 | 0.1471 | 9.095% | 9.175% |

各値は巡終了時の保存状態を次の更新まで保持し、評価区間の長さで重み付けしてから15試行で平均した。Dは前半ではCより高いHと大きい親集団Gapを示し、終盤にはHも親集団GapもCを下回った。探索全体の最良Gapは75%地点でD 8.6199%・C 8.4478%で、その後、終了までの平均改善幅はD 0.3535ポイント・C 0.1356ポイントだった。[推移グラフ](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/trajectories.png) · [四分位別の数表](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/phases.csv)

**Hの抽選回数がほぼ同じでも、品質と多様性を引き換えにする機会には差が生じた。** 15試行の合計37,320巡で、Hを引いたのはD 18,630巡・C 18,582巡。そのうち候補が8を超えて選ぶ余地があったのはD 3,779巡・C 981巡。実際に選んだ8個の平均makespanが同じ候補から取れる品質上位8個より大きくなったのは、D 3,601巡・C 860巡だった。各巡で生じた差を直接数えたもので、将来の候補はそれ以前の選抜でも変わる。特に、保存集団の最悪値が下がると新規提案の品質ゲートも厳しくなる。[選抜機会の内訳](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/selection.png)

各方式で生まれた子は7,440個、そのうち寿命まで走った子は7,380個。Dでは491個が良い方の親を厳密に上回り、145個が出生時またはSA中に探索全体の最良値を更新した。Cではそれぞれ342個・135個。一方、良い方の親の平均GapはD 10.529%・C 10.116%、SA後の子の平均最良GapはD 13.544%・C 13.315%。Dで親を上回った子の数が多くても、超える基準や子の絶対品質は異なる。個々の最良値更新を前半の特定のH選抜に帰属させることはできない。[親子の比較図](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/parent_child.png) · [子の全記録](../../../../visualizer/output/entropy_schedule/records/2026-11-24/184715821954_tk529eeh_entropy_schedule/children.csv)

## 単独SAとの比較と結論

同じ3問題・seed・100万評価の参照方式は、単独SAが5.4527%、従来のv2帯内ランダム選抜が8.1522%。Dは単独SAに1勝14敗（平均＋2.8136ポイント）、帯内ランダム選抜に6勝9敗（＋0.1141ポイント）だった。帯内ランダムは品質上位8個のBと選抜法が異なる。これらの参照試行は別バッチ・異なるログ量・並列数で実施したため、ここでは得点を比較した。[単独SA・帯内ランダムの原実験](../long_sa_v2/results.md)

この結果は、Hを参照する時期を操作すると、親集団の機械順序の多様性と品質が時間とともに変化し、常時Hから最終成績を改善できたことを示す。前半の多様性が固定50%や常時品質を一貫して上回る性能につながるかは、独立した確認が必要である。次にこの点を確かめる場合は、主比較のD対C、予算、問題、未使用seedの集合を成績を見る前に固定する。

## 保存・検証と再現

新規60試行はすべて100万評価で完走した。失敗・中断0件。最大6並列でバッチ実経過は163.87秒（約2分44秒）。上表の探索秒は個々のソルバー内の経過時間。149,280回の初期化後の更新を照合し、15組すべてで4方策の初期状態は一致した。全60件について染色体の独立復号と工程表の実行可能性を確認し、A全15件で以前の常時Hの全改善履歴・工程表・受理回数を再現した。ft06で品質上位・H最大選択・方針抽選を検査し、新ビルドで既存のPythonテスト116件も通過した。[小問題の検証](validation.json) · [全原本の監査](source_audit.json) · [入力照合](inputs.json) · [実験manifest](../../../../results/research_records/2026-11-24/entropy_schedule_1m/manifest.json) · [計測結果](../../../../results/research_records/2026-11-24/entropy_schedule_1m/summary.json)

標準のPowerShell用コマンドを示す。保存済みのデータから図表だけを再生成する場合は、リポジトリ直下で `python visualizer/visualizer.py entropy-schedule` を実行すると、visualizer/outputに新しい日付版が追加される。

```powershell
$exe = 'build/2026-11-24_entropy_schedule/jssp.exe'
$plan = 'configs/2026-11-24_entropy_schedule/experiment.json'
$new = 'results/research_records/2026-11-24/entropy_schedule_1m_repeat'
python scripts/run_experiments.py --experiment $plan --executable $exe --workers 6 --output-dir $new
python scripts/audit_entropy_schedule.py --batch $new --output "$new/source_audit.json"
python visualizer/visualizer.py entropy-schedule --input $new
```

再実行のたびに空いている結果フォルダ名を指定する。実装、計測に使ったビルド、全設定は次の通り。[保存集団の更新](../../../../src/elite_pool.cpp) · [ビルド情報](../../../../build/2026-11-24_entropy_schedule/jssp.build.json) · [4条件の設定](../../../../configs/2026-11-24_entropy_schedule/experiment.json)
