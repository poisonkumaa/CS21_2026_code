#pragma once

#include "model.hpp"
#include "search.hpp"
#include <nlohmann/json.hpp>
#include <cstdint>
#include <exception>
#include <string>
#include <vector>

namespace jssp {
using Json = nlohmann::json;

// All public paths and JSON strings use UTF-8, including on Windows.
std::vector<std::string> command_line_utf8(int argc, char** argv);
// Actual Windows consoles use Unicode output; redirected streams stay UTF-8.
// These helpers do not change the console's shared code page.
void write_stdout_utf8(const std::string& text);
void write_stderr_utf8(const std::string& text) noexcept;
std::string error_message_ja(const std::exception& error);
std::string read_text(const std::string& path);
void write_result(const std::string& path, const Json& value, bool overwrite);
bool same_path(const std::string& first, const std::string& second);
Instance load_instance(const std::string& path);
SearchConfig load_config(const std::string& path);
Json config_json(const SearchConfig& config, bool include_optional_defaults = false);
Json result_json(const Instance& instance, const SearchConfig& config,
                 std::uint32_t seed, const SearchResult& result);
} // namespace jssp
