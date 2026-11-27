#include "../src/evaluation.hpp"

#include <algorithm>
#include <cmath>
#include <exception>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

void require(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void require_near(double actual, double expected, const std::string& message) {
    require(std::isfinite(actual) && std::abs(actual - expected) < 1e-12,
            message + ": 実際の値 " + std::to_string(actual));
}

template <class Function>
void require_invalid(Function function, const std::string& message) {
    try {
        function();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error(message);
}

jssp::Instance crossed_instance() {
    return {"crossed", 2, 2, {{{0, 1}, {1, 1}}, {{1, 1}, {0, 1}}}};
}

void test_tiny_and_large_times() {
    const auto instance = crossed_instance();
    jssp::validate_instance(instance);
    const auto solution = jssp::decode(instance, {0, 1, 0, 1});
    require(jssp::validate_schedule(instance, solution).empty(), "小規模問題のスケジュールが実行可能である必要があります。");
    require(solution.makespan == 2, "交差する経路の問題のメイクスパンは2です。");
    require(jssp::lower_bound(instance) == 2, "交差する経路の問題では下界が最適値と一致します。");
    for (std::size_t index = 0; index < solution.schedule.size(); ++index) {
        require(solution.schedule[index].job == static_cast<int>(index / 2) &&
                    solution.schedule[index].step == static_cast<int>(index % 2),
                "復号結果の工程番号が標準の並び順と一致していません。");
    }

    const jssp::Instance large{"large", 1, 2,
                               {{{0, 3000000000LL}, {1, 3000000000LL}}}};
    jssp::validate_instance(large);
    const auto large_solution = jssp::decode(large, {0, 0});
    require(large_solution.makespan == 6000000000LL, "時刻を32ビットに切り詰めないでください。");
    require(jssp::lower_bound(large) == 6000000000LL, "下界の合計は64ビットで計算する必要があります。");
    require(jssp::validate_schedule(large, large_solution).empty(), "大きな処理時間でもスケジュールが実行可能である必要があります。");

    const jssp::Instance bottleneck{"bottleneck", 3, 2,
                                    {{{0, 5}, {1, 1}}, {{0, 5}, {1, 1}},
                                     {{1, 1}, {0, 5}}}};
    require(jssp::lower_bound(bottleneck) == 15, "下界には機械ごとの総処理時間を含める必要があります。");
}

void test_gap_insertion() {
    const jssp::Instance instance{"gap", 3, 2,
                                 {{{0, 2}, {1, 1}}, {{1, 7}, {0, 2}},
                                  {{0, 3}, {1, 1}}}};
    jssp::validate_instance(instance);
    const auto solution = jssp::decode(instance, {0, 1, 1, 2, 0, 2});
    require(solution.schedule[3].start == 7 && solution.schedule[3].end == 9,
            "挿入前に後方の機械使用区間が確保されている必要があります。");
    require(solution.schedule[4].start == 2 && solution.schedule[4].end == 5,
            "復号では末尾より前にある使用可能な空き時間へ工程を挿入する必要があります。");
    require(solution.makespan == 9, "空き時間への挿入後のメイクスパンは9です。");
    require(jssp::validate_schedule(instance, solution).empty(), "空き時間への挿入後も制約を満たす必要があります。");

    const jssp::Instance exact{"exact-gap", 2, 2,
                              {{{1, 5}, {0, 2}}, {{0, 5}, {1, 2}}}};
    jssp::validate_instance(exact);
    const auto exact_solution = jssp::decode(exact, {0, 0, 1, 1});
    require(exact_solution.schedule[2].start == 0 && exact_solution.schedule[2].end == 5,
            "空き時間と処理時間が一致する場合も工程を挿入する必要があります。");
    require(exact_solution.makespan == 7, "空き時間にちょうど入る場合のメイクスパンは7です。");
    require(jssp::validate_schedule(exact, exact_solution).empty(), "空き時間にちょうど入る解も実行可能である必要があります。");
}

void test_invalid_instances_and_chromosomes() {
    auto invalid = crossed_instance();
    invalid.jobs = 0;
    require_invalid([&] { jssp::validate_instance(invalid); }, "ジョブ数0は拒否する必要があります。");
    require(!jssp::validate_schedule(invalid, {}).empty(), "検証では不正な問題データを報告する必要があります。");
    invalid = crossed_instance();
    invalid.machines = 0;
    require_invalid([&] { jssp::validate_instance(invalid); }, "機械数0は拒否する必要があります。");
    invalid = crossed_instance();
    invalid.operations.pop_back();
    require_invalid([&] { jssp::validate_instance(invalid); }, "不足しているジョブデータは拒否する必要があります。");
    invalid = crossed_instance();
    invalid.operations[0].pop_back();
    require_invalid([&] { jssp::validate_instance(invalid); }, "工程が不足している場合は拒否する必要があります。");
    invalid = crossed_instance();
    invalid.operations[0][0].machine = 1;
    require_invalid([&] { jssp::validate_instance(invalid); }, "同じ機械の複数回使用は拒否する必要があります。");
    invalid = crossed_instance();
    invalid.operations[0][0].machine = -1;
    require_invalid([&] { jssp::validate_instance(invalid); }, "範囲外の機械番号は拒否する必要があります。");
    invalid = crossed_instance();
    invalid.operations[0][0].duration = 0;
    require_invalid([&] { jssp::validate_instance(invalid); }, "処理時間0は拒否する必要があります。");
    invalid.operations[0][0].duration = -1;
    require_invalid([&] { jssp::validate_instance(invalid); }, "負の処理時間は拒否する必要があります。");
    invalid = crossed_instance();
    invalid.operations[0][0].duration = std::numeric_limits<jssp::Time>::max() / 4;
    require_invalid([&] { jssp::validate_instance(invalid); }, "上限を超える処理時間の合計は拒否する必要があります。");

    const auto instance = crossed_instance();
    require_invalid([&] { jssp::decode(instance, {0, 1}); }, "長さが不足する染色体は拒否する必要があります。");
    require_invalid([&] { jssp::decode(instance, {0, 1, 0, 1, 0}); }, "長すぎる染色体は拒否する必要があります。");
    require_invalid([&] { jssp::decode(instance, {-1, 1, 0, 1}); }, "負のジョブ番号は拒否する必要があります。");
    require_invalid([&] { jssp::decode(instance, {0, 1, 0, 2}); }, "範囲外のジョブ番号は拒否する必要があります。");
    require_invalid([&] { jssp::decode(instance, {0, 0, 0, 1}); }, "ジョブの出現回数が不均等な染色体は拒否する必要があります。");
}

void test_schedule_validation() {
    const jssp::Instance instance{"same-route", 2, 2,
                                 {{{0, 1}, {1, 1}}, {{0, 1}, {1, 1}}}};
    jssp::validate_instance(instance);
    const auto valid = jssp::decode(instance, {0, 0, 1, 1});
    require(jssp::validate_schedule(instance, valid).empty(), "検証用スケジュールは実行可能である必要があります。");

    auto modified = valid;
    modified.chromosome = {-99};
    std::reverse(modified.schedule.begin(), modified.schedule.end());
    require(jssp::validate_schedule(instance, modified).empty(),
            "検証は染色体や要素の並び順に依存せずスケジュールを確認する必要があります。");

    modified = valid;
    modified.schedule[2].start = 0;
    modified.schedule[2].end = 1;
    require(jssp::validate_schedule(instance, modified).find("処理時間が重複") != std::string::npos,
            "先行制約とは独立に機械上の処理時間の重複を検出する必要があります。");

    modified = valid;
    modified.schedule[0].start = 3;
    modified.schedule[0].end = 4;
    modified.makespan = 4;
    require(jssp::validate_schedule(instance, modified).find("先行制約") != std::string::npos,
            "機械上の重複とは独立に先行制約違反を検出する必要があります。");

    modified = valid;
    modified.schedule[0].end = 0;
    require(jssp::validate_schedule(instance, modified).find("処理時間") != std::string::npos,
            "指定と異なる処理時間は拒否する必要があります。");
    modified = valid;
    modified.schedule.pop_back();
    require(!jssp::validate_schedule(instance, modified).empty(), "工程が不足している場合は拒否する必要があります。");
    modified = valid;
    modified.schedule[2] = modified.schedule[0];
    require(jssp::validate_schedule(instance, modified).find("重複") != std::string::npos,
            "重複する工程は拒否する必要があります。");
    modified = valid;
    modified.schedule[0].machine = 1;
    require(jssp::validate_schedule(instance, modified).find("機械") != std::string::npos,
            "指定と異なる機械への割当は拒否する必要があります。");
    modified = valid;
    modified.schedule[0].job = 2;
    require(!jssp::validate_schedule(instance, modified).empty(), "範囲外のジョブは拒否する必要があります。");
    modified = valid;
    modified.schedule[0].start = -1;
    modified.schedule[0].end = 0;
    require(!jssp::validate_schedule(instance, modified).empty(), "負の開始時刻は拒否する必要があります。");
    modified = valid;
    ++modified.makespan;
    require(jssp::validate_schedule(instance, modified).find("メイクスパン") != std::string::npos,
            "スケジュールと一致しないメイクスパンは拒否する必要があります。");
}

void test_entropy() {
    const auto crossed = crossed_instance();
    const auto clone = jssp::decode(crossed, {0, 1, 0, 1});
    require_near(jssp::normalized_entropy(crossed, {clone, clone, clone}), 0.0,
                 "各機械の順序が異なっていても、全個体が同じ解ならエントロピーは0です。");
    require_near(jssp::normalized_entropy(crossed, {clone}), 0.0, "1個体の個体群のエントロピーは0です。");
    require_invalid([&] { jssp::normalized_entropy(crossed, {}); }, "空の個体群は拒否する必要があります。");

    const jssp::Instance instance{"same-route", 2, 2,
                                 {{{0, 1}, {1, 1}}, {{0, 1}, {1, 1}}}};
    jssp::validate_instance(instance);
    const auto first = jssp::decode(instance, {0, 0, 1, 1});
    const auto second = jssp::decode(instance, {1, 1, 0, 0});
    require(jssp::machine_order_bits(instance, first) == std::vector<unsigned char>({1, 1}) &&
            jssp::machine_order_bits(instance, second) == std::vector<unsigned char>({0, 0}),
            "エリート選択のビット列は機械上のジョブ対順序を表す必要があります。");
    require_near(jssp::normalized_entropy(instance, {first, second}), 1.0,
                 "前後関係の頻度が同じ場合、エントロピーは最大です。");
    const double expected = -0.25 * std::log2(0.25) - 0.75 * std::log2(0.75);
    require_near(jssp::normalized_entropy(instance, {first, first, first, second}), expected,
                 "頻度が異なる場合は二値エントロピーを計算する必要があります。");

    auto reordered = first;
    std::reverse(reordered.schedule.begin(), reordered.schedule.end());
    reordered.chromosome.clear();
    require_near(jssp::normalized_entropy(instance, {first, reordered}), 0.0,
                 "エントロピーは表現方法に依存せず実際の機械上の処理順序から計算する必要があります。");

    const jssp::Instance half{"half", 2, 2,
                             {{{0, 1}, {1, 2}}, {{1, 2}, {0, 1}}}};
    jssp::validate_instance(half);
    const auto half_first = jssp::decode(half, {0, 0, 1, 1});
    const auto half_second = jssp::decode(half, {1, 1, 0, 0});
    require_near(jssp::normalized_entropy(half, {half_first, half_second}), 0.5,
                 "エントロピーは個体間の頻度から機械ごとに計算し、その後で平均する必要があります。");

    const jssp::Instance single{"single", 1, 2, {{{1, 3}, {0, 2}}}};
    jssp::validate_instance(single);
    const auto only = jssp::decode(single, {0, 0});
    require_near(jssp::normalized_entropy(single, {only, only}), 0.0, "1ジョブの問題には比較するジョブ対がありません。");

    auto broken = first;
    broken.schedule.clear();
    require_invalid([&] { jssp::normalized_entropy(instance, {first, broken}); },
                    "不正なスケジュールからエントロピーを計算してはいけません。");
}

void test_all_small_chromosomes() {
    const jssp::Instance instance{"exhaustive", 3, 3,
                                 {{{0, 2}, {2, 1}, {1, 3}},
                                  {{1, 3}, {0, 2}, {2, 2}},
                                  {{2, 2}, {1, 1}, {0, 4}}}};
    jssp::validate_instance(instance);
    const auto bound = jssp::lower_bound(instance);
    std::vector<int> chromosome{0, 0, 0, 1, 1, 1, 2, 2, 2};
    std::size_t checked = 0;
    do {
        const auto solution = jssp::decode(instance, chromosome);
        const auto error = jssp::validate_schedule(instance, solution);
        require(error.empty(), "出現回数が正しいすべての染色体を実行可能な解へ復号する必要があります: " + error);
        require(solution.makespan >= bound, "復号結果のメイクスパンが総処理時間に基づく下界を下回っています。");
        ++checked;
    } while (std::next_permutation(chromosome.begin(), chromosome.end()));
    require(checked == 1680, "異なる小規模染色体1680通りをすべて検証する必要があります。");
}

}  // namespace

int main() {
    try {
        test_tiny_and_large_times();
        test_gap_insertion();
        test_invalid_instances_and_chromosomes();
        test_schedule_validation();
        test_entropy();
        test_all_small_chromosomes();
        std::cout << "コアテストに成功しました（染色体1680通りの全列挙検証を含む）。\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "コアテストに失敗しました: " << error.what() << '\n';
        return 1;
    }
}
