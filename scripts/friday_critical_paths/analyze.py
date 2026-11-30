"""固定した機械順序に対する隣接交換を全列挙する、保存済み最終解の事後診断。"""
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "results/research_records/2026-11-24/long_sa_v2_1m"
OUTCOMES = ("improved", "equal", "worse", "infeasible")
CLASSES = ("critical", "other")
VARIANTS = ("v2_entropy", "v2_random")


def evaluate(job_next, machines, durations):
    """Returns the precedence graph, a topological order and earliest starts, or None on a cycle."""
    successors = [row.copy() for row in job_next]
    for order in machines:
        for u, v in zip(order, order[1:]):
            successors[u].append(v)
    indegrees = [0] * len(durations)
    for row in successors:
        for v in row:
            indegrees[v] += 1
    topo = [node for node, degree in enumerate(indegrees) if degree == 0]
    starts = [0] * len(durations)
    for u in topo:
        end = starts[u] + durations[u]
        for v in successors[u]:
            if end > starts[v]:
                starts[v] = end
            indegrees[v] -= 1
            if indegrees[v] == 0:
                topo.append(v)
    if len(topo) != len(durations):
        return None
    makespan = max(s + d for s, d in zip(starts, durations))
    return makespan, starts, topo, successors


def inspect(run):
    ops = sorted(run["schedule"], key=lambda op: (op["job"], op["step"]))
    durations = [op["end"] - op["start"] for op in ops]
    by_job, by_machine = defaultdict(list), defaultdict(list)
    for node, op in enumerate(ops):
        by_job[op["job"]].append(node)
        by_machine[op["machine"]].append(node)
    orders = [sorted(row, key=lambda node: ops[node]["start"]) for row in by_machine.values()]
    job_next = [[] for _ in ops]
    for job in by_job.values():
        for u, v in zip(job, job[1:]):
            job_next[u].append(v)

    assert all(len(row) == len(by_job) == len({ops[u]["job"] for u in row}) for row in orders)
    assert all(d > 0 for d in durations)
    info = evaluate(job_next, orders, durations)
    assert info is not None
    baseline, starts, topo, successors = info
    assert baseline == run["result"]["makespan"]
    assert all(starts[u] == op["start"] for u, op in enumerate(ops))
    tails = durations.copy()
    for u in reversed(topo):
        tails[u] += max((tails[v] for v in successors[u]), default=0)

    counts = {group: dict.fromkeys(OUTCOMES, 0) for group in CLASSES}
    for row in orders:
        for index in range(len(row) - 1):
            u, v = row[index:index + 2]
            group = "critical" if starts[u] + durations[u] + tails[v] == baseline else "other"
            row[index], row[index + 1] = v, u
            changed = evaluate(job_next, orders, durations)
            row[index], row[index + 1] = u, v
            if changed is None:
                outcome = "infeasible"
            elif changed[0] == baseline:
                outcome = "equal"
            elif changed[0] < baseline:
                outcome = "improved"
            else:
                outcome = "worse"
            counts[group][outcome] += 1
    adjacent = sum(len(row) - 1 for row in orders)
    assert sum(sum(group.values()) for group in counts.values()) == adjacent
    assert counts["other"]["improved"] == 0
    return {
        "variant": run["run_metadata"]["variant"],
        "instance": run["instance"]["name"],
        "seed": run["seed"],
        "makespan": baseline,
        "order_pairs": sum(len(row) * (len(row) - 1) // 2 for row in orders),
        "adjacent_pairs": adjacent,
        "counts": counts
    }


def total(trials, group):
    return {k: sum(row["counts"][group][k] for row in trials) for k in OUTCOMES}


def chart(trials, target):
    jp_font = Path("C:/Windows/Fonts/meiryo.ttc")
    if jp_font.exists():
        font_manager.fontManager.addfont(str(jp_font))
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=jp_font).get_name()
    fig, ax = plt.subplots(figsize=(8.6, 3.4))
    colors = ["#00735a", "#b2bfd0", "#d26536", "#423a57"]
    japanese = ["改善", "不変", "悪化", "実行不能"]
    for y, group in enumerate(CLASSES):
        row = total(trials, group)
        left = 0
        for key, color, label in zip(OUTCOMES, colors, japanese):
            width = row[key] / sum(row.values()) * 100
            ax.barh(y, width, left=left, color=color, label=label if y == 0 else None, height=.46)
            if width >= 7:
                ax.text(left + width / 2, y, f"{width:.1f}%", ha="center", va="center",
                        color="#15212b" if key == "equal" else "white")
            left += width
    labels = ["最長経路上の機械辺", "その他の機械辺"]
    ax.set_yticks([0, 1], [f"{name}（{sum(total(trials, g).values()):,}対）"
                            for name, g in zip(labels, CLASSES)])
    ax.set_xlim(0, 100)
    ax.invert_yaxis()
    ax.set_xlabel("隣接交換を試した順序対のうち各結果が占める割合（%）")
    ax.set_title("機械上で隣り合う作業を交換すると、メイクスパンはどう変わるか")
    for spine in ("top", "right", "left"):
        ax.spines[spine].set_visible(False)
    ax.legend(ncol=4, frameon=False, loc="upper center", bbox_to_anchor=(.5, -.32))
    fig.subplots_adjust(left=.27, right=.98, bottom=.32, top=.86)
    fig.savefig(target, dpi=180, bbox_inches="tight")
    plt.close(fig)


def main():
    start = perf_counter()
    now = datetime.now(timezone(timedelta(hours=9)))
    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    trials = []
    for plan in manifest["trial_plan"]:
        if plan["variant"] not in VARIANTS:
            continue
        path = SOURCE / (plan["run_id"] + ".json")
        source_bytes = path.read_bytes()
        run = json.loads(source_bytes)
        assert run["validation"]["valid"] and run["budget"]["evaluations"] == 1_000_000
        result = inspect(run)
        result.update(source=path.relative_to(ROOT).as_posix(),
                      sha256=hashlib.sha256(source_bytes).hexdigest())
        trials.append(result)
    cells = Counter((row["variant"], row["instance"], row["seed"]) for row in trials)
    expected = {(variant, instance, seed) for variant in VARIANTS
                for instance in ("la37", "dmu03", "dmu13") for seed in range(100, 105)}
    assert set(cells) == expected and set(cells.values()) == {1}
    assert len(trials) == 30
    output = (ROOT / "visualizer/output/friday_critical_paths/records" /
              now.strftime("%Y-%m-%d") / now.strftime("%H%M%S%f"))
    output.mkdir(parents=True, exist_ok=False)
    chart(trials, output / "critical_swaps.png")
    record = {"created_jst": now.isoformat(), "analysis_seconds": perf_counter() - start,
              "totals": {g: total(trials, g) for g in CLASSES}, "trials": trials}
    (output / "analysis.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output)
    print(json.dumps(record["totals"]))
    print(sum(row["order_pairs"] for row in trials))
    for instance in ("la37", "dmu03", "dmu13"):
        subset = [r for r in trials if r["instance"] == instance]
        print(instance, {g: total(subset, g) for g in CLASSES},
              sum(row["order_pairs"] for row in subset))
    print("seconds", record["analysis_seconds"])


if __name__ == "__main__":
    main()
