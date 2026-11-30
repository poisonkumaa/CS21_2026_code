#include "elite_pool.hpp"
#include "evaluation.hpp"
#include "search_operators.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <limits>
#include <numeric>
#include <random>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace jssp {
namespace {
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
using Bits = std::vector<unsigned char>;
using Count = std::int64_t;

std::mt19937 stream(std::uint32_t seed, unsigned tag, Count id = 0) {
    const auto u = static_cast<std::uint64_t>(id);
    std::seed_seq sequence{seed, static_cast<std::uint32_t>(tag),
                           static_cast<std::uint32_t>(u), static_cast<std::uint32_t>(u >> 32)};
    return std::mt19937(sequence);
}

// FNV-1a is an inexpensive deterministic diagnostic, not a security hash.
std::string fingerprint(const std::string& text) {
    std::uint64_t value = 14695981039346656037ULL;
    for (unsigned char byte : text) {
        value ^= byte;
        value *= 1099511628211ULL;
    }
    std::ostringstream out;
    out << std::hex << std::setfill('0') << std::setw(16) << value;
    return out.str();
}

std::string rng_fingerprint(const std::mt19937& rng) {
    std::ostringstream out;
    out << rng;
    return fingerprint(out.str());
}

struct Chain {
    Count id;
    Individual current;
    Individual best;
    Count n = 0;
    std::mt19937 rng;
    std::vector<Count> parents;
    std::vector<std::string> parent_hashes;
    Count reference_steps = 0;
    double log_start_temperature = 0.0;
};

struct Entry {
    Individual solution;
    Count source;
    Bits bits;
};

struct Selection {
    int proposals = 0;
    int gate_rejected = 0;
    int duplicates = 0;
    int new_admitted = 0;
    int new_eligible = 0;
    std::size_t candidate_count = 0;
    std::vector<std::size_t> band_widths;
    Time prior_worst = 0;
    int better_than_prior_worst = 0;
    int equal_to_prior_worst = 0;
    int retained_equal_to_prior_worst = 0;
    double quality_top_mean = 0.0;
    double policy_progress = 0.0;
    double p_band = 1.0;
    double policy_draw = 0.0;
    bool quality_selection = false;
    double seconds = 0;
    Json trace = Json::array();
    Json proposal_log = Json::array();
};

Json archive_details(const std::vector<Entry>& archive, bool detailed) {
    Json array = Json::array();
    for (const auto& entry : archive) {
        Json row{{"source_id", entry.source}, {"makespan", entry.solution.makespan},
                 {"hash", fingerprint(Json(entry.solution.chromosome).dump())}};
        if (detailed) row["chromosome"] = entry.solution.chromosome;
        array.push_back(std::move(row));
    }
    return array;
}

Json chain_details(const Chain& chain, int slot, bool detailed) {
    Json row{{"slot", slot}, {"chain_id", chain.id}, {"current", chain.current.makespan},
             {"best", chain.best.makespan}, {"n", chain.n}, {"parent_ids", chain.parents},
             {"parent_hashes", chain.parent_hashes},
             {"current_hash", fingerprint(Json(chain.current.chromosome).dump())},
             {"best_hash", fingerprint(Json(chain.best.chromosome).dump())},
             {"rng_fingerprint", rng_fingerprint(chain.rng)}};
    if (detailed) {
        row["current_chromosome"] = chain.current.chromosome;
        row["best_chromosome"] = chain.best.chromosome;
    }
    return row;
}

std::vector<double> entropy_weights(int size) {
    std::vector<double> weights(static_cast<std::size_t>(size) + 1);
    for (int i = 1; i <= size / 2; ++i) {
        const double p = static_cast<double>(i) / size;
        weights[i] = weights[size - i] = -p * std::log2(p) - (1 - p) * std::log2(1 - p);
    }
    return weights;
}

void accumulate_bits(std::vector<int>& ones, const Bits& bits) {
    for (std::size_t i = 0; i < bits.size(); ++i) ones[i] += bits[i];
}

double entropy_of_bits(const std::vector<const Bits*>& population) {
    if (population.size() <= 1 || population.front()->empty()) return 0.0;
    std::vector<int> ones(population.front()->size());
    for (const Bits* bits : population) accumulate_bits(ones, *bits);
    const auto weights = entropy_weights(static_cast<int>(population.size()));
    double total = 0.0;
    for (auto n : ones) total += weights[n];
    return total / ones.size();
}

double entropy_with_candidate(const std::vector<int>& ones, const Bits& bits,
                              const std::vector<double>& weights) {
    if (bits.empty()) return 0.0;
    double total = 0.0;
    for (std::size_t i = 0; i < bits.size(); ++i) total += weights[ones[i] + bits[i]];
    return total / bits.size();
}

class PoolSearch {
public:
    PoolSearch(const Instance& instance, const SearchConfig& config, std::uint32_t seed)
        : instance_(instance), config_(config), seed_(seed), started_(Clock::now()),
          initial_rng_(stream(seed, 1)), selection_rng_(stream(seed, 2)),
          active_rng_(stream(seed, 3)), child_rng_(stream(seed, 4)), policy_rng_(stream(seed, 6)),
          reference_(config.method == "elite_multistart_sa"),
          log_high_(std::log(config.sa_initial_temperature)), log_low_(std::log(config.sa_min_temperature)),
          bound_(config.stop_at_lower_bound ? lower_bound(instance) : 0) {
        result_.elite_pool = Json{{"schema_version", 1}, {"initial_state", nullptr},
            {"rounds", Json::array()}, {"chunks", Json::array()}, {"children", Json::array()}, {"improvements", Json::array()}};
    }

