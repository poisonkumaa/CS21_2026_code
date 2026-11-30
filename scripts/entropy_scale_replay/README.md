# 40個体の順序の違いを数える観測再生

11月25日の `all_pairs_extension` に保存した8問×15 seed×2方式の入力で、同じ探索を再生する。実行時間以外の原出力がすべて一致することを検証する。集団に対する読取り処理を足すのは隔離コピーだけである。世代0・1・16・50・250・894・1,787の確定集団を観測し、第1,787世代を最終完了世代とする。

研究フォルダから以下を実行する。再生成するときは新しい保存先を指定する。

```powershell
python scripts/entropy_scale_replay/build.py --dest build/entropy_scale_repeat
python scripts/entropy_scale_replay/run.py --build build/entropy_scale_repeat --dest results/entropy_scale_repeat --workers 8
```

`runs.csv` は1試行1行の最終完了世代、`checkpoints.csv` は同じ試行の7時点を収録する。`minority_k` は、ある機械の2ジョブのどちらが先かを40個体で数えて、少数側がちょうど k 個体だった機械・ジョブ対の件数。k は0～20、全21列の合計は `features`（機械数 × ジョブ数 × (ジョブ数 − 1) / 2）。k=20は20対20。

- `entropy` は全機械・全対の二値エントロピー（底2）の平均。原ログの `logged_entropy` との差は各時点で絶対値10⁻¹²以下であることを確認する。
- `variable_fraction` は40個体に両方の順序が存在する対の割合。少数票が1以上の件数を合計し、対の総数で割る。
- `disagreement` は異なる2個体と1つの機械・ジョブ対をともに一様に選んだとき、順序が異なる確率。各対につき不一致となる個体組は k(40−k) 通り。これを全対について合計し、780 × 対の総数で割る。`expected_discordant_features` はこの確率に対の総数を掛けた件数。
- `search_seconds` は観測再生の探索秒で、途中世代の行にも試行全体の秒数を付す。`replay_verification.csv` と `verification.json` に原ログ・照合結果の指紋と時間を残す。

8問全体を比較するときは各問題内で15 seedを平均し、8問題を等重みで平均する。問題ごとに対の総数が違うので、全問題の票をプールすると別の集計になる。再生は既存試行への観測の追加で、独立な性能標本数は120対応組である。
