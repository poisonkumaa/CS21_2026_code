#include "src/io.hpp"
#include "src/search.hpp"

#include <chrono>
#include <iostream>
#include <limits>
#include <set>
#include <stdexcept>

int main(int argc, char** argv) {
    std::string instance_path, config_path, output_path;
    std::uint32_t seed = 0;
    bool overwrite = false;
    bool arguments_complete = false;
    jssp::Json output;
    int exit_code = 0;
    const auto started = std::chrono::steady_clock::now();
    try {
        const auto arguments = jssp::command_line_utf8(argc, argv);
        std::set<std::string> seen;
        for (std::size_t i = 1; i < arguments.size(); ++i) {
            const auto& key = arguments[i];
            if (key == "--help" || key == "-h") {
                jssp::write_stdout_utf8("JSSP GA/SA 研究用ソルバー\n"
                    "使い方: jssp --instance FILE [--config FILE] [--seed UINT32]\n"
                    "             [--output FILE] [--force]\n"
                    "入力: 標準JSSPテキスト。先頭にジョブ数・機械数、その後に機械番号と処理時間の組を指定します。\n"
                    "機械番号は0始まりです。--output を省略するとJSONを標準出力に出します。\n"
                    "出力先の親フォルダは先に作成してください。既存結果の上書きには --force が必要です。\n"
                    "設定の手法名: ga、sa、ga_periodic_sa、ga_entropy_sa、ga_stagnation_sa、elite_pool_sa、elite_multistart_sa。\n"
                    "パラメータの詳細は configs/ と docs/implementation.md を参照してください。\n");
                return 0;
            }
            if (!seen.insert(key).second) throw std::invalid_argument("同じ引数が重複しています: " + key);
            if (key == "--force") { overwrite = true; continue; }
            if (key != "--instance" && key != "--config" && key != "--seed" && key != "--output")
                throw std::invalid_argument("未対応の引数です: " + key);
            if (++i >= arguments.size() || arguments[i].empty())
                throw std::invalid_argument("引数の値が指定されていません: " + key);
            const auto& value = arguments[i];
            if (key == "--instance") instance_path = value;
            else if (key == "--config") config_path = value;
            else if (key == "--output") output_path = value;
            else {
                if (value.find_first_not_of("0123456789") != std::string::npos)
                    throw std::invalid_argument("seed は0以上4,294,967,295以下の整数で指定してください。");
                unsigned long long parsed = 0;
                try {
                    parsed = std::stoull(value);
                } catch (const std::out_of_range&) {
                    throw std::invalid_argument("seed が上限4,294,967,295を超えています。");
                }
                if (parsed > std::numeric_limits<std::uint32_t>::max())
                    throw std::invalid_argument("seed が上限4,294,967,295を超えています。");
                seed = static_cast<std::uint32_t>(parsed);
            }
        }
        if (instance_path.empty()) throw std::invalid_argument("--instance は必須です。使い方は --help で確認できます。");
        arguments_complete = true;
        if (jssp::same_path(output_path, instance_path) || jssp::same_path(output_path, config_path)) {
            output_path.clear(); // Never overwrite an input, even while reporting an error.
            throw std::invalid_argument("出力先は問題ファイル・設定ファイルと異なるパスにしてください。");
        }
        const auto config = jssp::load_config(config_path);
        const auto instance = jssp::load_instance(instance_path);
        const auto result = jssp::search(instance, config, seed);
        output = jssp::result_json(instance, config, seed, result);
        output["instance"]["path"] = instance_path;
        output["process_seconds"] = std::chrono::duration<double>(
            std::chrono::steady_clock::now() - started).count();
        if (!result.has_solution) exit_code = 3;
    } catch (const std::exception& error) {
        // A later argument might identify the output as an input. Do not write
        // any file until the entire command line has been successfully parsed.
        if (!arguments_complete) output_path.clear();
        const auto message = jssp::error_message_ja(error);
        output = {{"schema_version", 1}, {"status", "error"}, {"error", message},
            {"seed", seed}, {"instance", {{"path", instance_path}}},
            {"result", {{"valid", false}, {"makespan", nullptr}, {"termination_reason", "error"}}}};
        jssp::write_stderr_utf8("JSSP: " + message + "\n");
        exit_code = 2;
    }
    try {
        // Also guard paths if argument/config parsing failed before the normal check.
        if (jssp::same_path(output_path, instance_path) || jssp::same_path(output_path, config_path)) {
            jssp::write_stderr_utf8("JSSP: 入力ファイルへの結果の上書きはできません。\n");
            return 2;
        }
        jssp::write_result(output_path, output, overwrite);
    } catch (const std::exception& error) {
        jssp::write_stderr_utf8("JSSP: 結果を書き込めませんでした。" + jssp::error_message_ja(error) + "\n");
        return 2;
    }
    return exit_code;
}
