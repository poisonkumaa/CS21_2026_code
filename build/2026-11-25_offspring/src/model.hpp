#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace jssp {

using Time = std::int64_t;

struct Operation {
    int machine = 0;
    Time duration = 0;
};

struct Instance {
    std::string name;
    int jobs = 0;
    int machines = 0;
    // operations[job][step], in the prescribed processing order.
    std::vector<std::vector<Operation>> operations;
};

struct ScheduledOperation {
    int job = 0;
    int step = 0;
    int machine = 0;
    Time start = 0;
    Time end = 0;
};

struct Individual {
    // Each job occurs exactly machines times; occurrence k selects its step k.
    std::vector<int> chromosome;
    // decode() stores operation (job, step) at job * machines + step.
    std::vector<ScheduledOperation> schedule;
    int birth_slot = -1;
    bool birth_slot_improved = false;
    Time makespan = 0;
};

}  // namespace jssp
