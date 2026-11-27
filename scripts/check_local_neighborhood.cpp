// Examine one saved JSSP chromosome. Python supplies the verified instance and schedule.
#include "evaluation.hpp"

#include <algorithm>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using Clock = std::chrono::steady_clock;
using jssp::Time;

template<class T>
T read_number() {
    T value;
    if (!(std::cin >> value)) throw std::invalid_argument("入力の数値を読み取れません。");
    return value;
}

void run() {
    jssp::Instance instance;
    instance.jobs = read_number<int>();
    instance.machines = read_number<int>();
    if (instance.jobs <= 0 || instance.machines <= 0)
        throw std::invalid_argument("ジョブ数と機械数は正値で指定してください。");
    instance.operations.resize(instance.jobs);
    for (auto& job : instance.operations) {
        for (int step = 0; step < instance.machines; ++step) {
            int machine = read_number<int>();
            Time duration = read_number<Time>();
            job.push_back({machine, duration});
        }
    }
    jssp::validate_instance(instance);
    const auto size = static_cast<std::size_t>(instance.jobs) * instance.machines;
    std::vector<int> original(size);
    for (auto& job : original) job = read_number<int>();
    const Time recorded = read_number<Time>();
    const Time optimum = read_number<Time>();
    const auto initial = jssp::decode(instance, original);
    if (initial.makespan != recorded || recorded < optimum || optimum <= 0)
        throw std::invalid_argument("保存makespan・染色体の復号値・公開最適値が整合していません。");
    for (const auto& operation : initial.schedule) {
        const int machine = read_number<int>();
        const Time start = read_number<Time>();
        const Time end = read_number<Time>();
        if (operation.machine != machine || operation.start != start || operation.end != end)
            throw std::invalid_argument("保存スケジュールと元の染色体の復号結果が一致しません。");
    }
    std::string extra;
    if (std::cin >> extra) throw std::invalid_argument("入力末尾に余分な項目があります。");

    const auto started = Clock::now();
    std::uint64_t swaps = 0, inserts = 0;
    std::vector<int> candidate = original;
    auto emit = [&](const char* move, std::size_t from, std::size_t to, Time score) {
        const double elapsed = std::chrono::duration<double>(Clock::now() - started).count();
        std::cout << move << ' ' << from << ' ' << to << ' ' << score << ' '
                  << swaps << ' ' << inserts << ' ' << std::setprecision(16) << elapsed << '\n';
    };
    auto improves = [&](const char* move, std::size_t from, std::size_t to) {
        const auto score = jssp::decode(instance, candidate).makespan;
        if (score < optimum) throw std::runtime_error("公開最適値を下回る復号結果です。");
        if (score >= recorded) return false;
        emit(move, from, to, score);
        return true;
    };
    for (std::size_t left = 0; left < size; ++left) {
        for (std::size_t right = left + 1; right < size; ++right) {
            if (original[left] != original[right]) {
                candidate = original;
                std::swap(candidate[left], candidate[right]);
                ++swaps;
                if (improves("swap", left, right)) return;
            }
            // The destination is the final index of the moved occurrence. Equal
            // endpoints can still give a different chromosome across another job.
            candidate = original;
            std::rotate(candidate.begin() + left, candidate.begin() + left + 1, candidate.begin() + right + 1);
            if (candidate != original) {
                ++inserts;
                if (improves("insert", left, right)) return;
            }
            candidate = original;
            std::rotate(candidate.begin() + left, candidate.begin() + right, candidate.begin() + right + 1);
            if (candidate != original) {
                ++inserts;
                if (improves("insert", right, left)) return;
            }
        }
    }
    emit("local", 0, 0, recorded);
}
}  // namespace

int main() {
    try {
        run();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "近傍の検証に失敗しました：" << error.what() << '\n';
        return 1;
    }
}
