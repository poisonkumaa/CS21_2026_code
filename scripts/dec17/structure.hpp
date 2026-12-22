#pragma once
#include "evaluation.hpp"
#include "search_operators.hpp"
#include <algorithm>
#include <cmath>
#include <numeric>
#include <set>
#include <stdexcept>
#include <vector>

namespace study {
using namespace jssp;
using Edge = std::pair<int,int>;
using Bits = std::vector<unsigned char>;

inline void check(bool test, const char* message) {
    if (!test) throw std::runtime_error(message);
}

// src/evaluation.cpp と同じ最早空き区間挿入。探索中は作業領域を再使用する。
// machine_prev と position は機械順序と染色体出現位置を区別するために保持する。
struct Solution : Individual {
    std::vector<int> machine_prev, position;
};

struct Decoder {
    const Instance& in;
    std::vector<int> steps, count, order;
    std::vector<Time> ready;
    explicit Decoder(const Instance& problem) : in(problem), steps(in.jobs), count(in.machines),
        order(in.jobs*in.machines), ready(in.jobs) {}

    void evaluate(Solution& x) {
        const int size=in.jobs*in.machines;
        check(int(x.chromosome.size())==size,"染色体が不正です");
        x.schedule.resize(size);
        x.position.resize(size);
        x.machine_prev.resize(size);
        x.makespan=0;
        std::fill(steps.begin(),steps.end(),0);
        std::fill(count.begin(),count.end(),0);
        std::fill(ready.begin(),ready.end(),0);
        for (int pos=0;pos<size;++pos) {
            int job=x.chromosome[pos];
            check(job>=0 && job<in.jobs && steps[job]<in.machines,"工程の出現回数が不正です");
            int k=steps[job]++, u=job*in.machines+k;
            x.position[u]=pos;
            auto [m,d]=in.operations[job][k];
            auto start=ready[job];
            int *row=order.data()+m*in.jobs;
            int i=0;
            for (;i<count[m];++i) {
                const auto& op=x.schedule[row[i]];
                if (start+d<=op.start) break;
                start=std::max(start,op.end);
            }
            x.machine_prev[u]=i ? row[i-1] : -1;
            if (i<count[m]) {
                x.machine_prev[row[i]]=u;
                std::move_backward(row+i,row+count[m],row+count[m]+1);
            }
            row[i]=u;
            ++count[m];
            ready[job]=start+d;
            x.schedule[u]={job,k,m,start,start+d};
            x.makespan=std::max(x.makespan,start+d);
        }
    }
};

// 最早開始表では、終点から待ちのない先行辺をすべて逆に辿ると
// ES(u)+d(u)+tail(v)=Cmax の全機械辺を得る。単一の経路を選ばない。
struct Critical {
    std::vector<int> stack;
    std::vector<unsigned char> seen;
    std::vector<Edge> edges;
    int operations=0;
    void trace(const Solution& x) {
        edges.clear();
        stack.clear();
        seen.assign(x.schedule.size(),0);
        auto push=[&](int u) {
            if (!seen[u]) {
                stack.push_back(u);
                seen[u]=1;
            }
        };
        for (int u=0;u<int(x.schedule.size());++u)
            if (x.schedule[u].end==x.makespan) push(u);
        operations=0;
        while (!stack.empty()) {
            int v=stack.back();
            stack.pop_back();
            ++operations;
            const auto& op=x.schedule[v];
            int u=x.machine_prev[v];
            bool machine=u>=0 && x.schedule[u].end==op.start;
            bool job=op.step && x.schedule[v-1].end==op.start;
            check(machine || job || op.start==0,"最早開始時刻と最長経路が一致しません");
            if (machine) {
                edges.emplace_back(u,v);
                push(u);
            }
            if (job) push(v-1);
        }
    }
    Edge move(const Solution& from, std::vector<int>& chromosome, std::mt19937& rng) {
        trace(from);
        if (edges.empty()) return {-1,-1};
        auto edge=edges[operators::index(rng,edges.size())];
        std::swap(chromosome[from.position[edge.first]],chromosome[from.position[edge.second]]);
        return edge;
    }
};

inline double entropy(const std::vector<int>& ones,int n) {
    std::vector<int> hist(n/2+1);
    for (int k:ones) ++hist[std::min(k,n-k)];
    double sum=0;
    for (int k=1;k<=n/2;++k) {
        double p=double(k)/n;
        sum+=hist[k]*(-p*std::log2(p)-(1-p)*std::log2(1-p));
    }
    return ones.empty() ? 0 : sum/ones.size();
}

inline double scaled(double x,const std::vector<double>& values) {
    auto range=std::minmax_element(values.begin(),values.end());
    double low=*range.first, high=*range.second;
    return high>low ? (x-low)/(high-low) : 0;
}
} // namespace study
