#pragma once

#include "model.hpp"

#include <cstdint>
#include <string>
#include <vector>

namespace jssp {

struct SearchConfig {
    std::string method = "ga_entropy_sa";
    int population_size = 40;
    int elite_count = 2;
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
};

struct HistoryEntry {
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
};

struct SearchResult {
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
    std::vector<HistoryEntry> history;
};

void validate_config(const SearchConfig& config);
// Fixed-seed runs are reproducible within the same build when stopped by a
// deterministic budget. A time limit can interrupt before any feasible solution.
SearchResult search(const Instance& instance, const SearchConfig& config,
                    std::uint32_t seed);

}  // namespace jssp
