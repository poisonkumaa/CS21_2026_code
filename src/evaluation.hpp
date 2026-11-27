#pragma once

#include "model.hpp"

namespace jssp {

// Standard JSSP only: positive durations, and one visit to each machine per job.
// Throws std::invalid_argument for invalid input. The total processing time must
// fit in numeric_limits<Time>::max() / 4, leaving room for subsequent arithmetic.
void validate_instance(const Instance& instance);

// Requires an instance already accepted by validate_instance(). The chromosome
// is checked on every call; invalid job IDs or occurrence counts throw
// std::invalid_argument. Operations are inserted into the earliest available
// machine interval after their job predecessor finishes. The resulting schedule
// is feasible and indexed by job * instance.machines + step.
Individual decode(const Instance& instance, const std::vector<int>& chromosome);

// Returns an empty string if valid, otherwise a human-readable reason. Checks
// the schedule itself, independently of the chromosome or vector element order.
// Also reports invalid instances rather than throwing for invalid input.
std::string validate_schedule(const Instance& instance, const Individual& individual);

// Mean binary entropy of machine/job-pair ordering across the population.
// Uses log2, so the result is in [0, 1]. Empty populations throw; one-job
// instances return 0. Invalid instances or schedules throw std::invalid_argument.
// This measures processing-order diversity, not differences in idle times or
// distinct chromosomes that decode to the same processing orders.
double normalized_entropy(const Instance& instance,
                          const std::vector<Individual>& population);

// Machine/job-pair order of one feasible decoded individual, in the same
// machine, first-job, second-job order as normalized_entropy().
std::vector<unsigned char> machine_order_bits(const Instance& instance,
                                             const Individual& individual);

// Maximum job workload / machine workload; a valid makespan lower bound.
Time lower_bound(const Instance& instance);

}  // namespace jssp
