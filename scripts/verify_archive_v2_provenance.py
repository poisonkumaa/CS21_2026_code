"""旧実験の原本を読み直し、v2診断の再測定と保存済みv1の軌跡を照合する。"""

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean
import sys
import time

from cli_ja import JapaneseArgumentParser, format_error
from common import ROOT, file_hash, read_json, resolve_path, write_json
from research_records import JST


BASE = ROOT / "results/research_records/2026-11-24"
OLD_METHODS = ("elite_sa_entropy", "elite_sa_random", "elite_multistart_continuous", "single_sa")


def require(test, description):
    if not test:
        raise ValueError(description)


def record(folder, trial):
    data = read_json(folder / (trial["run_id"] + ".json"))
    require(data["seed"] == trial["seed"] and data["status"] == "ok" and data["validation"]["valid"],
            f'{trial["run_id"]} の成功・検証記録が一致しません。')
    return data


def audit_previous():
    phases = {}
    for stage in ("pilot", "main", "time"):
        folder = BASE / ("elite_sa_" + stage)
        manifest = read_json(folder / "manifest.json")
        refs = manifest["references"]
        groups = defaultdict(dict)
        worst_changed = updates = 0
        for trial in manifest["trial_plan"]:
            d = record(folder, trial)
            instance = Path(trial["instance"]).stem
            optimum = refs[instance]["value"]
            require(refs[instance]["kind"] == "optimal" and optimum == refs[instance]["lower_bound"]
                    == refs[instance]["upper_bound"], "公開最適値を照合できません。")
            key = instance, trial["seed"]
            variant = trial["variant"]
            h = None
            if variant in OLD_METHODS[:3]:
                rr = d["elite_pool"]["rounds"]
                if variant in OLD_METHODS[:2]:
                    initial_w = rr[0]["archive_worst"]
                    updates += len(rr) - 1
                    worst_changed += sum(r["archive_worst"] != initial_w for r in rr[1:])
                if stage != "time":
                    ticks = [r["evaluations"] for r in rr]
                    limit = d["budget"]["evaluations"]
                    h = sum(r["archive_h"] * (end - start) for r, start, end in
                            zip(rr, ticks, ticks[1:] + [limit])) / (limit - ticks[0])
            groups[key][variant] = (100 * (d["result"]["makespan"] - optimum) / optimum, h)
        names = sorted(refs)
        gaps = {v: mean(mean(row[v][0] for (name, _), row in groups.items() if name == n)
                        for n in names) for v in OLD_METHODS}
        gap_diffs = [r[OLD_METHODS[0]][0] - r[OLD_METHODS[1]][0] for r in groups.values()]
        phase = {"runs": len(manifest["trial_plan"]), "distinct_problems": len(names),
                 "mean_gap_pct": gaps, "entropy_wins_ties_losses": [sum(x < 0 for x in gap_diffs),
                 sum(x == 0 for x in gap_diffs), sum(x > 0 for x in gap_diffs)],
                 "post_initial_updates_checked": updates, "worst_changed": worst_changed,
                 "manifest_sha256": file_hash(folder / "manifest.json")}
        if stage != "time":
            phase["mean_h"] = {v: mean(r[v][1] for r in groups.values()) for v in OLD_METHODS[:3]}
            phase["higher_h_pairs"] = sum(r[OLD_METHODS[0]][1] > r[OLD_METHODS[1]][1] for r in groups.values())
            phase["higher_h_problems"] = sum(mean(r[OLD_METHODS[0]][1] - r[OLD_METHODS[1]][1]
                                                  for (name, _), r in groups.items() if name == n) > 0 for n in names)
        phases[stage] = phase
    return phases


def equal_core_rows(old, new, ignore=()):
    if len(old) != len(new):
        return False
    return all(all(k in b and b[k] == v for k, v in a.items() if k not in ignore)
               for a, b in zip(old, new))


