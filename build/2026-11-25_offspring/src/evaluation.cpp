#include "evaluation.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <string>
#include <utility>

namespace jssp {
namespace {

std::size_t operation_count(const Instance& instance) {
    return static_cast<std::size_t>(instance.jobs) *
           static_cast<std::size_t>(instance.machines);
}

std::size_t operation_index(const Instance& instance, int job, int step) {
    return static_cast<std::size_t>(job) *
               static_cast<std::size_t>(instance.machines) +
           static_cast<std::size_t>(step);
}

std::string location(int job, int step) {
    return "ジョブ " + std::to_string(job) + "、工程 " + std::to_string(step);
}

// The public entry points validate the instance once before using this helper.
std::string validate_schedule_impl(const Instance& instance,
                                   const Individual& individual) {
    const std::size_t count = operation_count(instance);
    if (individual.schedule.size() != count) {
        return "スケジュールには全工程を重複なく1回ずつ含めてください。";
    }

    std::vector<const ScheduledOperation*> by_operation(count, nullptr);
    std::vector<std::vector<const ScheduledOperation*>> by_machine(
        static_cast<std::size_t>(instance.machines));
    Time makespan = 0;
    for (const ScheduledOperation& scheduled : individual.schedule) {
        if (scheduled.job < 0 || scheduled.job >= instance.jobs ||
            scheduled.step < 0 || scheduled.step >= instance.machines) {
            return "スケジュールのジョブ番号または工程番号が範囲外です。";
        }
        const std::size_t index = operation_index(instance, scheduled.job, scheduled.step);
        if (by_operation[index] != nullptr) {
            return "工程が重複しています: " + location(scheduled.job, scheduled.step);
        }
        const Operation& operation = instance.operations[scheduled.job][scheduled.step];
        if (scheduled.machine != operation.machine) {
            return "指定された機械と一致しません: " + location(scheduled.job, scheduled.step);
        }
        if (scheduled.start < 0 || scheduled.end < scheduled.start) {
            return "開始時刻または終了時刻が不正です: " + location(scheduled.job, scheduled.step);
        }
        if (scheduled.end - scheduled.start != operation.duration) {
            return "処理時間が問題の指定と一致しません: " + location(scheduled.job, scheduled.step);
        }
        by_operation[index] = &scheduled;
        by_machine[scheduled.machine].push_back(&scheduled);
        makespan = std::max(makespan, scheduled.end);
    }

    // The size and uniqueness checks above ensure no entry can be missing.
    for (int job = 0; job < instance.jobs; ++job) {
        for (int step = 1; step < instance.machines; ++step) {
            const auto* previous = by_operation[operation_index(instance, job, step - 1)];
            const auto* current = by_operation[operation_index(instance, job, step)];
            if (previous->end > current->start) {
                return "ジョブの先行制約に違反しています: " + location(job, step);
            }
        }
    }

    for (int machine = 0; machine < instance.machines; ++machine) {
        auto& operations = by_machine[machine];
        std::sort(operations.begin(), operations.end(),
                  [](const ScheduledOperation* left, const ScheduledOperation* right) {
                      return left->start < right->start;
                  });
        for (std::size_t i = 1; i < operations.size(); ++i) {
            if (operations[i - 1]->end > operations[i]->start) {
                return "同じ機械で処理時間が重複しています。機械番号: " + std::to_string(machine);
            }
        }
    }

    if (individual.makespan != makespan) {
        return "メイクスパンが全工程の最終終了時刻と一致しません。";
    }
    return {};
}

}  // namespace

void validate_instance(const Instance& instance) {
    if (instance.jobs <= 0 || instance.machines <= 0) {
        throw std::invalid_argument("ジョブ数と機械数は1以上にしてください。");
    }
    const auto jobs = static_cast<std::size_t>(instance.jobs);
    const auto machines = static_cast<std::size_t>(instance.machines);
    if (jobs > std::numeric_limits<std::size_t>::max() / machines) {
        throw std::invalid_argument("工程数が対応可能な大きさを超えています。");
    }
    if (instance.operations.size() != jobs) {
        throw std::invalid_argument("工程データのジョブ数が指定と一致しません。");
    }

    const Time limit = std::numeric_limits<Time>::max() / 4;
    Time total = 0;
    for (int job = 0; job < instance.jobs; ++job) {
        const auto& operations = instance.operations[job];
        if (operations.size() != machines) {
            throw std::invalid_argument("各ジョブは各機械で1回ずつ処理する必要があります。");
        }
        std::vector<bool> seen(machines, false);
        for (int step = 0; step < instance.machines; ++step) {
            const Operation& operation = operations[step];
            if (operation.machine < 0 || operation.machine >= instance.machines) {
                throw std::invalid_argument("機械番号が範囲外です: " + location(job, step));
            }
            if (seen[operation.machine]) {
                throw std::invalid_argument("同じジョブが同じ機械を複数回使用しています: " +
                                            location(job, step));
            }
            seen[operation.machine] = true;
            if (operation.duration <= 0) {
                throw std::invalid_argument("処理時間は1以上にしてください。");
            }
            if (operation.duration > limit - total) {
                throw std::invalid_argument("処理時間の合計が対応可能な上限を超えています。");
            }
            total += operation.duration;
        }
    }
}

Individual decode(const Instance& instance, const std::vector<int>& chromosome) {
    // The instance is immutable during search and has already been validated.
    if (instance.jobs <= 0 || instance.machines <= 0 ||
        chromosome.size() != operation_count(instance)) {
        throw std::invalid_argument("染色体の長さはジョブ数×機械数と一致させてください。");
    }

    Individual result;
    result.chromosome = chromosome;
    result.schedule.resize(chromosome.size());
    std::vector<int> next_step(static_cast<std::size_t>(instance.jobs), 0);
    std::vector<Time> job_ready(static_cast<std::size_t>(instance.jobs), 0);
    std::vector<std::vector<std::size_t>> machine_operations(
        static_cast<std::size_t>(instance.machines));
    for (auto& operations : machine_operations) {
        operations.reserve(static_cast<std::size_t>(instance.jobs));
    }

    for (int job : chromosome) {
        if (job < 0 || job >= instance.jobs) {
            throw std::invalid_argument("染色体に範囲外のジョブ番号が含まれています。");
        }
        const int step = next_step[job];
        if (step >= instance.machines) {
            throw std::invalid_argument("染色体で同じジョブの出現回数が機械数を超えています。");
        }
        ++next_step[job];

        const Operation& operation = instance.operations[job][step];
        auto& machine_order = machine_operations[operation.machine];
        Time start = job_ready[job];
        std::size_t insertion = 0;
        for (; insertion < machine_order.size(); ++insertion) {
            const auto& occupied = result.schedule[machine_order[insertion]];
            if (start <= occupied.start && operation.duration <= occupied.start - start) {
                break;
            }
            start = std::max(start, occupied.end);
        }

        const Time end = start + operation.duration;
        const std::size_t index = operation_index(instance, job, step);
        result.schedule[index] = {job, step, operation.machine, start, end};
        machine_order.insert(machine_order.begin() +
                                 static_cast<std::vector<std::size_t>::difference_type>(insertion),
                             index);
        job_ready[job] = end;
        result.makespan = std::max(result.makespan, end);
    }
    // Every job appears exactly machines times: the length is fixed, and no
    // individual job was allowed to occur more often.
    return result;
}

std::string validate_schedule(const Instance& instance, const Individual& individual) {
    try {
        validate_instance(instance);
    } catch (const std::invalid_argument& error) {
        return std::string("問題データが不正です: ") + error.what();
    }
    return validate_schedule_impl(instance, individual);
}

static std::vector<Time> machine_job_starts(const Instance& instance, const Individual& individual) {
    std::vector<Time> starts(operation_count(instance));
    for (const ScheduledOperation& operation : individual.schedule) {
        starts[static_cast<std::size_t>(operation.machine) * instance.jobs + operation.job] = operation.start;
    }
    return starts;
}

std::vector<unsigned char> machine_order_bits(const Instance& instance, const Individual& individual) {
    const auto starts = machine_job_starts(instance, individual);
    std::vector<unsigned char> bits;
    bits.reserve(static_cast<std::size_t>(instance.machines) * instance.jobs * (instance.jobs - 1) / 2);
    for (int machine = 0; machine < instance.machines; ++machine) {
        const std::size_t base = static_cast<std::size_t>(machine) * instance.jobs;
        for (int first = 0; first < instance.jobs; ++first) {
            for (int second = first + 1; second < instance.jobs; ++second) {
                bits.push_back(starts[base + first] < starts[base + second]);
            }
        }
    }
    return bits;
}

double normalized_entropy(const Instance& instance,
                          const std::vector<Individual>& population) {
    validate_instance(instance);
    if (population.empty()) {
        throw std::invalid_argument("エントロピーの計算には1個体以上の個体群が必要です。");
    }

    // Keep one start time per machine and job. Positive durations and validated
    // feasibility mean start-time comparison gives an unambiguous machine order.
    std::vector<std::vector<Time>> starts;
    starts.reserve(population.size());
    for (const Individual& individual : population) {
        const std::string error = validate_schedule_impl(instance, individual);
        if (!error.empty()) {
            throw std::invalid_argument("実行不可能なスケジュールのエントロピーは計算できません: " + error);
        }
        starts.push_back(machine_job_starts(instance, individual));
    }
    if (instance.jobs == 1 || population.size() == 1) {
        return 0.0;
    }

    long double entropy_sum = 0.0L;
    const long double population_size = static_cast<long double>(population.size());
    for (int machine = 0; machine < instance.machines; ++machine) {
        const std::size_t base = static_cast<std::size_t>(machine) *
                                 static_cast<std::size_t>(instance.jobs);
        for (int first = 0; first < instance.jobs; ++first) {
            for (int second = first + 1; second < instance.jobs; ++second) {
                std::size_t before = 0;
                for (const auto& individual_starts : starts) {
                    if (individual_starts[base + static_cast<std::size_t>(first)] <
                        individual_starts[base + static_cast<std::size_t>(second)]) {
                        ++before;
                    }
                }
                // Includes the 0 * log(0) limiting value without evaluating log(0).
                if (before != 0 && before != population.size()) {
                    const long double p = static_cast<long double>(before) / population_size;
                    const long double q = 1.0L - p;
                    entropy_sum -= p * std::log2(p) + q * std::log2(q);
                }
            }
        }
    }

    const long double pair_count = static_cast<long double>(instance.machines) *
                                   static_cast<long double>(instance.jobs) *
                                   static_cast<long double>(instance.jobs - 1) / 2.0L;
    const double entropy = static_cast<double>(entropy_sum / pair_count);
    return std::max(0.0, std::min(1.0, entropy));
}

Time lower_bound(const Instance& instance) {
    validate_instance(instance);
    Time bound = 0;
    std::vector<Time> machine_load(static_cast<std::size_t>(instance.machines), 0);
    for (const auto& job : instance.operations) {
        Time job_load = 0;
        for (const Operation& operation : job) {
            job_load += operation.duration;
            machine_load[operation.machine] += operation.duration;
        }
        bound = std::max(bound, job_load);
    }
    for (Time load : machine_load) {
        bound = std::max(bound, load);
    }
    return bound;
}

}  // namespace jssp
