"""追加8問の旧5・追加15・統合20 seedを、世代交代型GA＋SAの原本から照合・集計する。"""
from __future__ import annotations

import csv
from itertools import product
from pathlib import Path
import sys

import numpy as np

from analyze_elite_selection import analyze_trial
from analyze_friday_generational import aggregate, collect
from cli_ja import JapaneseArgumentParser
from common import ROOT, file_hash, read_instance, read_json, resolve_path, success_errors, write_json


OLD = ROOT / "results/research_records/2026-11-24/friday_new_instances"
NEW = ROOT / "results/research_records/2026-11-25/all_pairs_extension"
REPORT = ROOT / "docs/research_records/2026-11-25/all_pairs_extension"
FIGURE = ROOT / "visualizer/output/all_pairs_extension/2026-11-25"
PLAN = ROOT / "configs/2026-11-25_all_pairs_extension"
METHODS = ("entropy4", "random4")
OLD_SEEDS = list(range(2026112700, 2026112705))
NEW_SEEDS = list(range(2026113000, 2026113015))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_extension(source, old_plan, names, levels):
    plan = read_json(source / "manifest.json")
    summary = read_json(source / "summary.json")
    expected_plan = {**old_plan["experiment"], "seeds": NEW_SEEDS, "trial_order_seed": 2026113000}
    require(plan["experiment"] == expected_plan == read_json(PLAN / "experiment.json"),
            "追加15 seedの実験仕様が事前計画と一致しません")
    expected = set(product(names, METHODS, NEW_SEEDS))
    require((plan["run_count"], len(plan["trial_plan"]), summary["total_runs"],
             summary["successful_runs"], summary["failed_runs"]) == (240, 240, 240, 240, 0),
            "全240試行の正常終了を確認できません")
    for key in ("executable", "instances", "configs", "references_file", "difficulty_catalog_file",
                "references", "difficulty_catalog", "workers"):
        require(plan[key] == old_plan[key], f"旧5 seedと入力が一致しません {key}")
    files = [plan["executable"], plan["experiment_file"], plan["references_file"],
             plan["difficulty_catalog_file"], *plan["instances"], *plan["configs"]]
    for info in files:
        require(file_hash(Path(info["path"])) == info["sha256"], f"記録した原本と現在のファイルが異なります {info['path']}")
    inputs = {item["path"]: read_instance(Path(item["path"])) for item in plan["instances"]}
    configs = {item["path"]: read_json(Path(item["path"])) for item in plan["configs"]}
    fingerprints = {item["path"]: item["sha256"] for item in files}
    records = {}
    for trial in plan["trial_plan"]:
        run_id = trial["run_id"]
        raw_file = source / "raw" / (run_id + ".json")
        record = read_json(source / (run_id + ".json"))
        meta = record["run_metadata"]
        require(file_hash(raw_file) == meta["raw_sha256"] and
                all(record.get(k) == v for k, v in read_json(raw_file).items()), f"原出力と異なります {run_id}")
        instance, config = trial["instance"], trial["config"]
        name, method, seed = Path(instance).stem, trial["variant"], trial["seed"]
        key = name, method, seed
        require(key in expected and key not in records, f"予定外・重複した試行です {run_id}")
        cfg = configs[config]
        errors = success_errors(record, inputs[instance], expected_seed=seed, expected_method=cfg["method"])
        require(not errors and record["validation"]["independent_schedule_check"]
                and record["result"]["termination_reason"] == "evaluation_limit"
                and record["execution"]["returncode"] == 0 and record["run_id"] == run_id
                and method == meta["variant"] == Path(config).stem
                and all(record["config"].get(k) == v for k, v in cfg.items())
                and fingerprints[instance] == meta["instance_sha256"]
                and fingerprints[config] == meta["config_sha256"]
                and plan["executable"]["sha256"] == meta["binary_sha256"]
                and plan["experiment_file"]["sha256"] == meta["experiment_sha256"],
                f"工程表・条件の照合に失敗しました {run_id} {errors}")
        budget = record["budget"]
        require([budget[k] for k in ("evaluations", "ga_evaluations", "sa_evaluations", "sa_calls")]
                == [100001, 64401, 35600, 178], f"予算の不一致があります {run_id}")
        ref = plan["references"][name]
        require(ref["kind"] == "optimal" and ref["lower_bound"] == ref["value"] == ref["upper_bound"]
                and levels[name] == plan["difficulty_catalog"]["instances"][name]["difficulty"],
                f"公開最適値・難易度が不正です {name}")
        records[key] = {"instance": name, "seed": seed, "method": method, "run_id": run_id,
                        **analyze_trial(record, method, ref["value"], independent_check=seed == NEW_SEEDS[0])}
    require(set(records) == expected, "対応する240個の実行を回収できません")
    return records, summary["timing"]


