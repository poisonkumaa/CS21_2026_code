#pragma once
#include "model.hpp"
#include <iostream>
#include <vector>

namespace jssp {
// Read-only snapshot of the actual decoded schedules. No decoder, RNG or evaluator calls.
inline void snapshot_schedules(const std::vector<Individual>& population) {
    int slot = 0;
    for (const Individual& individual : population) {
        std::cerr << ++slot << ' ' << individual.makespan;
        for (const ScheduledOperation& op : individual.schedule) {
            std::cerr << ' ' << op.job << ' ' << op.step << ' ' << op.machine
                      << ' ' << op.start << ' ' << op.end;
        }
        std::cerr << '\n';
    }
}
} // namespace jssp
