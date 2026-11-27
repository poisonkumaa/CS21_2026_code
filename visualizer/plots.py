"""Portable static figures for archived JSSP experiments (no network assets)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.collections import PatchCollection
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle
import numpy as np

if __package__:
    from .data import detail_methods, instance_runs, sampled_summary, select_representative, trajectory
else:
    from data import detail_methods, instance_runs, sampled_summary, select_representative, trajectory


METHODS = ("ga", "ga_periodic_sa", "ga_entropy_sa")
NAMES = {"ga": "GA", "ga_periodic_sa": "Periodic SA", "ga_entropy_sa": "Entropy SA",
         "ga_stagnation_sa": "Stagnation SA", "sa": "SA"}
COLORS = {"ga": "#2878b5", "ga_periodic_sa": "#e58a2b", "ga_entropy_sa": "#32965c",
          "ga_stagnation_sa": "#8b5fbf", "sa": "#983b58"}
_AVAILABLE_FONTS = {font.name for font in font_manager.fontManager.ttflist}
_JAPANESE_FONT = next((name for name in ("Yu Gothic", "Meiryo", "Noto Sans CJK JP", "IPAexGothic", "IPAGothic", "MS Gothic")
                       if name in _AVAILABLE_FONTS), None)
STYLE = {
    "font.family": ["DejaVu Sans", *([_JAPANESE_FONT] if _JAPANESE_FONT else [])], "font.size": 10,
    "axes.titlesize": 12, "axes.labelsize": 10,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.axisbelow": True, "legend.frameon": False,
    "figure.facecolor": "white", "savefig.facecolor": "white",
}


def _finite(value: Any) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _ascii(value: Any, fallback: str) -> str:
    text = str(value)
    return text if text.isascii() else fallback


def _name(experiment: dict[str, Any]) -> str:
    label = _ascii(experiment.get("label", experiment["id"]), "Archived experiment")
    analysis = experiment.get("analysis")
    budget = analysis.get("budget", {}).get("label") if isinstance(analysis, dict) else None
    return label + f" | {budget}" if budget else label


def _method(record: dict[str, Any]) -> str:
    return record.get("method", "ga")


def _reference(experiment: dict[str, Any], instance: str) -> float | None:
    reference = experiment.get("references", {}).get(instance)
    value = reference.get("value") if isinstance(reference, dict) else reference
    return value if _finite(value) and value > 0 else None


def _array(values: list[Any]) -> np.ndarray:
    # Null entropy/quantiles must make a line break, never an artificial zero.
    return np.asarray([float(value) if _finite(value) else np.nan for value in values])


def _entropy_value(entry: dict[str, Any], field: str) -> float | None:
    value = entry.get(field)
    if entry.get("generation_complete") is False or not _finite(value) or not 0 <= value <= 1:
        return None
    return float(value)


def _save(figure: Any, experiment: dict[str, Any], outdir: Path, *, kind: str,
          instance: str = "", method: str = "", title: str, caption: str,
          variant: Any = None, **metadata: Any) -> dict[str, Any]:
    root = Path(outdir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    assets = root / "charts"
    if assets.is_symlink():
        raise ValueError("図の出力先ディレクトリにシンボリックリンクは指定できません")
    assets.mkdir(exist_ok=True)
    if not assets.resolve().is_relative_to(root):
        raise ValueError("図の保存先が指定した出力ディレクトリの外になっています")
    identity = json.dumps([experiment["id"], kind, instance, method, variant], ensure_ascii=False)
    identifier = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
    stem = f"{kind}_{identifier}"
    paths = {suffix: assets / f"{stem}.{suffix}" for suffix in ("png", "svg")}
    try:
        for suffix, path in paths.items():
            if path.is_symlink() or (path.exists() and path.stat().st_nlink > 1):
                raise ValueError(f"リンク先の図は上書きできません: {path}")
            figure.savefig(path, format=suffix, dpi=180, bbox_inches="tight")
    finally:
        plt.close(figure)
    return {
        "kind": kind, "experiment": experiment["id"], "instance": instance,
        "method": method, "title": title, "caption": caption,
        "png": paths["png"].relative_to(root).as_posix(),
        "svg": paths["svg"].relative_to(root).as_posix(), **metadata,
    }


def _grouped_bars(axis: Any, rows: list[dict[str, Any]], value_field: str,
                  std_field: str, *, xlabel: str | None = None) -> None:
    width = 0.24
    positions = np.arange(len(rows))
    for offset, method in enumerate(METHODS):
        for index, row in enumerate(rows):
            stats = row["methods"].get(method, {})
            value = stats.get(value_field)
            if not _finite(value):
                continue
            x = positions[index] + (offset - 1) * width
            axis.bar(x, value, width=width, color=COLORS[method], zorder=2)
            deviation = stats.get(std_field)
            if _finite(deviation):
                axis.errorbar(x, value, yerr=deviation, fmt="none", ecolor="#343c45",
                              elinewidth=0.9, capsize=2.2, zorder=3)
    axis.set_xticks(positions, [_ascii(row["instance"], f"Instance {index + 1}")
                               + f"\n(n={row['seed_count']})" for index, row in enumerate(rows)],
                    rotation=35 if len(rows) > 5 else 0,
                    ha="right" if len(rows) > 5 else "center")
    axis.legend(handles=[Patch(facecolor=COLORS[method], label=NAMES[method]) for method in METHODS],
                loc="upper left", fontsize=9)
    axis.grid(axis="y", alpha=0.2)
    if xlabel:
        axis.set_xlabel(xlabel)


def render_overview(experiment: dict[str, Any], outdir: Path) -> list[dict[str, Any]]:
    """Plot equal-instance macro gap and instance means, never pooled makespans."""
    analysis = experiment.get("analysis")
    if not isinstance(analysis, dict):
        return []
    rows = [row for row in analysis.get("instances", []) if row.get("seed_count", 0)]
    referenced = [row for row in rows if row.get("reference")]
    assets = []
    with plt.rc_context(STYLE):
        if referenced:
            figure, (macro, detail) = plt.subplots(
                1, 2, figsize=(17, 6), gridspec_kw={"width_ratios": [1, 3]}, layout="constrained")
            values = [analysis["overall"]["methods"][method].get("macro_mean_gap_percent") for method in METHODS]
            for index, (method, value) in enumerate(zip(METHODS, values)):
                if _finite(value):
                    macro.bar(index, value, color=COLORS[method], width=0.65)
                    macro.annotate(f"{value:.2f}", (index, value), xytext=(0, 5),
                                   textcoords="offset points", ha="center")
            finite_values = [value for value in values if _finite(value)]
            macro.set_ylim(min([0, *finite_values]) * 1.12, max(0.4, max([0, *finite_values]) * 1.2))
            macro.set_xticks(range(3), ["GA", "Periodic\nSA", "Entropy\nSA"])
            macro.set_ylabel("Mean gap to frozen reference (%)")
            macro.set_title("Equal weight per instance")
            macro.grid(axis="y", alpha=0.2)
            _grouped_bars(detail, referenced, "mean_gap_percent", "sample_std_gap_percent")
            detail.set_title("Instance mean and sample SD across paired seeds")
            detail.set_ylabel("Gap to frozen reference (%)")
            figure.suptitle(f"{_name(experiment)} | Matched-trial overview", fontsize=15)
            assets.append(_save(
                figure, experiment, outdir, kind="overview", title=f"全体比較：{experiment.get('label', experiment['id'])}",
                caption="3手法が揃う対応seedだけで比較しています。右の棒は問題別の平均Gap、エラーバーはseed間の標本標準偏差（n−1）で、信頼区間ではありません。"
                        "n=1ではSDを描きません。左は問題別平均Gapの等重み平均で、生のmakespanを異なる問題間で平均していません。参照値は実験時に固定された値です。"))
        for row in rows:
            if row.get("reference"):
                continue
            # Without a reference, raw makespans are meaningful only within one problem.
            figure, axis = plt.subplots(figsize=(8.5, 5.2), layout="constrained")
            _grouped_bars(axis, [row], "mean_makespan", "sample_std_makespan")
            axis.set_ylabel("Makespan (instance time units)")
            axis.set_title(f"{_name(experiment)} | {_ascii(row['instance'], 'Selected instance')}\n平均と標本SD（固定参照値なし）")
            assets.append(_save(
                figure, experiment, outdir, kind="overview", variant=row["instance"],
                title=f"参照値なしの個別比較：{row['instance']}",
                caption=f"{row['instance']} には固定参照値がないため、この問題内のmakespan平均と標本SDを表示します。"
                        "他の問題のmakespanとは混合しません。エラーバーは記述的なseed間SDで、信頼区間ではありません。"))
    return assets


def render_difficulty_comparison(experiment: dict[str, Any], outdir: Path,
                                summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare the four difficulty groups using their equal-instance macro gaps.

    The supplied summary retains the verified classification and paired cohorts.
    An empty group or unavailable reference stays missing, never a zero score.
    """
    if not isinstance(experiment.get("analysis"), dict):
        return []
    categories = ("toy", "easy", "medium", "hard")
    groups = summary.get("groups", {})
    values: dict[str, list[float | None]] = {method: [] for method in METHODS}
    labels, counts = [], []
    for category in categories:
        group = groups.get(category, {})
        analysis = group.get("analysis") or {}
        overall = analysis.get("overall", {})
        included = overall.get("included_instance_count", 0)
        referenced = overall.get("referenced_instance_count", 0)
        counts.append((included, referenced))
        label = f"{category}\n集計 {referenced} 問題"
        if included != referenced:
            label += f" / 有効 {included} 問題"
        labels.append(label)
        for method in METHODS:
            value = overall.get("methods", {}).get(method, {}).get("macro_mean_gap_percent")
            values[method].append(float(value) if referenced and _finite(value) else None)

    with plt.rc_context(STYLE):
        figure, axis = plt.subplots(figsize=(12.5, 6.1), layout="constrained")
        positions, width = np.arange(len(categories)), 0.24
        for method_index, method in enumerate(METHODS):
            for index, value in enumerate(values[method]):
                if value is None:
                    continue
                x = positions[index] + (method_index - 1) * width
                axis.bar(x, value, width=width, color=COLORS[method], zorder=2)
                axis.annotate(f"{value:.2f}", (x, value),
                              xytext=(0, 5 if value >= 0 else -6), textcoords="offset points",
                              ha="center", va="bottom" if value >= 0 else "top", fontsize=9)
        for index, (included, referenced) in enumerate(counts):
            if not any(values[method][index] is not None for method in METHODS):
                message = "データなし" if included == 0 else "参照値なし"
                axis.text(positions[index], 0.08, message, ha="center", va="bottom",
                          transform=axis.get_xaxis_transform(), color="#65717d")
        finite_values = [value for method_values in values.values() for value in method_values
                         if value is not None]
        axis.set_ylim(min([0, *finite_values]) * 1.18,
                      max(0.5, max([0, *finite_values]) * 1.20))
        axis.set_xlim(-0.6, len(categories) - 0.4)
        axis.set_xticks(positions, labels)
        axis.set_xlabel("難易度分類（各問題を等重みで平均）", labelpad=10)
        axis.set_ylabel("固定参照値に対する平均Gap（%） — 小さいほど良い")
        axis.set_title("難易度別比較：問題平均Gapの等重み平均", pad=35)
        axis.legend(handles=[Patch(facecolor=COLORS[method], label=NAMES[method]) for method in METHODS],
                    loc="lower center", bbox_to_anchor=(0.5, 1.005), ncol=3)
        axis.grid(axis="y", alpha=0.2)
        figure.suptitle(_name(experiment), fontsize=13)
        caption = ("toy・easy・medium・hardの4分類を比較します。各問題で3手法が揃う対応seedのGapを平均した後、"
                   "分類内の問題平均を等重みで平均しています。seed数や工程数で問題の重みを変えていません。"
                   "横軸の集計問題数は有効な固定参照値のある問題数です。データや参照値がない分類は0%として描きません。"
                   "参照値は実験記録の固定値で、既知最良値の場合は真の最適値との差とは限りません。"
                   "この図は対象問題での記述的比較であり、難易度分類全体への一般的な優越を示すものではありません。")
        excluded = [f"{category}: {group.get('instance_count', 0)}問" for category, group in groups.items()
                    if category not in categories and group.get("instance_count", 0)]
        if excluded:
            caption += "この図の対象外は" + "、".join(excluded) + "です。"
        return [_save(figure, experiment, outdir, kind="overview", variant="difficulty-comparison",
                      title=f"難易度別比較：{experiment.get('label', experiment['id'])}", caption=caption,
                      difficulty="all", overview_type="difficulty_comparison")]


