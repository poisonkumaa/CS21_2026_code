#include "structure.hpp"
#include "critical_entropy.hpp"
#include <nlohmann/json.hpp>
#include <chrono>
#include <iostream>
#include <memory>
#include <map>
#include <string>

namespace study {
using Json=nlohmann::json;
using Clock=std::chrono::steady_clock;
double since(Clock::time_point t) {
    return std::chrono::duration<double>(Clock::now()-t).count();
}

struct State {
    Solution current;
    int steps=0, calls=0, last_gain=0;
    double temp=10;
};

struct Member {
    Solution best;
    int id=0, born=0;
    std::unique_ptr<State> sa;
};

struct Solver {
    const Instance& in;
    Decoder decoder;
    Critical cp;
    std::mt19937 rng, tie, targets;
    int n,e,b,tournament,limit,interval,length,q,target,threshold;
    double seconds,cross,mutation,proportion,weight,start,end,alpha;
    std::string method,selection,mode;
    bool structural_mutation,diagnostic;
    Clock::time_point begin;
    Solution best,trial;
    int total=0,initial=0,children=0,neighbors=0,generation=0,batches=0,serial=0,marks=0;
    int crosses=0,mutants=0,better=0,child_records=0,sa_records=0;
    int cp_trials=0,flipped=0,cp_improve=0,cp_fallback=0,improve=0,worse=0,uphill=0;
    int cp_ops=0,cp_edges=0,revisits=0,freezes=0,calls=0,visited=0,repeat_ids=0;
    double elapsed_sa=0,elapsed_cp=0,elapsed_decode=0,elapsed_selection=0;
    double parent_sum=0,child_sum=0,coverage_sum=0,chosen_sum=0;
    int bands=0;
    Json history=Json::array(),updates=Json::array(),events=Json::array(),lives=Json::array();
    Json trace=Json::array(),example;
    std::vector<Member> pop;
    std::vector<int> base;
    double elapsed() const {return since(begin);}
    bool stop() const {return seconds ? elapsed()>=seconds : total>=limit;}
#ifdef JSSP_BAND_STUDY
    #include "../dec22/selection.hpp"
#endif

    Solver(const Instance& problem,const Json& c,unsigned seed)
        : in(problem),decoder(in),rng(seed),tie(seed^0x91e10da5U),targets(seed^0x25144adaU) {
        n=c.at("N"); e=c.at("e"); b=c.at("b"); tournament=c.at("tournament");
        limit=c.at("budget"); seconds=c.at("seconds"); interval=c.at("I"); length=c.at("L");
        q=c.at("Q"); target=c.at("target"); threshold=c.at("every_children");
        cross=c.at("cross"); mutation=c.at("mutation"); proportion=c.at("cp");
        weight=c.at("weight"); start=c.at("temperature"); end=c.at("end");
        method=c.at("method"); selection=c.at("selection"); mode=c.at("mode");
#ifdef JSSP_BAND_STUDY
        if(c.contains("bands")) configure_bands(c.at("bands"));
#endif
        structural_mutation=c.at("cp_mutation"); diagnostic=c.value("test",false);
        check(in.jobs>=2 && n>e && e>=1 && b>=1 && 1LL+(e-1LL)*b<=n &&
              limit>n && length>0 && interval>0 && tournament>0 && start>=.01 && end>=.01 &&
              seconds>=0 && q>=0 && threshold>=0,"設定の範囲または順位帯が不正です");
        for (double p:{cross,mutation,proportion,weight}) check(p>=0 && p<=1,"確率が範囲外です");
        check((method=="ga"||method=="hybrid"||method=="sa") &&
              (selection=="H"||selection=="R"||selection=="CP") &&
              mode.size()==1 && mode[0]>='A' && mode[0]<='D' &&
              (target==0||target==1||target==2||(target==4&&e>=2&&length>=2)),"未対応の実験条件です");
        alpha=q ? std::pow(.01/start,1.0/q) :
              (c.at("legacy").get<bool>() ? std::pow(.98,200.0/length) : std::pow(end/start,1.0/length));
        for (int j=0;j<in.jobs;++j) base.insert(base.end(),in.machines,j);
        begin=Clock::now();
    }