def compare_rerun(folder):
    prior = BASE / "elite_sa_pilot"
    archived, actual = [read_json(p / "manifest.json") for p in (prior, folder)]
    for key in ("instances", "references_file", "references", "difficulty_catalog_file"):
        require(archived[key] == actual[key], f"旧・新の {key} が異なります。")
    require(archived["experiment"]["seeds"] == actual["experiment"]["seeds"], "比較seedが一致しません。")
    builds = [read_json(Path(m["executable"]["path"]).with_suffix(".build.json")) for m in (archived, actual)]
    for key in ("flags", "compiler", "mode"):
        require(builds[0][key] == builds[1][key], f"ビルド条件 {key} が異なります。")
    lookup = {(Path(t["instance"]).stem, t["seed"], t["variant"]): t for t in archived["trial_plan"]}
    matched, init_matches = [], {}
    for t in actual["trial_plan"]:
        name, seed = Path(t["instance"]).stem, t["seed"]
        generation, mode = t["variant"].split("_")
        old = record(prior, lookup[name, seed, "elite_sa_" + mode])
        new = record(folder, t)
        for run, source in ((old, prior), (new, folder)):
            meta = run["run_metadata"]
            require(file_hash(source / meta["raw_result"]) == meta["raw_sha256"],
                    f"{run['run_id']} の生ログのSHA-256が保存時の記録と異なります。")
        if "archive_update_rule" in old["config"]:
            raise ValueError("旧設定の版が想定と異なります。")
        require(old["config"] == {k: v for k, v in new["config"].items() if k != "archive_update_rule"},
                "除去規則以外の設定差を検出しました。")
        op, np = old["elite_pool"], new["elite_pool"]
        require(op["initial_state"] == np["initial_state"] and op["initial_evaluations"] == np["initial_evaluations"] == 4040,
                "初期E・候補・SA状態・費用の照合に失敗しました。")
        init_matches.setdefault((name, seed), set()).add(np["initial_state"]["fingerprint"])
        if generation != "v1":
            continue
        for k in ("result", "schedule", "chromosome"):
            require(old[k] == new[k], f"v1の{k}が変化しました。")
        require(equal_core_rows(old["best_improvements"], new["best_improvements"], ("elapsed_seconds",))
                and equal_core_rows(op["rounds"], np["rounds"], ("elapsed_seconds", "selection_seconds"))
                and equal_core_rows(op["chunks"], np["chunks"])
                and equal_core_rows(op["children"], np["children"]),
                f"v1の決定的な更新履歴が変化しました。{name}, {seed}, {mode}")
        matched.append({"instance": name, "seed": seed, "variant": t["variant"],
                        "makespan": new["result"]["makespan"], "strict_updates": len(new["best_improvements"]),
                        "checked_archive_snapshots": len(np["rounds"]), "chunks": len(np["chunks"]),
                        "archive_sha256": old["run_metadata"]["raw_sha256"],
                        "diagnostic_sha256": new["run_metadata"]["raw_sha256"]})
    require(len(matched) == 30 and len(init_matches) == 15 and all(len(v) == 1 for v in init_matches.values()),
            "旧v1再現30件・初期状態15組の件数が合いません。")
    return {"same_initial_state_groups": len(init_matches), "reproduced_v1_trials": len(matched),
            "old_binary_sha256": archived["executable"]["sha256"], "new_binary_sha256": actual["executable"]["sha256"],
            "compiler": builds[1]["compiler"], "flags": builds[1]["flags"], "trials": matched}


def main():
    p = JapaneseArgumentParser(description="11月24日の旧原本再集計または診断の対応する全軌跡を照合します。")
    p.add_argument("--diagnostic", help="再計測の60試行の出力先。省略時は旧1,080件を集計します。")
    p.add_argument("--output", required=True, help="新規JSONの保存先")
    opts = p.parse_args()
    try:
        start = time.perf_counter()
        values = compare_rerun(resolve_path(opts.diagnostic)) if opts.diagnostic else audit_previous()
        out = resolve_path(opts.output)
        write_json(out, {"recorded_jst": datetime.now(JST).isoformat(),
                         "audit_seconds": time.perf_counter() - start, "audit": values})
        print(f"照合結果を保存しました。{out}")
        return 0
    except (OSError, KeyError, ValueError, TypeError) as exc:
        print(f"照合に失敗しました。{format_error(exc)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