def _convergence(experiment: dict[str, Any], instance: str, runs: list[dict[str, Any]],
                 outdir: Path) -> dict[str, Any]:
    reference = _reference(experiment, instance)
    figure, axes = plt.subplots(1, 2, figsize=(15.2, 5.5), layout="constrained")
    support_notes = []
    support_metadata = {}
    for axis, field, label in zip(axes, ("evaluations", "elapsed_seconds"),
                                  ("Objective evaluations (GA + SA, including initialization)", "Search elapsed time (seconds)")):
        traces = [trajectory(wrapper["record"], axis=field) for wrapper in runs]
        support = None
        if traces and all(traces):
            start = max(trace[0][0] for trace in traces)
            end = min(trace[-1][0] for trace in traces)
            if start <= end:
                support = (start, end)
        support_metadata[field] = list(support) if support is not None else None
        if support is None:
            support_notes.append(f"{field} は全手法・全seedの共通観測区間がないため、全曲線を省略しています。")
            axis.text(0.5, 0.5, "全試行に共通する観測区間がありません", ha="center", va="center", transform=axis.transAxes)
            axis.set_xlabel(label)
            axis.set_ylabel("Best-so-far gap to reference (%)" if reference else "Best-so-far makespan (instance time units)")
            axis.grid(alpha=0.2)
            continue
        drawn = 0
        for method in detail_methods(experiment):
            selected = [wrapper for wrapper in runs if _method(wrapper["record"]) == method]
            if not selected:
                continue
            summary = sampled_summary(selected, axis=field, reference=reference, points=200, support=support)
            x = _array(summary.get("x", []))
            median = _array(summary.get("median", []))
            if len(x) == 0 or len(median) != len(x) or not np.isfinite(median).any():
                support_notes.append(f"{NAMES[method]} の {field} 曲線は全seedの履歴が揃わず省略しています。")
                continue
            lower, upper = _array(summary.get("q25", [])), _array(summary.get("q75", []))
            axis.step(x, median, where="post", color=COLORS[method], linewidth=1.8,
                      label=f"{NAMES[method]} (n={len(selected)})")
            if len(lower) == len(x) and len(upper) == len(x):
                axis.fill_between(x, lower, upper, step="post", color=COLORS[method], alpha=0.17,
                                  linewidth=0, where=np.isfinite(lower) & np.isfinite(upper))
            if len(x) == 1:
                axis.scatter(x, median, color=COLORS[method], s=25, zorder=3)
            drawn += 1
        if support is not None:
            if support[0] < support[1]:
                axis.set_xlim(*support)
            else:
                # One common observation is a point, not a constant curve extension.
                axis.set_xlim(support[0] - max(0.01, abs(support[0]) * 0.01),
                              support[0] + max(0.01, abs(support[0]) * 0.01))
                axis.set_title("共通する観測点は1つだけです")
        if not drawn:
            axis.text(0.5, 0.5, "比較に使える完全な履歴がありません", ha="center", va="center", transform=axis.transAxes)
        else:
            axis.legend(loc="upper right", fontsize=9)
        axis.set_xlabel(label)
        axis.set_ylabel("Best-so-far gap to reference (%)" if reference else "Best-so-far makespan (instance time units)")
        axis.grid(alpha=0.2)
    figure.suptitle(f"{_name(experiment)} | {_ascii(instance, 'Selected instance')}\nMedian and interquartile range across matched seeds", fontsize=14)
    caption = ("全対応seedのbest-so-farを中央値と四分位範囲（25–75%）で表示します。IQRは信頼区間ではありません。"
               "左は初期化とSAを含む評価回数、右は探索の実測秒です。最初の観測より前と実際の終了より後は補外しません。"
               "全手法・全seedの共通観測区間に表示と標本点を揃え、共通区間がない軸では全曲線を省略します。ログ間は直前の観測値を保持し、最終結果も含めます。"
               "共通観測区間の終端は各試行の最終時点より早い場合があるため、曲線右端の値と最終結果表は一致しないことがあります。"
               "代表seedの指定はこの集計曲線には適用しません。")
    if reference is not None:
        caption += f" 固定参照値は {reference:g} です。"
    else:
        caption += " 固定参照値がないため、この問題のmakespanを表示します。"
    if support_notes:
        caption += " " + " ".join(dict.fromkeys(support_notes))
    return _save(figure, experiment, outdir, kind="convergence", instance=instance,
                 title=f"収束履歴：{instance}", caption=caption, common_support=support_metadata)