    void evaluate(Solution& x,const char* stage) {
        auto t=Clock::now();
        decoder.evaluate(x);
        elapsed_decode+=since(t);
        ++total;
        if (total==1 || x.makespan<best.makespan) {
            best=x;
            updates.push_back({total,best.makespan,elapsed(),stage});
            if (*stage=='S') ++sa_records;
            if (*stage=='G') ++child_records;
        }
    }

    std::vector<int> select() {
        auto t=Clock::now();
#ifdef JSSP_BAND_STUDY
        if(!band_widths.empty()) {
            auto chosen=select_bands();
            elapsed_selection+=since(t);
            return chosen;
        }
#endif
        std::vector<int> kept{0},ones;
        bool use_h=selection=="H" || (selection=="CP" && weight<1);
        if (use_h) {
            auto bits=machine_order_bits(in,pop[0].best);
            ones.assign(bits.begin(),bits.end());
        }
        std::set<Edge> covered;
        if (selection=="CP") {
            cp.trace(pop[0].best);
            covered.insert(cp.edges.begin(),cp.edges.end());
        }
        for(int s=1;s<e;++s) {
            std::vector<int> order(b);
            std::iota(order.begin(),order.end(),1+(s-1)*b);
            std::shuffle(order.begin(),order.end(),tie);
            int pick=0;
            if(selection!="R") {
                std::vector<double> h(b),fresh(b);
                std::vector<Bits> bits(b);
                std::vector<std::vector<Edge>> sets(b);
                for(int i=0;i<b;++i) {
                    const auto& x=pop[order[i]].best;
                    if(use_h) {
                        bits[i]=machine_order_bits(in,x);
                        std::vector<int> counts(ones);
                        for(size_t j=0;j<ones.size();++j) counts[j]+=bits[i][j];
                        h[i]=entropy(counts,s+1);
                    }
                    if(selection=="CP") {
                        cp.trace(x);
                        sets[i]=cp.edges;
                        int count=0;
                        for(auto edge:cp.edges) count+=!covered.count(edge);
                        if(!cp.edges.empty()) fresh[i]=double(count)/cp.edges.size();
                        coverage_sum+=fresh[i]/b;
                    }
                }
                auto score=[&](int i) {
                    return selection=="H" ? h[i] : (1-weight)*scaled(h[i],h)+weight*scaled(fresh[i],fresh);
                };
                for(int i=1;i<b;++i) if(score(i)>score(pick)) pick=i;
                if(selection=="CP") {
                    covered.insert(sets[pick].begin(),sets[pick].end());
                    chosen_sum+=fresh[pick];
                    ++bands;
                }
                if(use_h) for(size_t j=0;j<ones.size();++j) ones[j]+=bits[pick][j];
            }
            kept.push_back(order[pick]);
        }
        elapsed_selection+=since(t);
        return kept;
    }

    const Solution& parent() {
        int p=operators::index(rng,n);
        for(int j=1;j<tournament;++j) {
            int i=operators::index(rng,n);
            if(pop[i].best.makespan<pop[p].best.makespan) p=i;
        }
        return pop[p].best;
    }

    Member child() {
        Member m;
        m.id=++serial;
        m.born=generation+1;
        const auto& x=parent();
        Time ref=x.makespan;
        auto& seq=m.best.chromosome;
        if(operators::unit(rng)<cross) {
            const auto& y=parent();
            ref=std::min(ref,y.makespan);
            seq=operators::pox(in.jobs,rng,x.chromosome,y.chromosome);
            ++crosses;
        } else seq=x.chromosome;
        if(operators::unit(rng)<mutation) {
            ++mutants;
            // 親のクリティカル対に対応する出現位置を子の列で求め直す。
            if(structural_mutation) {
                cp.trace(x);
                if(!cp.edges.empty()) {
                    auto [u,v]=cp.edges[operators::index(rng,cp.edges.size())];
                    auto locate=[&](int op) {
                        int k=op%in.machines;
                        for(int i=0;i<int(seq.size());++i) if(seq[i]==op/in.machines && k--==0) return i;
                        throw std::runtime_error("子の対象工程がありません");
                    };
                    std::swap(seq[locate(u)],seq[locate(v)]);
                } else operators::mutate(in.jobs,rng,seq);
            } else operators::mutate(in.jobs,rng,seq);
        }
        evaluate(m.best,"GA");
        ++children;
        better+=m.best.makespan<ref;
        parent_sum+=ref;
        child_sum+=m.best.makespan;
        return m;
    }

