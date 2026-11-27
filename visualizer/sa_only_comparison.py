"""元の12問題と検証用12問題でSA単独とGA系4方式を対応比較する。"""

from __future__ import annotations

from collections import Counter
from html import escape
from itertools import product
from pathlib import Path
from statistics import mean
import sys
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from common import file_hash, read_json, success_errors, write_json
from report_records import dated_report
if __package__:
    from .plots import STYLE
else:
    from plots import STYLE
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle


METHODS = {
    "ga": "GA単独", "sa": "SA単独", "ga_periodic_sa": "定期SA",
    "entropy_035": "H ≤ 0.35", "entropy_0025": "H ≤ 0.025",
}
THRESHOLDS = {"entropy_035": 0.35, "entropy_0025": 0.025}
LABELS = {"original": "元の12問題", "holdout": "検証用12問題"}
DIFFICULTIES = ("toy", "easy", "medium", "hard")
OUT = ROOT / "visualizer/output/sa_only_comparison"
ARCHIVES = {
    "original": {
        "difficulty_balanced_evaluations": ("ga", "ga_periodic_sa"),
        "sa_trigger_evaluations": ("entropy_035",),
        "sa_threshold_0025_original": ("entropy_0025",),
        "sa_only_original": ("sa",),
    },
    "holdout": {
        "sa_only_controls_holdout": ("ga", "ga_periodic_sa"),
        "sa_threshold_035_holdout": ("entropy_035",),
        "sa_threshold_0025_holdout": ("entropy_0025",),
        "sa_only_holdout": ("sa",),
    },
}


