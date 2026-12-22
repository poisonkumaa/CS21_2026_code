// JSSP_BAND_STUDY のときだけ Solver に追加する選抜処理。
// 順位は0始まり。先頭を必ず残し、残りを重複なしで選ぶ。
std::vector<int> band_widths, final_widths;
std::string criterion;
bool pooled=false;

void configure_bands(const Json& settings) {
    band_widths=settings.at("widths").get<std::vector<int>>();
    final_widths=settings.value("late",band_widths);
    pooled=settings.value("pool",false);
    criterion=settings.at("criterion");
    for(const auto& widths:{band_widths,final_widths}) {
        check(int(widths.size())==e-1 && e>=2 &&
              *std::min_element(widths.begin(),widths.end())>=1 &&
              std::accumulate(widths.begin(),widths.end(),1)<=n,"追加順位帯が不正です");
    }
    const std::set<std::string> allowed={"H","R","quality","near","mix","early","late",
        "distance","unique","tournament","rank","cp","best","worst"};
    check(allowed.count(criterion),"選抜方式が不正です");
}

std::vector<int> select_bands() {
    bool second=total>=limit/2;
    const auto& widths=second?final_widths:band_widths;
    std::string rule=criterion;
    if(rule=="early") rule=second?"R":"H";
    if(rule=="late") rule=second?"H":"R";
    bool use_bits=rule=="H" || rule=="near" || rule=="quality" ||
                  rule=="mix" || rule=="distance" || rule=="unique";
    int cutoff=std::accumulate(widths.begin(),widths.end(),1);
    std::vector<int> chosen{0}, counts;
    std::vector<Bits> cache(cutoff);
    auto bits=[&](int i)->const Bits& {
        if(cache[i].empty()) cache[i]=machine_order_bits(in,pop[i].best);
        return cache[i];
    };
    std::set<Edge> covered;
    auto add=[&](int i) {
        if(use_bits) {
            const auto& x=bits(i);
            if(counts.empty()) counts.resize(x.size());
            for(size_t j=0;j<x.size();++j) counts[j]+=x[j];
        }
        if(rule=="cp") {
            cp.trace(pop[i].best);
            covered.insert(cp.edges.begin(),cp.edges.end());
        }
    };
    add(0);
    int start_rank=1;
    for(int width:widths) {
        std::vector<int> options;
        for(int i=pooled?1:start_rank;i<(pooled?cutoff:start_rank+width);++i)
            if(!pooled || std::find(chosen.begin(),chosen.end(),i)==chosen.end()) options.push_back(i);
        start_rank+=width;
        check(!options.empty(),"選抜候補がありません");
        std::shuffle(options.begin(),options.end(),tie);
        int pick=options.front();
        int first=*std::min_element(options.begin(),options.end());
        int last=*std::max_element(options.begin(),options.end());
        if(rule=="best") pick=first;
        else if(rule=="worst") pick=last;
        else if(rule=="tournament") {
            if(options.size()>1) pick=std::min(pick,options[1]);
        } else if(rule=="rank") {
            std::vector<double> weights;
            for(int i:options) weights.push_back(last-i+1);
            pick=options[std::discrete_distribution<int>(weights.begin(),weights.end())(tie)];
        } else if(rule!="R" && !(rule=="mix" && operators::unit(tie)<.5)) {
            std::vector<double> scores, quality;
            for(int i:options) {
                const auto& x=pop[i].best;
                quality.push_back(-double(x.makespan));
                double value=0;
                if(rule=="cp") {
                    cp.trace(x);
                    for(auto edge:cp.edges) value+=!covered.count(edge);
                    if(!cp.edges.empty()) value/=cp.edges.size();
                } else if(rule=="distance" || rule=="unique") {
                    const auto& a=bits(i);
                    int closest=int(a.size());
                    for(int j:chosen) {
                        const auto& z=bits(j);
                        int d=0;
                        for(size_t k=0;k<a.size();++k) d+=a[k]!=z[k];
                        closest=std::min(closest,d);
                    }
                    value=rule=="unique" ? double(closest>0)*(n+1)-i : closest;
                } else {
                    auto next=counts;
                    const auto& a=bits(i);
                    for(size_t j=0;j<a.size();++j) next[j]+=a[j];
                    value=entropy(next,int(chosen.size())+1);
                    if(rule=="near" && double(x.makespan)>1.01*pop[first].best.makespan) value=-1;
                }
                scores.push_back(value);
            }
            double best_value=-1e100;
            for(size_t j=0;j<scores.size();++j) {
                double value=rule=="quality" ? scaled(scores[j],scores)+scaled(quality[j],quality) : scores[j];
                if(value>best_value) {
                    best_value=value;
                    pick=options[j];
                }
            }
        }
        chosen.push_back(pick);
        add(pick);
    }
    check(int(std::set<int>(chosen.begin(),chosen.end()).size())==e && chosen.front()==0,
          "保存個体に重複または欠落があります");
    return chosen;
}