def summarize_cohort(names, levels, records, seeds):
    def group(selected):
        result = aggregate(selected, records, METHODS, seeds)
        ds = np.array([records[n, "entropy4", s]["gap_pct"] - records[n, "random4", s]["gap_pct"]
                       for n, s in product(selected, seeds)])
        result["gap_diff_distribution"] = dict(zip(("min", "p25", "median", "p75", "max"),
                                                    map(float, np.quantile(ds, [0, .25, .5, .75, 1]))))
        result["gap_diff_distribution"]["sample_sd"] = float(ds.std(ddof=1))
        return result
    return {"seeds": seeds, "overall": group(names),
            "by_problem": {n: {"difficulty": levels[n], **group([n])} for n in names},
            "by_difficulty": {level: group([n for n in names if levels[n] == level])
                              for level in dict.fromkeys(levels[n] for n in names)}}


def pair_rows(names, levels, references, records):
    rows = []
    for n, s in product(names, OLD_SEEDS + NEW_SEEDS):
        h, r = (records[n, m, s] for m in METHODS)
        rows.append({"cohort": "old5" if s in OLD_SEEDS else "new15", "instance": n,
                     "difficulty": levels[n], "optimum": references[n]["value"], "seed": s,
                     "makespan_h": h["makespan"], "makespan_random": r["makespan"],
                     "gap_h": h["gap_pct"], "gap_random": r["gap_pct"], "gap_diff": h["gap_pct"] - r["gap_pct"],
                     "mean_h_h": h["mean_h"], "mean_h_random": r["mean_h"],
                     "mean_h_diff": h["mean_h"] - r["mean_h"], "seconds_h": h["elapsed_seconds"],
                     "seconds_random": r["elapsed_seconds"], "run_h": h["run_id"], "run_random": r["run_id"]})
    return rows


