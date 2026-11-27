"""Integration checks for complete SA diagnostics and the stagnation ablation.

Build the solver first, or set JSSP_EXE. These tests use evaluation/generation
limits so wall-clock noise cannot change their expected search trajectories.
"""

import unittest

import test_solver as solver_fixture


def without_measured_seconds(value):
    """Drop timing observations while keeping counters and search outcomes."""
    if isinstance(value, dict):
        return {key: without_measured_seconds(item) for key, item in value.items()
                if "seconds" not in key}
    if isinstance(value, list):
        return [without_measured_seconds(item) for item in value]
    return value


class SAEventsIntegrationTests(unittest.TestCase):
    # Reuse the existing executable/temporary-directory/schedule fixture without
    # inheriting its test methods and running those integration tests twice.
    @classmethod
    def setUpClass(cls):
        solver_fixture.SolverIntegrationTests.setUpClass.__func__(cls)

    setUp = solver_fixture.SolverIntegrationTests.setUp
    cleanup_temporary = solver_fixture.SolverIntegrationTests.cleanup_temporary
    config_file = solver_fixture.SolverIntegrationTests.config_file
    invoke = solver_fixture.SolverIntegrationTests.invoke
    invoke_arguments = solver_fixture.SolverIntegrationTests.invoke_arguments
    parse_json = solver_fixture.SolverIntegrationTests.parse_json
    successful = solver_fixture.SolverIntegrationTests.successful
    assert_schedule = solver_fixture.SolverIntegrationTests.assert_schedule

    def assert_event_consistency(self, result):
        events = result["sa_events"]
        budget = result["budget"]
        self.assertEqual(len(events), budget["sa_calls"])
        self.assertEqual(sum(event["neighbor_evaluations"] for event in events),
                         budget["sa_evaluations"])
        self.assertAlmostEqual(sum(event["duration_seconds"] for event in events),
                               budget["sa_seconds"], places=12)
        counts = result["diagnostics"]["trigger_counts"]
        self.assertEqual(result["diagnostics"]["schema_version"], 1)
        self.assertEqual(counts["started_decisions"], len({event["generation"] for event in events}))
        self.assertLessEqual(counts["started_decisions"], counts["selected_decisions"])
        self.assertLessEqual(counts["selected_decisions"], counts["total_decisions"])
        self.assertLessEqual(counts["entropy_threshold_met"], counts["entropy_observed"])
        self.assertLessEqual(counts["entropy_observed"], counts["total_decisions"])
        self.assertLessEqual(counts["entropy_blocked_eligible"] + counts["entropy_unobserved_eligible"],
                             counts["stagnation_interval_eligible"])
        for count in counts.values():
            self.assertIs(type(count), int)
            self.assertGreaterEqual(count, 0)
            self.assertLessEqual(count, counts["total_decisions"])

        previous_event = None
        for index, event in enumerate(events, start=1):
            with self.subTest(call=index):
                self.assertEqual(event["call_index"], index)
                self.assertGreaterEqual(event["generation"], 1)
                self.assertGreaterEqual(event["target_index"], 0)
                self.assertLess(event["target_index"], result["config"]["sa_target_count"])
                self.assertEqual(event["neighbor_evaluations"],
                                 event["evaluations_after"] - event["evaluations_before"])
                self.assertEqual(event["neighbor_evaluations"],
                                 event["sa_evaluations_after"] - event["sa_evaluations_before"])
                self.assertEqual(event["accepted_moves"], sum(event[field] for field in (
                    "accepted_improving_moves", "accepted_equal_moves", "accepted_worsening_moves")))
                self.assertLessEqual(event["accepted_moves"], event["neighbor_evaluations"])
                self.assertLessEqual(event["local_best_improvements"], event["accepted_improving_moves"])
                self.assertLessEqual(event["individual_makespan_after"], event["individual_makespan_before"])
                self.assertLessEqual(event["individual_makespan_after"], event["current_makespan_after"])
                self.assertLessEqual(event["global_best_before"], event["individual_makespan_before"])
                self.assertLessEqual(event["global_best_after"], event["individual_makespan_after"])
                self.assertLessEqual(event["global_best_after"], event["global_best_before"])
                self.assertEqual(event["local_best_improvements"] > 0,
                                 event["individual_makespan_after"] < event["individual_makespan_before"])
                self.assertGreater(event["initial_temperature"], 0)
                self.assertGreater(event["final_temperature"], 0)
                self.assertLessEqual(event["final_temperature"], event["initial_temperature"])
                self.assertGreaterEqual(event["duration_seconds"], 0)
                self.assertGreaterEqual(event["elapsed_seconds_before"], 0)
                self.assertGreaterEqual(event["elapsed_seconds_after"], event["elapsed_seconds_before"])
                self.assertLessEqual(event["elapsed_seconds_after"], budget["elapsed_seconds"])
                for field in ("neighbor_evaluations", "accepted_moves", "accepted_improving_moves",
                              "accepted_equal_moves", "accepted_worsening_moves", "local_best_improvements"):
                    self.assertIs(type(event[field]), int)
                    self.assertGreaterEqual(event[field], 0)
                if previous_event is not None:
                    self.assertGreaterEqual(event["evaluations_before"], previous_event["evaluations_after"])
                    self.assertEqual(event["sa_evaluations_before"], previous_event["sa_evaluations_after"])
                    self.assertLessEqual(event["global_best_before"], previous_event["global_best_after"])
                previous_event = event

    def test_threshold_one_matches_stagnation_ablation_at_fixed_seed(self):
        common = {"max_generations": 16, "sa_interval": 2, "stagnation_generations": 2,
                  "entropy_threshold": 1, "sa_iterations": 12, "log_interval": 5}
        entropy = self.successful(self.invoke({**common, "method": "ga_entropy_sa"}, seed=73))
        stagnation = self.successful(self.invoke({**common, "method": "ga_stagnation_sa"}, seed=73))
        self.assertGreater(entropy["budget"]["sa_calls"], 0)
        for result in (entropy, stagnation):
            self.assert_event_consistency(result)
        for field in ("chromosome", "schedule", "result", "budget", "history", "sa_events"):
            with self.subTest(field=field):
                self.assertEqual(without_measured_seconds(entropy[field]),
                                 without_measured_seconds(stagnation[field]))
        self.assertEqual(entropy["diagnostics"]["trigger_counts"],
                         stagnation["diagnostics"]["trigger_counts"])

    def test_all_target_events_are_preserved_independently_of_history_interval(self):
        config = {"method": "ga_periodic_sa", "max_generations": 5,
                  "sa_target_count": 2, "sa_iterations": 20,
                  "sa_initial_temperature": 1000000, "sa_cooling": 1}
        dense = self.successful(self.invoke({**config, "log_interval": 1}))
        sparse = self.successful(self.invoke({**config, "log_interval": 100}))
        self.assertLess(len(sparse["history"]), len(dense["history"]))
        for result in (dense, sparse):
            self.assert_event_consistency(result)
            self.assertEqual([(event["generation"], event["target_index"]) for event in result["sa_events"]],
                             [(generation, target) for generation in range(1, 6) for target in range(2)])
            self.assertEqual(result["diagnostics"]["trigger_counts"]["total_decisions"], 5)
            self.assertEqual(result["diagnostics"]["trigger_counts"]["started_decisions"], 5)
            self.assertTrue(all(not event["interrupted"] and event["termination_reason"] == "iteration_limit"
                                for event in result["sa_events"]))
            self.assertGreater(sum(event["accepted_improving_moves"] for event in result["sa_events"]), 0)
            self.assertGreater(sum(event["accepted_worsening_moves"] for event in result["sa_events"]), 0)
            for offset in range(0, len(result["sa_events"]), 2):
                first, second = result["sa_events"][offset:offset + 2]
                for field in ("entropy_before_sa", "stagnation", "generations_since_last_sa",
                              "stagnation_condition_met", "interval_condition_met", "entropy_condition_met"):
                    self.assertEqual(first[field], second[field])
        for field in ("chromosome", "schedule", "result", "budget", "sa_events"):
            self.assertEqual(without_measured_seconds(dense[field]), without_measured_seconds(sparse[field]))
        self.assertEqual(dense["diagnostics"]["trigger_counts"], sparse["diagnostics"]["trigger_counts"])

    def test_evaluation_limit_separates_decisions_from_started_and_partial_calls(self):
        # Population 4 + 3 offspring: the first SA starts after evaluation 7.
        for limit, decisions, calls in ((2, 0, 0), (5, 0, 0), (7, 1, 0), (8, 1, 1)):
            with self.subTest(limit=limit):
                result = self.successful(self.invoke({"method": "ga_periodic_sa", "population_size": 4,
                                                      "max_evaluations": limit, "log_interval": 100}))
                self.assert_event_consistency(result)
                self.assertEqual(result["budget"]["evaluations"], limit)
                self.assertEqual(result["diagnostics"]["trigger_counts"]["total_decisions"], decisions)
                self.assertEqual(result["diagnostics"]["trigger_counts"]["selected_decisions"], decisions)
                self.assertEqual(result["diagnostics"]["trigger_counts"]["started_decisions"], calls)
                self.assertEqual(len(result["sa_events"]), calls)
                if calls:
                    event = result["sa_events"][0]
                    self.assertEqual(event["evaluations_before"], 7)
                    self.assertEqual(event["neighbor_evaluations"], 1)
                    self.assertTrue(event["interrupted"])
                    self.assertEqual(event["termination_reason"], "evaluation_limit")

    def test_entropy_gate_can_block_an_otherwise_eligible_stagnation_call(self):
        config = {"population_size": 16, "max_generations": 1, "entropy_threshold": 0,
                  "stagnation_generations": 0, "sa_interval": 1,
                  "crossover_rate": 1, "mutation_rate": 1}
        entropy = self.successful(self.invoke({**config, "method": "ga_entropy_sa"}))
        stagnation = self.successful(self.invoke({**config, "method": "ga_stagnation_sa"}))
        for result in (entropy, stagnation):
            self.assert_event_consistency(result)
            counts = result["diagnostics"]["trigger_counts"]
            self.assertEqual(counts["total_decisions"], 1)
            self.assertEqual(counts["entropy_observed"], 1)
            self.assertEqual(counts["stagnation_interval_eligible"], 1)
            self.assertEqual(counts["entropy_blocked_eligible"], 1)
            self.assertEqual(counts["entropy_threshold_met"], 0)
            self.assertEqual(counts["entropy_unobserved_eligible"], 0)
        self.assertEqual(entropy["sa_events"], [])
        self.assertEqual(entropy["diagnostics"]["trigger_counts"]["selected_decisions"], 0)
        self.assertEqual(len(stagnation["sa_events"]), 1)
        self.assertFalse(stagnation["sa_events"][0]["entropy_condition_met"])
        self.assertGreater(stagnation["sa_events"][0]["entropy_before_sa"], 0)
        self.assertEqual(stagnation["diagnostics"]["trigger_counts"]["selected_decisions"], 1)

    def test_equal_quality_neighbors_are_accepted_without_false_improvements(self):
        instance = self.work / "equal_makespans.txt"
        instance.write_text("3 1\n0 1\n0 1\n0 1\n", encoding="utf-8")
        result = self.successful(self.invoke({"method": "ga_periodic_sa", "max_generations": 2,
                                              "sa_iterations": 9}, instance=instance), instance=instance)
        self.assert_event_consistency(result)
        self.assertEqual(result["budget"]["sa_evaluations"], 18)
        for event in result["sa_events"]:
            self.assertEqual(event["accepted_equal_moves"], event["neighbor_evaluations"])
            for field in ("accepted_improving_moves", "accepted_worsening_moves", "local_best_improvements"):
                self.assertEqual(event[field], 0)
            for field in ("individual_makespan_before", "individual_makespan_after", "current_makespan_after",
                          "global_best_before", "global_best_after"):
                self.assertEqual(event[field], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
