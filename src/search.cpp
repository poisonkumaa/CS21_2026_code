#include "search.hpp"

#include "evaluation.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <limits>
#include <random>
#include <stdexcept>
#include <utility>

namespace jssp {
namespace {

using Clock = std::chrono::steady_clock;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::invalid_argument(message);
    }
}

bool probability(double value) {
    return std::isfinite(value) && value >= 0.0 && value <= 1.0;
}

void order_by_fitness(std::vector<Individual>& population) {
    // Keep equal-fitness individuals in their original order for reproducibility.
    std::stable_sort(population.begin(), population.end(),
                     [](const Individual& a, const Individual& b) {
                         return a.makespan < b.makespan;
                     });
}

class SearchRunner {
public:
    SearchRunner(const Instance& instance, const SearchConfig& config,
                 std::uint32_t seed)
        : instance_(instance), config_(config), rng_(seed), started_(Clock::now()) {
        if (config_.stop_at_lower_bound) {
            lower_bound_ = lower_bound(instance_);
        }
    }

    SearchResult run() {
        initialize();
        const bool initialized =
            population_.size() == static_cast<std::size_t>(config_.population_size);
        if (!population_.empty()) {
            order_by_fitness(population_);
            entropy_ = measure_entropy(population_);
        }
        record(0, initialized, entropy_, entropy_, false, true);
        if (!initialized) {
            return finish(stop_reason());
        }

        while (result_.generations < config_.max_generations) {
            const std::string reason = stop_reason();
            if (!reason.empty()) {
                return finish(reason);
            }

            const int generation = result_.generations + 1;
            const Time previous_best = result_.best.makespan;
            std::vector<Individual> next;
            next.reserve(static_cast<std::size_t>(config_.population_size));
            for (int i = 0; i < config_.elite_count; ++i) {
                next.push_back(population_[static_cast<std::size_t>(i)]);
            }

            while (next.size() < static_cast<std::size_t>(config_.population_size)) {
                if (!stop_reason().empty()) {
                    break;
                }
                std::vector<int> chromosome = make_child();
                Individual child;
                if (!evaluate(chromosome, child, false)) {
                    break;
                }
                next.push_back(std::move(child));
            }

            if (next.size() != static_cast<std::size_t>(config_.population_size)) {
                // No partial population is committed. Its evaluated offspring
                // still contributed to the independent best-solution archive.
                record(generation, false, entropy_, entropy_, false, true);
                return finish(stop_reason());
            }

            order_by_fitness(next);
            const double before_sa = measure_entropy(next);
            bool interrupted = false;
            bool sa_applied = false;
            bool population_changed = false;

            if (should_apply_sa(generation, before_sa)) {
                for (int i = 0; i < config_.sa_target_count; ++i) {
                    if (!stop_reason().empty()) {
                        interrupted = true;
                        break;
                    }
                    ++result_.sa_calls;
                    sa_applied = true;
                    last_sa_generation_ = generation;
                    const auto sa_started = Clock::now();
                    SAOutcome outcome = anneal(next[static_cast<std::size_t>(i)]);
                    result_.sa_seconds +=
                        std::chrono::duration<double>(Clock::now() - sa_started).count();
                    if (outcome.best.makespan < next[static_cast<std::size_t>(i)].makespan) {
                        next[static_cast<std::size_t>(i)] = std::move(outcome.best);
                        population_changed = true;
                    }
                    if (!outcome.completed) {
                        interrupted = true;
                        break;
                    }
                }
            }

            const double after_sa = population_changed
                                        ? measure_entropy(next)
                                        : before_sa;
            order_by_fitness(next);
            population_ = std::move(next);
            entropy_ = after_sa;
            if (interrupted) {
                record(generation, false, before_sa, after_sa, sa_applied, true);
                return finish(stop_reason());
            }

            // Stagnation refers to whole completed generations, including SA.
            // The SA trigger above intentionally sees the preceding generation's value.
            stagnation_ = result_.best.makespan < previous_best ? 0 : stagnation_ + 1;
            result_.generations = generation;
            record(generation, true, before_sa, after_sa, sa_applied,
                   generation == config_.max_generations || !stop_reason().empty());
        }

        const std::string reason = stop_reason();
        return finish(reason.empty() ? "generation_limit" : reason);
    }

private:
    struct SAOutcome {
        Individual best;
        bool completed = true;
    };

