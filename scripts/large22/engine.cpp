// 旧版のデコーダ、最長経路抽出、解表現と互換実行を共用する。
#define main archived_entry
#include "../dec17/solver.cpp"
#undef main
#include <array>
#include <climits>
#include <cmath>
#include <cstdint>
#include <unordered_set>

namespace study {
using Edges=std::set<Edge>;
struct Candidate {
    Solution best,current;
    int id=0,born=0,last=0,calls=0,failed=0,cooling=0,steps=0;
    double temp=0;
};
struct Engine {
    const Instance& in;
    const Json cfg;
    Decoder decoder;
    Critical critical;
    std::mt19937 init,parents,genes,sa,draw,ties,coin;
    int n,e,budget,cap,total=0,k,children=0,proposals=0,gen=0,batches=0,serial=0,last_gain=0;
    int branch=0,empty=0,flips=0,hslots=0,slots=0,changed=0,selects=0,zero_h=0;
    int accepted=0,uphill=0,bad=0,at_floor=0,repeat=0,recovered=0,chains=0,reheats=0;
    int tied=0,tied_saved=0,clones=0,survived=0,life=0,maxlife=0,maxcalls=0;
    int head_end=0,head_score=0,head_sa=0,duplicates=0,window_min=INT_MAX,best_child=INT_MAX;
    int crosses=0,mutations=0,parentwins=0,ga_updates=0,sa_updates=0;
    long long parent_sum=0,child_sum=0,rank_sum=0;
    double wall,deadline,initial_h=0,pop_h=0,diversity=1,elite_h=0,avg=0,elite_avg=0;
    double rank_tie=0,selection_h=0,sum_h=0,sum_div=0,sum_elite=0,sum_temp=0;
    bool detail,tail=false,solo;
    std::string rule;
    std::vector<int> widths,base;
    std::vector<Candidate> pop;
    Solution best,trial;
    Json updates=Json::array(),curve=Json::array(),events=Json::array(),history=Json::array();
    Json starts=Json::array(),windows=Json::array(),origins=Json::array(),life_table=Json::array();
    std::map<int,std::array<long long,4>> child_stats;
    std::map<std::pair<int,int>,std::pair<int,int>> child_scores;
    Clock::time_point begin;
    uint64_t digest=1469598103934665603ULL;
    std::vector<uint64_t> prefixes;
    Engine(const Instance& problem,const Json& request):
        in(problem),cfg(request.at("config")),decoder(in) {
        unsigned seed=request.at("seed");
        init.seed(seed); parents.seed(seed^0x21bb7aU); genes.seed(seed^0x385a2dU);
        sa.seed(seed^0x7771ddU); draw.seed(seed^0x91e10da5U); ties.seed(seed^0x991df0U); coin.seed(seed^0x25144adaU);
        solo=cfg.value("solo",false); n=cfg.value("N",1); e=cfg.value("e",1);
        budget=request.at("budget"); k=cfg.value("k",3); rule=cfg.value("rule","R");
        wall=request.value("seconds",0.); detail=request.value("detail",false);
        double fraction=cfg.value("fraction",1.);
        cap=int(std::floor(fraction*budget)); deadline=wall*fraction;
        widths=cfg.value("widths",std::vector<int>{});
        check(solo||(int(widths.size())==e-1 && std::accumulate(widths.begin(),widths.end(),1)<=n &&
              e<n && cap>n && std::all_of(widths.begin(),widths.end(),[](int w){return w>0;})),"保存枠の不整合");
        for(int j=0;j<in.jobs;++j) for(int m=0;m<in.machines;++m) base.push_back(j);
        begin=Clock::now();
    }
    double elapsed()const{return since(begin);}
    bool stop()const{return wall?elapsed()>=deadline:total>=cap;}
    double progress()const {
        return std::clamp(wall?elapsed()/deadline:double(total-n)/(cap-n),0.,1.);
    }
    void evaluate(Solution& x,const char *source){
        decoder.evaluate(x);
        ++total;
        if(total==1 || x.makespan<best.makespan){
            best=x;
            last_gain=total;
            updates.push_back({total,x.makespan,source,elapsed()});
            ga_updates+=*source=='G'; sa_updates+=*source=='S';
        }
        int tick=std::min(100,int(100*(wall?elapsed()/wall:double(total)/budget)));
        while(int(curve.size())<tick){
            if(tail||solo) curve.push_back({total,best.makespan,nullptr,nullptr,nullptr});
            else curve.push_back({total,best.makespan,pop_h,diversity,gen});
        }
    }
    Bits bits(const Solution& x)const{
        std::vector<int> starts(in.jobs*in.machines);
        for(const auto& a:x.schedule) starts[a.machine*in.jobs+a.job]=int(a.start);
        Bits result(in.machines*in.jobs*(in.jobs-1)/2);
        size_t t=0;
        for(int m=0;m<in.machines;++m){
            auto p=starts.data()+m*in.jobs;
            for(int i=0;i<in.jobs;++i) for(int j=i+1;j<in.jobs;++j) result[t++]=p[i]<p[j];
        }
        return result;
    }
    static void add(std::vector<int>& counts,const Bits& x){
        if(counts.empty()) counts.resize(x.size());
        for(size_t i=0;i<x.size();++i) counts[i]+=x[i];
    }
    void snapshot(){
        std::set<std::vector<int>> orders;
        std::vector<int> counts,kept;
        avg=elite_avg=0;
        for(const auto& m:pop){
            auto v=bits(m.best);
            add(counts,v);
            orders.insert(m.best.machine_prev);
            avg+=m.best.makespan;
            if(m.born<gen){add(kept,v); elite_avg+=m.best.makespan;}
        }
        avg/=n; elite_avg/=e;
        pop_h=entropy(counts,n); elite_h=gen?entropy(kept,e):0;
        diversity=double(orders.size())/n;
        if(!gen) initial_h=pop_h;
        else {sum_h+=pop_h; sum_div+=diversity; sum_elite+=elite_h; clones+=n-int(orders.size());}
    }
    int pair_index(Edge edge)const{
        int a=edge.first/in.machines,b=edge.second/in.machines;
        if(a>b) std::swap(a,b);
        int machine=in.operations[a][(edge.first/in.machines==a?edge.first:edge.second)%in.machines].machine;
        return machine*in.jobs*(in.jobs-1)/2 + a*(2*in.jobs-a-1)/2+b-a-1;
    }
    Edges edges(const Solution& x){
        critical.trace(x);
        return Edges(critical.edges.begin(),critical.edges.end());
    }
    static double distance(const Edges& a,const Edges& b){
        int same=0;
        for(auto x:a) same+=int(b.count(x));
        return a.empty()&&b.empty()?0.:1.-double(same)/(a.size()+b.size()-same);
    }
    static double rank(double value,const std::vector<double>& xs){
        double r=0;
        for(double x:xs) r+=double(x<value)+.5*double(x==value);
        return r;
    }
    double chance(){
        double u=progress();
        if(rule=="fixed")return cfg.at("prob");
        if(rule=="fade"||rule=="genDown")return 1-u;
        if(rule=="rise"||rule=="genUp")return u;
        if(rule=="gen50")return .5;
        if(rule=="p25"||rule=="p50"||rule=="p75")return std::stoi(rule.substr(1))*.01;
        if(rule=="H")return 1;
        int threshold=0;
        auto pos=rule.find_first_of("0123456789");
        if(pos!=std::string::npos)threshold=std::stoi(rule.substr(pos));
        if(rule.find("early")==0)return u<threshold*.01;
        if(rule.find("late")==0)return u>=threshold*.01;
        if(rule.find("unique")==0)return diversity<threshold*.01;
        if(rule.find("stall")==0)return (total-last_gain)*100LL>=1LL*threshold*budget;
        if(rule.find("low")==0){ zero_h+=initial_h==0; return initial_h==0||pop_h<initial_h*threshold*.01; }
        return 0;
    }
    std::vector<int> select(){
        ++selects;
        if(cfg.value("shuffle",false)){
            for(int i=0,z;i<n;i=z){
                z=i+1;
                while(z<n&&pop[i].best.makespan==pop[z].best.makespan)++z;
                std::shuffle(pop.begin()+i,pop.begin()+z,ties);
            }
        }
        for(int i=0,z;i<n;i=z){
            z=i+1;
            while(z<n&&pop[i].best.makespan==pop[z].best.makespan)++z;
            if(z-i>1){
                tied+=z-i;
                for(int j=i;j<z;++j) if(pop[j].born<gen){
                    ++tied_saved; rank_tie+=double(j-i)/(z-i-1);
                }
            }
        }
        std::vector<int> chosen{0},counts;
        std::vector<Edges> critical_sets;
        std::set<int> weighted;
        bool structural=rule=="J"||rule=="rank"||rule=="half"||rule=="weighted";
        auto keep=[&](int idx){
            const auto& sol=pop[idx].best;
            add(counts,bits(sol));
            if(structural){
                critical_sets.push_back(edges(sol));
                if(rule=="weighted") for(auto edge:critical_sets.back())weighted.insert(pair_index(edge));
            }
        };
        keep(0);
        double prob=chance();
        bool by_gen=rule.rfind("gen",0)==0;
        if(by_gen)prob=operators::unit(coin)<prob;
        int first=1;
        for(int width:widths){
            int pick=first,number=int(chosen.size());
            ++slots;
            bool use_h=rule=="rank"||rule=="weighted"||rule=="near"||rule=="half"||
                       prob==1||(prob>0&&operators::unit(coin)<prob);
            hslots+=use_h;
            if(rule=="skip"||rule=="distinct"){
                int limit=rule=="skip"?n:first+width;
                auto different=[&](int i){
                    for(int j:chosen)if(pop[i].best.machine_prev==pop[j].best.machine_prev)return false;
                    return true;
                };
                if(rule=="skip"){
                    pick=1;
                    while(std::find(chosen.begin(),chosen.end(),pick)!=chosen.end()) ++pick;
                }
                for(int i=rule=="skip"?1:first;i<limit;++i) if(different(i)){pick=i; break;}
            } else if(rule=="last") pick=first+width-1;
            else if(rule=="first"||rule=="top"||(by_gen&&!use_h)) pick=by_gen?number:first;
            else {
                std::vector<int> order(width);
                std::iota(order.begin(),order.end(),first);
                std::shuffle(order.begin(),order.end(),draw);
                pick=order[0];
                if(use_h||structural){
                    std::vector<double> hs(width),ds(width,1);
                    for(int i=0;i<width;++i){
                        const auto& sol=pop[order[i]].best;
                        if(use_h){
                            auto next=counts;
                            add(next,bits(sol));
                            hs[i]=entropy(next,number+1);
                            if(rule=="weighted"){
                                double sum=hs[i]*next.size();
                                for(int j:weighted){
                                    double p=double(next[j])/(number+1);
                                    if(p>0&&p<1)sum-=p*std::log2(p)+(1-p)*std::log2(1-p);
                                }
                                hs[i]=sum/(next.size()+weighted.size());
                            }
                        }
                        if(structural&&rule!="weighted"){
                            auto set=edges(sol);
                            for(auto& prev:critical_sets)ds[i]=std::min(ds[i],distance(prev,set));
                        }
                    }
                    std::vector<int> order_h(width);
                    std::iota(order_h.begin(),order_h.end(),0);
                    if(rule=="half"){
                        std::stable_sort(order_h.begin(),order_h.end(),[&](int a,int b){return hs[a]>hs[b];});
                        order_h.resize((width+1)/2);
                        std::sort(order_h.begin(),order_h.end());
                    }
                    double best_value=-1;
                    for(int i:order_h){
                        if(rule=="near" && pop[order[i]].best.makespan*100>pop[first].best.makespan*101) continue;
                        double v=hs[i];
                        if(rule=="rank")v=rank(hs[i],hs)+rank(ds[i],ds);
                        if(rule=="J"||rule=="half")v=ds[i];
                        if(v>best_value){best_value=v; pick=order[i];}
                    }
                }
            }
            chosen.push_back(pick); keep(pick);
            selection_h+=entropy(counts,number+1);
            first+=width;
        }
        bool different=false;
        for(int j:chosen){rank_sum+=j+1; different|=j>=e;}
        changed+=different;
        check(int(chosen.size())==e && int(std::set<int>(chosen.begin(),chosen.end()).size())==e,"重複した保存枠");
        if(detail){
            Json ids=Json::array();
            for(int i:chosen)ids.push_back({i+1,pop[i].id,pop[i].born});
            origins.push_back(ids);
        }
        return chosen;
    }
    int tournament(int avoid=-1){
        int winner=-1,other=-1;
        for(int i=0;i<k;++i){
            int j=int(operators::index(parents,n));
            if(winner<0||pop[j].best.makespan<pop[winner].best.makespan)winner=j;
            if(avoid>=0 && pop[j].best.machine_prev!=pop[avoid].best.machine_prev &&
               (other<0||pop[j].best.makespan<pop[other].best.makespan))other=j;
        }
        return other<0?winner:other;
    }
    Candidate child(int generation_best){
        Candidate m;
        m.id=++serial; m.born=gen+1; m.last=total;
        int a=tournament(),b=a;
        auto& x=pop[a].best;
        auto& seq=m.best.chromosome;
        bool cross=operators::unit(genes)<cfg.at("cross").get<double>();
        if(cross){
            b=tournament(cfg.value("second",false)?a:-1);
            seq=operators::pox(in.jobs,genes,x.chromosome,pop[b].best.chromosome);
            ++crosses;
        }else seq=x.chromosome;
        bool mut=operators::unit(genes)<cfg.at("mut").get<double>();
        if(mut){
            ++mutations;
            auto op=cfg.value("op","swap");
            if(op=="swap")operators::mutate(in.jobs,genes,seq);
            else if(op=="mix")operators::neighbor(in.jobs,genes,seq);
            else{
                size_t i=0,j=0;
                if(operators::different_job_positions(in.jobs,genes,seq,i,j)){
                    if(i<j)std::rotate(seq.begin()+i,seq.begin()+i+1,seq.begin()+j+1);
                    else std::rotate(seq.begin()+j,seq.begin()+i,seq.begin()+i+1);
                }
            }
        }
        evaluate(m.best,"GA");
        ++children;
        int score=int(m.best.makespan),ref=int(std::min(x.makespan,pop[b].best.makespan));
        parent_sum+=ref; child_sum+=score; parentwins+=score<ref;
        window_min=std::min(window_min,score);
        best_child=std::min(best_child,score);
        auto& st=child_stats[2*int(cross)+int(mut)];
        ++st[0]; st[1]+=score<ref; st[2]+=score<generation_best;
        st[3]+=m.best.machine_prev==x.machine_prev||m.best.machine_prev==pop[b].best.machine_prev;
        if(detail){
            auto& a_stat=child_scores[{ref,score}];
            ++a_stat.first;
            a_stat.second+=score<generation_best;
            if(children%360==0){windows.push_back(window_min);window_min=INT_MAX;}
        }
        return m;
    }
    void anneal(Candidate& m,int amount,bool longrun=false,double until=0){
        bool again=m.calls>0;
        auto mode=cfg.value("mode","A");
        double initial=cfg.at(tail?"tailT":"T"),floor=cfg.at(tail?"tailEnd":"end");
        const auto& cp=cfg.at(tail?"tailcp":"cp");
        int q=cfg.value("Q",0),cycles=cfg.value("cycles",1),reheat=cfg.value("reheat",0);
        double alpha=q?std::pow(floor/initial,1./q):cfg.value("rate",.98);
        if(!again||mode=="A"||mode=="B")m.current=m.best;
        if(!again||mode=="A"||mode=="C"){m.temp=initial;m.cooling=0;}
        if(again&&reheat&&m.failed>=reheat){
            if(m.temp<initial*.5){
                m.temp=initial*.5;
                m.cooling=int(std::log(.5)/std::log(alpha)); ++reheats;
            }
            m.failed=0;
        }
        int prior=total,old=int(m.best.makespan),cur=int(m.current.makespan);
        double tin=m.temp,begin_t=wall?elapsed():0.;
        auto& current=m.current;
        for(int j=0;(longrun&&wall?elapsed()<until:j<amount)&&!stop();++j){
            double p=longrun?(wall?(elapsed()-begin_t)/std::max(1.e-12,until-begin_t):double(j)/std::max(1,amount-1)):progress();
            p=std::clamp(p,0.,1.);
            if(longrun){
                double phase=p==1?1.:p*cycles-std::floor(p*cycles);
                if(!wall){
                    int cycle=int(1LL*j*cycles/amount);
                    int a=(cycle*amount+cycles-1)/cycles,z=((cycle+1)*amount+cycles-1)/cycles;
                    phase=double(j-a)/std::max(1,z-a-1);
                }
                m.temp=initial*std::pow(floor/initial,phase);
            }
            double chance=cp.is_number()?cp.get<double>():(cp=="down"?.75-.5*p:.25+.5*p);
            trial.chromosome=current.chromosome;
            Edge edge{-1,-1};
            if(chance>0&&(chance==1||operators::unit(sa)<chance)){
                ++branch;
                edge=critical.move(current,trial.chromosome,sa);
                empty+=edge.first<0;
            }
            if(edge.first<0)operators::neighbor(in.jobs,sa,trial.chromosome);
            evaluate(trial,tail?"SA-tail":"SA");
            ++proposals; ++m.steps;
            if(edge.first>=0)flips+=trial.schedule[edge.first].start>trial.schedule[edge.second].start;
            if(trial.makespan<m.best.makespan){m.best=trial;m.last=total;}
            auto delta=trial.makespan-current.makespan;
            bool ok=delta<=0||operators::unit(sa)<std::exp(-double(delta)/m.temp);
            accepted+=ok; bad+=delta>0; uphill+=ok&&delta>0;
            if(ok)std::swap(current,trial);
            sum_temp+=m.temp; at_floor+=m.temp<=floor*(1+1.e-12);
            if(!longrun){
                ++m.cooling;
                m.temp=(q&&m.cooling>=q)?floor:std::max(floor,alpha*m.temp);
            }
        }
        if(total==prior)return;
        ++batches; repeat+=again; recovered+=again&&m.best.makespan<old;
        maxcalls=std::max(maxcalls,++m.calls);
        m.failed=m.best.makespan<old?0:m.failed+1;
        if(detail)events.push_back({m.id,gen,prior,total,m.steps,tin,m.temp,cur,m.current.makespan,old,m.best.makespan,m.calls});
    }
    void sort_pop(){
        std::stable_sort(pop.begin(),pop.end(),[](const Candidate& a,const Candidate& b){return a.best.makespan<b.best.makespan;});
    }
    void run_head(){
        int interval=cfg.value("L",360),length=cfg.at("K");
        auto target=cfg.value("target","best");
        while(!stop()){
            auto keep=select();
            int before=int(best.makespan),prior_cross=crosses;
            best_child=INT_MAX;
            std::vector<Candidate> next(n);
            for(int i=e;i<n;++i){
                if(stop())return;
                next[i]=child(before);
            }
            std::vector<int> ids;
            for(int j=0;j<e;++j){
                auto& member=pop[keep[j]];
                ids.push_back(member.id);
                int age=gen+1-member.born;
                maxlife=std::max(maxlife,age);life+=age;++survived;
                next[j]=std::move(member);
            }
            pop=std::move(next);sort_pop();
            int before_sa=int(best.makespan);
            while(length && children>=(batches+1)*interval && !stop()){
                int idx=0;
                if(target=="cycle")idx=batches%4;
                if(target=="alternate"&&batches%2){
                    int id=ids[(batches/2)%e];
                    while(pop[idx].id!=id)++idx;
                }
                if(target=="stale"){
                    idx=-1;
                    for(int i=0;i<n;++i) if(pop[i].born<=gen&&(idx<0||pop[i].last<pop[idx].last))idx=i;
                }
                int start=total;
                anneal(pop[idx],length);sort_pop();
                if(total-start<length)return;
            }
            if(length && children>=(batches+1)*interval && stop())return;
            ++gen;
            snapshot();
            if(detail)history.push_back({gen,total,n+children,proposals,before,best_child,before_sa,best.makespan,
                 avg,elite_avg,pop_h,elite_h,diversity,crosses-prior_cross,total-last_gain});
        }
    }
    void finish_tail(){
        head_end=total;head_score=int(best.makespan);head_sa=proposals;
        tail=true; cap=budget;deadline=wall;
        chains=cfg.at("chains");
        std::vector<Candidate> seeds(chains);
        seeds[0].best=best;
        std::vector<int> counts;
        add(counts,bits(best));
        std::set<std::vector<int>> seen{best.machine_prev};
        bool diverse=cfg.value("diverse",false);
        starts.push_back({0,best.makespan,0});
        for(int i=1;i<chains;++i){
            int idx=-1,num=0;
            double highest=-1;
            std::set<std::vector<int>> unique;
            for(int j=0;j<n;++j){
                auto& x=pop[j].best;
                if(!unique.insert(x.machine_prev).second)continue;
                if(diverse&&++num>4*chains)break;
                if(seen.count(x.machine_prev))continue;
                if(!diverse){idx=j;break;}
                auto next=counts;
                add(next,bits(x));
                double h=entropy(next,i+1);
                if(h>highest){highest=h;idx=j;}
            }
            if(idx<0){idx=duplicates++;}
            seeds[i].best=pop[idx].best;
            seen.insert(seeds[i].best.machine_prev);
            add(counts,bits(seeds[i].best));
            starts.push_back({idx+1,seeds[i].best.makespan,entropy(counts,i+1)});
        }
        int left=budget-total;
        double now=elapsed();
        for(int j=0;j<chains;++j){
            seeds[j].id=++serial;
            anneal(seeds[j],wall?1:left/chains+(j<left%chains),true,now+(wall-now)*(j+1)/chains);
        }
    }
    Json execute(){
        for(int i=0;i<n;++i){
            Candidate m;
            m.id=++serial;
            m.best.chromosome=base;
            if(i)std::shuffle(m.best.chromosome.begin(),m.best.chromosome.end(),init);
            for(int v:m.best.chromosome){digest^=uint64_t(v+1);digest*=1099511628211ULL;}
            if(detail)prefixes.push_back(digest);
            evaluate(m.best,"init");
            pop.push_back(std::move(m));
        }
        if(solo)anneal(pop.front(),budget-1,true,wall);
        else{
            sort_pop();snapshot();
            run_head();
            if(cfg.contains("fraction"))finish_tail();
        }
        double seconds=elapsed();
        check(total==n+children+proposals&&(wall||total==budget),"評価数の不一致");
        auto independent=decode(in,best.chromosome);
        check(independent.makespan==best.makespan&&validate_schedule(in,best).empty(),"工程表検査に失敗");
        for(size_t i=0;i<best.schedule.size();++i)check(independent.schedule[i].start==best.schedule[i].start,"開始時刻の不一致");
        Json result={{"score",best.makespan},{"chromosome",best.chromosome},{"updates",updates},{"curve",curve},
            {"seconds",seconds},{"evaluations",total},{"initial",n},{"children",children},{"sa",proposals},
            {"complete",gen},{"calls",batches},{"cp_draws",branch},{"cp_empty",empty},{"cp_trials",branch-empty},{"cp_flipped",flips},
            {"H",sum_h/std::max(gen,1)},{"distinct",sum_div/std::max(gen,1)},{"eliteH",sum_elite/std::max(gen,1)},
            {"selectionH",selection_h/std::max(slots,1)},{"Huse",double(hslots)/std::max(slots,1)},
            {"changed",double(changed)/std::max(1,selects)},{"initialH",initial_h},{"zeroH",zero_h},
            {"tied",tied},{"tiedSaved",tied_saved},{"tiePosition",rank_tie/std::max(1,tied_saved)},
            {"clones",clones},{"maxAge",maxlife},{"survivalAge",double(life)/std::max(1,survived)},
            {"rank",double(rank_sum)/std::max(1,e*selects)},{"relativeRank",double(rank_sum)/std::max(1LL,1LL*e*selects*n)},
            {"revisits",repeat},{"repeatGains",recovered},{"maxCalls",maxcalls},{"floor",at_floor},{"meanT",sum_temp/std::max(1,proposals)},
            {"reheats",reheats},{"accepted",accepted},{"bad",bad},{"uphill",uphill},{"crosses",crosses},{"mutants",mutations},
            {"childSum",child_sum},{"parentSum",parent_sum},{"parentWins",parentwins},{"childStats",child_stats},
            {"gaUpdates",ga_updates},{"saUpdates",sa_updates},{"switchEval",head_end},{"switchScore",head_score},{"headSA",head_sa},
            {"starts",starts},{"duplicates",duplicates},{"initDigest",digest}};
        if(detail){
            result["history"]=history;result["windows"]=windows;result["events"]=events;result["origins"]=origins;
            result["childScores"]=child_scores;result["prefixes"]=prefixes;
        }
        return result;
    }
};
}
int main(){
    using namespace study;
    try{
        Json req;std::cin>>req;
        Instance in;
        const auto& ops=req.at("ops");
        in.jobs=int(ops.size());in.machines=int(ops.at(0).size());
        for(auto& job:ops){
            in.operations.emplace_back();
            for(auto& a:job)in.operations.back().push_back({a.at(0),a.at(1)});
        }
        validate_instance(in);
        if(req.value("legacy",false)){
            Solver original(in,req.at("config"),req.at("seed"));
            original.run();
            std::cout<<original.result().dump();
        }else std::cout<<Engine(in,req).execute().dump();
        return 0;
    }catch(const std::exception& error){
        std::cerr<<"実験中にエラーが発生しました。"<<error.what();
        return 1;
    }
}