def _representative_info(method: str, wrapper: dict[str, Any], candidate_count: int) -> dict[str, Any]:
    record = wrapper["record"]
    return {"method": method, "seed": record.get("seed"), "source_run": str(wrapper["path"]),
            "candidate_count": candidate_count,
            "makespan": record["result"]["makespan"],
            "reported_sa_calls": record.get("budget", {}).get("sa_calls"),
            "observed_sa_markers": sum(entry.get("sa_applied") is True for entry in record.get("history", [])
                                       if isinstance(entry, dict) and _finite(entry.get("generation")))}


def _selection_caption(seed: int | None) -> str:
    if seed is not None:
        return f"代表試行は指定seed={seed}です。存在しない手法は代わりのseedへ切り替えません。"
    return "代表試行は手法ごとの対応試行n本から最良makespan、同値なら小さいseed・ファイル名の順で選ぶbest-of-nです。手法間でseedが異なる場合があります。"


def _entropy(experiment: dict[str, Any], instance: str,
             representatives: dict[str, dict[str, Any]], outdir: Path, seed: int | None,
             candidate_counts: dict[str, int]) -> dict[str, Any]:
    figure, axes = plt.subplots(max(1, len(representatives)), 1,
                                figsize=(13.5, max(3.4, 2.7 * len(representatives))),
                                squeeze=False, layout="constrained")
    info = []
    for axis, (method, wrapper) in zip(axes[:, 0], representatives.items()):
        record = wrapper["record"]
        metadata = _representative_info(method, wrapper, candidate_counts[method])
        info.append(metadata)
        history = record.get("history", [])
        history_error = None
        if not isinstance(history, list) or not history:
            history_error = "世代履歴がありません"
        elif any(not isinstance(entry, dict) or type(entry.get("generation")) is not int
                 or entry["generation"] < 0 for entry in history):
            history_error = "世代番号が不正です"
        elif any(before["generation"] > after["generation"] for before, after in zip(history, history[1:])):
            history_error = "世代番号が途中で減少しています"
        if history_error:
            history = []
            metadata["entropy_history_omitted_reason"] = history_error
        metadata["observed_sa_markers"] = sum(entry.get("sa_applied") is True for entry in history)
        generations = [entry["generation"] for entry in history]
        before = _array([_entropy_value(entry, "entropy_before_sa") for entry in history])
        after = _array([_entropy_value(entry, "entropy_after_sa") for entry in history])
        handles = []
        if generations:
            line, = axis.plot(generations, before, color=COLORS[method], linestyle="--", alpha=0.65,
                              linewidth=1.2, marker="o" if np.isfinite(before).sum() == 1 else None,
                              markersize=3, label="Before SA (logged generation)")
            handles.append(line)
            line, = axis.plot(generations, after, color=COLORS[method], linewidth=1.7,
                              marker="o" if np.isfinite(after).sum() == 1 else None,
                              markersize=3, label="After SA")
            handles.append(line)
            if not np.isfinite(before).any() and not np.isfinite(after).any():
                axis.text(0.5, 0.5, "完了世代の有効なエントロピー値がありません", ha="center", va="center", transform=axis.transAxes)
            observed = [entry["generation"] for entry in history if entry.get("sa_applied") is True]
            if observed:
                axis.plot(observed, [0.98] * len(observed), transform=axis.get_xaxis_transform(),
                          marker="v", linestyle="none", color="#3f4750", markersize=5)
                handles.append(Line2D([], [], marker="v", linestyle="none", color="#3f4750", markersize=5,
                                      label="Recorded SA flag (partial event log)"))
        else:
            axis.text(0.5, 0.5, "表示できるエントロピー履歴がありません", ha="center", va="center", transform=axis.transAxes)
        threshold = record.get("config", {}).get("entropy_threshold")
        if method == "ga_entropy_sa" and _finite(threshold) and 0 <= threshold <= 1:
            line = axis.axhline(threshold, color="#6a737e", linestyle=":", linewidth=1.1,
                               label=f"Entropy threshold = {threshold:g}")
            handles.append(line)
        axis.set_ylim(-0.03, 1.07)
        axis.set_ylabel("Normalized entropy")
        axis.set_xlabel("Logged generation (may include a partial final generation)")
        selection = f"best-of-{metadata['candidate_count']}" if seed is None else "specified seed"
        axis.set_title(f"{NAMES[method]} | seed {metadata['seed']} | best makespan {metadata['makespan']} | {selection}", loc="left", fontsize=11)
        axis.grid(alpha=0.18)
        if handles:
            axis.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.01, 1),
                        fontsize=8, ncol=1)
    if not representatives:
        axes[0, 0].text(0.5, 0.5, "指定したseedの代表試行がありません", ha="center", va="center")
        axes[0, 0].set_axis_off()
    figure.suptitle(f"{_name(experiment)} | {_ascii(instance, 'Selected instance')}\nEntropy around logged SA events", fontsize=14)
    caption = (_selection_caption(seed) + " SA前後のHは同じ世代ログで比較し、前Hの正確な時刻・評価回数は推定していません。"
               "三角印はログに残ったsa_applied=trueの位置だけです。間引きログでは全SAイベントを復元できず、印がないことはSA未実行を意味しません。"
               "欠損Hは線の切れ目にし、0に置き換えません。未完了世代は前の個体群の値を保持している場合があるため、Hを省略します。"
               "Hはその試行の個体群全体の指標です。Ganttに示す保存最良解1個のエントロピーではありません。"
               "Entropy SAの発動はH・停滞・適用間隔の複合条件で、閾値だけでは決まりません。")
    if "ga_stagnation_sa" in representatives:
        caption += " Stagnation SAではHを観測用に計算しますが発動条件に使いません。停滞と適用間隔でSAを発動します。"
    for metadata in info:
        caption += (f" [{NAMES[metadata['method']]}: n={metadata['candidate_count']}, seed={metadata['seed']}, Cmax={metadata['makespan']}, "
                    f"SA呼出={metadata['reported_sa_calls']}, 観測印={metadata['observed_sa_markers']}, "
                    f"file={Path(metadata['source_run']).name}]")
        if metadata.get("entropy_history_omitted_reason"):
            caption += f" {NAMES[metadata['method']]} のH履歴を省略: {metadata['entropy_history_omitted_reason']}。"
    return _save(figure, experiment, outdir, kind="entropy", instance=instance,
                 title=f"エントロピーと観測SA：{instance}", caption=caption, variant=seed, representatives=info)


