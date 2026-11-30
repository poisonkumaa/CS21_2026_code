#pragma once
#include <array>
#include <algorithm>
#include <cstdint>
#include <limits>
#include <nlohmann/json.hpp>
#include "model.hpp"

namespace jssp {
// The parent references are only used while the preceding population is alive.
struct BirthParents {
    const Individual* first = nullptr;
    const Individual* second = nullptr;
};

struct BirthBin {
    std::int64_t n = 0, parent_sum = 0, child_sum = 0, better = 0, tied = 0;
    std::int64_t beats_start = 0, record_breaks = 0, slots = 0, band_slots = 0;
    std::int64_t elite_slots = 0, sa_elite_slots = 0;
};

class BirthObserver {
public:
    void add(const BirthParents& parents, Time child, Time generation_best,
             Time incumbent, std::int64_t evaluations, std::int64_t limit) {
        const int phase = static_cast<int>(std::min<std::int64_t>(3, (evaluations-1)*4/limit));
        const bool crossed = parents.second != nullptr;
        const Time best_parent = crossed ? std::min(parents.first->makespan, parents.second->makespan)
                                         : parents.first->makespan;
        int band = 0, elite = 0, improved_elite = 0;
        for (const auto* p : {parents.first, parents.second}) {
            if (!p) continue;
            elite += p->birth_slot >= 0;
            band += p->birth_slot > 0;
            improved_elite += p->birth_slot >= 0 && p->birth_slot_improved;
        }
        const int group = band ? 2 : (elite ? 1 : 0);
        auto& b = bins_[phase][group][crossed ? 1 : 0];
        ++b.n;
        b.parent_sum += best_parent;
        b.child_sum += child;
        b.better += child < best_parent;
        b.tied += child == best_parent;
        b.beats_start += child < generation_best;
        b.record_breaks += child < incumbent;
        b.slots += crossed ? 2 : 1;
        b.band_slots += band;
        b.elite_slots += elite;
        b.sa_elite_slots += improved_elite;
        best_child_ = std::min(best_child_, child);
    }

    void complete_generation() {
        ++full_generations_;
        best_sum_ += best_child_;
        best_child_ = std::numeric_limits<Time>::max();
    }

    nlohmann::json summary() const {
        auto rows = nlohmann::json::array();
        for (int p=0; p<4; ++p) for (int g=0; g<3; ++g) for (int x=0; x<2; ++x) {
            const auto& b = bins_[p][g][x];
            if (!b.n) continue;
            rows.push_back({{"phase",p+1},{"parent_group",g},{"crossed",x==1},
                {"children",b.n},{"better_parent_sum",b.parent_sum},{"child_sum",b.child_sum},
                {"beats_parent",b.better},{"ties_parent",b.tied},{"beats_generation_start",b.beats_start},
                {"beats_incumbent",b.record_breaks},{"parent_slots",b.slots},{"band_slots",b.band_slots},
                {"elite_slots",b.elite_slots},{"sa_refined_elite_slots",b.sa_elite_slots}});
        }
        return {{"bins",rows},{"full_broods",full_generations_},{"best_child_sum",best_sum_}};
    }

private:
    BirthBin bins_[4][3][2]{};
    Time best_child_ = std::numeric_limits<Time>::max();
    std::int64_t full_generations_ = 0, best_sum_ = 0;
};
}
