# 保存集団の最悪値が固定される問題と、その修正後の結果

2026年11月24日。**帯から選んだ1個だけを除くと、H選抜とランダム選抜の両方で保存集団の最悪値と最終Gapが改善した。修正後のH選抜は全15組で機械順序の多様性を高く保ったが、平均最終Gapはランダム選抜より1.2089ポイント大きかった。**

[図表付きの実験結果を開く](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/index.html) · [詳細レポートをMarkdownで読む](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/index.md) · [同一問題・seedの対応差](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/pairs.csv)

## 何を変えたか

旧方式（v1）は最良の1個を保護した後、makespan順の候補から帯を作り、1個選ぶと帯全体を取り除いていた。候補12個・保存枠8個・帯幅上限4で目的値が全て異なる場合、最良枠の後の帯幅は4、2、1、1、1、1、1となり、末尾の候補が必ず残る。品質ゲートは旧最悪値以下を通し、旧保存集団も候補に含むので、集団内の最悪値が固定される。旧本実験の2方式・114,720巡を再集計し、全巡で初期の最悪値と一致した。[旧1,080試行の再集計](prior_audit.json) · [旧本実験の記録](../results.md)

修正版（v2）は**初期化後に限り、選んだ1個だけ**を取り除く。未選択の個体はmakespan順位を保って次の帯の候補になる。4方式とも初期候補40個を同じH選抜で8個に絞り、同じ4本のSAを稼働する。「ランダム」は更新時の帯内の選び方を指す。初期化4,040評価、1区間100近傍、寿命2,000近傍、冷却10→0.01、交叉率1.0、突然変異率0.2は共通。[計測前に固定した比較条件](../../../../configs/2026-11-24_archive_update_v2/protocol.md) · [保存集団の実装](../../../../src/elite_pool.cpp)

## 3問題・5 seedの対応比較

以前の予備実験と同じla37（toy、公開最適値1,397）、dmu03（easy、2,731）、dmu13（hard、3,681）、seed 100～104を使用した。各試行は初期化を含め100,000評価。Gapは最適値に対する最良makespanの超過率で、小さいほど良い。各問題の5 seedの平均を取り、3問を等重みで平均した。平均Hは、初期化完了から終了まで、保存集団の機械順序エントロピーを有効だった評価回数で重み付けした値である。今回の対象問題とseedは開発に使用済みである。[問題データと参照値の照合](inputs.json)

| 更新規則・帯内選抜 | 最終Gap | 保存集団の平均H | 保存集団の最終最悪Gap | 最悪値が改善した試行 | 平均探索秒 |
|---|---:|---:|---:|---:|---:|
| v1・H | 12.9354% | 0.26637 | 27.1791% | 0/15 | 2.400 |
| v1・ランダム | 12.5046% | 0.24882 | 27.1791% | 0/15 | 2.308 |
| v2・H | 11.9166% | 0.27767 | 16.4603% | 15/15 | 2.243 |
| v2・ランダム | 10.7077% | 0.14747 | 11.7738% | 15/15 | 2.233 |

初期保存集団の最悪Gapは全方式で平均27.1791%。最終列の探索秒はソルバー内部の計時である。旧方式にも同じ診断ログを追加して再測定した。60試行は1ワーカーで順序をシャッフルして実行し、実経過161.28秒、探索時間の合計137.76秒、成功60件、失敗・中断0件。旧方式の30試行は再現照合にも使い、過去の30件を標本に加算していない。固定時間でのv2の順位は今回の測定対象外である。[実験manifest](../../../../results/research_records/2026-11-24/archive_update_v2_diagnostic/manifest.json) · [実行時間と件数](../../../../results/research_records/2026-11-24/archive_update_v2_diagnostic/summary.json) · [環境](../../../../results/research_records/2026-11-24/archive_update_v2_diagnostic/environment.json)

| 左の方式から右の方式を引いた対応Gap差 | 全体平均（ポイント） | 中央値 | 標本標準偏差 | 左の勝・分・敗 |
|---|---:|---:|---:|---:|
| v2・H − v1・H | −1.0188 | −1.5032 | 1.7133 | 13・0・2 |
| v2・ランダム − v1・ランダム | −1.7969 | −1.7576 | 1.6012 | 13・0・2 |
| v2・H − v2・ランダム | ＋1.2089 | ＋1.2083 | 1.3884 | 4・1・10 |

最終Gapは同じ選抜基準ならv2が両方式で改善した。v2内では、H選抜の平均Hは15組すべてでランダム選抜より高く、最終Gapの問題平均はla37で6.829%対6.156%、dmu03で13.219%対11.878%、dmu13で15.702%対14.089%だった。問題ごとの個々のseed、中央値、標準偏差は詳細表に収録した。[問題別分布](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/problem_stats.csv) · [全60試行](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/trials.csv)