def load_archive(directory, variants):
    path = ROOT / "results" / directory
    manifest = read_json(path / "manifest.json")
    summary = read_json(path / "summary.json")
    planned = manifest["run_count"]
    if (summary["total_runs"] != planned or summary["successful_runs"] != planned
            or summary["failed_runs"] or len(manifest["trial_plan"]) != planned):
        raise ValueError(f"{directory} のすべての試行が正常終了したことを確認できません")
    hashes = {item["path"]: item["sha256"] for item in manifest["configs"]}
    inputs = {item["path"]: item["sha256"] for item in manifest["instances"]}
    catalog = manifest["difficulty_catalog"]["instances"]
    metadata = {
        "directory": directory, "manifest_sha256": file_hash(path / "manifest.json"),
        "binary_sha256": manifest["executable"]["sha256"], "configurations": {},
        "reference_sha256": manifest["references_file"]["sha256"],
        "catalog_sha256": manifest["difficulty_catalog_file"]["sha256"],
    }
    variant_hashes = {}
    for variant in variants:
        method = "ga_entropy_sa" if variant in THRESHOLDS else variant
        matches = {row["config_sha256"] for row in summary["groups"] if row["method"] == method}
        if len(matches) != 1 or not matches.issubset(hashes.values()):
            raise ValueError(f"{directory} で {METHODS[variant]} の設定が一意に決まりません")
        variant_hashes[matches.pop()] = (method, variant)
    names = {Path(p.replace("\\", "/")).stem for p in inputs}
    expected = set(product(names, range(20)))
    if len(names) != 12 or sorted(manifest["experiment"]["seeds"]) != list(range(20)):
        raise ValueError(f"{directory} の対象問題またはseedが比較計画と異なります")
    instances = {}
    results = {variant: {} for variant in variants}
    for trial in manifest["trial_plan"]:
        config_hash = hashes[trial["config"]]
        if config_hash not in variant_hashes:
            continue
        method, variant = variant_hashes[config_hash]
        name = Path(trial["instance"].replace("\\", "/")).stem
        seed = trial["seed"]
        record = read_json(path / (trial["run_id"] + ".json"))
        meta, cfg, budget = record["run_metadata"], record["config"], record["budget"]
        errors = success_errors(record, expected_method=method, expected_seed=seed)
        ref, classification = manifest["references"][name], catalog[name]
        expected_meta = {"instance_name": name, "instance_sha256": inputs[trial["instance"]],
                         "binary_sha256": metadata["binary_sha256"], "config_sha256": config_hash,
                         "experiment_sha256": manifest["experiment_file"]["sha256"], "config_path": trial["config"],
                         "requested_method": method, "requested_seed": seed}
        requested = all(meta.get(key) == value for key, value in expected_meta.items())
        validated = (record["run_id"] == trial["run_id"] and record["execution"]["returncode"] == 0
                     and record["validation"].get("independent_schedule_check") is True
                     and record["validation"]["valid"] is True)
        same_input = (record["instance"]["name"] == name and classification["sha256"] == inputs[trial["instance"]]
                      and all(classification[key] == record["instance"][key] for key in ("jobs", "machines"))
                      and ref["kind"] == "optimal" and ref["lower_bound"] == ref["value"] == ref["upper_bound"])
        fixed_budget = (budget["evaluations"] == budget["ga_evaluations"] + budget["sa_evaluations"] == 30000
                        and record["result"]["termination_reason"] == "evaluation_limit")
        if errors or not (requested and validated and same_input and fixed_budget):
            raise ValueError(f"{directory}/{trial['run_id']} の入力・設定・評価予算・解の検証に失敗しました。" + "、".join(errors))
        expected_config = {"method": method, "max_evaluations": 30000, "time_limit_seconds": 0}
        if method != "sa":
            expected_config["population_size"] = 40
        if method != "ga":
            expected_config.update(sa_iterations=200, sa_initial_temperature=10, sa_cooling=0.98)
        if method.startswith("ga_"):
            expected_config["sa_interval"] = 10
        if variant in THRESHOLDS:
            expected_config["stagnation_generations"] = 10
        if any(cfg.get(key) != value for key, value in expected_config.items()):
            raise ValueError(f"{directory}/{trial['run_id']} の探索条件が比較計画と異なります")
        if variant in THRESHOLDS and cfg["entropy_threshold"] != THRESHOLDS[variant]:
            raise ValueError(f"{directory} で {METHODS[variant]} の閾値が異なります")
        if method == "sa" and (budget["ga_evaluations"] != 0 or budget.get("sa_initial_evaluations") != 1
                               or budget["sa_calls"] != 150 or len(record["sa_events"]) != 150):
            raise ValueError(f"{directory} に初期1評価・150サイクルの再加熱方式と異なる結果があります")
        config = {"sha256": config_hash, "config": cfg}
        if config != metadata["configurations"].setdefault(variant, config) or (name, seed) in results[variant]:
            raise ValueError(f"{directory} に設定の混在または問題・seedの重複があります")
        instances[name] = {"difficulty": classification["difficulty"], "optimum": ref["value"],
                           "input_sha256": meta["instance_sha256"]}
        results[variant][name, seed] = record["result"]["makespan"]
    if (any(set(runs) != expected for runs in results.values())
            or Counter(item["difficulty"] for item in instances.values()) != {d: 3 for d in DIFFICULTIES}):
        raise ValueError(f"{directory} で難易度ごとに3問題・各20 seedの対応が揃いません")
    return instances, results, metadata


def win_tie_loss(sa_scores, other_scores):
    return [sum(x < y for x, y in zip(sa_scores, other_scores)),
            sum(x == y for x, y in zip(sa_scores, other_scores)),
            sum(x > y for x, y in zip(sa_scores, other_scores))]


def summarize(cohort):
    instances, results, sources = {}, {}, []
    for directory, variants in ARCHIVES[cohort].items():
        records, scores, source = load_archive(directory, variants)
        if instances and instances != records:
            raise ValueError(f"{directory} と他の手法で問題、難易度、入力SHA-256または公開最適値が異なります")
        instances = records
        results.update(scores)
        sources.append(source)
    if len({(s["reference_sha256"], s["catalog_sha256"]) for s in sources}) != 1:
        raise ValueError("手法間で公開参照値または分類カタログの版が異なります")
    by_instance = {}
    for name, info in sorted(instances.items()):
        scores = {v: [results[v][name, seed] for seed in range(20)] for v in METHODS}
        gaps = {v: 100 * (mean(values) - info["optimum"]) / info["optimum"] for v, values in scores.items()}
        comparisons = {v: win_tie_loss(scores["sa"], scores[v]) for v in METHODS if v != "sa"}
        by_instance[name] = {**info, "mean_gap_pct": gaps, "sa_win_tie_loss": comparisons,
                             "makespans_by_seed_0_to_19": scores}
    groups = {}
    for group in (*DIFFICULTIES, "all"):
        selected = [r for r in by_instance.values() if group == "all" or r["difficulty"] == group]
        groups[group] = {
            "pair_count": 20 * len(selected),
            "mean_gap_pct": {v: mean(r["mean_gap_pct"][v] for r in selected) for v in METHODS},
            "sa_win_tie_loss": {v: [sum(r["sa_win_tie_loss"][v][i] for r in selected) for i in range(3)]
                                for v in METHODS if v != "sa"},
        }
    return {"sources": sources, "groups": groups, "instances": by_instance}