    SearchResult run() {
        std::vector<Chain> initial;
        std::vector<int> base;
        for (int job = 0; job < instance_.jobs; ++job) {
            if (!stop_reason().empty()) return finish();
            base.insert(base.end(), instance_.machines, job);
        }
        for (int i = 0; i < config_.initial_candidates; ++i) {
            if (!stop_reason().empty()) return finish();
            auto chromosome = base;
            if (i > 0) std::shuffle(chromosome.begin(), chromosome.end(), initial_rng_);
            Individual individual;
            const Count id = next_id_++;
            if (!evaluate(chromosome, individual, id, "initial_candidate", false)) return finish();
            ++initial_candidates_;
            if (instance_.jobs < 2) {
                no_neighbor_ = true;
                return finish();
            }
            auto chain = spawn(id, individual, {});
            if (config_.pool_debug_snapshots) {
                result_.elite_pool["debug_initial_chromosomes"].push_back(chromosome);
            }
            if (!advance(chain, -1, config_.sa_chunk_evaluations, "warmup")) return finish();
            initial.push_back(std::move(chain));
        }
        init_evals_ = result_.evaluations;
        if (!stop_reason().empty()) return finish();
        initialize_active(initial);
        if (reference_) configure_reference();
        while (stop_reason().empty()) {
            std::vector<Entry> proposals;
            for (std::size_t slot = 0; slot < chains_.size(); ++slot) {
                if (!stop_reason().empty()) return finish();
                auto& chain = chains_[slot];
                if (!reference_ && chain.n == config_.chain_lifetime_evaluations) {
                    if (!replace_chain(chain)) return finish();
                }
                Count count = config_.sa_chunk_evaluations;
                if (!reference_) count = std::min(count, config_.chain_lifetime_evaluations - chain.n);
                if (!advance(chain, static_cast<int>(slot), count, "continuous_sa")) return finish();
                if (!stop_reason().empty()) return finish();
                if (!reference_) proposals.push_back({chain.best, chain.id, {}});
            }
            // E and the round counter change only when selection can still begin.
            if (!stop_reason().empty()) return finish();
            Selection selection;
            if (!reference_) update_archive(proposals, false, selection);
            ++rounds_completed_;
            log_round(selection);
        }
        return finish();
    }

private:
    Chain spawn(Count id, const Individual& value, std::vector<Count> parents) const {
        return Chain{id, value, value, 0, stream(seed_, 5, id), std::move(parents), {}, 0, 0};
    }
    double elapsed() const {
        return std::chrono::duration<double>(Clock::now() - started_).count();
    }
    bool time_expired() const {
        return config_.time_limit_seconds > 0 && elapsed() >= config_.time_limit_seconds;
    }
    std::string stop_reason() const {
        if (no_neighbor_) return "no_neighbor";
        if (result_.has_solution && config_.stop_at_lower_bound && result_.best.makespan <= bound_) return "lower_bound";
        if (config_.max_evaluations > 0 && result_.evaluations >= config_.max_evaluations) return "evaluation_limit";
        if (time_expired()) return "time_limit";
        return {};
    }
    bool evaluate(const std::vector<int>& chromosome, Individual& value, Count id, const char* stage, bool neighbor) {
        if (!stop_reason().empty()) return false;
        value = decode(instance_, chromosome);
        ++result_.evaluations;
        if (neighbor) ++result_.sa_evaluations;
        else ++result_.ga_evaluations;
        if (!result_.has_solution || value.makespan < result_.best.makespan) {
            result_.has_solution = true;
            result_.best = value;
            best_source_ = id;
            if (config_.log_best_improvements) {
                const double t = elapsed();
                result_.best_improvements.push_back({result_.evaluations, value.makespan, t, static_cast<int>(id), stage});
                result_.elite_pool["improvements"].push_back({{"evaluations", result_.evaluations},
                    {"elapsed_seconds", t}, {"makespan", value.makespan}, {"chain_id", id}, {"stage", stage}});
            }
        }
        return true;
    }
    double scheduled_log(Count n) const {
        const double progress = static_cast<double>(n) / (config_.chain_lifetime_evaluations - 1);
        return (1.0 - progress) * log_high_ + progress * log_low_;
    }
    double temperature(const Chain& chain, bool after_init) const {
        if (!reference_ || !after_init) {
            if (chain.n == 0) return config_.sa_initial_temperature;
            if (chain.n == config_.chain_lifetime_evaluations - 1) return config_.sa_min_temperature;
            return std::exp(scheduled_log(chain.n));
        }
        const Count s = chain.n - config_.sa_chunk_evaluations;
        double progress = chain.reference_steps > 1 ? static_cast<double>(s) / (chain.reference_steps - 1) : 0.0;
        if (config_.time_limit_seconds > 0) {
            const double left = config_.time_limit_seconds - reference_started_;
            if (left > 0) progress = std::max(progress, (elapsed() - reference_started_) / left);
        }
        progress = std::clamp(progress, 0.0, 1.0);
        if (progress == 1.0) return config_.sa_min_temperature;
        return std::exp((1.0 - progress) * chain.log_start_temperature + progress * log_low_);
    }
    bool advance(Chain& chain, int slot, Count count, const char* stage) {
        const auto start = Clock::now();
        const auto before = result_.evaluations;
        const auto n_before = chain.n;
        const Time current_before = chain.current.makespan, best_before = chain.best.makespan;
        int accepted = 0, worsening = 0, improvements = 0, improving = 0;
        double first_t = 0.0, last_t = 0.0;
        while (chain.n - n_before < count && stop_reason().empty()) {
            auto chromosome = chain.current.chromosome;
            if (!operators::neighbor(instance_.jobs, chain.rng, chromosome)) {
                no_neighbor_ = true;
                break;
            }
            const double t = temperature(chain, slot >= 0);
            Individual candidate;
            if (!evaluate(chromosome, candidate, chain.id, stage, true)) break;
            if (chain.n == n_before) first_t = t;
            last_t = t;
            if (candidate.makespan < chain.best.makespan) {
                chain.best = candidate;
                ++improvements;
            }
            const auto delta = candidate.makespan - chain.current.makespan;
            if (delta <= 0 || operators::unit(chain.rng) < std::exp(-static_cast<double>(delta) / t)) {
                ++accepted;
                if (delta > 0) ++worsening;
                if (delta < 0) ++improving;
                chain.current = std::move(candidate);
            }
            ++chain.n;
        }
        if (chain.n != n_before) {
            ++result_.sa_calls;
            result_.sa_seconds += std::chrono::duration<double>(Clock::now() - start).count();
            if (!config_.archive_policy_schedule.empty() && !chain.parents.empty()) {
                // Initial IDs occupy [0, initial_candidates_); each later ID is one child.
                auto& child_row = result_.elite_pool["children"].at(
                    static_cast<std::size_t>(chain.id - initial_candidates_));
                child_row["sa_neighbors"] = chain.n;
                child_row["sa_best_makespan"] = chain.best.makespan;
            }
            if (config_.pool_compact_log) {
                ++logged_chunks_;
                logged_neighbors_ += chain.n - n_before;
                accepted_moves_ += accepted;
                accepted_worse_ += worsening;
                accepted_better_ += improving;
                local_improvements_ += improvements;
                return chain.n - n_before == count;
            }
            Json row{{"stage", stage}, {"slot", slot}, {"chain_id", chain.id}, {"parent_ids", chain.parents},
                {"parent_hashes", chain.parent_hashes},
                {"evaluations_before", before}, {"evaluations_after", result_.evaluations},
                {"n_before", n_before}, {"n_after", chain.n}, {"temperature_first", first_t},
                {"temperature_last", last_t}, {"current_before", current_before}, {"current_after", chain.current.makespan},
                {"best_before", best_before}, {"best_after", chain.best.makespan}, {"accepted", accepted},
                {"worsening_accepted", worsening}, {"improving_accepted", improving}, {"best_improvements", improvements}};
            if (config_.pool_debug_snapshots) row["state_after"] = chain_details(chain, slot, true);
            result_.elite_pool["chunks"].push_back(std::move(row));
        }
        return chain.n - n_before == count;
    }