    double elapsed() const {
        return std::chrono::duration<double>(Clock::now() - started_).count();
    }

    double measure_entropy(const std::vector<Individual>& population) const {
        // Do not start another expensive measurement after a time limit.
        // A measurement already in progress is indivisible in this prototype.
        if (config_.time_limit_seconds > 0.0 && elapsed() >= config_.time_limit_seconds) {
            return std::numeric_limits<double>::quiet_NaN(); // Written as JSON null.
        }
        return normalized_entropy(instance_, population);
    }

    std::string stop_reason() const {
        if (config_.stop_at_lower_bound && result_.has_solution &&
            result_.best.makespan <= lower_bound_) {
            return "lower_bound";
        }
        if (config_.max_evaluations > 0 &&
            result_.evaluations >= config_.max_evaluations) {
            return "evaluation_limit";
        }
        if (config_.time_limit_seconds > 0.0 &&
            elapsed() >= config_.time_limit_seconds) {
            return "time_limit";
        }
        return {};
    }

    bool evaluate(const std::vector<int>& chromosome, Individual& individual,
                  bool from_sa) {
        // Decode is one indivisible evaluation; check the shared budget before
        // every call. An evaluation already running may finish after a time limit.
        if (!stop_reason().empty()) {
            return false;
        }
        individual = decode(instance_, chromosome);
        ++result_.evaluations;
        if (from_sa) {
            ++result_.sa_evaluations;
        } else {
            ++result_.ga_evaluations;
        }
        if (!result_.has_solution || individual.makespan < result_.best.makespan) {
            result_.best = individual;
            result_.has_solution = true;
        }
        return true;
    }

    void initialize() {
        if (!stop_reason().empty()) {
            return;
        }
        std::vector<int> base;
        base.reserve(static_cast<std::size_t>(instance_.jobs) *
                     static_cast<std::size_t>(instance_.machines));
        for (int job = 0; job < instance_.jobs; ++job) {
            if (!stop_reason().empty()) {
                return;
            }
            base.insert(base.end(), static_cast<std::size_t>(instance_.machines), job);
        }
        population_.reserve(static_cast<std::size_t>(config_.population_size));
        for (int i = 0; i < config_.population_size; ++i) {
            if (!stop_reason().empty()) {
                return;
            }
            std::vector<int> chromosome = base;
            if (i > 0) {
                std::shuffle(chromosome.begin(), chromosome.end(), rng_);
            }
            Individual individual;
            if (!evaluate(chromosome, individual, false)) {
                return;
            }
            population_.push_back(std::move(individual));
        }
    }

    double random_unit() {
        return std::uniform_real_distribution<double>(0.0, 1.0)(rng_);
    }

    std::size_t random_position(std::size_t size) {
        return std::uniform_int_distribution<std::size_t>(0, size - 1)(rng_);
    }

    const Individual& select_parent() {
        std::size_t selected = random_position(population_.size());
        for (int i = 1; i < config_.tournament_size; ++i) {
            const std::size_t candidate = random_position(population_.size());
            if (population_[candidate].makespan < population_[selected].makespan) {
                selected = candidate;
            }
        }
        return population_[selected];
    }

    std::vector<int> crossover(const std::vector<int>& first,
                               const std::vector<int>& second) {
        if (instance_.jobs < 2) {
            return first;
        }
        // POX fixes every occurrence of selected jobs in the first parent and
        // fills the other positions in second-parent order. Job counts survive.
        std::vector<bool> selected(static_cast<std::size_t>(instance_.jobs), false);
        int count = 0;
        for (int job = 0; job < instance_.jobs; ++job) {
            selected[static_cast<std::size_t>(job)] = random_unit() < 0.5;
            count += selected[static_cast<std::size_t>(job)] ? 1 : 0;
        }
        if (count == 0) {
            selected[random_position(selected.size())] = true;
        } else if (count == instance_.jobs) {
            selected[random_position(selected.size())] = false;
        }

        std::vector<int> child(first.size(), -1);
        for (std::size_t i = 0; i < first.size(); ++i) {
            if (selected[static_cast<std::size_t>(first[i])]) {
                child[i] = first[i];
            }
        }
        std::size_t position = 0;
        for (int job : second) {
            if (selected[static_cast<std::size_t>(job)]) {
                continue;
            }
            while (child[position] != -1) {
                ++position;
            }
            child[position++] = job;
        }
        return child;
    }

