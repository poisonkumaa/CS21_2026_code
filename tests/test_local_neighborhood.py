"""Compare the C++ neighborhood checker against an exhaustive time-slot oracle."""

from itertools import permutations
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_local_neighborhood import build_checker, check_chromosome


INSTANCE = {"name": "small", "jobs": 3, "machines": 2,
            "operations": [[(1, 2), (0, 1)], [(1, 6), (0, 2)], [(1, 1), (0, 6)]]}


def time_slot_schedule(chromosome):
    occupied = [set(), set()]
    ready, steps = [0] * 3, [0] * 3
    schedule = []
    for job in chromosome:
        step = steps[job]
        machine, duration = INSTANCE["operations"][job][step]
        start = ready[job]
        while occupied[machine].intersection(range(start, start + duration)):
            start += 1
        end = start + duration
        occupied[machine].update(range(start, end))
        ready[job], steps[job] = end, step + 1
        schedule.append(dict(job=job, step=step, machine=machine, start=start, end=end))
    return max(ready), schedule


def neighbor(chromosome, move, a, b):
    result = list(chromosome)
    if move == "insert":
        result.insert(b, result.pop(a))
    else:
        result[a], result[b] = result[b], result[a]
    return tuple(result)


@unittest.skipUnless(shutil.which("g++"), "C++17のコンパイラが見つかりません")
class NeighborhoodTests(unittest.TestCase):
    def test_every_chromosome_and_reported_move(self):
        table = {c: time_slot_schedule(c) for c in set(permutations((0, 0, 1, 1, 2, 2)))}
        optimum = min(score for score, _ in table.values())
        self.assertEqual((len(table), optimum), (90, 10))
        nonoptimal_local = insert_only = equal_end_insert = False
        with tempfile.TemporaryDirectory() as directory:
            exe, _ = build_checker(Path(directory))
            for c, (score, schedule) in table.items():
                checked = check_chromosome(exe, INSTANCE, c, score, optimum, schedule)
                improves, counts = {}, {}
                for move in ("swap", "insert"):
                    moves = [neighbor(c, move, a, b) for a in range(len(c)) for b in range(len(c))
                             if (a < b if move == "swap" else a != b)]
                    if move == "insert":
                        solver_moves = {neighbor(c, move, a, b) for a in range(len(c)) for b in range(len(c))
                                        if c[a] != c[b]}
                        self.assertEqual(set(moves) - {c}, solver_moves)
                    counts[move] = sum(n != c for n in moves)
                    improves[move] = any(table[n][0] < score for n in moves)
                self.assertEqual(checked["local_optimum"], not any(improves.values()))
                if checked["local_optimum"]:
                    self.assertIsNone(checked["witness"])
                    self.assertEqual((checked["swap_evaluations"], checked["insert_evaluations"]),
                                     (counts["swap"], counts["insert"]))
                    nonoptimal_local |= score != optimum
                    equal_end_insert |= any(c[a] == c[b] and neighbor(c, "insert", a, b) != c
                                            for a in range(len(c)) for b in range(len(c)))
                else:
                    w = checked["witness"]
                    self.assertLess(w["makespan"], score)
                    self.assertEqual(table[neighbor(c, w["move"], w["from"], w["to"])][0], w["makespan"])
                    insert_only |= improves["insert"] and not improves["swap"]
            c = next(iter(table))
            score, schedule = table[c]
            with self.assertRaisesRegex(ValueError, "復号値"):
                check_chromosome(exe, INSTANCE, c, score + 1, optimum, schedule)
        self.assertTrue(nonoptimal_local and insert_only and equal_end_insert)


if __name__ == "__main__":
    unittest.main()