    void choose_update_policy(Selection& stats) {
        const auto& schedule = config_.archive_policy_schedule;
        stats.policy_progress = static_cast<double>(result_.evaluations - init_evals_) /
                                static_cast<double>(config_.max_evaluations - init_evals_);
        if (schedule == "linear_decay") stats.p_band = 1.0 - stats.policy_progress;
        else if (schedule == "constant_half") stats.p_band = 0.5;
        else if (schedule == "always_quality") stats.p_band = 0.0;
        // Draw once per post-initialization round, even when every candidate fits.
        // Stream 6 is separate from tie breaking, parent choice and SA moves.
        stats.policy_draw = operators::unit(policy_rng_);
        stats.quality_selection = stats.policy_draw >= stats.p_band;
    }

    bool contains_chromosome(const std::vector<Entry>& group, const std::vector<int>& chromosome) const {
        return std::any_of(group.begin(), group.end(), [&](const Entry& e) {return e.solution.chromosome == chromosome;});
    }
    void update_archive(const std::vector<Entry>& proposals, bool initial, Selection& stats) {
        const auto started = Clock::now();
        std::vector<Entry> candidates;
        // Global first: when chromosome duplicates exist, its exact source wins.
        const auto append = [&](const Entry& entry) {
            if (contains_chromosome(candidates, entry.solution.chromosome)) {
                ++stats.duplicates;
                return;
            }
            candidates.push_back(entry);
            if (candidates.back().bits.empty()) {
                candidates.back().bits = machine_order_bits(instance_, entry.solution);
            }
        };
        append({result_.best, best_source_, {}});
        for (const auto& e : archive_) append(e);
        stats.proposals = static_cast<int>(proposals.size());
        std::set<std::vector<int>> incoming;
        for (const auto& e : proposals) {
            if (config_.pool_debug_snapshots) {
                stats.proposal_log.push_back({{"source_id", e.source}, {"makespan", e.solution.makespan},
                    {"chromosome", e.solution.chromosome}, {"eligible", initial || e.solution.makespan <= archive_worst_}});
            }
            if (!initial && e.solution.makespan > archive_worst_) {
                ++stats.gate_rejected;
                continue;
            }
            if (!contains_chromosome(archive_, e.solution.chromosome)) incoming.insert(e.solution.chromosome);
            append(e);
        }
        stats.new_eligible = static_cast<int>(incoming.size());
        stats.candidate_count = candidates.size();
        if (!initial) {
            if (!config_.archive_policy_schedule.empty()) {
                choose_update_policy(stats);
                // Record the quality-only counterfactual before selection moves the candidates.
                std::vector<Time> scores;
                scores.reserve(candidates.size());
                for (const auto& entry : candidates) scores.push_back(entry.solution.makespan);
                std::sort(scores.begin(), scores.end());
                const auto n = std::min(scores.size(), static_cast<std::size_t>(config_.archive_size));
                const auto sum = std::accumulate(scores.begin(), scores.begin() + static_cast<std::ptrdiff_t>(n), 0.0L);
                stats.quality_top_mean = static_cast<double>(sum / n);
            }
            stats.prior_worst = archive_worst_;
            for (const auto& candidate : candidates) {
                if (candidate.solution.makespan < stats.prior_worst) ++stats.better_than_prior_worst;
                if (candidate.solution.makespan == stats.prior_worst) ++stats.equal_to_prior_worst;
            }
        }
        std::vector<Entry> next;
        const auto capacity = static_cast<std::size_t>(config_.archive_size);
        if (candidates.size() <= capacity) {
            next = std::move(candidates);
        } else {
            next.push_back(std::move(candidates.front()));
            // Shuffle before the stable sort for common tie breaking by makespan.
            std::shuffle(candidates.begin() + 1, candidates.end(), selection_rng_);
            std::stable_sort(candidates.begin() + 1, candidates.end(), [](const Entry& a, const Entry& b) {
                return a.solution.makespan < b.solution.makespan;
            });
            if (stats.quality_selection) {
                // The protected global best is already in next; equal-score candidates
                // retain the randomized order established by the stable sort.
                for (std::size_t i = 1; i < capacity; ++i) next.push_back(std::move(candidates[i]));
            } else {
                const bool by_h = initial || config_.archive_selection == "band_entropy";
                std::vector<int> ones(next[0].bits.begin(), next[0].bits.end());
                const bool keep_unselected = !initial && config_.archive_update_rule == "band_selected_only_v2";
                std::vector<std::size_t> ranked(candidates.size() - 1);
                std::iota(ranked.begin(), ranked.end(), std::size_t{1});
                while (next.size() < capacity) {
                    const auto slots = capacity - next.size();
                    const auto width = std::min(static_cast<std::size_t>(config_.archive_band_size), ranked.size() - slots + 1);
                    stats.band_widths.push_back(width);
                    const auto band_end = ranked.begin() + static_cast<std::ptrdiff_t>(width);
                    // Shuffle a copy to retain the makespan order of unused candidates across v2 slots.
                    std::vector<std::size_t> band(ranked.begin(), band_end);
                    std::shuffle(band.begin(), band.end(), selection_rng_);
                    auto chosen = band.begin();
                    if (by_h && width > 1) {
                        const auto weights = entropy_weights(static_cast<int>(next.size()) + 1);
                        double highest = -1.0;
                        // Identify the actual maximum first; retain the first tied candidate within 1e-12.
                        std::vector<double> scores;
                        for (const auto index : band) {
                            scores.push_back(entropy_with_candidate(ones, candidates[index].bits, weights));
                            highest = std::max(highest, scores.back());
                        }
                        auto i = std::find_if(scores.begin(), scores.end(), [&](double h) {return highest - h <= 1e-12;});
                        chosen += i - scores.begin();
                    }
                    auto& chosen_entry = candidates[*chosen];
                    if (config_.pool_debug_snapshots) {
                        Json chromosomes = Json::array();
                        for (const auto index : band) chromosomes.push_back(candidates[index].solution.chromosome);
                        stats.trace.push_back({{"band", std::move(chromosomes)}, {"selected", chosen_entry.solution.chromosome}});
                    }
                    if (by_h) accumulate_bits(ones, chosen_entry.bits);
                    next.push_back(std::move(chosen_entry));
                    if (keep_unselected) ranked.erase(std::find(ranked.begin(), band_end, *chosen));
                    else ranked.erase(ranked.begin(), band_end);
                }
            }
        }
        for (const auto& e : next) {
            if (incoming.count(e.solution.chromosome)) ++stats.new_admitted;
            if (!initial && e.solution.makespan == stats.prior_worst) ++stats.retained_equal_to_prior_worst;
        }
        archive_ = std::move(next);
        archive_worst_ = std::max_element(archive_.begin(), archive_.end(), [](const Entry& a, const Entry& b) {
            return a.solution.makespan < b.solution.makespan;
        })->solution.makespan;
        stats.seconds = std::chrono::duration<double>(Clock::now() - started).count();
    }
    void initialize_active(std::vector<Chain>& initial) {
        std::vector<Entry> proposals;
        Json fingerprints = Json::array();
        for (const auto& chain : initial) {
            proposals.push_back({chain.best, chain.id, {}});
            fingerprints.push_back(chain_details(chain, -1, false));
        }
        Selection selection;
        update_archive(proposals, true, selection);
        // Select the global-best source first. All warmup records indexed by their unique ID.
        std::vector<Count> other;
        for (const auto& e : archive_) if (e.source != best_source_) other.push_back(e.source);
        std::shuffle(other.begin(), other.end(), active_rng_);
        chains_.push_back(std::move(initial.at(static_cast<std::size_t>(best_source_))));
        const auto wanted = std::min(static_cast<std::size_t>(config_.active_chains), archive_.size());
        for (std::size_t i = 1; i < wanted; ++i) {
            chains_.push_back(std::move(initial.at(static_cast<std::size_t>(other[i - 1]))));
        }
        Json state{{"evaluations", result_.evaluations}, {"candidate_fingerprint", fingerprint(fingerprints.dump())},
                   {"archive", archive_details(archive_, config_.pool_debug_snapshots)}, {"chains", Json::array()}};
        for (std::size_t i = 0; i < chains_.size(); ++i) {
            state["chains"].push_back(chain_details(chains_[i], static_cast<int>(i), config_.pool_debug_snapshots));
        }
        state["fingerprint"] = fingerprint(state.dump());
        result_.elite_pool["initial_state"] = std::move(state);
        log_round(selection);
    }
    bool replace_chain(Chain& chain) {
        auto first = operators::index(child_rng_, archive_.size());
        std::vector<Count> parents{archive_[first].source};
        std::vector<Time> parent_makespans{archive_[first].solution.makespan};
        auto chromosome = archive_[first].solution.chromosome;
        std::vector<std::string> hashes{fingerprint(Json(chromosome).dump())};
        if (archive_.size() > 1) {
            auto second = operators::index(child_rng_, archive_.size() - 1);
            if (second >= first) ++second;
            parents.push_back(archive_[second].source);
            parent_makespans.push_back(archive_[second].solution.makespan);
            hashes.push_back(fingerprint(Json(archive_[second].solution.chromosome).dump()));
            if (operators::unit(child_rng_) < config_.crossover_rate) {
                chromosome = operators::pox(instance_.jobs, child_rng_, chromosome, archive_[second].solution.chromosome);
            }
        }
        if (operators::unit(child_rng_) < config_.mutation_rate) operators::mutate(instance_.jobs, child_rng_, chromosome);
        Individual child;
        if (!evaluate(chromosome, child, next_id_, "child", false)) return false;
        ++children_;
        chain = spawn(next_id_++, child, std::move(parents));
        chain.parent_hashes = std::move(hashes);
        if (config_.pool_compact_log && config_.archive_policy_schedule.empty()) return true;
        auto& child_rows = result_.elite_pool["children"];
        child_rows.push_back({{"evaluations", result_.evaluations}, {"chain_id", chain.id},
            {"parent_ids", chain.parents}, {"parent_hashes", chain.parent_hashes}, {"makespan", child.makespan},
            {"parent_makespans", std::move(parent_makespans)},
            {"child_hash", fingerprint(Json(child.chromosome).dump())}});
        if (!config_.archive_policy_schedule.empty()) {
            auto& row = child_rows.back();
            row["parent_archive_round"] = rounds_completed_;
            row["sa_neighbors"] = 0;
            row["sa_best_makespan"] = child.makespan;
        }
        return true;
    }
    void configure_reference() {
        reference_started_ = elapsed();
        const Count remaining = config_.max_evaluations > 0 ? config_.max_evaluations - result_.evaluations : 0;
        const Count block = config_.sa_chunk_evaluations;
        const Count sweep = static_cast<Count>(chains_.size()) * block;
        for (std::size_t i = 0; i < chains_.size(); ++i) {
            const Count residual = remaining % sweep - static_cast<Count>(i) * block;
            auto& chain = chains_[i];
            chain.reference_steps = (remaining / sweep) * block + std::clamp(residual, Count{0}, block);
            chain.log_start_temperature = scheduled_log(chain.n);
            result_.elite_pool["reference_allocations"].push_back(chain.reference_steps);
        }
    }
    void log_round(const Selection& stats) {
        if (config_.pool_compact_log && config_.archive_policy_schedule.empty()) return;
        std::vector<const Bits*> bits;
        std::set<Bits> distinct;
        long double total = 0.0;
        Time best = archive_.front().solution.makespan;
        for (const auto& entry : archive_) {
            bits.push_back(&entry.bits);
            distinct.insert(entry.bits);
            total += entry.solution.makespan;
            best = std::min(best, entry.solution.makespan);
        }
        std::vector<Bits> current;
        for (const auto& chain : chains_) current.push_back(machine_order_bits(instance_, chain.current));
        std::vector<const Bits*> current_bits;
        for (const auto& order : current) current_bits.push_back(&order);
        Json row{{"round", rounds_completed_}, {"evaluations", result_.evaluations},
            {"elapsed_seconds", elapsed()}, {"archive_size", archive_.size()},
            {"archive_best", best}, {"archive_mean", static_cast<double>(total / archive_.size())},
            {"archive_worst", archive_worst_}, {"archive_h", entropy_of_bits(bits)}, {"unique_orders", distinct.size()},
            {"current_h", entropy_of_bits(current_bits)}, {"proposals", stats.proposals},
            {"gate_rejected", stats.gate_rejected}, {"duplicates", stats.duplicates},
            {"new_eligible", stats.new_eligible}, {"new_admitted", stats.new_admitted}, {"selection_seconds", stats.seconds}};
        if (!config_.archive_policy_schedule.empty()) {
            const bool initial = rounds_completed_ == 0;
            row["policy_progress"] = stats.policy_progress;
            row["quality_top_mean"] = initial ? Json(nullptr) : Json(stats.quality_top_mean);
            const bool random_band = config_.archive_selection == "band_random";
            if (random_band) row["p_band"] = initial ? Json(nullptr) : Json(stats.p_band);
            row["p_entropy"] = initial ? Json(nullptr) : Json(random_band ? 0.0 : stats.p_band);
            row["policy_draw"] = initial ? Json(nullptr) : Json(stats.policy_draw);
            row["selected_policy"] = initial ? "initial_entropy" :
                (stats.quality_selection ? "quality" : (random_band ? "random" : "entropy"));
            row["selection_opportunity"] = !initial && stats.candidate_count > static_cast<std::size_t>(config_.archive_size);
            Time current_best = chains_.front().current.makespan, current_worst = current_best;
            long double current_total = 0.0;
            for (const auto& chain : chains_) {
                current_best = std::min(current_best, chain.current.makespan);
                current_worst = std::max(current_worst, chain.current.makespan);
                current_total += chain.current.makespan;
            }
            row["current_best"] = current_best;
            row["current_mean"] = static_cast<double>(current_total / chains_.size());
            row["current_worst"] = current_worst;
        }
        if (stats.candidate_count > 0) {
            row["candidate_count"] = stats.candidate_count;
            row["eligible_proposals"] = stats.proposals - stats.gate_rejected;
            row["band_widths"] = stats.band_widths;
            row["single_width_count"] = std::count(stats.band_widths.begin(), stats.band_widths.end(), std::size_t{1});
            row["prior_worst"] = rounds_completed_ ? Json(stats.prior_worst) : Json(nullptr);
            row["better_than_prior_worst"] = rounds_completed_ ? Json(stats.better_than_prior_worst) : Json(nullptr);
            row["equal_to_prior_worst"] = rounds_completed_ ? Json(stats.equal_to_prior_worst) : Json(nullptr);
            row["retained_equal_to_prior_worst"] = rounds_completed_ ? Json(stats.retained_equal_to_prior_worst) : Json(nullptr);
        }
        if (config_.pool_debug_snapshots) {
            row["archive"] = archive_details(archive_, true);
            row["chains"] = Json::array();
            for (std::size_t i = 0; i < chains_.size(); ++i) {
                row["chains"].push_back(chain_details(chains_[i], static_cast<int>(i), true));
            }
            row["selection_trace"] = stats.trace;
            row["proposal_details"] = stats.proposal_log;
        }
        result_.elite_pool["rounds"].push_back(std::move(row));
    }
    SearchResult finish() {
        auto& log = result_.elite_pool;
        log["initial_candidate_evaluations"] = initial_candidates_;
        log["initial_evaluations"] = init_evals_ >= 0 ? init_evals_ : result_.evaluations;
        log["child_evaluations"] = children_;
        log["replacements"] = children_;
        log["sa_neighbor_evaluations"] = result_.sa_evaluations;
        log["rounds_completed"] = rounds_completed_;
        if (config_.pool_compact_log) {
            log["chunk_totals"] = {{"chunks", logged_chunks_}, {"neighbors", logged_neighbors_},
                {"accepted", accepted_moves_}, {"worsening_accepted", accepted_worse_},
                {"improving_accepted", accepted_better_}, {"best_improvements", local_improvements_}};
        }
        result_.termination_reason = stop_reason();
        result_.elapsed_seconds = elapsed();
        result_.ga_seconds = std::max(0.0, result_.elapsed_seconds - result_.sa_seconds);
        return std::move(result_);
    }