def render_figure(cohorts, output):
    from matplotlib.colors import Normalize

    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(1, 2, figsize=(12.3, 4.4), layout="constrained")
        maximum = max(g for c in cohorts.values() for row in c["groups"].values() for g in row["mean_gap_pct"].values())
        norm = Normalize(vmin=0, vmax=maximum or 1)
        for (cohort, report), axis in zip(cohorts.items(), axes):
            groups = report["groups"]
            matrix = [[row["mean_gap_pct"][v] for v in METHODS] for row in groups.values()]
            axis.imshow(matrix, cmap="Blues", norm=norm, aspect="auto")
            axis.set_xticks(range(len(METHODS)), METHODS.values())
            axis.set_yticks(range(len(groups)), (*DIFFICULTIES, "全体"))
            axis.set_title(LABELS[cohort])
            axis.tick_params(length=0, pad=7)
            for y, row in enumerate(matrix):
                for x, gap in enumerate(row):
                    if gap == min(row):
                        axis.add_patch(Rectangle((x - .47, y - .47), .94, .94, fill=False, ec="#e2a312", lw=2.5))
                    axis.text(x, y, f"{gap:.2f}", color="white" if norm(gap) > .62 else "#142e45",
                              ha="center", va="center", weight="bold" if gap == min(row) else "normal")
        fig.suptitle("5方式の公開最適値からの平均Gap（%）", fontsize=15)
        fig.supxlabel("小さいほど良い。枠は各行の最小値。各難易度3問題・各20 seed・総評価数30,000回。", fontsize=10)
        for ext in ("png", "svg"):
            fig.savefig(output / f"mean_gap.{ext}", dpi=165)
        plt.close(fig)