    void retire(const Member& m,int death) {
        if(m.sa && method!="sa") lives.push_back({m.id,m.born,death,m.sa->calls,m.sa->steps,m.sa->last_gain});
    }

    void anneal(Member& member,int amount) {
        auto t=Clock::now();
        bool solo=method=="sa";
        if(!member.sa) {
            member.sa=std::make_unique<State>();
            ++visited;
        }
        State& state=*member.sa;
        bool again=state.calls>0;
        if(again) ++revisits;
        if(state.calls==1) ++repeat_ids;
        ++state.calls;
        ++calls;
        if(!again || mode=="A" || mode=="B") state.current=member.best;
        if(!again || mode=="A" || mode=="C") state.temp=start;
        auto& x=state.current;
        auto before=member.best.makespan, from=x.makespan, global_before=best.makespan;
        double temp=state.temp;
        int at=total, bad=0, accepted=0, down=0, equal=0, gains=0;
        for(int k=0;k<amount && !stop();++k) {
            if(solo) {
                double p=seconds ? std::min(1.,elapsed()/seconds) : double(state.steps)/(limit-2);
                state.temp=p>=1 ? .01 : p<=0 ? start : std::exp((1-p)*std::log(start)+p*std::log(.01));
            }
            trial.chromosome=x.chromosome;
            Edge edge{-1,-1};
            if(proportion>0 && (proportion==1 || operators::unit(rng)<proportion)) {
                auto compute=Clock::now();
                edge=cp.move(x,trial.chromosome,rng);
                cp_ops+=cp.operations;
                cp_edges+=int(cp.edges.size());
                cp_fallback+=edge.first<0;
                elapsed_cp+=since(compute);
            }
            if(edge.first<0) operators::neighbor(in.jobs,rng,trial.chromosome);
            if(seconds && stop()) break;
            evaluate(trial,"SA");
            ++neighbors;
            ++state.steps;
            auto delta=trial.makespan-x.makespan;
            if(edge.first>=0) {
                ++cp_trials;
                bool reversed=trial.schedule[edge.first].start>trial.schedule[edge.second].start;
                flipped+=reversed;
                cp_improve+=delta<0;
                if(example.is_null() && reversed && delta<0 && limit==100001 && !seconds)
                    example={{"edge",edge},{"before",x.chromosome},{"after",trial.chromosome},
                             {"old",x.makespan},{"new",trial.makespan},{"evaluation",total}};
            }
            if(trial.makespan<member.best.makespan) {
                member.best=trial;
                state.last_gain=state.steps;
                ++gains;
            }
            bad+=delta>0;
            bool accept=delta<=0 || operators::unit(rng)<std::exp(-double(delta)/state.temp);
            if(accept) {
                down+=delta<0;
                equal+=delta==0;
                accepted+=delta>0;
                std::swap(x,trial);
            }
            if(diagnostic) trace.push_back({accept,x.makespan,member.best.makespan,state.temp});
            if(!solo) {
                state.temp=std::max(.01,state.temp*alpha);
                if(q && (mode=="B" || mode=="D") && state.steps>=q) state.temp=.01;
            }
        }
        elapsed_sa+=since(t);
        worse+=bad;
        uphill+=accepted;
        improve+=down;
        freezes+=state.temp<=.01;
        events.push_back({member.id,generation+1,at,total,state.steps,temp,state.temp,from,x.makespan,
                          before,member.best.makespan,bad,accepted,down,equal,gains,global_before,best.makespan});
    }

