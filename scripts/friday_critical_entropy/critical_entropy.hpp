#pragma once

#include "evaluation.hpp"

#include <algorithm>
#include <cmath>
#include <numeric>
#include <utility>
#include <vector>

namespace jssp::critical_entropy {

using Features = std::vector<std::pair<int, int>>;

// Both endpoints are operation indices, always oriented by job ID for projection.
// Positive durations make increasing start time a topological order of both
// the prescribed job arcs and the consecutive machine-order arcs.
inline Features critical_pairs(const Instance& instance, const Individual& reference) {
    const auto& schedule = reference.schedule;
    const int count = static_cast<int>(schedule.size());
    std::vector<int> topo(count);
    std::iota(topo.begin(), topo.end(), 0);
    std::sort(topo.begin(), topo.end(), [&](int a, int b) { return schedule[a].start < schedule[b].start; });
    std::vector<int> machine_next(count, -1), last(instance.machines, -1);
    for (int node : topo) {
        int& predecessor = last[schedule[node].machine];
        if (predecessor >= 0) machine_next[predecessor] = node;
        predecessor = node;
    }
    auto job_next = [&](int node) { return schedule[node].step + 1 < instance.machines ? node + 1 : -1; };
    auto duration = [&](int node) { return schedule[node].end - schedule[node].start; };
    std::vector<Time> earliest(count, 0), tail(count, 0);
    Time length = 0;
    for (int node : topo) {
        const Time end = earliest[node] + duration(node);
        length = std::max(length, end);
        for (int successor : {job_next(node), machine_next[node]}) {
            if (successor >= 0) earliest[successor] = std::max(earliest[successor], end);
        }
    }
    for (auto it = topo.rbegin(); it != topo.rend(); ++it) {
        const int node = *it;
        Time remaining = 0;
        for (int successor : {job_next(node), machine_next[node]}) {
            if (successor >= 0) remaining = std::max(remaining, tail[successor]);
        }
        tail[node] = duration(node) + remaining;
    }
    Features pairs;
    for (int node : topo) {
        const int next = machine_next[node];
        if (next >= 0 && earliest[node] + duration(node) + tail[next] == length) {
            pairs.emplace_back(std::min(node, next), std::max(node, next));
        }
    }
    return pairs;
}

inline std::vector<unsigned char> projected_bits(const Instance& instance, const Individual& value,
                                                 const Features& pairs) {
    if (pairs.empty()) return machine_order_bits(instance, value);
    std::vector<unsigned char> result;
    result.reserve(pairs.size());
    for (const auto& pair : pairs) {
        result.push_back(value.schedule[pair.first].start < value.schedule[pair.second].start);
    }
    return result;
}

// The input candidate order is the already shuffled quality band. Strict
// comparison preserves the baseline tie break. Counts persist across bands.
template<typename BitGetter>
int choose_band(const std::vector<int>& candidates, std::vector<int>& ones, int size, BitGetter bits_of) {
    std::vector<double> weights(size / 2 + 1);
    for (int i = 1; i <= size / 2; ++i) {
        const double p = static_cast<double>(i) / size;
        weights[i] = -p * std::log2(p) - (1 - p) * std::log2(1 - p);
    }
    double best_score = -1;
    int chosen = candidates.front();
    std::vector<unsigned char> best_bits;
    std::vector<int> histogram(weights.size());
    for (int candidate : candidates) {
        auto bits = bits_of(candidate);
        std::fill(histogram.begin(), histogram.end(), 0);
        for (std::size_t i = 0; i < ones.size(); ++i) {
            const int count = ones[i] + bits[i];
            ++histogram[std::min(count, size - count)];
        }
        const double score = std::inner_product(histogram.begin(), histogram.end(), weights.begin(), 0.0);
        if (score > best_score) {
            best_score = score;
            chosen = candidate;
            best_bits = std::move(bits);
        }
    }
    for (std::size_t i = 0; i < ones.size(); ++i) ones[i] += best_bits[i];
    return chosen;
}

}  // namespace jssp::critical_entropy
