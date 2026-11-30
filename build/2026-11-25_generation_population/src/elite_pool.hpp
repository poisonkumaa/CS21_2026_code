#pragma once

#include "search.hpp"

namespace jssp {
void validate_pool_config(const SearchConfig& config);
SearchResult run_elite_pool(const Instance& instance, const SearchConfig& config, std::uint32_t seed);
}
