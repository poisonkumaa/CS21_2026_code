#ifdef _WIN32
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0600
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#endif

#include "io.hpp"
#include "evaluation.hpp"

#include <algorithm>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <memory>
#include <new>
#include <sstream>
#include <stdexcept>
#include <system_error>
#include <type_traits>
#include <fcntl.h>
#include <sys/stat.h>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <shellapi.h>
#include <io.h>
#else
#include <unistd.h>
#endif

namespace jssp {
namespace {
using File = std::unique_ptr<std::FILE, int (*)(std::FILE*)>;

#ifdef _WIN32
std::wstring wide(const std::string& value) {
    if (value.empty()) return {};
    const int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
                                         value.c_str(), -1, nullptr, 0);
    if (!count) throw std::runtime_error("文字列が正しいUTF-8ではありません。");
    std::wstring output(static_cast<std::size_t>(count), L'\0');
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, value.c_str(), -1,
                        &output[0], count);
    output.pop_back();
    return output;
}
std::string utf8(const wchar_t* value) {
    const int count = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS,
                                         value, -1, nullptr, 0, nullptr, nullptr);
    if (!count) throw std::runtime_error("コマンドライン引数をUTF-8へ変換できません。");
    std::string output(static_cast<std::size_t>(count), '\0');
    WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value, -1,
                        &output[0], count, nullptr, nullptr);
    output.pop_back();
    return output;
}
std::wstring absolute_path(const std::string& path) {
    const auto input = wide(path);
    const DWORD count = GetFullPathNameW(input.c_str(), 0, nullptr, nullptr);
    if (!count) throw std::runtime_error("パスを解決できません: " + path);
    std::wstring output(count, L'\0');
    const DWORD written = GetFullPathNameW(input.c_str(), count, &output[0], nullptr);
    if (!written || written >= count) throw std::runtime_error("パスを解決できません: " + path);
    output.resize(written);
    return output;
}
#endif

void write_stream_utf8(const std::string& text, bool error_stream) {
    auto& stream = error_stream ? std::cerr : std::cout;
#ifdef _WIN32
    const HANDLE handle = GetStdHandle(error_stream ? STD_ERROR_HANDLE : STD_OUTPUT_HANDLE);
    DWORD mode = 0;
    if (handle != INVALID_HANDLE_VALUE && handle != nullptr && GetConsoleMode(handle, &mode)) {
        // WriteConsoleW bypasses the shared console code page. Pipes and files
        // instead receive exactly the same UTF-8 bytes used in result JSON.
        stream.flush();
        const auto text_wide = wide(text);
        std::size_t offset = 0;
        while (offset < text_wide.size()) {
            auto count = static_cast<DWORD>(std::min<std::size_t>(16384, text_wide.size() - offset));
            if (offset + count < text_wide.size() && text_wide[offset + count - 1] >= 0xD800 &&
                text_wide[offset + count - 1] <= 0xDBFF) --count;
            DWORD written = 0;
            if (!WriteConsoleW(handle, text_wide.data() + offset, count, &written, nullptr) || !written)
                throw std::runtime_error("コンソールに出力できません。");
            offset += written;
        }
        return;
    }
#endif
    stream << text;
    if (!stream) throw std::runtime_error(error_stream ? "標準エラー出力に書き込めません。"
                                                     : "標準出力に書き込めません。");
}

std::int64_t integer_token(const std::string& token) {
    std::size_t consumed = 0;
    try {
        const auto value = std::stoll(token, &consumed);
        if (consumed == token.size()) return value;
    } catch (const std::exception&) {
        // Convert both lexical errors and overflow into an input diagnostic.
    }
    throw std::invalid_argument("問題データの値を64ビット整数として読み取れません: " + token);
}

std::int64_t json_integer(const Json& value, const std::string& key) {
    if (!value.is_number_integer())
        throw std::invalid_argument("設定項目には整数を指定してください: " + key);
    if (value.is_number_unsigned()) {
        const auto unsigned_value = value.get<std::uint64_t>();
        if (unsigned_value > static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max()))
            throw std::invalid_argument("設定項目の整数が大きすぎます: " + key);
        return static_cast<std::int64_t>(unsigned_value);
    }
    return value.get<std::int64_t>();
}
} // namespace

void write_stdout_utf8(const std::string& text) {
    write_stream_utf8(text, false);
}

