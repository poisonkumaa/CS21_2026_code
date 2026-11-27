"""短い決定的な実行で、保存・探索・温度・予算の境界を外部から検査する。"""

from functools import lru_cache
from itertools import combinations
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_local_neighborhood import time_slot_schedule

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import read_instance, success_errors

CONFIG = json.loads((ROOT / "configs/2026-11-24_entropy_elite_sa/short_check.json").read_bytes())
FT06 = ROOT / "benchmarks-main/jobshop/instances/text/FisherThompson1963/ft06.txt"


@lru_cache(maxsize=None)
def tiny_bits(chromosome):
    _, schedule = time_slot_schedule(chromosome)
    starts = {(s["machine"], s["job"]): s["start"] for s in schedule}
    return [starts[m, a] < starts[m, b] for m in range(2) for a, b in combinations(range(3), 2)]


def exact_h(chromosomes):
    terms = []
    for feature in zip(*(tiny_bits(tuple(c)) for c in chromosomes)):
        p = sum(feature) / len(feature)
        terms.append(-p * math.log2(p) - (1 - p) * math.log2(1 - p) if 0 < p < 1 else 0)
    return sum(terms) / len(terms)


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.tiny = self.directory / "tiny.txt"
        self.tiny.write_text("3 2\n1 2 0 1\n1 6 0 2\n1 1 0 6\n", encoding="utf-8")
        self.exe = Path(os.environ.get("JSSP_EXE", str(ROOT / "build/jssp.exe"))).resolve()

    def run_solver(self, instance=FT06, **options):
        cfg = self.directory / "cfg.json"
        cfg.write_text(json.dumps({**CONFIG, **options}), encoding="utf-8")
        done = subprocess.run([str(self.exe), "--instance", str(instance), "--config", str(cfg), "--seed", "100"],
                              capture_output=True, timeout=15)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", errors="replace"))
        data = json.loads(done.stdout)
        self.assertEqual(success_errors(data, read_instance(instance)), [])
        return data

    def test_compact_log_preserves_partial_and_completed_search(self):
        for budget in (1, 50, 500):
            with self.subTest(budget=budget):
                options = {"max_evaluations": budget, "archive_update_rule": "band_selected_only_v2",
                           "pool_debug_snapshots": False}
                full = self.run_solver(**options)
                compact = self.run_solver(**options, pool_compact_log=True)
                for key in ("chromosome", "schedule", "result"):
                    self.assertEqual(compact[key], full[key])
                logs = compact["elite_pool"]
                self.assertEqual(logs["initial_state"], full["elite_pool"]["initial_state"])
                self.assertEqual(logs["chunk_totals"]["chunks"], len(full["elite_pool"]["chunks"]))
                self.assertEqual(logs["chunk_totals"]["neighbors"], full["budget"]["sa_evaluations"])
                self.assertEqual([logs[k] for k in ("rounds", "chunks", "children")], [[], [], []])
                self.assertEqual([(p["evaluations"], p["makespan"]) for p in compact["best_improvements"]],
                                 [(p["evaluations"], p["makespan"]) for p in full["best_improvements"]])
                logs["chunk_totals"]["neighbors"] += 1
                self.assertTrue(success_errors(compact))

    def test_common_initial_state_and_reference_cooling(self):
        for budget in (45, 57, 500):
            with self.subTest(budget=budget):
                a = self.run_solver(max_evaluations=budget)["elite_pool"]
                b = self.run_solver(max_evaluations=budget, archive_selection="band_random")["elite_pool"]
                r = self.run_solver(max_evaluations=budget, method="elite_multistart_sa")["elite_pool"]
                self.assertEqual(a["initial_state"], b["initial_state"])
                self.assertEqual(a["initial_state"], r["initial_state"])
                self.assertEqual(a["initial_evaluations"], 44)
                allocated = r["reference_allocations"]
                self.assertEqual(sum(allocated), budget - 44)
                self.assertEqual(r["replacements"], 0)
                for slot, n in enumerate(allocated):
                    chunks = [c for c in r["chunks"] if c["slot"] == slot]
                    self.assertEqual(sum(c["n_after"] - c["n_before"] for c in chunks), n)
                    if n:
                        self.assertAlmostEqual(chunks[0]["temperature_first"], 10 * (0.001 ** (10 / 39)))
                    if n > 1:
                        self.assertAlmostEqual(chunks[-1]["temperature_last"], 0.01)
                self.assertEqual(len({x["archive_h"] for x in r["rounds"]}), 1)

    def test_chunking_carries_accepted_state_rng_and_best(self):
        opts = dict(initial_candidates=1, archive_size=1, active_chains=1, chain_lifetime_evaluations=300,
                    max_evaluations=240, sa_initial_temperature=100, sa_min_temperature=0.01)
        first = self.run_solver(sa_chunk_evaluations=7, **opts)
        second = self.run_solver(sa_chunk_evaluations=39, **opts)
        for k in ("result", "chromosome", "schedule"):
            self.assertEqual(first[k], second[k])
        def path(raw):
            return [(v["evaluations"], v["makespan"]) for v in raw["best_improvements"]]
        self.assertEqual(path(first), path(second))
        x, y = [r["elite_pool"]["chunks"] for r in (first, second)]
        self.assertEqual(x[-1]["state_after"], y[-1]["state_after"])
        self.assertTrue(any(c["current_after"] > c["best_after"] for c in x))
        for u, v in zip(x, x[1:]):
            self.assertEqual((u["current_after"], u["best_after"], u["n_after"]),
                             (v["current_before"], v["best_before"], v["n_before"]))
        self.assertGreater(sum(c["worsening_accepted"] for c in x), 0)
        self.assertLess(sum(c["accepted"] for c in x), 239)

    def test_archive_against_independent_decoder_and_active_chains(self):
        for mode in ("band_entropy", "band_random"):
            raw = self.run_solver(self.tiny, archive_selection=mode, initial_candidates=12, archive_size=4,
                                  active_chains=3, archive_band_size=4, max_evaluations=950)
            pool = raw["elite_pool"]
            replay = []
            for row in pool["rounds"]:
                group = row["archive"]
                genes = [a["chromosome"] for a in group]
                scores = [time_slot_schedule(c)[0] for c in genes]
                self.assertEqual(scores, [a["makespan"] for a in group])
                self.assertEqual(len({tuple(c) for c in genes}), len(genes))
                self.assertAlmostEqual(row["archive_h"], exact_h(genes))
                self.assertAlmostEqual(row["current_h"], exact_h([c["current_chromosome"] for c in row["chains"]]))
                self.assertEqual(len({tuple(tiny_bits(tuple(c))) for c in genes}), row["unique_orders"])
                self.assertEqual(min(scores), min(i["makespan"] for i in raw["best_improvements"]
                                                  if i["evaluations"] <= row["evaluations"]))
                selected = [genes[0]]
                for step in row["selection_trace"]:
                    options = step["band"]
                    if mode == "band_entropy" or row["round"] == 0:
                        entropies = [exact_h(selected + [candidate]) for candidate in options]
                        expected = options[next(i for i, h in enumerate(entropies) if max(entropies) - h <= 1e-12)]
                    else:
                        expected = options[0]
                    self.assertEqual(expected, step["selected"])
                    selected.append(expected)
                if row["selection_trace"]:
                    self.assertEqual(selected, genes)
                if replay:
                    previous = replay[-1]
                    self.assertLessEqual(max(scores), previous["archive_worst"])
                    old = {tuple(a["chromosome"]) for a in previous["archive"]}
                    incoming = {tuple(c["best_chromosome"]) for c in row["chains"]
                                if c["best"] <= previous["archive_worst"]}
                    self.assertTrue(all(tuple(c) in old | incoming for c in genes))
                    self.assertEqual(row["gate_rejected"], sum(c["best"] > previous["archive_worst"] for c in row["chains"]))
                for chain in row["chains"]:
                    last = [c for c in pool["chunks"] if c["chain_id"] == chain["chain_id"]
                            and c["evaluations_after"] <= row["evaluations"]][-1]["state_after"]
                    for field in ("current_chromosome", "best_chromosome", "rng_fingerprint", "n"):
                        self.assertEqual(chain[field], last[field])
                replay.append(row)
            self.assertGreater(pool["replacements"], 0)
            self.assertGreater(sum(r["duplicates"] for r in replay), 0)
            self.assertTrue(any(len(s["band"]) < 4 for r in replay for s in r["selection_trace"]))

    def test_budget_edges_and_lifetime(self):
        opts = dict(initial_candidates=1, archive_size=1, active_chains=1, sa_chunk_evaluations=3,
                    chain_lifetime_evaluations=7)
        for budget in (1, 2, 4, 5, 8, 9, 10, 16):
            with self.subTest(budget=budget):
                data = self.run_solver(max_evaluations=budget, **opts)
                log = data["elite_pool"]
                self.assertEqual(data["budget"]["evaluations"], budget)
                self.assertEqual(log["child_evaluations"], int(budget >= 9))
                self.assertEqual(data["best_improvements"][-1]["makespan"], data["result"]["makespan"])
                self.assertTrue(all(c["n_after"] <= 7 for c in log["chunks"]))
                if budget > 8:
                    last = next(c for c in log["chunks"] if c["n_after"] == 7)
                    self.assertAlmostEqual(last["temperature_last"], 0.01)
                if budget == 10:
                    self.assertEqual(log["chunks"][-1]["n_before"], 0)
                    self.assertAlmostEqual(log["chunks"][-1]["temperature_first"], 10)

    def test_no_neighbor_and_small_candidate_pool(self):
        one = self.directory / "one.txt"
        one.write_text("1 1\n0 5\n", encoding="utf-8")
        raw = self.run_solver(one)
        self.assertEqual(raw["budget"]["evaluations"], 1)
        self.assertEqual(raw["result"]["termination_reason"], "no_neighbor")
        self.assertEqual(raw["result"]["makespan"], 5)
        small = self.run_solver(self.tiny, initial_candidates=1, archive_size=8, active_chains=4)
        self.assertEqual(len(small["elite_pool"]["initial_state"]["chains"]), 1)


if __name__ == "__main__":
    unittest.main()