## なぜ多様性と解品質が異なる方向に動いたか

- **最悪値を改善できる候補があっても、H選抜では見送る巡が多かった。** 旧最悪値Wより厳密に良い異なる染色体が8個そろった巡のうち、Wが下がったのはv2・Hで226/2,938巡（7.7%）、v2・ランダムで476/897巡（53.1%）。選抜によって将来提案される解も変わるので、この割合は各方式が実際に遭遇した候補群での記述値である。[全更新巡の候補と帯幅](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/archive_rounds.csv)
- **低いHは、この評価予算でのスコア悪化を意味しなかった。** 修正後はどちらも、候補が容量を超えて帯を作ったときの全枠で2個以上から選べた。一方、候補が容量以下で全件を保存したのは全3,585巡のうちH選抜で608巡、ランダム選抜で2,612巡。保存集団の最終平均Gapも順に14.8651%と11.2886%で、今回のランダム選抜は親として使える集団全体をより高品質に保った。多様な親が長期探索に寄与するか、系統が局所解を脱出したかは、この測定から判定できない。[保存集団と稼働SAの推移](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/archive.png) · [親・子・SA後の記録](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/children.csv)

寿命2,000近傍を完了した子はv2各方式で660個。良い方の親・子の生成直後・子のSA後bestの平均Gapは、H選抜で15.247%→29.011%→16.035%、ランダム選抜で12.694%→24.786%→14.327%だった。SAは両方式とも子の品質を回復させた。H選抜の子が良い親を上回った例は222/660、ランダム選抜は127/660で、後者は超えるべき親の品質が高かった。[親子の比較図](../../../../visualizer/output/archive_update_v2/records/2026-11-24/154720055763_94x47dj__archive_update_v2/children.png)

**次の比較は、v2・Hとv2・ランダムを未使用seedで測る。** 更新規則・評価予算・問題・seed集合・主評価量（同じ問題・seedの最終Gap差）を計測前に固定し、Hの差と最終Gapの差を併記する。同じ問題に対するseedの変更で確認できるのは、その問題集合での再現性である。再加熱と再出発の比較は別の未実施案として[今回の依頼書](followup_request.md)に残した。

## 実装・動作検証と再実行

人工例では、12候補でv1の全8分岐が最下位を残し、v2の全16,384分岐が最下位を除いた。9候補ではv2の128分岐中64分岐で最下位が残り、12候補でも末尾が同値なら最悪値を保つ例があった。小問題ft06で旧4試行・新8試行を650評価ずつ走らせ、各系統の状態、予算、最終工程表、帯内の選択を監査した。短試行の監査は8.62秒。3問題の本診断では、15組すべてで4方式の初期状態が一致し、旧方式を再測定した30件すべてで旧バイナリと最終染色体・工程表・改善履歴・SA区間・保存集団の決定的な記録が一致した。同じ実行ファイルで既存のPythonテスト115件も成功した（50.802秒）。60件とも独立復号とスケジュールの実行可能性検査に合格した。[人工例・ft06の検証](validation.json) · [旧バイナリとの全30件の照合](pilot_trace_audit.json)

次はリポジトリ直下のPowerShellで使ったコマンド。初回に用いた保存先を記載した。再実行時はビルド先と出力JSON名に新しい名前を指定する。実験ランナーは `--output-dir` を省略しても日付付きの新規フォルダを作る。可視化コマンドは実行ごとに新しい日付版を追加する。

```powershell
$cfg = 'configs/2026-11-24_archive_update_v2'
$build = 'build/2026-11-24_archive_update_v2'
$old = 'build/2026-11-24_entropy_elite_sa/experiment/jssp.exe'
$raw = 'results/research_records/2026-11-24/archive_update_v2_diagnostic'
$doc = 'docs/research_records/2026-11-24/archive_update_v2'
python scripts/build.py --mode release --output-dir $build
python scripts/audit_archive_update_v2.py --old-executable $old --new-executable "$build/jssp.exe" --output "$doc/validation.json"
python scripts/run_experiments.py --experiment "$cfg/diagnostic.json" --executable "$build/jssp.exe" --workers 1 --output-dir $raw
python scripts/verify_archive_v2_provenance.py --output "$doc/prior_audit.json"
python scripts/verify_archive_v2_provenance.py --diagnostic $raw --output "$doc/pilot_trace_audit.json"
python visualizer/visualizer.py archive-update-v2 --input $raw
```
