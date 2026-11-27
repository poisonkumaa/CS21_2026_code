# 2026年11月25日　全対順序エントロピーの追加実験

最初に [統合報告](results.md) を読む。日本語本文の表と図だけで研究の問い、固定条件、効果量、適用範囲を理解できる。研究フォルダへのアクセスは不要。

| 検討 | 内容と明細 |
|---|---|
| 11月24日までの原本再集計 | [説明](audit/results.md)・[5条件の440対応差](audit/paired_runs.csv)・[問題別の分布](audit/problem_distribution.csv)・[区間とswv06依存](audit/audit.json) |
| 追加8問・各20 seed | [問題別結果](extension/results.md)・[旧5と新15の計160対応差](extension/pairs.csv)・[全数値](extension/analysis.json)・[分布図](figures/paired_gap.png) |
| SAの有無とH選抜 | [測定前の仕様](factorial/protocol.md)・[120組の4条件](factorial/paired_blocks.csv)・[480試行の時間と配分](factorial/runs.csv)・[問題別推定・再標本化](factorial/analysis.json)・[比較図](figures/factorial_gap.png) |
| 親と子 | [定義・限界・計時](offspring/results.md)・[親と子の件数](offspring/birth_counts.csv)・[対応指標](offspring/paired_birth_metrics.csv)・[問題別集計](offspring/by_instance.csv)・[原実行との再現照合80件](offspring/replay_verification.csv) |
| 追加8問で各方式3秒 | [3秒の結果](fixed_time/results.md)・[測定前の仕様](fixed_time/protocol.md)・[40対応差](fixed_time/paired_blocks.csv)・[80試行の実測](fixed_time/runs.csv)・[固定8問の区間と計時](fixed_time/analysis.json) |

Gap = 100 ×（最良メイクスパン − 公開最適値）/ 公開最適値。差の主な向きはH選抜 − 同順位帯ランダム。負がH選抜の改善方向。差の差は「SAありのH差 − GAのみのH差」で、正ならSAありでHによる改善幅が小さい方向。問題を固定し、同じ問題・seedで方式を対応させている。

11月24日の830は再現照合を含む実行数。旧5 seedは追試の統合20 seedにも含まれる。新15 seedのSAありは4条件比較にも再利用し、出生観測はそのうち5 seedを再生した。異なるCSVに同じ試行が現れるため足し合わせて独立標本数としない。

[識別情報・原本照合](provenance/references.md) ／ [ZIP内ファイルの行数とSHA-256](provenance/archive_checks.json)