void write_stderr_utf8(const std::string& text) noexcept {
    try {
        write_stream_utf8(text, true);
    } catch (...) {
        // A broken diagnostic stream must not cause a second uncaught error.
    }
}

std::string error_message_ja(const std::exception& error) {
    if (const auto* parsed = dynamic_cast<const Json::parse_error*>(&error))
        return "JSONの書式が正しくありません（位置: " + std::to_string(parsed->byte) + "バイト）。";
    if (dynamic_cast<const Json::type_error*>(&error))
        return "JSONの値の型が正しくありません。";
    if (dynamic_cast<const Json::out_of_range*>(&error))
        return "JSONの数値または要素の指定が扱える範囲を超えています。";
    if (const auto* json_error = dynamic_cast<const Json::exception*>(&error))
        return "JSONの処理に失敗しました（エラー番号: " + std::to_string(json_error->id) + "）。";
    if (dynamic_cast<const std::bad_alloc*>(&error))
        return "処理に必要なメモリを確保できません。問題規模や個体数を小さくしてください。";
    if (dynamic_cast<const std::length_error*>(&error))
        return "データが大きすぎるため処理できません。";
    if (dynamic_cast<const std::out_of_range*>(&error))
        return "数値または要素の指定が扱える範囲を超えています。";
    if (const auto* system_error = dynamic_cast<const std::system_error*>(&error))
        return "OSの処理に失敗しました（エラー番号: " + std::to_string(system_error->code().value()) + "）。";
    const std::string message = error.what();
    if (std::any_of(message.begin(), message.end(), [](unsigned char byte) { return byte >= 0x80; }))
        return message;
    return "処理中に予期しないエラーが発生しました。入力と設定を確認してください。";
}

std::vector<std::string> command_line_utf8(int argc, char** argv) {
    std::vector<std::string> output;
#ifdef _WIN32
    (void)argc;
    (void)argv;
    int wide_argc = 0;
    auto wide_argv = CommandLineToArgvW(GetCommandLineW(), &wide_argc);
    if (!wide_argv) throw std::runtime_error("コマンドライン引数を読み取れません。");
    try {
        for (int i = 0; i < wide_argc; ++i) output.push_back(utf8(wide_argv[i]));
    } catch (...) {
        LocalFree(wide_argv);
        throw;
    }
    LocalFree(wide_argv);
#else
    for (int i = 0; i < argc; ++i) output.emplace_back(argv[i]);
#endif
    return output;
}

std::string read_text(const std::string& path) {
#ifdef _WIN32
    File file(_wfopen(wide(path).c_str(), L"rb"), &std::fclose);
#else
    File file(std::fopen(path.c_str(), "rb"), &std::fclose);
#endif
    if (!file) throw std::runtime_error("入力ファイルを開けません。パスとアクセス権を確認してください: " + path);
    std::string contents;
    char buffer[8192];
    std::size_t count = 0;
    while ((count = std::fread(buffer, 1, sizeof(buffer), file.get())) != 0) {
        contents.append(buffer, count);
        if (contents.size() > 32 * 1024 * 1024)
            throw std::runtime_error("入力ファイルが初版の上限32 MiBを超えています: " + path);
    }
    if (std::ferror(file.get())) throw std::runtime_error("入力ファイルを読み取れません: " + path);
    if (contents.compare(0, 3, "\xEF\xBB\xBF") == 0) contents.erase(0, 3);
    return contents;
}

