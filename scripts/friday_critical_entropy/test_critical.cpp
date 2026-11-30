#include "critical_entropy.hpp"
#include <algorithm>
#include <iostream>
#include <stdexcept>

using namespace jssp;
using namespace jssp::critical_entropy;

void check(bool condition, const char* detail) {
    if (!condition) throw std::runtime_error(detail);
}

int main() {
    // Parallel longest paths on opposing job routes, each carries a different machine arc.
    Instance crossing{"two_paths", 2, 2, {{{0,1},{1,1}},{{1,1},{0,1}}}};
    const auto first = decode(crossing, {0,1,0,1});
    auto union_edges = critical_pairs(crossing, first);
    std::sort(union_edges.begin(), union_edges.end());
    check(union_edges == Features{{0,3},{1,2}}, "複数の最長経路の辺集合が不正です。");
    check(projected_bits(crossing, first, union_edges) == std::vector<unsigned char>{1,0},
          "仕事番号を基準にした符号が不正です。");

    Instance flow{"flow", 2, 2, {{{0,3},{1,7}},{{0,2},{1,1}}}};
    const auto bottleneck = decode(flow, {0,0,1,1});
    check(critical_pairs(flow, bottleneck) == Features{{1,3}}, "非クリティカルな機械辺が含まれています。");

    Instance slack{"job_only", 2, 2, {{{0,5},{1,5}},{{1,1},{0,1}}}};
    const auto job_path = decode(slack, {0,1,0,1});
    const auto none = critical_pairs(slack, job_path);
    check(none.empty(), "ジョブ辺だけの最長経路で機械辺を検出しました。");
    check(projected_bits(slack, job_path, none) == machine_order_bits(slack, job_path),
          "クリティカル機械辺が0のとき全対に復帰できません。");

    const std::vector<std::vector<unsigned char>> candidates = {{1,1,1},{1,0,0},{0,1,1},{1,0,0}};
    const auto all = [&](int c){ return candidates[c]; };
    const auto focus = [&](int c){ return std::vector<unsigned char>{candidates[c][0]}; };
    std::vector<int> all_counts{0,0,0}, restricted{0};
    check(choose_band({1,2}, all_counts, 2, all) == 2, "全対で帯内の最大Hを選べません。");
    check(choose_band({1,2}, restricted, 2, focus) == 1, "絞り込んだ対で帯内の最大Hを選べません。");
    check(restricted == std::vector<int>{1}, "帯をまたぐ集計の更新が不正です。");
    check(choose_band({3,1}, restricted, 3, focus) == 3, "同点でシャッフルの先頭を保持できません。");
    std::cout << "全ての玩具例を通過しました。\n";
}
