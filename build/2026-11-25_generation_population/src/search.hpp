#pragma once

#include "model.hpp"
#include <nlohmann/json.hpp>

#include <cstdint>
#include <string>
#include <vector>

namespace jssp {

struct SearchConfig {
    std::string method = "ga_entropy_sa";
    int population_size = 40;
    int elite_count = 2;
    std::string elite_selection = "fitness";
    int elite_band_size = 4;
    int initial_candidates = 40;
    int archive_size = 8;
    int active_chains = 4;
    int sa_chunk_evaluations = 100;
    int chain_lifetime_evaluations = 2000;
    int archive_band_size = 4;
    std::string initial_archive_selection = "band_entropy";
    std::string archive_selection = "band_entropy";
    std::string archive_update_rule = "band_whole_v1";
    std::string archive_policy_schedule;
    bool pool_debug_snapshots = false;
    bool pool_compact_log = false;
    int tournament_size = 3;
    double crossover_rate = 0.9;
    double mutation_rate = 0.2;
    // Zero generations evaluates only the initial population. Zero evaluations
    // or seconds means that particular budget does not impose a limit.
    int max_generations = 200;
    std::int64_t max_evaluations = 20000;
    double time_limit_seconds = 0.0;
    double entropy_threshold = 0.35;
    int stagnation_generations = 10;
    int sa_interval = 10;
    int sa_iterations = 200;
    int sa_target_count = 1;
    double sa_initial_temperature = 10.0;
    double sa_cooling = 0.98;
    double sa_min_temperature = 0.01;
    int log_interval = 1;
    bool stop_at_lower_bound = false;
    bool log_best_improvements = false;
    bool log_improvement_details = false;
    // For standalone SA, explicitly pin the evaluation at which cooling ends.
    // Zero retains the run-budget schedule.
    std::int64_t sa_cooling_evaluations = 0;
    std::int64_t plateau_min_evaluations = 0;
    std::int64_t plateau_patience_evaluations = 0;
};

struct BestImprovement {
    std::int64_t evaluations;
    Time makespan;
    double elapsed_seconds = 0.0;
    int chain_id = -1;
    std::string stage = {};
};

struct HistoryEntry {
    std::int64_t observed_population_sum = 0;
    int observed_population_size = 0;
    // Generation zero is initialization; incomplete generations are logged but
    // do not increase SearchResult::generations.
    int generation = 0;
    bool generation_complete = false;
    Time best_makespan = 0;
    double entropy_before_sa = 0.0;
    double entropy_after_sa = 0.0;
    bool sa_applied = false;
    int stagnation = 0;
    std::int64_t evaluations = 0;
    std::int64_t sa_evaluations = 0;
    double elapsed_seconds = 0.0;
    // Standalone SA records the accepted state and the temperature used for its proposal.
    Time current_makespan = 0;
    double sa_temperature = 0.0;
    double sa_progress = 0.0;
};

// Counts overlap: each predicate is measured at every completed-size GA
// population, before the method-specific decision and before its budget guard.
// Eligibility deliberately describes stagnation AND interval, even for methods
// that do not use these predicates. It is not a count of actual SA calls.
struct SATriggerCounts {
    std::int64_t total_decisions = 0;
    std::int64_t entropy_observed = 0;
    std::int64_t entropy_threshold_met = 0;
    std::int64_t stagnation_met = 0;
    std::int64_t interval_met = 0;
    std::int64_t stagnation_interval_eligible = 0;
    std::int64_t entropy_blocked_eligible = 0;
    std::int64_t entropy_unobserved_eligible = 0;
    std::int64_t selected_decisions = 0;
    std::int64_t started_decisions = 0;
};

// One event per individual annealed, without history log-interval sampling.
// All targets in a generation share the pre-batch trigger measurements; their
// fitness, evaluation counters and times refer to the individual call itself.
struct SAEvent {
    std::int64_t call_index = 0;
    int generation = 0;
    int target_index = 0;
    double entropy_before_sa = 0.0;
    int stagnation = 0;
    int generations_since_last_sa = 0;
    bool stagnation_condition_met = false;
    bool interval_condition_met = false;
    bool entropy_condition_met = false;
    Time individual_makespan_before = 0;
    Time individual_makespan_after = 0;
    Time current_makespan_after = 0;
    Time global_best_before = 0;
    Time global_best_after = 0;
    std::int64_t evaluations_before = 0;
    std::int64_t evaluations_after = 0;
    std::int64_t sa_evaluations_before = 0;
    std::int64_t sa_evaluations_after = 0;
    std::int64_t neighbor_evaluations = 0;
    std::int64_t accepted_moves = 0;
    std::int64_t accepted_improving_moves = 0;
    std::int64_t accepted_equal_moves = 0;
    std::int64_t accepted_worsening_moves = 0;
    std::int64_t local_best_improvements = 0;
    double initial_temperature = 0.0;
    double final_temperature = 0.0;
    double elapsed_seconds_before = 0.0;
    double elapsed_seconds_after = 0.0;
    double duration_seconds = 0.0;
    bool interrupted = false;
    std::string termination_reason;
};

struct SearchResult {
    nlohmann::json elite_pool;
    bool has_solution = false;
    Individual best;
    std::string termination_reason;
    int generations = 0;
    std::int64_t evaluations = 0;
    std::int64_t ga_evaluations = 0;
    std::int64_t sa_evaluations = 0;
    // One call is one individual annealed, not one batch of SA targets.
    std::int64_t sa_calls = 0;
    double elapsed_seconds = 0.0;
    double ga_seconds = 0.0;
    double sa_seconds = 0.0;
    std::vector<BestImprovement> best_improvements;
    std::int64_t elite_band_decisions = 0;
    std::int64_t elite_entropy_gains = 0;
    std::vector<HistoryEntry> history;
    SATriggerCounts trigger_counts;
    std::vector<SAEvent> sa_events;
};

void validate_config(const SearchConfig& config);
// Fixed-seed runs are reproducible within the same build when stopped by a
// deterministic budget. A time limit can interrupt before any feasible solution.
SearchResult search(const Instance& instance, const SearchConfig& config,
                    std::uint32_t seed);

}  // namespace jssp