bool same_path(const std::string& first, const std::string& second) {
    if (first.empty() || second.empty()) return false;
#ifdef _WIN32
    const auto a = absolute_path(first);
    const auto b = absolute_path(second);
    if (CompareStringOrdinal(a.c_str(), -1, b.c_str(), -1, TRUE) == CSTR_EQUAL) return true;
    // Existing files can have different names but the same identity (links).
    const DWORD share = FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE;
    HANDLE first_handle = CreateFileW(a.c_str(), 0, share, nullptr, OPEN_EXISTING, 0, nullptr);
    HANDLE second_handle = CreateFileW(b.c_str(), 0, share, nullptr, OPEN_EXISTING, 0, nullptr);
    BY_HANDLE_FILE_INFORMATION first_info{}, second_info{};
    const bool readable = first_handle != INVALID_HANDLE_VALUE && second_handle != INVALID_HANDLE_VALUE &&
        GetFileInformationByHandle(first_handle, &first_info) && GetFileInformationByHandle(second_handle, &second_info);
    if (first_handle != INVALID_HANDLE_VALUE) CloseHandle(first_handle);
    if (second_handle != INVALID_HANDLE_VALUE) CloseHandle(second_handle);
    return readable && first_info.dwVolumeSerialNumber == second_info.dwVolumeSerialNumber &&
        first_info.nFileIndexHigh == second_info.nFileIndexHigh && first_info.nFileIndexLow == second_info.nFileIndexLow;
#else
    struct stat first_info{}, second_info{};
    if (stat(first.c_str(), &first_info) == 0 && stat(second.c_str(), &second_info) == 0 &&
        first_info.st_dev == second_info.st_dev && first_info.st_ino == second_info.st_ino) return true;
    std::unique_ptr<char, decltype(&std::free)> a(realpath(first.c_str(), nullptr), &std::free);
    std::unique_ptr<char, decltype(&std::free)> b(realpath(second.c_str(), nullptr), &std::free);
    return a && b ? std::string(a.get()) == b.get() : first == second;
#endif
}

void write_result(const std::string& path, const Json& value, bool overwrite) {
    // Serialize before opening the destination, so serialization errors do not
    // truncate a previous result. Exclusive create is the default.
    const std::string content = value.dump(2, ' ', false, Json::error_handler_t::replace) + "\n";
    if (path.empty()) {
        write_stdout_utf8(content);
        return;
    }
    int descriptor = -1;
#ifdef _WIN32
    const int flags = _O_WRONLY | _O_CREAT | _O_BINARY | (overwrite ? _O_TRUNC : _O_EXCL);
    descriptor = _wopen(wide(path).c_str(), flags, _S_IREAD | _S_IWRITE);
    std::FILE* raw = descriptor < 0 ? nullptr : _fdopen(descriptor, "wb");
#else
    const int flags = O_WRONLY | O_CREAT | (overwrite ? O_TRUNC : O_EXCL);
    descriptor = open(path.c_str(), flags, 0666);
    std::FILE* raw = descriptor < 0 ? nullptr : fdopen(descriptor, "wb");
#endif
    if (!raw) {
        if (descriptor >= 0) {
#ifdef _WIN32
            _close(descriptor);
#else
            close(descriptor);
#endif
        }
        throw std::runtime_error("出力ファイルを作成できません。親フォルダの存在・アクセス権と、同名ファイルの有無を確認してください（上書きには --force が必要です）: " + path);
    }
    File file(raw, &std::fclose);
    if (std::fwrite(content.data(), 1, content.size(), file.get()) != content.size() ||
        std::fflush(file.get()) != 0)
        throw std::runtime_error("結果を最後まで書き込めません: " + path);
    if (std::fclose(file.release()) != 0)
        throw std::runtime_error("結果ファイルを閉じられません: " + path);
}

Instance load_instance(const std::string& path) {
    const auto text = read_text(path);
    std::istringstream lines(text);
    std::vector<std::int64_t> values;
    std::string line;
    while (std::getline(lines, line)) {
        auto comment = line.find('#');
        const auto slash_comment = line.find("//");
        if (slash_comment != std::string::npos) comment = std::min(comment, slash_comment);
        if (comment != std::string::npos) line.erase(comment);
        std::istringstream tokens(line);
        std::string token;
        while (tokens >> token) values.push_back(integer_token(token));
    }
    if (values.size() < 2 || values[0] <= 0 || values[1] <= 0 ||
        values[0] > 1000000 || values[1] > 1000000 || values[0] * values[1] > 1000000)
        throw std::invalid_argument("標準JSSPのテキスト形式で指定してください。先頭は正のジョブ数・機械数で、工程数の上限は1,000,000です。");
    const auto operation_count = static_cast<std::size_t>(values[0] * values[1]);
    if (values.size() != 2 + 2 * operation_count)
        throw std::invalid_argument("機械番号・処理時間の組数が一致しません。各ジョブが各機械を1回ずつ使う標準JSSPテキスト形式にのみ対応しています。");
    Instance instance;
    const auto begin = path.find_last_of("/\\");
    instance.name = path.substr(begin == std::string::npos ? 0 : begin + 1);
    const auto extension = instance.name.find_last_of('.');
    if (extension != std::string::npos) instance.name.erase(extension);
    instance.jobs = static_cast<int>(values[0]);
    instance.machines = static_cast<int>(values[1]);
    instance.operations.resize(instance.jobs);
    std::size_t cursor = 2;
    for (auto& job : instance.operations) {
        for (int step = 0; step < instance.machines; ++step) {
            const auto machine = values[cursor++];
            const auto duration = values[cursor++];
            if (machine < 0 || machine >= instance.machines)
                throw std::invalid_argument("機械番号は0以上、機械数未満にしてください。");
            job.push_back({static_cast<int>(machine), duration});
        }
    }
    validate_instance(instance);
    return instance;
}