def _gantt(experiment: dict[str, Any], instance: str, method: str,
           wrapper: dict[str, Any], outdir: Path, seed: int | None,
           shared_makespan: float, candidate_count: int) -> dict[str, Any]:
    record = wrapper["record"]
    jobs, machines = record["instance"]["jobs"], record["instance"]["machines"]
    metadata = _representative_info(method, wrapper, candidate_count)
    palette = (list(plt.get_cmap("tab20").colors) if jobs <= 20
               else [plt.get_cmap("turbo")(value) for value in np.linspace(0.03, 0.97, jobs)])
    figure, axis = plt.subplots(figsize=(17, max(4.5, machines * 0.34 + 2.5)), layout="constrained")
    rectangles, colors = [], []
    for operation in sorted(record["schedule"], key=lambda item: (item["machine"], item["start"], item["end"])):
        start, duration = operation["start"], operation["end"] - operation["start"]
        y, job = operation["machine"], operation["job"]
        color = palette[job]
        rectangles.append(Rectangle((start, y - 0.36), duration, 0.72))
        colors.append(color)
        if duration / shared_makespan >= 0.018:
            luminance = 0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]
            axis.text(start + duration / 2, y, f"J{job + 1}", ha="center", va="center", fontsize=7,
                      color="#15202b" if luminance > 0.58 else "white", clip_on=True)
    axis.add_collection(PatchCollection(rectangles, facecolors=colors, edgecolors="white", linewidths=0.45))
    axis.set_xlim(0, shared_makespan * 1.01)
    axis.set_ylim(machines - 0.4, -0.6)
    axis.set_yticks(range(machines), [f"M{index + 1}" for index in range(machines)])
    axis.set_ylabel("Machine (displayed as 1-based)")
    axis.set_xlabel("Schedule time (processing units; not search seconds)")
    axis.grid(axis="x", alpha=0.18)
    selection = f"best-of-{candidate_count}" if seed is None else "specified seed"
    axis.set_title(f"{_name(experiment)} | {_ascii(instance, 'Selected instance')} | {NAMES[method]}\n"
                   f"seed {metadata['seed']} | makespan {metadata['makespan']} | {selection} | common time scale", pad=12)
    legend = [Patch(facecolor=palette[job], label=f"J{job + 1}") for job in range(jobs)]
    axis.legend(handles=legend, loc="upper center", bbox_to_anchor=(0.5, -0.18),
                ncol=min(10, jobs), fontsize=8.5, title="Job colors (same across methods)", title_fontsize=9)
    caption = (_selection_caption(seed) + f" {NAMES[method]}: n={candidate_count}, seed={metadata['seed']}, Cmax={metadata['makespan']}, "
               f"file={Path(metadata['source_run']).name}。"
               "機械M1・ジョブJ1からの1始まりで表示しますが、元JSONは0始まりです。横軸は問題の処理時間単位で、探索の実測秒ではありません。"
               "同じ問題の代表試行では横軸上限とジョブ色を揃えています。短い工程はラベルを省略し、色と凡例で識別します。")
    return _save(figure, experiment, outdir, kind="schedule", instance=instance, method=method,
                 title=f"スケジュール：{instance} / {NAMES[method]}", caption=caption,
                 variant=metadata["seed"], seed=metadata["seed"], source_run=metadata["source_run"],
                 makespan=metadata["makespan"], candidate_count=candidate_count, shared_time_upper_bound=shared_makespan)