    bool different_job_positions(const std::vector<int>& chromosome,
                                 std::size_t& first, std::size_t& second) {
        if (instance_.jobs < 2 || chromosome.size() < 2) {
            return false;
        }
        first = random_position(chromosome.size());
        // Bound rejection sampling, so degenerate or concentrated chromosomes
        // cannot cause an unbounded retry loop.
        for (int attempt = 0; attempt < 16; ++attempt) {
            second = random_position(chromosome.size());
            if (chromosome[first] != chromosome[second]) {
                return true;
            }
        }
        for (std::size_t offset = 1; offset < chromosome.size(); ++offset) {
            second = (first + offset) % chromosome.size();
            if (chromosome[first] != chromosome[second]) {
                return true;
            }
        }
        return false;
    }

    std::vector<int> make_child() {
        const Individual& first = select_parent();
        std::vector<int> chromosome;
        if (random_unit() < config_.crossover_rate) {
            chromosome = crossover(first.chromosome, select_parent().chromosome);
        } else {
            chromosome = first.chromosome;
        }
        if (random_unit() < config_.mutation_rate) {
            std::size_t a = 0;
            std::size_t b = 0;
            if (different_job_positions(chromosome, a, b)) {
                std::swap(chromosome[a], chromosome[b]);
            }
        }
        return chromosome;
    }

    bool should_apply_sa(int generation, double entropy) const {
        if (config_.method == "ga" || config_.sa_iterations == 0 || instance_.jobs < 2) {
            return false;
        }
        if (config_.method == "ga_periodic_sa") {
            return generation % config_.sa_interval == 0;
        }
        return entropy <= config_.entropy_threshold &&
               stagnation_ >= config_.stagnation_generations &&
               generation - last_sa_generation_ >= config_.sa_interval;
    }

    SAOutcome anneal(const Individual& initial) {
        Individual current = initial;
        SAOutcome outcome{initial, true};
        double temperature = config_.sa_initial_temperature;
        for (int iteration = 0;
             iteration < config_.sa_iterations && temperature >= config_.sa_min_temperature;
             ++iteration) {
            if (!stop_reason().empty()) {
                outcome.completed = false;
                break;
            }
            std::vector<int> chromosome = current.chromosome;
            std::size_t a = 0;
            std::size_t b = 0;
            if (!different_job_positions(chromosome, a, b)) {
                break;
            }
            if (random_unit() < 0.5) {
                std::swap(chromosome[a], chromosome[b]);
            } else if (a < b) {
                std::rotate(chromosome.begin() + static_cast<std::ptrdiff_t>(a),
                            chromosome.begin() + static_cast<std::ptrdiff_t>(a + 1),
                            chromosome.begin() + static_cast<std::ptrdiff_t>(b + 1));
            } else {
                std::rotate(chromosome.begin() + static_cast<std::ptrdiff_t>(b),
                            chromosome.begin() + static_cast<std::ptrdiff_t>(a),
                            chromosome.begin() + static_cast<std::ptrdiff_t>(a + 1));
            }

            Individual candidate;
            if (!evaluate(chromosome, candidate, true)) {
                outcome.completed = false;
                break;
            }
            if (candidate.makespan < outcome.best.makespan) {
                outcome.best = candidate;
            }
            // Makespans are nonnegative Time values, so their difference fits Time.
            const Time delta = candidate.makespan - current.makespan;
            if (delta <= 0 || random_unit() < std::exp(-static_cast<double>(delta) / temperature)) {
                current = std::move(candidate);
            }
            temperature *= config_.sa_cooling;
        }
        return outcome;
    }