Json config_json(const SearchConfig& c, bool include_optional_defaults) {
    Json json = {{"method", c.method}, {"population_size", c.population_size},
        {"elite_count", c.elite_count}, {"tournament_size", c.tournament_size},
        {"crossover_rate", c.crossover_rate}, {"mutation_rate", c.mutation_rate},
        {"max_generations", c.max_generations}, {"max_evaluations", c.max_evaluations},
        {"time_limit_seconds", c.time_limit_seconds}, {"entropy_threshold", c.entropy_threshold},
        {"stagnation_generations", c.stagnation_generations}, {"sa_interval", c.sa_interval},
        {"sa_iterations", c.sa_iterations}, {"sa_target_count", c.sa_target_count},
        {"sa_initial_temperature", c.sa_initial_temperature}, {"sa_cooling", c.sa_cooling},
        {"sa_min_temperature", c.sa_min_temperature}, {"log_interval", c.log_interval},
        {"stop_at_lower_bound", c.stop_at_lower_bound}};
    if (c.method == "elite_pool_sa" || c.method == "elite_multistart_sa") {
        json.update(Json{
            {"initial_candidates", c.initial_candidates}, {"archive_size", c.archive_size},
            {"active_chains", c.active_chains}, {"sa_chunk_evaluations", c.sa_chunk_evaluations},
            {"chain_lifetime_evaluations", c.chain_lifetime_evaluations},
            {"archive_band_size", c.archive_band_size},
            {"initial_archive_selection", c.initial_archive_selection},
            {"archive_selection", c.archive_selection}, {"pool_debug_snapshots", c.pool_debug_snapshots}
        });
        if (c.method == "elite_pool_sa") {
            json["archive_update_rule"] = c.archive_update_rule;
            if (include_optional_defaults || !c.archive_policy_schedule.empty())
                json["archive_policy_schedule"] = c.archive_policy_schedule;
        }
        if (include_optional_defaults || c.pool_compact_log) json["pool_compact_log"] = c.pool_compact_log;
    }
    if (include_optional_defaults || c.log_improvement_details)
        json["log_improvement_details"] = c.log_improvement_details;
    if (include_optional_defaults || c.elite_selection != "fitness" || c.elite_band_size != 4) {
        json["elite_selection"] = c.elite_selection;
        json["elite_band_size"] = c.elite_band_size;
    }
    if (include_optional_defaults || c.log_best_improvements)
        json["log_best_improvements"] = c.log_best_improvements;
    if (include_optional_defaults || c.sa_cooling_evaluations > 0)
        json["sa_cooling_evaluations"] = c.sa_cooling_evaluations;
    if (include_optional_defaults || c.plateau_patience_evaluations > 0) {
        json["plateau_min_evaluations"] = c.plateau_min_evaluations;
        json["plateau_patience_evaluations"] = c.plateau_patience_evaluations;
    }
    return json;
}

