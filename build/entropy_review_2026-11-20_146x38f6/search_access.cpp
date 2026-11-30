#include "search.hpp"

#include "evaluation.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numeric>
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
        : instance_(instance), config_(config), rng_(seed), elite_rng_(seed ^ 0x91e10da5U), started_(Clock::now()) {
        if (config_.stop_at_lower_bound) {
            lower_bound_ = lower_bound(instance_);
        }
    }

    SearchResult run() {
        if (config_.method == "sa") {
            return run_standalone_sa();
        }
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
            copy_elites(next);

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
            const int generations_since_last_sa = generation - last_sa_generation_;
            const bool apply_sa = should_apply_sa(generation, before_sa);
            record_trigger_decision(generation, before_sa, apply_sa);

            if (apply_sa) {
                for (int i = 0; i < config_.sa_target_count; ++i) {
                    if (!stop_reason().empty()) {
                        interrupted = true;
                        break;
                    }
                    if (!sa_applied) {
                        ++result_.trigger_counts.started_decisions;
                    }
                    sa_applied = true;
                    last_sa_generation_ = generation;
                    SAEvent event;
                    event.generation = generation;
                    event.target_index = i;
                    event.entropy_before_sa = before_sa;
                    event.stagnation = stagnation_;
                    event.generations_since_last_sa = generations_since_last_sa;
                    event.stagnation_condition_met =
                        stagnation_ >= config_.stagnation_generations;
                    event.interval_condition_met =
                        generations_since_last_sa >= config_.sa_interval;
                    event.entropy_condition_met = before_sa <= config_.entropy_threshold;
                    SAOutcome outcome = anneal_recorded(next[static_cast<std::size_t>(i)], event);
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

public:
    void copy_elites(std::vector<Individual>& next) {
        if (config_.elite_selection == "fitness") {
            next.insert(next.end(), population_.begin(), population_.begin() + config_.elite_count);
            return;
        }
        next.push_back(population_.front());
        const bool use_entropy = config_.elite_selection == "band_entropy";
        std::vector<int> ones;
        if (use_entropy) {
            const auto bits = machine_order_bits(instance_, next.front());
            ones.assign(bits.begin(), bits.end());
        }
        std::vector<int> candidates(config_.elite_band_size);
        for (int slot = 1; slot < config_.elite_count; ++slot) {
            const int first = 1 + (slot - 1) * config_.elite_band_size;
            std::iota(candidates.begin(), candidates.end(), first);
            // The blind control and entropy rule use the same random tie order,
            // independently of crossover, parent choice and SA proposals.
            std::shuffle(candidates.begin(), candidates.end(), elite_rng_);
            int chosen = candidates.front();
            ++result_.elite_band_decisions;
            if (use_entropy) {
                const int size = slot + 1;
                std::vector<double> weights(size / 2 + 1);
                for (int i = 1; i <= size / 2; ++i) {
                    const double p = static_cast<double>(i) / size;
                    weights[i] = -p * std::log2(p) - (1 - p) * std::log2(1 - p);
                }
                double best_score = -1;
                std::vector<unsigned char> best_bits;
                std::vector<int> histogram(weights.size());
                for (int candidate : candidates) {
                    auto bits = machine_order_bits(instance_, population_[candidate]);
                    std::fill(histogram.begin(), histogram.end(), 0);
                    for (std::size_t i = 0; i < ones.size(); ++i) {
                        const int count = ones[i] + bits[i];
                        ++histogram[std::min(count, size - count)];
                    }
                    // The number of pairs is common to all candidates.
                    const double score = std::inner_product(histogram.begin(), histogram.end(), weights.begin(), 0.0);
                    if (score > best_score) {
                        best_score = score;
                        chosen = candidate;
                        best_bits = std::move(bits);
                    }
                }
                if (chosen != candidates.front()) ++result_.elite_entropy_gains;
                for (std::size_t i = 0; i < ones.size(); ++i) ones[i] += best_bits[i];
            }
            next.push_back(population_[chosen]);
        }
    }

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
        if (config_.plateau_patience_evaluations > 0 && result_.has_solution &&
            result_.evaluations >= config_.plateau_min_evaluations &&
            result_.evaluations - last_improvement_evaluation_ >= config_.plateau_patience_evaluations) {
            return "plateau";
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
            last_improvement_evaluation_ = result_.evaluations;
            if (config_.log_best_improvements) {
                result_.best_improvements.push_back({result_.evaluations, individual.makespan});
            }
        }
        return true;
    }

    std::vector<int> base_chromosome() const {
        std::vector<int> base;
        base.reserve(static_cast<std::size_t>(instance_.jobs) *
                     static_cast<std::size_t>(instance_.machines));
        for (int job = 0; job < instance_.jobs; ++job) {
            if (!stop_reason().empty()) {
                return {};
            }
            base.insert(base.end(), static_cast<std::size_t>(instance_.machines), job);
        }
        return base;
    }

    void initialize() {
        if (!stop_reason().empty()) {
            return;
        }
        const auto base = base_chromosome();
        if (base.empty()) {
            return;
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

    SearchResult run_standalone_sa() {
        auto chromosome = base_chromosome();
        if (!chromosome.empty()) {
            std::shuffle(chromosome.begin(), chromosome.end(), rng_);
            Individual initial;
            evaluate(chromosome, initial, true);
        }
        const double missing = std::numeric_limits<double>::quiet_NaN();
        record_standalone(result_.best, missing, missing);
        const std::string reason = stop_reason();
        if (!reason.empty()) return finish(reason);
        if (config_.max_generations == 0) return finish("generation_limit");
        if (instance_.jobs < 2) return finish("no_neighbor");

        SAEvent event;
        event.generation = 1;
        event.entropy_before_sa = missing;
        anneal_recorded(result_.best, event);
        // A time limit can expire between the guard above and the first proposal.
        if (result_.sa_events.empty()) return finish(stop_reason());
        return finish(result_.sa_events.back().termination_reason);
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
        if (config_.method == "ga_stagnation_sa") {
            return stagnation_ >= config_.stagnation_generations &&
                   generation - last_sa_generation_ >= config_.sa_interval;
        }
        return entropy <= config_.entropy_threshold &&
               stagnation_ >= config_.stagnation_generations &&
               generation - last_sa_generation_ >= config_.sa_interval;
    }

    void record_trigger_decision(int generation, double entropy, bool selected) {
        auto& counts = result_.trigger_counts;
        const bool observed = std::isfinite(entropy);
        const bool entropy_met = observed && entropy <= config_.entropy_threshold;
        const bool stagnation_met = stagnation_ >= config_.stagnation_generations;
        const bool interval_met = generation - last_sa_generation_ >= config_.sa_interval;
        ++counts.total_decisions;
        if (observed) ++counts.entropy_observed;
        if (entropy_met) ++counts.entropy_threshold_met;
        if (stagnation_met) ++counts.stagnation_met;
        if (interval_met) ++counts.interval_met;
        if (stagnation_met && interval_met) {
            ++counts.stagnation_interval_eligible;
            if (!observed) {
                ++counts.entropy_unobserved_eligible;
            } else if (!entropy_met) {
                ++counts.entropy_blocked_eligible;
            }
        }
        if (selected) ++counts.selected_decisions;
    }

    SAOutcome anneal_recorded(const Individual& initial, SAEvent& event) {
        event.individual_makespan_before = initial.makespan;
        event.global_best_before = result_.best.makespan;
        event.evaluations_before = result_.evaluations;
        event.sa_evaluations_before = result_.sa_evaluations;
        const auto sa_started = Clock::now();
        const bool standalone = config_.method == "sa";
        SAOutcome outcome = standalone ? anneal_continuously(initial, event) : anneal(initial, event);
        const auto sa_finished = Clock::now();
        if (standalone && event.neighbor_evaluations == 0) return outcome;
        event.call_index = ++result_.sa_calls;
        event.duration_seconds = std::chrono::duration<double>(sa_finished - sa_started).count();
        result_.sa_seconds += event.duration_seconds;
        event.elapsed_seconds_before = std::chrono::duration<double>(sa_started - started_).count();
        event.elapsed_seconds_after = std::chrono::duration<double>(sa_finished - started_).count();
        event.individual_makespan_after = outcome.best.makespan;
        event.global_best_after = result_.best.makespan;
        event.evaluations_after = result_.evaluations;
        event.sa_evaluations_after = result_.sa_evaluations;
        event.interrupted = !outcome.completed;
        result_.sa_events.push_back(std::move(event));
        return outcome;
    }

    bool anneal_step(Individual& current, SAOutcome& outcome, SAEvent& event, double temperature) {
        std::vector<int> chromosome = current.chromosome;
        std::size_t a = 0;
        std::size_t b = 0;
        if (!different_job_positions(chromosome, a, b)) {
            event.termination_reason = "no_neighbor";
            return false;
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
            event.termination_reason = stop_reason();
            return false;
        }
        ++event.neighbor_evaluations;
        if (candidate.makespan < outcome.best.makespan) {
            outcome.best = candidate;
            ++event.local_best_improvements;
        }
        const Time delta = candidate.makespan - current.makespan;
        if (delta <= 0 || random_unit() < std::exp(-static_cast<double>(delta) / temperature)) {
            ++event.accepted_moves;
            if (delta < 0) ++event.accepted_improving_moves;
            else if (delta == 0) ++event.accepted_equal_moves;
            else ++event.accepted_worsening_moves;
            current = std::move(candidate);
        }
        return true;
    }

    SAOutcome anneal(const Individual& initial, SAEvent& event) {
        Individual current = initial;
        SAOutcome outcome{initial, true};
        double temperature = config_.sa_initial_temperature;
        event.initial_temperature = temperature;
        for (int iteration = 0;
             iteration < config_.sa_iterations && temperature >= config_.sa_min_temperature;
             ++iteration) {
            const std::string reason = stop_reason();
            if (!reason.empty()) {
                outcome.completed = false;
                event.termination_reason = reason;
                break;
            }
            if (!anneal_step(current, outcome, event, temperature)) break;
            temperature *= config_.sa_cooling;
        }
        event.current_makespan_after = current.makespan;
        event.final_temperature = temperature;
        if (event.termination_reason.empty()) {
            event.termination_reason = event.neighbor_evaluations >= config_.sa_iterations
                                           ? "iteration_limit"
                                           : "temperature_limit";
        }
        return outcome;
    }

    SAOutcome anneal_continuously(const Individual& initial, SAEvent& event) {
        Individual current = initial;
        SAOutcome outcome{initial, true};
        std::int64_t planned = config_.max_generations;
        if (config_.max_evaluations > 0) planned = std::min(planned, config_.max_evaluations - 1);
        if (config_.sa_cooling_evaluations > 0) planned = config_.sa_cooling_evaluations - 1;
        const double log_initial = std::log(config_.sa_initial_temperature);
        const double log_minimum = std::log(config_.sa_min_temperature);
        while (true) {
            event.termination_reason = stop_reason();
            if (!event.termination_reason.empty()) break;
            if (result_.generations >= config_.max_generations) {
                event.termination_reason = "generation_limit";
                break;
            }

            double progress = planned > 1 ? static_cast<double>(result_.generations) /
                                                static_cast<double>(planned - 1) : 0.0;
            if (config_.sa_cooling_evaluations > 0) {
                progress = planned > 1 ? std::min(progress, 1.0) : 1.0;
            }
            if (config_.time_limit_seconds > 0.0) {
                progress = std::min(1.0, std::max(progress, elapsed() / config_.time_limit_seconds));
            }
            double temperature = config_.sa_initial_temperature;
            if (progress >= 1.0) temperature = config_.sa_min_temperature;
            else if (progress > 0.0 && log_initial != log_minimum) {
                // Interpolation in log space avoids underflow of Tmin / T0.
                temperature = std::clamp(std::exp((1.0 - progress) * log_initial + progress * log_minimum),
                                         config_.sa_min_temperature, config_.sa_initial_temperature);
            }
            if (!anneal_step(current, outcome, event, temperature)) break;
            if (result_.generations == 0) event.initial_temperature = temperature;
            event.final_temperature = temperature;
            ++result_.generations;
            record_standalone(current, temperature, progress);
        }
        // Evaluation, time and generation bounds are the planned end of this one trajectory.
        outcome.completed = event.termination_reason != "lower_bound" && event.termination_reason != "no_neighbor";
        event.current_makespan_after = current.makespan;
        return outcome;
    }

    void record_standalone(const Individual& current, double temperature, double progress) {
        latest_entry_.current_makespan = current.makespan;
        latest_entry_.sa_temperature = temperature;
        latest_entry_.sa_progress = progress;
        const double missing = std::numeric_limits<double>::quiet_NaN();
        record(result_.generations, result_.has_solution, missing, missing,
               result_.generations > 0, result_.generations == 0);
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
        if (config_.method == "sa") {
            result_.sa_seconds = result_.elapsed_seconds;
        } else {
            result_.ga_seconds = std::max(0.0, result_.elapsed_seconds - result_.sa_seconds);
        }
        return std::move(result_);
    }

    const Instance& instance_;
    const SearchConfig& config_;
    std::mt19937 rng_;
    std::mt19937 elite_rng_;
    Clock::time_point started_;
    SearchResult result_;
    std::int64_t last_improvement_evaluation_ = 0;
    std::vector<Individual> population_;
    HistoryEntry latest_entry_;
    Time lower_bound_ = 0;
    double entropy_ = 0.0;
    int stagnation_ = 0;
    int last_sa_generation_ = 0;
};

}  // namespace

void validate_config(const SearchConfig& config) {
    require(config.method == "ga" || config.method == "sa" || config.method == "ga_periodic_sa" ||
                config.method == "ga_entropy_sa" || config.method == "ga_stagnation_sa",
            "method は ga、sa、ga_periodic_sa、ga_entropy_sa、ga_stagnation_sa のいずれかにしてください。");
    require(config.population_size >= 1, "population_size は1以上にしてください。");
    require(config.elite_count >= 0 && config.elite_count < config.population_size,
            "elite_count は0以上、population_size 未満にしてください。");
    require(config.elite_selection == "fitness" || config.elite_selection == "band_random" ||
            config.elite_selection == "band_entropy", "elite_selection の指定が不正です。");
    require(config.elite_band_size >= 1, "elite_band_size は1以上にしてください。");
    if (config.elite_selection != "fitness") {
        require(config.method != "sa" && config.elite_count >= 2 &&
                1 + static_cast<std::int64_t>(config.elite_count - 1) * config.elite_band_size <= config.population_size,
                "順位帯で選ぶにはGAのエリートが2個体以上必要です。全順位帯が集団内に収まる幅を指定してください。");
    }
    require(config.tournament_size >= 1, "tournament_size は1以上にしてください。");
    require(probability(config.crossover_rate), "crossover_rate は0以上1以下の有限の数値にしてください。");
    require(probability(config.mutation_rate), "mutation_rate は0以上1以下の有限の数値にしてください。");
    require(config.max_generations >= 0, "max_generations は0以上にしてください。");
    require(config.max_evaluations >= 0, "max_evaluations は0以上にしてください。");
    require(config.sa_cooling_evaluations >= 0, "sa_cooling_evaluations は0以上にしてください。");
    require(config.sa_cooling_evaluations == 0 || (config.method == "sa" && config.time_limit_seconds == 0),
            "sa_cooling_evaluations の正値は、時間制限のない単独SAで指定してください。");
    require(config.plateau_min_evaluations >= 0 && config.plateau_patience_evaluations >= 0,
            "停滞判定の評価回数には0以上の整数を指定してください。");
    require(config.plateau_min_evaluations == 0 || config.plateau_patience_evaluations > 0,
            "plateau_min_evaluations を指定するときは plateau_patience_evaluations を正値にしてください。");
    require(config.plateau_patience_evaluations == 0 || config.time_limit_seconds == 0,
            "評価回数による停滞判定は時間制限のない試行で指定してください。");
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
