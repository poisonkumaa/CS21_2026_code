#include "search_access.cpp"
#include <iostream>
#include <set>
using namespace jssp;
static void must(bool ok, const char* reason) { if (!ok) throw std::logic_error(reason); }

int main() {
    unsigned long long score_checks=0, decisions=0, ties=0, gains=0, bit_checks=0;
    std::mt19937 fixture(7341);
    for (unsigned seed=20; seed<50; ++seed) {
        Instance ins{"test", 9, 4, {}};
        for (int j=0; j<ins.jobs; ++j) {
            std::vector<int> route{0,1,2,3}; std::shuffle(route.begin(),route.end(),fixture);
            std::vector<Operation> ops;
            for (int m:route) ops.push_back({m,1+int(fixture()%8)});
            ins.operations.push_back(ops);
        }
        std::vector<int> base;
        for (int j=0; j<ins.jobs; ++j)
            for (int r=0;r<ins.machines;++r) base.push_back(j);
        std::vector<Individual> pop;
        for (int k=0;k<40;++k) {
            std::shuffle(base.begin(),base.end(),fixture);
            auto solution=decode(ins,base);
            auto bits=machine_order_bits(ins,solution);
            std::vector<unsigned char> oracle_bits;
            for (int m=0;m<ins.machines;++m) {
                std::vector<std::pair<Time,int>> order;
                for (auto op:solution.schedule) if(op.machine==m) order.emplace_back(op.start,op.job);
                std::sort(order.begin(),order.end());
                std::vector<int> rank(ins.jobs);
                for (int j=0;j<ins.jobs;++j) rank[order[j].second]=j;
                for(int j=0;j<ins.jobs;++j) for(int l=j+1;l<ins.jobs;++l) oracle_bits.push_back(rank[j]<rank[l]);
            }
            must(bits==oracle_bits,"bit/order mismatched");
            bit_checks+=bits.size(); pop.push_back(std::move(solution));
        }
        if(seed%3==0) for (int i=1;i<20;++i) pop[i]=pop[0]; // force clones & exact ties
        std::stable_sort(pop.begin(),pop.end(),[](const auto& a,const auto& b){return a.makespan<b.makespan;});
        SearchConfig entropy, random;
        entropy.method=random.method="ga_periodic_sa";
        entropy.population_size=random.population_size=40; entropy.elite_count=random.elite_count=4;
        entropy.elite_band_size=random.elite_band_size=4;
        entropy.elite_selection="band_entropy"; random.elite_selection="band_random";
        SearchRunner E(ins,entropy,seed), R(ins,random,seed);
        E.population_=R.population_=pop;
        const auto main_rng=E.rng_;
        std::mt19937 shuffled(seed ^ 0x91e10da5U);
        for (int repeat=0;repeat<8;repeat++) {
            std::vector<Individual> ep,rp;
            E.copy_elites(ep);R.copy_elites(rp);
            must(ep.size()==4&&rp.size()==4&&ep[0].chromosome==pop[0].chromosome
                 &&rp[0].chromosome==ep[0].chromosome,"champion mismatch");
            std::vector<Individual> kept{pop[0]};
            for (int slot=1;slot<4;slot++) {
                std::vector<int> band{1+(slot-1)*4,2+(slot-1)*4,3+(slot-1)*4,4+(slot-1)*4};
                std::shuffle(band.begin(),band.end(),shuffled);
                must(rp[slot].chromosome==pop[band.front()].chromosome,"random band mismatch");
                int winner=-1,count=0;double largest=-1; std::vector<double> all;
                for(int idx:band) {
                    kept.push_back(pop[idx]);
                    double score=normalized_entropy(ins,kept);
                    kept.pop_back();
                    all.push_back(score);++score_checks;
                    if (score>largest+1e-13) {winner=idx;largest=score;}
                }
                for (double score:all) if(std::abs(score-largest)<1e-13) ++count;
                if(count>1)++ties;
                if(all.front()+1e-13<largest)++gains;
                must(ep[slot].chromosome==pop[winner].chromosome,"direct public H argmax differs");
                kept.push_back(pop[winner]);++decisions;
            }
            must(E.elite_rng_==shuffled&&R.elite_rng_==shuffled&&E.rng_==main_rng&&R.rng_==main_rng,"rng changed");
        }
        must(E.result_.elite_band_decisions==24&&R.result_.elite_band_decisions==24,"decision count differs");
        must(E.result_.evaluations==0&&R.result_.evaluations==0,"elite selection changed evaluation budgets");
    }
    std::cout<<"bits "<<bit_checks<<" candidates "<<score_checks<<" entropy and random decisions "<<decisions<<" ties "<<ties<<" strict gains "<<gains<<"\n";
}