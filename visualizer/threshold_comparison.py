"""11月18日の4実験から、H閾値変更前後の対応比較図を再生成する。"""

from collections import Counter
from itertools import product
from pathlib import Path
from statistics import mean
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import format_error
from common import file_hash, read_json, success_errors, write_json
if __package__:
    from .plots import STYLE
    from .sa_diagnostics import generate
else:
    from plots import STYLE
    from sa_diagnostics import generate
import matplotlib.pyplot as plt


ARCHIVES = {
    "original": ("閾値の選定に使った12問題", "sa_trigger_evaluations", "sa_threshold_0025_original"),
    "holdout": ("別に選んだ検証用12問題", "sa_threshold_035_holdout", "sa_threshold_0025_holdout"),
}
DIFFICULTIES = ("toy", "easy", "medium", "hard")
OUT = ROOT / "visualizer/output/sa_diagnostics/threshold_0025"
METHOD = "ga_entropy_sa"


def load_trials(directory, threshold):
    path = ROOT / "results" / directory
    manifest = read_json(path / "manifest.json")
    summary = read_json(path / "summary.json")
    planned = manifest["run_count"]
    if (summary["successful_runs"] != planned or summary["failed_runs"] != 0
            or summary["total_runs"] != planned or len(manifest["trial_plan"]) != planned):
        raise ValueError(f"{directory} に未完了または失敗した試行があります")
    configs = {item["path"]: item["sha256"] for item in manifest["configs"]}
    entropy_hashes = {row["config_sha256"] for row in summary["groups"] if row["method"] == METHOD}
    if len(entropy_hashes) != 1:
        raise ValueError(f"{directory} のエントロピー方式の設定を特定できません")
    binary = manifest["executable"]["sha256"]
    inputs = {item["path"]: item["sha256"] for item in manifest["instances"]}
    catalog = manifest["difficulty_catalog"]["instances"]
    expected_names = {Path(p.replace("\\", "/")).stem for p in inputs}
    instances, trials, config = {}, {}, None
    for trial in manifest["trial_plan"]:
        if configs[trial["config"]] not in entropy_hashes:
            continue
        record = read_json(path / (trial["run_id"] + ".json"))
        metadata = record["run_metadata"]
        name, seed = Path(trial["instance"].replace("\\", "/")).stem, trial["seed"]
        errors = success_errors(record, expected_seed=seed, expected_method=METHOD)
        if errors:
            raise ValueError(f"{directory}/{trial['run_id']} " + "、".join(errors))
        ref = manifest["references"][name]
        fingerprint = inputs[trial["instance"]]
        setting = record["config"]
        if (metadata["binary_sha256"] != binary or metadata["instance_sha256"] != fingerprint
                or metadata["experiment_sha256"] != manifest["experiment_file"]["sha256"]
                or metadata["config_sha256"] != configs[trial["config"]]
                or metadata["instance_name"] != name or record["instance"]["name"] != name
                or metadata["requested_seed"] != seed or metadata["requested_method"] != METHOD
                or metadata["config_path"] != trial["config"] or record["run_id"] != trial["run_id"]
                or record["execution"]["returncode"] != 0 or not record["validation"]["valid"]
                or catalog[name]["sha256"] != fingerprint or ref["kind"] != "optimal"
                or ref["value"] != ref["lower_bound"] or ref["value"] != ref["upper_bound"]
                or record["budget"]["evaluations"] != 30000 or record["result"]["termination_reason"] != "evaluation_limit"
                or setting["method"] != METHOD or setting["entropy_threshold"] != threshold
                or setting["sa_target_count"] != 1 or (config is not None and config != setting)):
            raise ValueError(f"{directory}/{trial['run_id']} の設定、計算予算、参照値または実行記録が不一致です")
        config = setting
        calls = record["budget"]["sa_calls"]
        if (name, seed) in trials or calls != len(record["sa_events"]):
            raise ValueError(f"{directory}/{trial['run_id']} のseedが重複しているか、SA発動回数が不一致です")
        instances[name] = (catalog[name]["difficulty"], ref["value"], fingerprint)
        gap = 100 * (record["result"]["makespan"] - ref["value"]) / ref["value"]
        trials[name, seed] = (gap, calls)
    if (len(expected_names) != 12 or set(trials) != set(product(expected_names, range(20)))
            or Counter(v[0] for v in instances.values()) != {diff: 3 for diff in DIFFICULTIES}):
        raise ValueError(f"{directory} に各難易度3問題 × 20 seedの記録が揃っていません")
    return trials, instances, config, {
        "directory": directory, "binary_sha256": binary, "config_sha256": next(iter(entropy_hashes)),
        "manifest_sha256": file_hash(path / "manifest.json"),
    }


