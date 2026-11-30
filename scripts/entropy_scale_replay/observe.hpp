// 既存の個体から順序だけを読み、標準エラーに少数票のヒストグラムを出す。
#pragma once
#include "evaluation.hpp"
#include <algorithm>
#include <iostream>
#include <vector>

namespace jssp {
inline void observe_order_votes(const Instance& instance, const std::vector<Individual>& population, int generation) {
    if (generation != 0 && generation != 1 && generation != 16 && generation != 50 &&
        generation != 250 && generation != 894 && generation != 1787) return;
    const int n = static_cast<int>(population.size());
    std::vector<int> votes;
    for (const auto& individual : population) {
        const auto bits = machine_order_bits(instance, individual);
        if (votes.empty()) votes.assign(bits.size(), 0);
        for (std::size_t i = 0; i < bits.size(); ++i) votes[i] += bits[i];
    }
    std::vector<int> histogram(n / 2 + 1, 0);
    for (int k : votes) ++histogram[std::min(k, n - k)];
    std::cerr << "votes " << generation << ' ' << n;
    for (int count : histogram) std::cerr << ' ' << count;
    std::cerr << '\n';
}
}