    void apply(std::vector<int> kept) {
        auto by_id=[&](int id)->Member& {
            auto iter=std::find_if(pop.begin(),pop.end(),[&](const Member& m){return m.id==id;});
            check(iter!=pop.end(),"保存IDが見つかりません");
            return *iter;
        };
        if(target==1) anneal(by_id(kept[batches%e]),length);
        else if(target==2) anneal(by_id(kept[operators::index(targets,e)]),length);
        else if(target==4) {
            auto ref=machine_order_bits(in,pop.front().best);
            int chosen=-1,far=-1;
            for(int id:kept) if(id!=pop.front().id) {
                auto bits=machine_order_bits(in,by_id(id).best);
                int dist=0;
                for(size_t k=0;k<bits.size();++k) dist+=ref[k]!=bits[k];
                if(dist>far) {far=dist; chosen=id;}
            }
            anneal(pop.front(),(length+1)/2);
            if(!stop()) anneal(by_id(chosen),length/2);
        } else anneal(pop.front(),length);
        ++batches;
    }
    void snapshot() {
        std::vector<int> all,elite;
        double avg=0,saved=0;
        std::set<Bits> distinct;
        for(const auto& m:pop) {
            auto bits=machine_order_bits(in,m.best);
            if(all.empty()) {
                all.resize(bits.size());
                elite.resize(bits.size());
            }
            for(size_t k=0;k<bits.size();++k) all[k]+=bits[k];
            if(m.born<generation) {
                saved+=m.best.makespan;
                for(size_t k=0;k<bits.size();++k) elite[k]+=bits[k];
            }
            avg+=m.best.makespan;
            distinct.insert(std::move(bits));
        }
        double dist=0;
        for(int x:all) dist+=2.*x*(n-x)/(n*(n-1));
        history.push_back({total,elapsed(),generation,entropy(all,n),generation?entropy(elite,e):0.,
                           avg/n,generation?saved/e:0.,dist/all.size(),distinct.size(),pop.front().best.makespan});
    }

    void run() {
        bool solo=method=="sa";
        for(int i=0;i<(solo?1:n);++i) {
            Member m;
            m.id=++serial;
            m.best.chromosome=base;
            if(solo || i) std::shuffle(m.best.chromosome.begin(),m.best.chromosome.end(),rng);
            evaluate(m.best,"init");
            ++initial;
            pop.push_back(std::move(m));
        }
        if(solo) {
            anneal(pop.front(),seconds?2147483647:limit-1);
            return;
        }
        auto sort_pop=[&]() {
            std::stable_sort(pop.begin(),pop.end(),[](const Member& a,const Member& b) {
                return a.best.makespan<b.best.makespan;
            });
        };
        sort_pop();
        snapshot();
        while(!stop()) {
            auto indices=select();
            std::vector<Member> next(n);
            std::vector<int> ids;
            for(int i=e;i<n;++i) {
                if(stop()) return;
                next[i]=child();
            }
            for(int i=0;i<e;++i) {
                ids.push_back(pop[indices[i]].id);
                next[i]=std::move(pop[indices[i]]);
            }
            for(const Member& m:pop) retire(m,generation+1);
            pop=std::move(next);
            sort_pop();
            bool due=threshold ? children>=(batches+1)*threshold : (generation+1)%interval==0;
            if(method=="hybrid" && due) {
                if(stop()) return;
                int previous=neighbors;
                apply(ids);
                sort_pop();
                if(neighbors-previous<length) return;
            }
            ++generation;
            int tick=seconds ? int(50*elapsed()/seconds) : int(50LL*total/limit);
            if(tick>marks) {
                snapshot();
                marks=tick;
            }
        }
    }

