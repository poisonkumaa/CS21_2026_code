#pragma once

#include <algorithm>
#include <cstddef>
#include <random>
#include <vector>

namespace jssp::operators {

inline double unit(std::mt19937& rng) {
    return std::uniform_real_distribution<double>(0.0, 1.0)(rng);
}

inline std::size_t index(std::mt19937& rng, std::size_t size) {
    return std::uniform_int_distribution<std::size_t>(0, size - 1)(rng);
}

inline std::vector<int> pox(int jobs, std::mt19937& rng, const std::vector<int>& first,
                           const std::vector<int>& second) {
    if (jobs < 2) {
        return first;
    }
    // POX fixes every occurrence of selected jobs in the first parent and
    // fills the other positions in second-parent order. Job counts survive.
    std::vector<bool> selected(static_cast<std::size_t>(jobs), false);
    int count = 0;
    for (int job = 0; job < jobs; ++job) {
        selected[static_cast<std::size_t>(job)] = unit(rng) < 0.5;
        count += selected[static_cast<std::size_t>(job)] ? 1 : 0;
    }
    if (count == 0) {
        selected[index(rng, selected.size())] = true;
    } else if (count == jobs) {
        selected[index(rng, selected.size())] = false;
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

inline bool different_job_positions(int jobs, std::mt19937& rng, const std::vector<int>& chromosome,
                             std::size_t& first, std::size_t& second) {
    if (jobs < 2 || chromosome.size() < 2) {
        return false;
    }
    first = index(rng, chromosome.size());
    // Bound rejection sampling, so degenerate or concentrated chromosomes
    // cannot cause an unbounded retry loop.
    for (int attempt = 0; attempt < 16; ++attempt) {
        second = index(rng, chromosome.size());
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

inline bool neighbor(int jobs, std::mt19937& rng, std::vector<int>& chromosome) {
    std::size_t a = 0;
    std::size_t b = 0;
    if (!different_job_positions(jobs, rng, chromosome, a, b)) return false;
    if (unit(rng) < 0.5) {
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
    return true;
}

inline void mutate(int jobs, std::mt19937& rng, std::vector<int>& chromosome) {
    std::size_t a = 0;
    std::size_t b = 0;
    if (different_job_positions(jobs, rng, chromosome, a, b)) {
        std::swap(chromosome[a], chromosome[b]);
    }
}

} // namespace jssp::operators