def draw(target, names, levels, rows, pooled):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = ["BIZ UDGothic", "Yu Gothic", "Meiryo", "DejaVu Sans"]
    fig, ax = plt.subplots(figsize=(9, 5.1), layout="constrained")
    ax.axvline(0, color="#777", linewidth=1)
    for y, n in enumerate(names):
        g = pooled["by_problem"][n]["pairs"]["random4"]["gap_pct"]
        for phase, color, sign, marker in (("old5", "#A45D16", -1, "s"), ("new15", "#226B9B", 1, "o")):
            v = [r["gap_diff"] for r in rows if r["instance"] == n and r["cohort"] == phase]
            # 順序を保った決定的な縦ずらし。点の重なりは実測差のない場合にも生じる。
            offsets = np.linspace(.07, .36, len(v))
            ax.scatter(v, y + sign * offsets, s=20, c=color, alpha=.67, marker=marker,
                       label=({"old5": "11/24 の5 seed", "new15": "追加15 seed"}[phase] if y == 0 else None))
        ax.plot(g["ci95"], [y, y], linewidth=2, color="#202020")
        ax.scatter(g["difference"], y, marker="D", color="#202020", s=28,
                   label=("20 seedの平均と95%区間" if y == 0 else None))
    ax.set_yticks(range(len(names)), [f"{n}  ({levels[n]})" for n in names])
    ax.invert_yaxis()
    ax.grid(axis="x", alpha=.18)
    ax.set_xlabel("既知最適値からのGap差（H選抜 − 同順位帯ランダム、ポイント）")
    ax.legend(loc="upper center", bbox_to_anchor=(.5, -.13), ncols=3, frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    with target.open("xb") as output:
        fig.savefig(output, format="png", dpi=165)
    plt.close(fig)


def fmt_ci(s, places=3):
    return " ～ ".join(f"{v:+.{places}f}" for v in s)


def markdown(result, figure_path, data_dir):
    import os

    def link(p):
        return Path(os.path.relpath(p, result["report_directory"])).as_posix()

    def counts(vals):
        return "/".join(map(str, vals))

    c = result["cohorts"]
    rows = ["# 追加8問で全対H選抜を15 seed追試した結果", "",
            "2026年11月25日。11月24日と同じ8問・2方式の設定と実行ファイルを固定し、新しい15 seedで240試行を実行した。旧5 seedを合わせると、同じ8問で各20 seed、160対応組（320試行）になる。", "",
            "## 最終解と多様性", "", "| 対象 | H選抜Gap | 同帯ランダムGap | 対応差・ポイント [95%区間] | Hの問題勝/分/敗 | Hのseed組勝/分/敗 |",
            "|---|---:|---:|---:|---:|---:|"]
    for key, label in (("old5","旧5 seed"),("new15","追加15 seed"),("pooled20","統合20 seed")):
        g = c[key]["overall"]
        delta = g["pairs"]["random4"]["gap_pct"]
        methods = g["methods"]
        rows.append(f"| {label} | {methods['entropy4']['gap_pct']:.3f}% | {methods['random4']['gap_pct']:.3f}% | "
                    f"{delta['difference']:+.3f} [{fmt_ci(delta['ci95'])}] | {counts(delta['problem_lower_equal_higher'])} | {counts(delta['lower_equal_higher'])} |")
    rows.extend(["", "差はH選抜から同順位帯ランダムを引いた値。負のGap差はH選抜の改善。1試行のGap = 100 ×（最良makespan − 公開最適値）/ 公開最適値。各問題でseedを平均した後、8問を等重み平均した。勝分敗は最良makespanで数えた。", "",
                 "| 対象 | 探索中の集団H（H選抜 / 無作為） | Hの対応差 [95%区間] | H上昇の問題数 | H上昇のseed組数 | 平均探索秒（H選抜 / 無作為） |","|---|---:|---:|---:|---:|---:|"])
    for key,label in (("old5","旧5"),("new15","追加15"),("pooled20","統合20")):
        g = c[key]["overall"]
        h,r = (g["methods"][m] for m in METHODS)
        d = g["pairs"]["random4"]["mean_h"]
        rows.append(f"| {label} | {h['mean_h']:.5f} / {r['mean_h']:.5f} | {d['difference']:+.5f} [{fmt_ci(d['ci95'],5)}] | "
                    f"{d['problem_lower_equal_higher'][2]}/8 | {d['lower_equal_higher'][2]}/{8*len(c[key]['seeds'])} | "
                    f"{h['elapsed_seconds']:.3f} / {r['elapsed_seconds']:.3f} |")
    rows.extend(["", "集団Hは40個体における各機械・各仕事対の処理順の二値エントロピーを平均した値。10,001～100,001評価の区間で各完了世代のHを評価回数で重み付けした。", "",
                 "## 問題別の再現性", "", f"![8問の対応差の分布]({link(figure_path)})", "",
                 "点は1問題・1 seedの対応差。線とひし形は、20 seedでの問題別平均差と区間。下表の標準偏差（SD）は同じ問題の20個の個別対応差の標本標準偏差で、平均の標準誤差とは異なる。", "",
                 "| 難易度・問題 | 旧5の差 | 追加15の差 [95%区間] | 統合20の差 [95%区間] | 統合のSD | 統合の勝/分/敗 |", "|---|---:|---:|---:|---:|---:|"])
    for name in result["instances"]:
        o,n,p = (c[key]["by_problem"][name] for key in ("old5","new15","pooled20"))
        od,nd,pd = (g["pairs"]["random4"]["gap_pct"] for g in (o,n,p))
        rows.append(f"| {p['difficulty']}・{name} | {od['difference']:+.3f} | {nd['difference']:+.3f} [{fmt_ci(nd['ci95'])}] | "
                    f"{pd['difference']:+.3f} [{fmt_ci(pd['ci95'])}] | {p['gap_diff_distribution']['sample_sd']:.3f} | {counts(pd['lower_equal_higher'])} |")
    p = c["pooled20"]["by_problem"]
    ranked = sorted(((p[n]["pairs"]["random4"]["gap_pct"]["difference"],n) for n in p))
    new_diff = c["new15"]["overall"]["pairs"]["random4"]["gap_pct"]
    direction = ("小さく" if new_diff["difference"]<0 else "大きく" if new_diff["difference"]>0 else "等しく")
    rows.extend(["", f"追加15 seedだけでH選抜の平均Gapは対照より{abs(new_diff['difference']):.3f}ポイント{direction}、"
                 + ("95%区間の上端も0未満だった。" if new_diff["ci95"][1]<0 else "95%区間は0を含んだ。" if new_diff["ci95"][0]<=0 else "95%区間の下端も0を上回った。"),
                 f"統合20 seedで最も差が小さい問題は{ranked[0][1]}（{ranked[0][0]:+.3f}）、最も差が大きい問題は{ranked[-1][1]}（{ranked[-1][0]:+.3f}）だった。この8問内で乱数による変動を調べた結果であり、別の問題での改善率や局所最適解を抜けた頻度は推定していない。", "",
                 "| 問題（統合20 seed） | H選抜の平均Gap | 無作為の平均Gap | 探索中の集団H（H選抜 / 無作為） |", "|---|---:|---:|---:|"])
    for name in result["instances"]:
        h,r = (p[name]["methods"][m] for m in METHODS)
        rows.append(f"| {name} | {h['gap_pct']:.3f}% | {r['gap_pct']:.3f}% | {h['mean_h']:.5f} / {r['mean_h']:.5f} |")
    rows.extend(["", "## 計算条件・再現方法", "",
                 "既知最適値（上下界一致）、入力8問、ソルバー・設定のSHA-256を11月24日のmanifestと照合。集団40、エリート4、最良1と2～5・6～9・10～13位の各帯から1個体を選択。両方式とも1試行100,001評価（GA 64,401、SA 35,600）、10世代ごとに最良1個体へ200近傍、計178回。新旧全320試行で原JSON照合、実行条件・全工程の実行可能性・最良値とHの履歴を確認した。", "",
                 "新旧のデータ集合は区別して集計した。乱数は旧2026112700～04、新2026113000～14。各集合で問題別に対応するseed差を復元抽出し、8問の等重み平均を20,000回再計算した。2.5、97.5パーセンタイル（NumPy default_rng、初期値112427、線形補間）を区間とした。問題ごとの再標本化は独立、問題の入れ替えはなし。問題別区間は多重性未調整。旧5の後に新規15を計画したため、独立な追試成績は「追加15」、精度を上げた固定8問の推定は「統合20」として示す。", ""])
    for key,label in (("old5","旧5"),("new15","追加15")):
        t=result["batch_timing"][key]
        rows.append(f"- {label} seedのバッチは{t['workers']}並列、壁時計{t['batch_wall_seconds']:.2f}秒、"
                    f"ソルバー探索の延べ時間{t['solver_search_successful']['sum_seconds']:.2f}秒。")
    rows.extend(["", "固定評価回数での計測で、並列実行やほかの処理の負荷を含む。時間内に達成できる品質を比較する実験とは別に解釈する。", "",
                 f"[事前仕様]({link(PLAN/'protocol.md')}) ／ [生ログと順序]({link(Path(result['source_new'])/'manifest.json')}) ／ [対応差160行（CSV）]({link(data_dir/'pairs.csv')}) ／ [問題・難易度別を含む全数値（JSON）]({link(data_dir/'analysis.json')})", "",
                 "再計測では新規保存先を指定する。分析の出力先にも新しいフォルダを指定できる。", "",
                 "```powershell", "python scripts/run_experiments.py --experiment configs/2026-11-25_all_pairs_extension/experiment.json --executable build/jssp.exe --workers 3",
                 "python scripts/analyze_all_pairs_extension.py --help", "```", ""])
    return "\n".join(rows)


def main(args):
    source, data, report, figures = map(resolve_path, (args.source, args.data_dir or args.source, args.report_dir, args.figure_dir))
    old_plan = read_json(OLD / "manifest.json")
    names, levels, old, timing, solver_hash, methods, seeds, _ = collect(OLD)
    require(list(seeds) == OLD_SEEDS and tuple(methods) == METHODS and len(old) == 80,
            "旧5 seedの照合に失敗しました")
    new, new_timing = read_extension(source, old_plan, names, levels)
    require(not old.keys() & new.keys(), "新規seedと旧seedが重複しています")
    records = {**old, **new}
    result = {"schema_version": 1, "date": "2026-11-25", "instances": names, "source_old": str(OLD),
              "source_new": str(source), "report_directory": str(report), "methods": list(METHODS),
              "verified_runs": {"old5":80, "new15":240}, "batch_timing":{"old5":timing, "new15":new_timing},
              "sha256":{"old_manifest":file_hash(OLD/"manifest.json"), "new_manifest":file_hash(source/"manifest.json"),
                        "protocol":file_hash(PLAN/"protocol.md"), "executable":solver_hash, "analyzer":file_hash(Path(__file__))},
              "bootstrap":{"unit":"問題を固定、各問題内で対応するseedを復元抽出、問題を等重み平均",
                           "replicates":20000, "seed":112427, "percentiles":[2.5,97.5], "method":"linear"}}
    result["cohorts"] = {key: summarize_cohort(names, levels, records, cohort_seeds)
                         for key,cohort_seeds in (("old5", OLD_SEEDS), ("new15", NEW_SEEDS), ("pooled20", OLD_SEEDS+NEW_SEEDS))}
    old_saved = read_json(OLD / "analysis.json")
    require(result["cohorts"]["old5"]["overall"]["pairs"] == old_saved["overall"]["pairs"],
            "旧5 seedを再計算した対応差・区間が11月24日の記録と一致しません")
    rows = pair_rows(names, levels, old_plan["references"], records)
    image = figures / "paired_gap.png"
    for path in (data/"analysis.json", data/"pairs.csv", report/"results.md", image):
        require(not path.exists(), f"既存の結果を保護するため新しい保存先を指定してください {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
    draw(image, names, levels, rows, result["cohorts"]["pooled20"])
    write_json(data / "analysis.json", result)
    with (data / "pairs.csv").open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with (report/"results.md").open("x", encoding="utf-8", newline="\n") as out:
        out.write(markdown(result, image, data))
    print(f"全320試行を照合し、160対応組の結果を保存しました {report/'results.md'}")


if __name__ == "__main__":
    parser = JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--source", default=NEW, help="新15 seedの実行記録")
    parser.add_argument("--data-dir", help="新規CSV/JSON保存先（既定はsource）")
    parser.add_argument("--report-dir", default=REPORT, help="日本語レポートの新規保存先")
    parser.add_argument("--figure-dir", default=FIGURE, help="対応差の図の新規保存先")
    try:
        main(parser.parse_args())
    except (KeyError, OSError, ValueError) as e:
        sys.exit(f"追加8問の集計に失敗しました。{e}")
