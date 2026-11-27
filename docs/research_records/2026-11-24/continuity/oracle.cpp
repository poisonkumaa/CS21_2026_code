// Audit one trajectory in an uninterrupted loop, independently of PoolSearch.
#include "src/evaluation.hpp"
#include "src/search_operators.hpp"
#include <nlohmann/json.hpp>
#include <iostream>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <algorithm>
#include <cmath>
using J = nlohmann::json;
std::string engine_hash(const std::mt19937& rng) {
    std::ostringstream o; o << rng;
    std::uint64_t h=14695981039346656037ULL;
    for(unsigned char c:o.str()) {h ^= c; h *= 1099511628211ULL;}
    std::ostringstream x; x << std::hex << std::setfill('0') << std::setw(16) << h;
    return x.str();
}
int main(int argc,char** argv) {
    jssp::Instance ins;
    std::ifstream f(argv[1]);
    f >> ins.jobs >> ins.machines;
    ins.operations.resize(ins.jobs);
    for(auto& row:ins.operations) {
        row.resize(ins.machines);
        for(auto& op:row) f >> op.machine >> op.duration;
    }
    J req; std::cin >> req; J out=J::array();
    for(auto spec:req) {
        const unsigned seed=spec.at("seed").get<unsigned>(),id=spec.at("id").get<unsigned>();
        std::seed_seq seq{seed,5U,id,0U}; std::mt19937 rng(seq);
        auto cur=jssp::decode(ins,spec.at("chromosome").get<std::vector<int>>()); auto best=cur;
        const int b=10,L=40,q=spec.at("q").get<int>(),end=spec.at("end").get<int>();
        const double temp0=10,tempMin=0.01;
        const double t_start=temp0*std::pow(tempMin/temp0,static_cast<double>(b)/(L-1));
        J steps=J::array();
        for(int n=0;n<end;++n) {
            double t=temp0*std::pow(tempMin/temp0,static_cast<double>(n)/(L-1));
            if(n>=b && q>0) t=t_start*std::pow(tempMin/t_start,q==1?0.0:static_cast<double>(n-b)/(q-1));
            auto chrom=cur.chromosome;
            jssp::operators::neighbor(ins.jobs,rng,chrom);
            auto candidate=jssp::decode(ins,chrom);
            auto delta=candidate.makespan-cur.makespan;
            bool strict=candidate.makespan<best.makespan;
            if(strict) best=candidate;
            bool accepted=delta<=0 || jssp::operators::unit(rng)<std::exp(-double(delta)/t);
            if(accepted) cur=candidate;
            steps.push_back({{"t",t},{"accepted",accepted},{"worsening",accepted&&delta>0},{"strict",strict},
                {"cur",cur.chromosome},{"best",best.chromosome},{"rng",engine_hash(rng)}});
        }
        out.push_back(steps);
    }
    std::cout<<out;
}
