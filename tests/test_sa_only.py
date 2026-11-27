"""CLI checks for standalone SA with one temperature schedule per trial."""

import math
import unittest

import test_solver as solver_fixture


class StandaloneSATests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        solver_fixture.SolverIntegrationTests.setUpClass.__func__(cls)

    setUp = solver_fixture.SolverIntegrationTests.setUp
    cleanup_temporary = solver_fixture.SolverIntegrationTests.cleanup_temporary
    config_file = solver_fixture.SolverIntegrationTests.config_file
    invoke = solver_fixture.SolverIntegrationTests.invoke
    invoke_arguments = solver_fixture.SolverIntegrationTests.invoke_arguments
    parse_json = solver_fixture.SolverIntegrationTests.parse_json
    assert_schedule = solver_fixture.SolverIntegrationTests.assert_schedule

    def solve(self, settings, *, instance=solver_fixture.FT06, seed=1729):
        process = self.invoke({"method": "sa", **settings}, seed=seed, instance=instance)
        self.assertEqual(process.returncode, 0, process.stderr)
        result = self.parse_json(process.stdout)
        self.assertEqual(result["method"], "sa")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["result"]["valid"])
        self.assert_schedule(result, instance)
        budget = result["budget"]
        self.assertEqual(budget["ga_evaluations"], 0)
        self.assertEqual(budget["ga_seconds"], 0)
        self.assertEqual(budget["sa_seconds"], budget["elapsed_seconds"])
        self.assertEqual(budget["sa_initial_evaluations"], 1)
        self.assertEqual(budget["evaluations"], budget["sa_evaluations"])
        self.assertEqual(budget["sa_calls"], len(result["sa_events"]))
        self.assertEqual(budget["sa_calls"], int(budget["evaluations"] > 1))
        self.assertEqual(1 + sum(e["neighbor_evaluations"] for e in result["sa_events"]),
                         budget["evaluations"])
        self.assertEqual(result["result"]["generations"], budget["evaluations"] - 1)
        self.assertEqual(result["history"][0]["evaluations"], 1)
        self.assertEqual(result["history"][-1]["evaluations"], budget["evaluations"])
        self.assertEqual(result["history"][-1]["best_makespan"], result["result"]["makespan"])
        for h in result["history"]:
            self.assertIsNone(h["entropy_before_sa"])
            self.assertIsNone(h["entropy_after_sa"])
            self.assertLessEqual(h["best_makespan"], h["current_makespan"])
            self.assertEqual(h["generation"], h["evaluations"] - 1)
        self.assertIsNone(result["history"][0]["sa_temperature"])
        self.assertIsNone(result["history"][0]["sa_progress"])
        self.assertEqual(result["diagnostics"]["cooling_schedule"], "geometric_budget")
        return result

    def assert_schedule_point(self, result, entry, expected_progress):
        self.assertAlmostEqual(entry["sa_progress"], expected_progress, places=12)
        cfg = result["config"]
        temperature = cfg["sa_initial_temperature"] * (
            cfg["sa_min_temperature"] / cfg["sa_initial_temperature"]
        ) ** expected_progress
        self.assertTrue(math.isclose(entry["sa_temperature"], temperature, rel_tol=1e-12))

    def test_single_cooling_schedule_spans_all_30000_evaluations(self):
        result = self.solve({"max_generations": 1000000, "max_evaluations": 30000,
                             "sa_iterations": 200, "log_interval": 100})
        self.assertEqual(result["result"]["termination_reason"], "evaluation_limit")
        event, = result["sa_events"]
        self.assertEqual(event["neighbor_evaluations"], 29999)
        self.assertEqual(event["evaluations_before"], 1)
        self.assertEqual(event["evaluations_after"], 30000)
        self.assertEqual(event["global_best_before"], result["history"][0]["current_makespan"])
        self.assertEqual(event["global_best_after"], result["result"]["makespan"])
        self.assertEqual(event["current_makespan_after"], result["history"][-1]["current_makespan"])
        self.assertEqual(event["termination_reason"], "evaluation_limit")
        self.assertIsNone(event["entropy_before_sa"])
        self.assertIsNone(event["entropy_condition_met"])
        self.assertAlmostEqual(event["initial_temperature"], result["config"]["sa_initial_temperature"])
        self.assertAlmostEqual(event["final_temperature"], result["config"]["sa_min_temperature"])
        self.assertIn(200, [h["generation"] for h in result["history"]])
        for h in result["history"][1:]:
            self.assert_schedule_point(result, h, (h["generation"] - 1) / 29998)
        self.assertTrue(all(count == 0 for count in result["diagnostics"]["trigger_counts"].values()))

    def test_same_seed_reproduces_trajectory_and_ignores_hybrid_settings(self):
        cfg = {"max_evaluations": 301, "max_generations": 1000, "sa_iterations": 200}
        first = self.solve(cfg, seed=71)
        repeated = self.solve(cfg, seed=71)
        self.assertEqual(solver_fixture.without_timings(first), solver_fixture.without_timings(repeated))
        changed = self.solve({
            **cfg, "population_size": 40, "elite_count": 7, "tournament_size": 13,
            "crossover_rate": 0, "mutation_rate": 0, "sa_target_count": 3,
            "sa_interval": 100, "entropy_threshold": 0, "stagnation_generations": 99,
            "sa_iterations": 0, "sa_cooling": 0.001,
        }, seed=71)
        for key in ("budget", "history", "sa_events", "chromosome", "schedule", "result"):
            self.assertEqual(solver_fixture.without_timings(first[key]),
                             solver_fixture.without_timings(changed[key]))

    def test_initial_solution_only_and_seeded_shuffle(self):
        for settings, reason in [({"max_evaluations": 1}, "evaluation_limit"),
                                 ({"max_generations": 0}, "generation_limit")]:
            with self.subTest(settings=settings):
                result = self.solve(settings)
                self.assertEqual(result["budget"]["evaluations"], 1)
                self.assertEqual(result["result"]["generations"], 0)
                self.assertEqual(result["result"]["termination_reason"], reason)
        other = self.solve({"max_generations": 0}, seed=7)
        self.assertNotEqual(result["chromosome"], other["chromosome"])

    def test_generation_horizon_and_one_neighbor_boundary(self):
        for evaluations in (0, 100):
            with self.subTest(max_evaluations=evaluations):
                result = self.solve({"max_generations": 3, "max_evaluations": evaluations,
                                     "sa_initial_temperature": 16, "sa_min_temperature": 1})
                self.assertEqual(result["result"]["termination_reason"], "generation_limit")
                self.assertEqual(result["budget"]["evaluations"], 4)
                for expected, h in zip([0, 0.5, 1], result["history"][1:], strict=True):
                    self.assert_schedule_point(result, h, expected)
        single = self.solve({"max_evaluations": 2, "sa_initial_temperature": 16})
        self.assert_schedule_point(single, single["history"][-1], 0.0)
        self.assertEqual(single["sa_events"][0]["final_temperature"], 16)

    def test_current_solution_is_carried_between_moves(self):
        result = self.solve({"max_generations": 601, "sa_initial_temperature": 1000000,
                             "sa_min_temperature": 1000000, "log_interval": 1}, seed=23)
        history = result["history"]
        self.assertEqual(len(history), 602)
        self.assertTrue(any(h["current_makespan"] > h["best_makespan"] for h in history))
        # Compare the event's accepted move counts with differences between
        # successive *current* solutions, including the old 200-step boundaries.
        differences = [b["current_makespan"] - a["current_makespan"] for a, b in zip(history, history[1:])]
        event, = result["sa_events"]
        self.assertGreater(event["accepted_worsening_moves"], 0)
        self.assertEqual(sum(d > 0 for d in differences), event["accepted_worsening_moves"])
        self.assertEqual(sum(d < 0 for d in differences), event["accepted_improving_moves"])
        self.assertEqual(min(h["current_makespan"] for h in history), result["result"]["makespan"])

    def test_one_job_and_optional_lower_bound(self):
        instance = self.work / "one_job.txt"
        instance.write_text("1 2\n0 2 1 3\n", encoding="utf-8")
        for stop, reason in [(False, "no_neighbor"), (True, "lower_bound")]:
            with self.subTest(stop=stop):
                result = self.solve({"stop_at_lower_bound": stop}, instance=instance)
                self.assertEqual(result["result"]["termination_reason"], reason)
                self.assertEqual(result["result"]["makespan"], 5)
                self.assertEqual(result["budget"]["evaluations"], 1)

    def test_time_budget_drives_cooling_and_terminates_search(self):
        limit = 0.2
        cap = 1000000000
        process = self.invoke({"method": "sa", "max_generations": cap, "max_evaluations": 0,
                               "time_limit_seconds": limit, "log_interval": 1000})
        result = self.parse_json(process.stdout)
        self.assertEqual(result["result"]["termination_reason"], "time_limit")
        self.assertGreaterEqual(result["budget"]["elapsed_seconds"], limit)
        self.assertEqual(result["budget"]["ga_evaluations"], 0)
        if result["status"] == "no_solution":
            # An OS pause can use the budget before the initial evaluation.
            self.assertEqual(process.returncode, 3)
            self.assertEqual(result["budget"]["evaluations"], 0)
            return
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assert_schedule(result, solver_fixture.FT06)
        history = result["history"]
        for previous, entry in zip(history, history[1:]):
            # The temperature is chosen after the previous record and before
            # this one. The allowable range remains valid across OS pauses.
            iteration_fraction = (entry["generation"] - 1) / (cap - 1)
            earliest = min(1, max(iteration_fraction, previous["elapsed_seconds"] / limit))
            latest = min(1, max(iteration_fraction, entry["elapsed_seconds"] / limit))
            self.assertGreaterEqual(entry["sa_progress"] + 1e-12, earliest)
            self.assertLessEqual(entry["sa_progress"] - 1e-12, latest)
            self.assert_schedule_point(result, entry, entry["sa_progress"])
        if len(history) > 1:
            self.assertEqual(result["budget"]["sa_calls"], 1)
            self.assertEqual(result["sa_events"][0]["final_temperature"], history[-1]["sa_temperature"])