SearchConfig load_config(const std::string& path) try {
    SearchConfig config;
    if (path.empty()) { validate_config(config); return config; }
    const auto input = Json::parse(read_text(path));
    if (!input.is_object()) throw std::invalid_argument("設定JSONはオブジェクト形式で指定してください。");
    if (input.contains("method")) {
        if (!input.at("method").is_string()) throw std::invalid_argument("method は文字列で指定してください。");
        config.method = input.at("method").get<std::string>();
    }
    if (config.method == "elite_pool_sa" || config.method == "elite_multistart_sa") {
        config.crossover_rate = 1.0;
        config.max_evaluations = 100000;
    }
    const auto defaults = config_json(config, true);
    for (const auto& entry : input.items())
        if (!defaults.contains(entry.key())) throw std::invalid_argument("未対応の設定項目です: " + entry.key());
    auto integer = [&](const char* key, auto& target) {
        if (!input.contains(key)) return;
        const auto value = json_integer(input.at(key), key);
        using T = std::decay_t<decltype(target)>;
        if (value < std::numeric_limits<T>::min() || value > std::numeric_limits<T>::max())
            throw std::invalid_argument(std::string("設定項目の整数が扱える範囲を超えています: ") + key);
        target = static_cast<T>(value);
    };
    auto real = [&](const char* key, double& target) {
        if (!input.contains(key)) return;
        if (!input.at(key).is_number()) throw std::invalid_argument(std::string("設定項目には数値を指定してください: ") + key);
        target = input.at(key).get<double>();
        if (!std::isfinite(target)) throw std::invalid_argument(std::string("設定項目には有限の数値を指定してください: ") + key);
    };
    auto boolean = [&](const char* key, bool& target) {
        if (!input.contains(key)) return;
        if (!input.at(key).is_boolean())
            throw std::invalid_argument(std::string(key) + " は真偽値（true または false）で指定してください。");
        target = input.at(key).get<bool>();
    };
    boolean("stop_at_lower_bound", config.stop_at_lower_bound);
    boolean("log_best_improvements", config.log_best_improvements);
    boolean("log_improvement_details", config.log_improvement_details);
    boolean("pool_debug_snapshots", config.pool_debug_snapshots);
    boolean("pool_compact_log", config.pool_compact_log);
    auto string_setting = [&](const char* key, std::string& target) {
        if (!input.contains(key)) return;
        if (!input.at(key).is_string())
            throw std::invalid_argument(std::string(key) + " は文字列で指定してください。");
        target = input.at(key).get<std::string>();
    };
    string_setting("elite_selection", config.elite_selection);
    string_setting("initial_archive_selection", config.initial_archive_selection);
    string_setting("archive_selection", config.archive_selection);
    string_setting("archive_update_rule", config.archive_update_rule);
    string_setting("archive_policy_schedule", config.archive_policy_schedule);
    integer("initial_candidates", config.initial_candidates);
    integer("archive_size", config.archive_size);
    integer("active_chains", config.active_chains);
    integer("sa_chunk_evaluations", config.sa_chunk_evaluations);
    integer("chain_lifetime_evaluations", config.chain_lifetime_evaluations);
    integer("archive_band_size", config.archive_band_size);
    integer("elite_band_size", config.elite_band_size);
    integer("population_size", config.population_size);
    integer("elite_count", config.elite_count);
    integer("tournament_size", config.tournament_size);
    integer("max_generations", config.max_generations);
    integer("max_evaluations", config.max_evaluations);
    integer("sa_cooling_evaluations", config.sa_cooling_evaluations);
    integer("plateau_min_evaluations", config.plateau_min_evaluations);
    integer("plateau_patience_evaluations", config.plateau_patience_evaluations);
    integer("stagnation_generations", config.stagnation_generations);
    integer("sa_interval", config.sa_interval);
    integer("sa_iterations", config.sa_iterations);
    integer("sa_target_count", config.sa_target_count);
    integer("log_interval", config.log_interval);
    real("crossover_rate", config.crossover_rate);
    real("mutation_rate", config.mutation_rate);
    real("time_limit_seconds", config.time_limit_seconds);
    real("entropy_threshold", config.entropy_threshold);
    real("sa_initial_temperature", config.sa_initial_temperature);
    real("sa_cooling", config.sa_cooling);
    real("sa_min_temperature", config.sa_min_temperature);
    validate_config(config);
    return config;
} catch (const Json::parse_error& error) {
    throw std::invalid_argument("設定JSONの書式が正しくありません（位置: " +
                                std::to_string(error.byte) + "バイト）: " + path);
} catch (const Json::type_error&) {
    throw std::invalid_argument("設定JSONの値の型が正しくありません: " + path);
} catch (const Json::out_of_range&) {
    throw std::invalid_argument("設定JSONの数値または要素の指定が扱える範囲を超えています: " + path);
} catch (const Json::exception& error) {
    throw std::invalid_argument("設定JSONの処理に失敗しました（エラー番号: " +
                                std::to_string(error.id) + "）: " + path);
}