    Json result() {
        double duration=elapsed();
        if(method!="sa") for(auto& m:pop) retire(m,-1);
        check(total==initial+children+neighbors && (seconds || total==limit),"評価回数が一致しません");
        auto independent=decode(in,best.chromosome);
        check(independent.makespan==best.makespan && validate_schedule(in,best).empty(),"最終工程表の検証に失敗しました");
        Json schedule=Json::array();
        for(auto& s:best.schedule) schedule.push_back({s.job,s.step,s.machine,s.start,s.end});
        return {{"evaluations",total},{"initial",initial},{"children",children},{"sa",neighbors},
                {"complete",generation},{"partial",method!="sa" && (total>n && (children!=generation*(n-e)))},
                {"end_reason",seconds?"時間":"評価数"},{"seconds",duration},{"sa_seconds",elapsed_sa},
                {"decode_seconds",elapsed_decode},{"cp_seconds",elapsed_cp},{"selection_seconds",elapsed_selection},
                {"score",best.makespan},{"chromosome",best.chromosome},{"schedule",std::move(schedule)},
                {"updates",std::move(updates)},{"history",std::move(history)},{"events",std::move(events)},
                {"lives",std::move(lives)},{"example",std::move(example)},{"ga_records",child_records},
                {"sa_records",sa_records},{"crosses",crosses},{"mutants",mutants},{"better",better},
                {"parent_sum",parent_sum},{"child_sum",child_sum},{"calls",calls},{"revisits",revisits},
                {"visited",visited},{"repeat_ids",repeat_ids},{"freezes",freezes},{"cp_trials",cp_trials},
                {"cp_flipped",flipped},{"cp_improve",cp_improve},{"cp_fallback",cp_fallback},
                {"cp_ops",cp_ops},{"cp_edges",cp_edges},{"improve",improve},{"worse",worse},{"uphill",uphill},
                {"bands",bands},{"fresh_sum",coverage_sum},{"chosen_sum",chosen_sum}};
    }
};

void tests(const Instance& in,Json c) {
    c["test"]=true;
    c["mode"]="D";
    c["Q"]=2000;
    c["budget"]=3001;
    Solver a(in,c,97),b(in,c,97);
    Member m,p;
    m.best.chromosome=a.base;
    std::mt19937 initial_rng(812);
    std::shuffle(m.best.chromosome.begin(),m.best.chromosome.end(),initial_rng);
    a.decoder.evaluate(m.best);
    p.best=m.best;
    a.anneal(m,2000);
    bool different=false;
    for(int k=0;k<10;++k) {
        b.anneal(p,200);
        different|=p.best.makespan!=p.sa->current.makespan;
    }
    check(a.trace==b.trace && p.best.chromosome==m.best.chromosome &&
          p.sa->current.chromosome==m.sa->current.chromosome && p.sa->temp==m.sa->temp,
          "分割したSAと連続SAの検査に失敗しました");
    // チャンク境界で改悪が残るかは入力依存。改悪状態を明示的に与えた再開も検査する。
    if(!different) {
        p.sa->current.chromosome=b.base;
        b.decoder.evaluate(p.sa->current);
        auto current=p.sa->current.makespan;
        check(current!=p.best.makespan,"改悪状態を構成できません");
        b.anneal(p,1);
        check(b.events.back().at(7)==current,"GA用の最良解と現在解が混同されました");
    }
    for(int k=0;k<100;++k) {
        auto& x=m.best;
        std::shuffle(x.chromosome.begin(),x.chromosome.end(),a.rng);
        a.decoder.evaluate(x);
        auto ref=decode(in,x.chromosome);
        for(size_t j=0;j<x.schedule.size();++j)
            check(x.schedule[j].start==ref.schedule[j].start,"復号結果が一致しません");
        auto baseline=critical_entropy::critical_pairs(in,ref);
        a.cp.trace(x);
        auto actual=a.cp.edges;
        for(auto& edge:actual) if(edge.first>edge.second) std::swap(edge.first,edge.second);
        std::sort(actual.begin(),actual.end());
        std::sort(baseline.begin(),baseline.end());
        check(actual==baseline,"旧最長経路と不一致です");
    }
    Instance twin{"twin",2,2,{{{0,1},{1,1}},{{1,1},{0,1}}}};
    Decoder small(twin);
    Solution x;
    x.chromosome={0,1,0,1};
    small.evaluate(x);
    a.cp.trace(x);
    check(x.makespan==2 && a.cp.edges.size()==2 && a.cp.operations==4,"複数最長経路検査失敗");
    x.schedule[0].start=2;
    check(!validate_schedule(twin,x).empty(),"不正な工程表です");
    Instance one{"one",1,2,{{{0,1},{1,1}}}};
    x.chromosome={0,0};
    Decoder(one).evaluate(x);
    a.cp.trace(x);
    check(a.cp.edges.empty(),"機械辺なし検査失敗");
}

} // namespace study

int main() {
    using namespace study;
    try {
        Json request;
        std::cin>>request;
        Instance in;
        const auto& ops=request.at("ops");
        in.jobs=int(ops.size());
        in.machines=int(ops.at(0).size());
        for(auto& job:ops) {
            in.operations.emplace_back();
            for(auto& pair:job) in.operations.back().push_back({pair.at(0),pair.at(1)});
        }
        validate_instance(in);
        if(request.value("test",false)) tests(in,request.at("config"));
        Solver solver(in,request.at("config"),request.at("seed"));
        solver.run();
        std::cout<<solver.result().dump();
    } catch(const std::exception& ex) {
        std::cerr<<"実験ソルバーでエラーが発生しました。"<<ex.what();
        return 1;
    }
}