def table(headers, rows):
    head = "".join(f"<th>{escape(str(value))}</th>" for value in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def render_html(cohorts):
    sections = []
    rivals = [v for v in METHODS if v != "sa"]
    for cohort, report in cohorts.items():
        gap_rows, win_rows, details = [], [], []
        for group, row in report["groups"].items():
            label = "全体" if group == "all" else group
            gap_rows.append([label, *[f"{row['mean_gap_pct'][v]:.3f}" for v in METHODS]])
            win_rows.append([label, row["pair_count"], *[" / ".join(map(str, row["sa_win_tie_loss"][v])) for v in rivals]])
        for name, info in report["instances"].items():
            scores = info["makespans_by_seed_0_to_19"]
            seed_rows = []
            for seed in range(20):
                score = scores["sa"][seed]
                row = [seed, score]
                for v in rivals:
                    other = scores[v][seed]
                    outcome = "勝" if score < other else "負" if score > other else "同点"
                    row.append(f"{other}（{outcome}）")
                seed_rows.append(row)
            seed_table = table(["seed", METHODS["sa"], *[METHODS[v] for v in rivals]], seed_rows)
            instance_table = table(
                ["指標", *METHODS.values()],
                [["20 seedの平均Gap（%）", *[f"{info['mean_gap_pct'][v]:.3f}" for v in METHODS]],
                 ["SA単独の勝／同点／負", *["—" if v == "sa" else " / ".join(map(str, info["sa_win_tie_loss"][v]))
                                     for v in METHODS]]])
            details.append(f"<details><summary>{escape(name)} · {escape(info['difficulty'])} · 公開最適値 {info['optimum']}</summary>"
                           f"{instance_table}"
                           f"<h4>seed別の最終makespan（括弧内はSA単独の勝敗）</h4>{seed_table}</details>")
        sections.append(f"""<section><h2>{LABELS[cohort]}</h2><h3>平均Gap（%）</h3>
          {table(["難易度", *METHODS.values()], gap_rows)}
          <h3>SA単独の勝／同点／負</h3><p>同じ問題・seedの最終makespanを比較。SA単独が小さければ勝ちです。</p>
          {table(["難易度", "対応組", *[METHODS[v] for v in rivals]], win_rows)}
          <h3>問題別の勝敗とseedごとの最終makespan</h3>{''.join(details)}</section>""")
    return f"""<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SA単独とGA系4方式の比較</title><style>
*{{box-sizing:border-box}} body{{background:#f4f6f8;color:#17374d;font:16px/1.6 system-ui,sans-serif;margin:0}}
main{{max-width:1180px;margin:auto;padding:clamp(12px,3vw,38px)}} section,figure{{background:white;padding:clamp(14px,2.5vw,28px);margin:20px 0;border-radius:10px}}
h1,h2,h3,h4{{line-height:1.35}} h3{{margin-top:1.6em}} img{{width:100%;height:auto}} a{{color:#075ca0}}
table{{border-collapse:collapse;min-width:480px;width:100%;font-variant-numeric:tabular-nums}} td,th{{text-align:right;border-bottom:1px solid #d0dde4;padding:7px}}
td:first-child,th:first-child{{text-align:left}} th{{background:#edf3f5}} .scroll{{overflow-x:auto}} details{{border-top:1px solid #d0dde4;padding:8px 0}}summary{{cursor:pointer}}
</style><main><h1>SA単独とGA系4方式の比較</h1>
<p>2つの集合をそれぞれ12問題・20 seed・30,000評価で比較しました。Gapは公開最適値を上回った割合です。問題ごとに20 seedを平均し、各問題を等重みで集計しています。</p>
<figure><img src="mean_gap.png" alt="元の12問題と検証用12問題の難易度別・手法別の平均Gap。数値は下表に記載。">
<figcaption><a href="mean_gap.png" download>PNG</a> · <a href="mean_gap.svg" download>SVG</a> · <a href="comparison.json" download>全スコアと実験条件（JSON）</a></figcaption></figure>
<section><h2>比較した方式</h2><p>SA単独はランダムな初期解を1つ作り、交換・挿入近傍で探索します。初期温度10、冷却率0.98で最大200近傍を評価し、それまでの最良解から温度を10に戻して探索を続けます。初期解に1評価、近傍に29,999評価を使います。</p>
<p>GA単独は40個体で探索し、定期SAはGAに10世代ごとのSAを加えます。H ≤ 0.35とH ≤ 0.025は、停滞と前回発動からの間隔がともに10世代以上のとき、集団のエントロピーHが各閾値以下ならSAを発動するGAです。併用方式ではGAとSAが30,000評価の予算を共有します。</p></section>
{''.join(sections)}</main></html>"""


def generate():
    cohorts = {key: summarize(key) for key in ARCHIVES}
    if set(cohorts["original"]["instances"]) & set(cohorts["holdout"]["instances"]):
        raise ValueError("元の問題と検証用の問題が重複しています")
    snapshots = {key: {variant: config for source in report["sources"]
                       for variant, config in source["configurations"].items()} for key, report in cohorts.items()}
    if snapshots["original"] != snapshots["holdout"]:
        raise ValueError("2つの問題集合で手法設定または設定ファイルのSHA-256が異なります")
    with dated_report(OUT, "sa-only") as (staging, published):
        render_figure(cohorts, staging)
        write_json(staging / "comparison.json", {"methods": METHODS, "cohorts": cohorts})
        (staging / "index.html").write_text(render_html(cohorts), encoding="utf-8")
    print(f"SA単独とGA系4方式の比較を保存しました。{published / 'index.html'}")
    return published


def main(argv: list[str] | None = None) -> int:
    parser = JapaneseArgumentParser(description="SA単独とGA系4方式を同じ問題・seedで比較します。")
    parser.add_argument("--open", action="store_true", help="作成した比較レポートをブラウザで開きます")
    args = parser.parse_args(argv)
    try:
        published = generate()
        if args.open:
            webbrowser.open((published / "index.html").as_uri())
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"SA単独の比較に失敗しました。{format_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