    const Instance& instance_;
    const SearchConfig& config_;
    std::uint32_t seed_;
    Clock::time_point started_;
    std::mt19937 initial_rng_, selection_rng_, active_rng_, child_rng_, policy_rng_;
    bool reference_;
    double log_high_, log_low_;
    Time bound_;
    SearchResult result_;
    Count next_id_ = 0, best_source_ = 0, children_ = 0, init_evals_ = -1, initial_candidates_ = 0, rounds_completed_ = 0;
    Count logged_chunks_ = 0, logged_neighbors_ = 0, accepted_moves_ = 0, accepted_worse_ = 0, accepted_better_ = 0, local_improvements_ = 0;
    std::vector<Entry> archive_;
    std::vector<Chain> chains_;
    Time archive_worst_ = 0;
    double reference_started_ = 0.0;
    bool no_neighbor_ = false;
};

} // namespace

void validate_pool_config(const SearchConfig& c) {
    auto require = [](bool ok, const char* why) { if (!ok) throw std::invalid_argument(why); };
    require(c.initial_candidates > 0 && c.archive_size > 0 && c.archive_band_size > 0,
            "初期候補数、保存集団容量、品質帯幅には正の整数を指定してください。");
    require(!c.pool_compact_log || !c.pool_debug_snapshots, "軽量ログと詳細スナップショットは同時に指定できません。");
    require(c.active_chains > 0 && c.active_chains <= c.archive_size, "稼働本数は1以上で保存集団容量以下にしてください。");
    require(c.sa_chunk_evaluations > 0 && c.sa_chunk_evaluations < c.chain_lifetime_evaluations,
            "SA区間の長さは正で、系統の寿命より短くしてください。");
    require(c.initial_archive_selection == "band_entropy", "初期選抜には band_entropy を指定してください。");
    require(c.archive_selection == "band_entropy" || c.archive_selection == "band_random",
            "集団更新には band_entropy または band_random を指定してください。");
    require(c.archive_update_rule == "band_whole_v1" || c.archive_update_rule == "band_selected_only_v2",
            "保存集団の更新規則には band_whole_v1 または band_selected_only_v2 を指定してください。");
    if (!c.archive_policy_schedule.empty()) {
        const auto& schedule = c.archive_policy_schedule;
        require(schedule == "always_entropy" || schedule == "always_quality" ||
                schedule == "constant_half" || schedule == "linear_decay",
                "選抜スケジュールには always_entropy、always_quality、constant_half、linear_decay のいずれかを指定してください。");
        require(c.method == "elite_pool_sa" && c.archive_update_rule == "band_selected_only_v2" &&
                c.max_evaluations > 0,
                "選抜スケジュールには elite_pool_sa、band_selected_only_v2、正の総評価予算を指定してください。");
        require(c.archive_selection == "band_entropy" || schedule == "linear_decay",
                "帯内無作為選抜と組み合わせるスケジュールには linear_decay を指定してください。");
    }
    require(c.max_evaluations >= 0 && std::isfinite(c.time_limit_seconds) && c.time_limit_seconds >= 0.0 &&
            (c.max_evaluations > 0 || c.time_limit_seconds > 0.0), "総評価予算または制限時間を正にしてください。");
    require(std::isfinite(c.sa_initial_temperature) && std::isfinite(c.sa_min_temperature) &&
            c.sa_initial_temperature >= c.sa_min_temperature && c.sa_min_temperature > 0.0,
            "温度は有限かつ、開始温度≧最低温度＞0としてください。");
    require(c.crossover_rate >= 0 && c.crossover_rate <= 1 && c.mutation_rate >= 0 && c.mutation_rate <= 1,
            "交叉率・突然変異率は0以上1以下にしてください。");
    require(c.plateau_patience_evaluations == 0 && c.plateau_min_evaluations == 0 && c.sa_cooling_evaluations == 0,
            "本方式には旧停滞停止または単独SA用の冷却長を指定できません。");
}

SearchResult run_elite_pool(const Instance& instance, const SearchConfig& config, std::uint32_t seed) {
    return PoolSearch(instance, config, seed).run();
}
} // namespace jssp