    void record(int generation, bool complete, double before_sa, double after_sa,
                bool sa_applied, bool force) {
        latest_entry_.generation = generation;
        latest_entry_.generation_complete = complete;
        latest_entry_.best_makespan = result_.has_solution ? result_.best.makespan : 0;
        latest_entry_.entropy_before_sa = before_sa;
        latest_entry_.entropy_after_sa = after_sa;
        latest_entry_.sa_applied = sa_applied;
        latest_entry_.stagnation = stagnation_;
        latest_entry_.evaluations = result_.evaluations;
        latest_entry_.sa_evaluations = result_.sa_evaluations;
        latest_entry_.elapsed_seconds = elapsed();
        if (force || generation % config_.log_interval == 0) {
            result_.history.push_back(latest_entry_);
        }
    }

    SearchResult finish(const std::string& reason) {
        // Keep the terminal entry even when its generation was omitted by log_interval.
        if (result_.history.empty() ||
            result_.history.back().generation != latest_entry_.generation) {
            result_.history.push_back(latest_entry_);
        }
        result_.termination_reason = reason;
        result_.elapsed_seconds = elapsed();
        // GA time includes initialization, entropy and orchestration. SA time is
        // exclusive, so the two components partition the measured search time.
        result_.ga_seconds = std::max(0.0, result_.elapsed_seconds - result_.sa_seconds);
        return std::move(result_);
    }

    const Instance& instance_;
    const SearchConfig& config_;
    std::mt19937 rng_;
    Clock::time_point started_;
    SearchResult result_;
    std::vector<Individual> population_;
    HistoryEntry latest_entry_;
    Time lower_bound_ = 0;
    double entropy_ = 0.0;
    int stagnation_ = 0;
    int last_sa_generation_ = 0;
};

}  // namespace

void validate_config(const SearchConfig& config) {
    require(config.method == "ga" || config.method == "ga_periodic_sa" ||
                config.method == "ga_entropy_sa",
            "method は ga、ga_periodic_sa、ga_entropy_sa のいずれかにしてください。");
    require(config.population_size >= 1, "population_size は1以上にしてください。");
    require(config.elite_count >= 0 && config.elite_count < config.population_size,
            "elite_count は0以上、population_size 未満にしてください。");
    require(config.tournament_size >= 1, "tournament_size は1以上にしてください。");
    require(probability(config.crossover_rate), "crossover_rate は0以上1以下の有限の数値にしてください。");
    require(probability(config.mutation_rate), "mutation_rate は0以上1以下の有限の数値にしてください。");
    require(config.max_generations >= 0, "max_generations は0以上にしてください。");
    require(config.max_evaluations >= 0, "max_evaluations は0以上にしてください。");
    require(std::isfinite(config.time_limit_seconds) && config.time_limit_seconds >= 0.0,
            "time_limit_seconds は0以上の有限の数値にしてください。");
    require(probability(config.entropy_threshold), "entropy_threshold は0以上1以下の有限の数値にしてください。");
    require(config.stagnation_generations >= 0, "stagnation_generations は0以上にしてください。");
    require(config.sa_interval >= 1, "sa_interval は1以上にしてください。");
    require(config.sa_iterations >= 0, "sa_iterations は0以上にしてください。");
    require(config.sa_target_count >= 1 && config.sa_target_count <= config.population_size,
            "sa_target_count は1以上、population_size 以下にしてください。");
    require(std::isfinite(config.sa_initial_temperature) && config.sa_initial_temperature > 0.0,
            "sa_initial_temperature は0より大きい有限の数値にしてください。");
    require(std::isfinite(config.sa_cooling) && config.sa_cooling > 0.0 && config.sa_cooling <= 1.0,
            "sa_cooling は0より大きく1以下の有限の数値にしてください。");
    require(std::isfinite(config.sa_min_temperature) && config.sa_min_temperature > 0.0 &&
                config.sa_min_temperature <= config.sa_initial_temperature,
            "sa_min_temperature は0より大きく、sa_initial_temperature 以下にしてください。");
    require(config.log_interval >= 1, "log_interval は1以上にしてください。");
}

SearchResult search(const Instance& instance, const SearchConfig& config,
                    std::uint32_t seed) {
    validate_config(config);
    validate_instance(instance);
    return SearchRunner(instance, config, seed).run();
}

}  // namespace jssp