def render_instance(experiment: dict[str, Any], instance: str, outdir: Path,
                    seed: int | None = None) -> list[dict[str, Any]]:
    """Aggregate all paired seeds; use --seed only for entropy/Gantt selection."""
    runs = instance_runs(experiment, instance)
    if not runs:
        return []
    methods = detail_methods(experiment)
    representatives = {}
    candidate_counts = {method: sum(_method(wrapper["record"]) == method for wrapper in runs) for method in methods}
    for method in methods:
        selected = select_representative(runs, method, seed=seed)
        if selected is not None:
            representatives[method] = selected
    with plt.rc_context(STYLE):
        assets = [_convergence(experiment, instance, runs, outdir)]
        if methods != ("sa",):
            assets.append(_entropy(experiment, instance, representatives, outdir, seed, candidate_counts))
        if representatives:
            common_time = max(wrapper["record"]["result"]["makespan"] for wrapper in representatives.values())
            for method, wrapper in representatives.items():
                assets.append(_gantt(experiment, instance, method, wrapper, outdir, seed, common_time, candidate_counts[method]))
    return assets


def render_benchmark(experiment: dict[str, Any], instance: str,
                     outdir: Path) -> list[dict[str, Any]]:
    """Compare one instance's observed scores with its frozen optimal/BKS value."""
    analysis = experiment.get("analysis")
    if not isinstance(analysis, dict):
        return []
    row = next((item for item in analysis.get("instances", [])
                if item.get("instance") == instance), None)
    reference = row.get("reference") if row else None
    reference_value = reference.get("value") if isinstance(reference, dict) else None
    if not _finite(reference_value) or reference_value <= 0:
        return []
    reference_kind = reference.get("kind")
    reference_label = {
        "optimal": "Proven optimum",
        "best_known": "Best known (not proven)",
    }.get(reference_kind, "Reference value")
    observations = []
    for method in METHODS:
        stats = row.get("methods", {}).get(method, {})
        mean, best = stats.get("mean_makespan"), stats.get("min_makespan")
        if not _finite(mean) or not _finite(best):
            continue
        deviation = stats.get("sample_std_makespan")
        if not _finite(deviation) or deviation < 0:
            deviation = None
        observations.append({"method": method, "mean": mean, "best": best,
                             "sample_std": deviation,
                             "seed_count": stats.get("seed_count", row.get("seed_count", 0))})
    if not observations:
        return []

    with plt.rc_context(STYLE):
        figure, axis = plt.subplots(figsize=(13.5, 5.5), layout="constrained")
        extent = [reference_value]
        for y, observation in enumerate(observations):
            method, mean, best = (observation[field] for field in ("method", "mean", "best"))
            deviation = observation["sample_std"]
            color = COLORS[method]
            if deviation is not None:
                axis.errorbar(mean, y, xerr=deviation, fmt="none", ecolor=color,
                              elinewidth=1.7, capsize=5, zorder=2)
                extent.extend([mean - deviation, mean + deviation])
            extent.extend([mean, best])
            axis.scatter([mean], [y], s=60, color=color, edgecolors="white", linewidths=0.7, zorder=4)
            # An open diamond remains visible when the mean and best coincide.
            axis.scatter([best], [y], s=105, marker="D", facecolors="none",
                         edgecolors=color, linewidths=1.7, zorder=5)
            spread = f" ± {deviation:,.2f}" if deviation is not None else "（SDは算出できません）"
            axis.text(1.025, y, f"mean {mean:,.2f}{spread}\nbest {best:,}",
                      transform=axis.get_yaxis_transform(), ha="left", va="center", fontsize=10)
        minimum, maximum = min(extent), max(extent)
        padding = max((maximum - minimum) * 0.10, abs(reference_value) * 0.015, 0.5)
        axis.set_xlim(minimum - padding, maximum + padding)
        axis.set_ylim(len(observations) - 0.45, -0.6)
        axis.set_yticks(range(len(observations)),
                        [f"{NAMES[item['method']]}\nn={item['seed_count']}" for item in observations])
        axis.axvline(reference_value, color="#485360", linestyle="--", linewidth=1.6, zorder=1)
        axis.set_xlabel("Makespan (processing time units; lower is better)")
        axis.set_title(f"{_name(experiment)} | {_ascii(instance, 'Selected instance')}\n"
                       f"Observed makespans vs frozen benchmark: {reference_label} = {reference_value:,}", pad=13)
        axis.grid(axis="x", alpha=0.18)
        axis.legend(handles=[
            Line2D([], [], color="#485360", marker="o", linewidth=1.5,
                   label="Mean +/- sample SD across seeds"),
            Line2D([], [], color="#485360", marker="D", markerfacecolor="none", linestyle="none",
                   label="Best observed across seeds"),
            Line2D([], [], color="#485360", linestyle="--", linewidth=1.6,
                   label=f"{reference_label} = {reference_value:,}"),
        ], loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=2, fontsize=9)

        caption = (f"{instance} のmakespanは小さいほど良い値です。丸は3手法で対応するseedの平均、横線は標本SD（n−1）、"
                   "白抜きの菱形は同じ試行集合の最小makespan（best-of-n）です。SDは信頼区間ではなく、n=1では表示しません。"
                   f"参照線は実験時のmanifestに固定された {reference_value:,} で、現在のWeb/BKSを取得し直した値ではありません。")
        if reference_kind == "optimal":
            caption += " スナップショットの種別はoptimalで、証明済み最適値として表示しています。"
        elif reference_kind == "best_known":
            caption += " スナップショットの種別はbest_knownです。最適性が証明された値ではなく、この参照値との差を最適性gapとは呼びません。"
        else:
            caption += " 参照値の最適性は確認できる種別ではないため、一般の参照値として表示しています。"
        caption += " 比較するのは解の品質であり、ベンチマーク記録と同じ計算時間・計算予算・実行環境での速度比較ではありません。"
        return [_save(figure, experiment, outdir, kind="benchmark", instance=instance,
                      title=f"ベンチマーク値との比較：{instance}", caption=caption,
                      reference=reference, score_summary=observations)]