def compare(old_directory, new_directory):
    old, instances, config, source_old = load_trials(old_directory, 0.35)
    new, other_instances, new_config, source_new = load_trials(new_directory, 0.025)
    if (instances != other_instances or source_old["binary_sha256"] != source_new["binary_sha256"]
            or new_config != dict(config, entropy_threshold=0.025)):
        raise ValueError("比較するアーカイブの入力、公開最適値、難易度、バイナリ、または閾値以外の設定が異なります")
    per_instance = {}
    for name, (difficulty, reference, _) in instances.items():
        row = {"difficulty": difficulty, "optimal_makespan": reference, "seeds": 20}
        for field, pos in [("gap_percent", 0), ("sa_calls", 1)]:
            row[field] = {label: mean(records[name, seed][pos] for seed in range(20))
                          for label, records in [("0.35", old), ("0.025", new)]}
        per_instance[name] = row
    groups = {}
    for group in (*DIFFICULTIES, "all"):
        selected = [r for r in per_instance.values() if group == "all" or r["difficulty"] == group]
        groups[group] = {"instances": len(selected), "pairs": 20 * len(selected)}
        for field in ("gap_percent", "sa_calls"):
            values = {h: mean(r[field][h] for r in selected) for h in ("0.35", "0.025")}
            values["difference"] = values["0.025"] - values["0.35"]
            groups[group][field] = values
    return {"sources": [source_old, source_new], "per_instance": per_instance, "groups": groups}


def render(cohorts, output):
    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(3, 2, figsize=(11.8, 8), gridspec_kw={"height_ratios": [1, 1, 0.93]},
                                 layout="constrained")
        fig.suptitle("エントロピーの閾値を 0.35 から 0.025 に下げたときの変化", fontsize=16)
        for i, (field, label) in enumerate([("gap_percent", "最終Gapの差（ポイント）"),
                                            ("sa_calls", "1試行あたりのSA発動回数の差（回）")]):
            extent = max(abs(cohort["groups"][d][field]["difference"]) for cohort in cohorts.values()
                         for d in DIFFICULTIES) or 1
            for col, (key, cohort) in enumerate(cohorts.items()):
                ax = axes[i, col]
                deltas = [cohort["groups"][d][field]["difference"] for d in DIFFICULTIES]
                colors = ["#176C66" if delta < 0 else "#AD4B23" for delta in deltas] if i == 0 else "#536F98"
                bars = ax.barh(DIFFICULTIES, deltas, color=colors, height=0.56)
                ax.set_xlim(-1.43 * extent, 1.43 * extent)
                ax.axvline(0, color="#425267", linewidth=0.9)
                ax.grid(axis="x", alpha=0.17)
                ax.bar_label(bars, labels=[f"{d:+.4f}" if i == 0 else f"{d:+.2f}" for d in deltas], padding=4)
                ax.invert_yaxis()
                ax.set_xlabel(label + "　［0.025 − 0.35］")
                if i == 0:
                    ax.set_title(ARCHIVES[key][0], fontsize=13, fontweight="bold")
        for col, cohort in enumerate(cohorts.values()):
            ax = axes[2, col]
            ax.axis("off")
            rows = []
            for key, row in cohort["groups"].items():
                rows.append([key if key != "all" else "全体", *[f"{row['gap_percent'][h]:.3f}" for h in ("0.35", "0.025")],
                             *[f"{row['sa_calls'][h]:.2f}" for h in ("0.35", "0.025")]])
            table = ax.table(cellText=rows, colLabels=["難易度", "Gap %\n0.35", "Gap %\n0.025",
                                                     "SA 回\n0.35", "SA 回\n0.025"],
                             cellLoc="center", bbox=(0.02, 0.02, 0.96, 0.97))
            table.auto_set_font_size(False)
            table.set_fontsize(9)
            for (row, _), cell in table.get_celld().items():
                cell.set_edgecolor("#E1E7EA")
                if row in (0, 5):
                    cell.set_facecolor("#E8EFF2")
                    cell.set_text_props(weight="bold")
        fig.supxlabel("各難易度3問題 × 20 seed、各試行30,000評価。問題を等重みで平均。Gap差が負なら新閾値で改善。",
                      fontsize=10)
        for suffix in ("png", "svg"):
            fig.savefig(output / f"threshold_comparison.{suffix}", dpi=160)
        plt.close(fig)


def main():
    cohorts = {key: compare(old, new) for key, (_, old, new) in ARCHIVES.items()}
    if set(cohorts["original"]["per_instance"]) & set(cohorts["holdout"]["per_instance"]):
        raise ValueError("選定用の問題と検証用の問題に重複があります")
    for a, b in zip(cohorts["original"]["sources"], cohorts["holdout"]["sources"]):
        if (a["binary_sha256"], a["config_sha256"]) != (b["binary_sha256"], b["config_sha256"]):
            raise ValueError("選定用・検証用で同じ閾値の手法設定またはソルバーが異なります")
    def write_overview(staging):
        render(cohorts, staging)
        write_json(staging / "threshold_comparison.json", {"method": METHOD, "difference": "0.025 - 0.35",
                                                           "cohorts": cohorts})

    report = generate([ROOT / "results" / new for _, _, new in ARCHIVES.values()], OUT,
                      overview_figure={"title": "エントロピー閾値0.35と0.025の比較", "png": "threshold_comparison.png",
                                       "svg": "threshold_comparison.svg", "caption": "負のGap差は閾値0.025での改善を示します。"},
                      write_overview=write_overview)
    print(f"閾値の比較図・集計JSON・診断ビューアを保存しました。{report['record_directory']}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        print(f"閾値の比較に失敗しました。{format_error(error)}", file=sys.stderr)
        sys.exit(1)