Json result_json(const Instance& instance, const SearchConfig& config,
                 std::uint32_t seed, const SearchResult& result) {
    const bool standalone_sa = config.method == "sa";
    const auto validation = result.has_solution ? validate_schedule(instance, result.best) : "実行可能解がありません。";
    if (result.has_solution && !validation.empty())
        throw std::runtime_error("最終スケジュールの検証に失敗しました: " + validation);
    Json output = {
        {"schema_version", 1}, {"status", result.has_solution ? "ok" : "no_solution"},
        {"method", config.method}, {"seed", seed}, {"config", config_json(config)},
        {"instance", {{"name", instance.name}, {"jobs", instance.jobs},
            {"machines", instance.machines}, {"lower_bound", lower_bound(instance)}}},
        {"result", {{"makespan", result.has_solution ? Json(result.best.makespan) : Json(nullptr)},
            {"valid", result.has_solution}, {"termination_reason", result.termination_reason},
            {"generations", result.generations}}},
        {"budget", {{"evaluations", result.evaluations}, {"ga_evaluations", result.ga_evaluations},
            {"sa_evaluations", result.sa_evaluations}, {"sa_calls", result.sa_calls},
            {"elapsed_seconds", result.elapsed_seconds}, {"ga_seconds", result.ga_seconds},
            {"sa_seconds", result.sa_seconds}}},
        {"environment", {{"compiler", __VERSION__}, {"cplusplus", __cplusplus},
            {"threads", 1}, {"rng", "std::mt19937"}, {"json_library", "nlohmann/json 3.12.0"}}},
        {"entropy_definition", "mean pairwise binary entropy over individuals, normalized by ln(2)"},
        {"schedule", Json::array()}, {"history", Json::array()},
        {"sa_events", Json::array()}
    };
    const bool pool_method = config.method == "elite_pool_sa" || config.method == "elite_multistart_sa";
    if (pool_method) {
        output["elite_pool"] = result.elite_pool;
        output["result"].erase("generations");
    }
    if (config.elite_selection != "fitness") {
        output["elite_selection_counts"] = {{"band_decisions", result.elite_band_decisions},
                                            {"strict_gain_over_first", result.elite_entropy_gains}};
    }
    if (config.log_best_improvements) {
        auto& updates = output["best_improvements"] = Json::array();
        for (const auto& point : result.best_improvements) {
            updates.push_back({{"evaluations", point.evaluations}, {"makespan", point.makespan}});
            if (pool_method || config.log_improvement_details) {
                updates.back().update(Json{{"elapsed_seconds", point.elapsed_seconds},
                                           {"chain_id", point.chain_id}, {"stage", point.stage}});
            }
        }
    }
    if (result.has_solution) {
        output["chromosome"] = result.best.chromosome;
        for (const auto& operation : result.best.schedule)
            output["schedule"].push_back({{"job", operation.job}, {"step", operation.step},
                {"machine", operation.machine}, {"start", operation.start}, {"end", operation.end}});
    }
    for (const auto& entry : result.history) {
        output["history"].push_back({{"generation", entry.generation},
            {"generation_complete", entry.generation_complete},
            {"observed_population_sum", entry.observed_population_sum}, {"observed_population_size", entry.observed_population_size},
            {"best_makespan", result.has_solution ? Json(entry.best_makespan) : Json(nullptr)},
            {"entropy_before_sa", result.has_solution ? Json(entry.entropy_before_sa) : Json(nullptr)},
            {"entropy_after_sa", result.has_solution ? Json(entry.entropy_after_sa) : Json(nullptr)},
            {"sa_applied", entry.sa_applied}, {"stagnation", standalone_sa ? Json(nullptr) : Json(entry.stagnation)},
            {"evaluations", entry.evaluations}, {"sa_evaluations", entry.sa_evaluations},
            {"elapsed_seconds", entry.elapsed_seconds}});
        if (standalone_sa) {
            auto& row = output["history"].back();
            row["sa_temperature"] = entry.sa_temperature;
            row["sa_progress"] = entry.sa_progress;
            row["current_makespan"] = result.has_solution ? Json(entry.current_makespan) : Json(nullptr);
        }
    }
    const auto& counts = result.trigger_counts;
    output["diagnostics"] = {
        {"schema_version", 1},
        {"trigger_counts", {
            {"total_decisions", counts.total_decisions},
            {"entropy_observed", counts.entropy_observed},
            {"entropy_threshold_met", counts.entropy_threshold_met},
            {"stagnation_met", counts.stagnation_met},
            {"interval_met", counts.interval_met},
            {"stagnation_interval_eligible", counts.stagnation_interval_eligible},
            {"entropy_blocked_eligible", counts.entropy_blocked_eligible},
            {"entropy_unobserved_eligible", counts.entropy_unobserved_eligible},
            {"selected_decisions", counts.selected_decisions},
            {"started_decisions", counts.started_decisions}}},
        {"trigger_count_semantics", {
            {"scope", "次世代個体群が設定個体数に達した後のSA判定を毎回集計。初期化・未完成のGA個体群は対象外。履歴のログ間隔には依存しない。"},
            {"overlap", "各条件は全手法で独立に数えるため重複する。条件別件数を足して総判定数にしない。"},
            {"total_decisions", "SA判定地点に到達した世代数。SA呼出数や完了世代数とは限らない。"},
            {"entropy_observed", "判定時のSA前エントロピーが有限値だった回数。初期化・SA後の測定は含めない。"},
            {"entropy_threshold_met", "有限のSA前エントロピーが閾値以下だった回数。"},
            {"stagnation_met", "前世代までの完了世代に基づく停滞数が設定値以上だった回数。当世代GAの改善を先に反映しない。"},
            {"interval_met", "最後にSAを開始した世代からの差が設定間隔以上だった回数。開始前は最終開始世代を0とする。"},
            {"stagnation_interval_eligible", "停滞条件と間隔条件の両方が成立した回数。手法・SA有効設定・残予算とは独立の診断条件。"},
            {"entropy_blocked_eligible", "停滞と間隔が成立し、有限のHが閾値を超えた回数。エントロピー方式以外ではH条件を追加した場合の仮想的な拒否回数。"},
            {"entropy_unobserved_eligible", "停滞と間隔が成立したがHを観測できなかった回数。閾値超過による拒否とは分ける。"},
            {"selected_decisions", "実際の手法の発動条件が成立した回数。SA直前の残予算確認は含めない。"},
            {"started_decisions", "1個体以上へのSA呼出を実際に開始した世代数。複数対象でも1世代につき1回。"}}},
        {"sa_event_semantics", {
            {"scope", "SA対象1個体につき1イベント。近傍を評価できず中断した呼出も記録し、件数はsa_callsと一致する。"},
            {"target_index", "その世代のSA開始前に適応度順で並べた個体群の0始まり順位。"},
            {"trigger_context", "H・停滞数・前回SAからの世代差は、その世代のSA全対象を処理する前の値を共有する。"},
            {"individual_makespan_after", "SAが保持した局所最良解。current_makespan_afterは最後に受理した現在解で、局所最良解と異なる場合がある。"},
            {"accepted_moves", "改善・同値・悪化の受理数の和。改善は直前の現在解との比較。local_best_improvementsは局所最良解の厳密な改善回数。"},
            {"interrupted", "予算または下界到達により反復を途中終了した場合にtrue。反復数・温度による通常終了はfalse。"},
            {"timing", "elapsed_seconds_before/afterは探索開始からSA呼出開始/終了まで。duration_secondsはその差で、SA区間の合計はbudget.sa_secondsと一致する。"}}}
    };
    if (standalone_sa) {
        output["budget"]["sa_initial_evaluations"] = result.has_solution ? 1 : 0;
        output["entropy_definition"] = nullptr;
        auto& diagnostics = output["diagnostics"];
        diagnostics["cooling_schedule"] = config.sa_cooling_evaluations > 0
                                              ? "geometric_fixed_horizon" : "geometric_budget";
        diagnostics["trigger_count_semantics"] = {{"scope", "単独SAにGA集団の発動判定はなく、全カウンタは0。"}};
        auto& semantics = diagnostics["sa_event_semantics"];
        semantics["scope"] = "初期解から1本の現在解を探索終了まで更新する。1回以上近傍を評価した試行のイベント数は1。";
        semantics["generation"] = "初期化は0、以後は評価済み近傍数。max_generationsは近傍評価回数の上限。イベントの開始世代は1。";
        semantics["target_index"] = "単独の探索対象を表す0。";
        semantics["trigger_context"] = "個体群のHとGAの発動条件に関する項目はnull。";
        semantics["evaluations"] = "sa_evaluationsは初期解の評価1回（評価前終了なら0）と、近傍評価の合計。";
        semantics["temperature"] = "予定近傍数はmax_generationsと有効なmax_evaluations−1の小さい方。回数進捗は直前までの近傍数÷(予定近傍数−1)、予定1回の場合は0。時間制限がある場合は探索経過時間÷制限との大きい方を使う。温度は進捗0から1にかけて初期温度から下限温度まで幾何補間する。sa_iterations・sa_coolingは併用方式用。";
        if (config.sa_cooling_evaluations > 0)
            semantics["temperature"] = "初期解を含む総評価数がsa_cooling_evaluationsに達する近傍で下限温度に達し、その後も下限温度を保つ。3以上の指定では最初の近傍を開始温度で評価し、指定位置まで幾何補間する。1・2では最初の近傍から下限温度を使う。";
        semantics["history"] = "sa_temperature・sa_progressはその近傍の提案に使用した温度と進捗で、初期化行はnull。current_makespanは受理判定後の現在解、best_makespanは探索全体の最良解。イベントの初期・最終温度は先頭・末尾の近傍に実際に使用した値。";
        semantics["interrupted"] = "下界到達または近傍なしによる早期終了の場合はtrue。評価・世代・時間の予算終了はfalse。";
        semantics["timing"] = "budget.sa_secondsは初期化を含む総探索時間。duration_secondsは1本の近傍探索の所要時間。";
    }
    for (const auto& event : result.sa_events)
        output["sa_events"].push_back({
            {"call_index", event.call_index}, {"generation", event.generation},
            {"target_index", event.target_index}, {"entropy_before_sa", event.entropy_before_sa},
            {"stagnation", standalone_sa ? Json(nullptr) : Json(event.stagnation)},
            {"generations_since_last_sa", standalone_sa ? Json(nullptr) : Json(event.generations_since_last_sa)},
            {"stagnation_condition_met", standalone_sa ? Json(nullptr) : Json(event.stagnation_condition_met)},
            {"interval_condition_met", standalone_sa ? Json(nullptr) : Json(event.interval_condition_met)},
            {"entropy_condition_met", standalone_sa ? Json(nullptr) : Json(event.entropy_condition_met)},
            {"individual_makespan_before", event.individual_makespan_before},
            {"individual_makespan_after", event.individual_makespan_after},
            {"current_makespan_after", event.current_makespan_after},
            {"global_best_before", event.global_best_before},
            {"global_best_after", event.global_best_after},
            {"evaluations_before", event.evaluations_before},
            {"evaluations_after", event.evaluations_after},
            {"sa_evaluations_before", event.sa_evaluations_before},
            {"sa_evaluations_after", event.sa_evaluations_after},
            {"neighbor_evaluations", event.neighbor_evaluations},
            {"accepted_moves", event.accepted_moves},
            {"accepted_improving_moves", event.accepted_improving_moves},
            {"accepted_equal_moves", event.accepted_equal_moves},
            {"accepted_worsening_moves", event.accepted_worsening_moves},
            {"local_best_improvements", event.local_best_improvements},
            {"initial_temperature", event.initial_temperature},
            {"final_temperature", event.final_temperature},
            {"elapsed_seconds_before", event.elapsed_seconds_before},
            {"elapsed_seconds_after", event.elapsed_seconds_after},
            {"duration_seconds", event.duration_seconds},
            {"interrupted", event.interrupted}, {"termination_reason", event.termination_reason}});
    if (pool_method) {
        output["diagnostics"] = {
            {"rounds", "世代履歴は使用しない。初期選抜と完了一巡の保存集団・稼働状態をelite_pool.roundsに記録する。"},
            {"budget", "ga_evaluationsは初期候補と子の最初の評価数、sa_evaluationsは初期育成を含むSA近傍評価数。"},
            {"sa_calls", "1件以上の近傍を評価したSA区間の数。elite_pool.chunksに内訳を記録する。"}
        };
        if (config.pool_compact_log) {
            output["diagnostics"]["rounds"] = config.archive_policy_schedule.empty()
                ? "軽量記録。初期状態と完了一巡数を保存し、各巡・各子の履歴は省略する。"
                : "選抜時期の記録。全巡の方針・保存集団・稼働状態と各子のSA後bestを保存する。";
            output["diagnostics"]["sa_calls"] = "SA区間数と近傍・受理の合計をelite_pool.chunk_totalsに記録する。";
        }
    }
    return output;
}
} // namespace jssp
