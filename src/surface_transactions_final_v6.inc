int v6_core_recipient(const std::vector<int>& votes){
    int best=-1;for(std::size_t j=0;j<votes.size();++j)if(votes[j]>0 && (best<0 || votes[j]>votes[best]))best=static_cast<int>(j);return best;
}
// Two complete local states share immutable input geometry and one adjacency
// graph. A model node owns one entire support, so group commit cannot mix its
// parameters with labels or a finite domain from the other state.
void v6_commit_surface_transaction(const Observations& obs,const Config& config,double threshold,const SurfaceGraph& graph,
    std::vector<PrimitiveModel>& baseline,std::vector<int>& labels,std::vector<PrimitiveModel>& trial,
    const std::vector<int>& trial_labels,std::map<std::string,std::uint64_t>& counts,std::vector<CandidateAuditEntry>* audit){
    const int b=static_cast<int>(baseline.size()),t=static_cast<int>(trial.size()),n=static_cast<int>(labels.size());
    std::vector<int> parent(b+t);std::iota(parent.begin(),parent.end(),0);
    auto root=[&](int a){while(parent[a]!=a){parent[a]=parent[parent[a]];a=parent[a];}return a;};
    auto unite=[&](int a,int c){if(a<0 || c<0)return;int x=root(a),y=root(c);if(x!=y)parent[std::max(x,y)]=std::min(x,y);};
    for(int i=0;i<n;++i){const int old=labels[i],next=trial_labels[i]<0?-1:b+trial_labels[i];unite(old,next);
        if(config.v7_transaction_dependency==1)continue;
        for(int e=graph.offsets[i];e<graph.offsets[i+1];++e){const int j=graph.neighbors[e],other_next=trial_labels[j]<0?-1:b+trial_labels[j];
            if(config.v7_transaction_dependency==2){
                if(old>=0 && labels[j]>=0 && residual(baseline[old],obs.points[j])<=baseline[old].fit_threshold && residual(baseline[labels[j]],obs.points[i])<=baseline[labels[j]].fit_threshold)unite(old,labels[j]);
                if(next>=0 && other_next>=0 && residual(trial[next-b],obs.points[j])<=trial[next-b].fit_threshold && residual(trial[other_next-b],obs.points[i])<=trial[other_next-b].fit_threshold)unite(next,other_next);
            }else{unite(old,labels[j]);unite(next,other_next);unite(old,other_next);unite(next,labels[j]);}}}
    std::vector<int> group_models(b+t,0);for(int j=0;j<b+t;++j)++group_models[root(j)];
    std::vector<double> before(b+t,0),after(b+t,0);std::vector<int> region_size(b+t,0);
    for(int i=0;i<n;++i){const int old=labels[i],next=trial_labels[i];if(old<0 && next<0)continue;const int group=root(old>=0?old:b+next);
        before[group]+=old<0?1.:std::min(1.,v6_energy_cost(obs,baseline[old],i,threshold,-1.));
        after[group]+=next<0?1.:std::min(1.,v6_energy_cost(obs,trial[next],i,threshold,-1.));++region_size[group];}
    std::vector<std::set<std::string>> rejected(b+t);for(int g=0;g<b+t;++g)if(after[g]>before[g]+1e-6*std::max(1,region_size[g]))rejected[g].insert("energy");
    const double noise=.1*threshold,core_alignment=std::cos(config.normal_angle_deg*kPi/540.);
    std::vector<int> mark(n,0),seen(n,0),destination(b,-1),physical(b,-1);std::vector<std::vector<int>> core_pilot(b);int epoch=0;
    for(int o=0;o<b;++o)if(!baseline[o].points.empty())physical[o]=graph.component[baseline[o].points.front()];
    for(int o=0;o<b;++o){const int group=root(o);std::vector<int> core,target,preserved,retained;
        for(int i:baseline[o].points){const double old_error=residual(baseline[o],obs.points[i]);
            if(old_error>std::min(.25*threshold,.5*baseline[o].fit_threshold) || (obs.normal_valid[i] && normal_alignment(baseline[o],obs.points[i],obs.normals[i])<core_alignment))continue;
            double other=std::numeric_limits<double>::infinity();for(int j=0;j<b;++j)if(j!=o && physical[j]==physical[o])other=std::min(other,residual(baseline[j],obs.points[i]));
            // A sub-noise residual tie cannot establish a reliable old owner.
            if(old_error+noise>=other || old_error>.5*other)continue;
            core.push_back(i);const int next=trial_labels[i];
            const bool explained=next>=0 && residual(trial[next],obs.points[i])<=old_error+noise && (!obs.normal_valid[i] || normal_alignment(trial[next],obs.points[i],obs.normals[i])>=core_alignment);
            target.push_back(explained?next:-1);
        }
        if(core.size()<static_cast<std::size_t>(std::max(24,config.min_points/4)))continue;
        std::vector<int> votes(t,0);for(int next:target)if(next>=0)++votes[next];const int best=v6_core_recipient(votes);
        destination[o]=best;for(std::size_t j=0;j<core.size();++j)if(best>=0 && target[j]==best)preserved.push_back(core[j]);
        if(preserved.size()<.98*core.size())rejected[group].insert("core");
        const int minimum=std::max(24,config.min_points/8);const auto c0=v6_connectivity(graph,core,mark,seen,++epoch,minimum),c1=v6_connectivity(graph,preserved,mark,seen,++epoch,minimum);
        if(c1.fragments>c0.fragments || c1.largest+.02*core.size()<c0.largest)rejected[group].insert("core_fragment");
        for(int i:baseline[o].points)if(best>=0 && trial_labels[i]==best)retained.push_back(i);
        const auto s0=v6_connectivity(graph,baseline[o].points,mark,seen,++epoch,config.min_points),s1=v6_connectivity(graph,retained,mark,seen,++epoch,config.min_points);
        if(s1.fragments>s0.fragments || s1.largest/static_cast<double>(std::max(1,s1.count))+.02<s0.largest/static_cast<double>(std::max(1,s0.count)))rejected[group].insert("support_fragment");
        core_pilot[o]=v6_spatial_sample(obs,core);
        audit_event(audit,baseline[o],"c1_surface_validation",{},static_cast<std::int64_t>(preserved.size()));
        if(audit)audit->back().metrics={{"group",static_cast<double>(group)},{"core",static_cast<double>(core.size())},{"retained_core",static_cast<double>(preserved.size())},
            {"recipient",static_cast<double>(best)},{"before_energy",before[group]},{"after_energy",after[group]},
            {"before_support",static_cast<double>(s0.count)},{"retained_support",static_cast<double>(s1.count)},{"before_lcc",static_cast<double>(s0.largest)},{"after_lcc",static_cast<double>(s1.largest)},
            {"before_fragments",static_cast<double>(s0.fragments)},{"after_fragments",static_cast<double>(s1.fragments)}};
    }
    for(int a=0;a<b;++a)if(destination[a]>=0 && !core_pilot[a].empty())for(int c=a+1;c<b;++c)if(destination[c]==destination[a] && !core_pilot[c].empty()){
        std::vector<double> ac,ca;for(int i:core_pilot[c])ac.push_back(residual(baseline[a],obs.points[i]));for(int i:core_pilot[a])ca.push_back(residual(baseline[c],obs.points[i]));
        if(surface_quantile(ac,.5)>noise && surface_quantile(ca,.5)>noise)rejected[root(a)].insert("merged_distinct_cores");}
    std::vector<int> old_remap(b,-1),new_remap(t,-1);std::vector<PrimitiveModel> committed;
    for(int o=0;o<b;++o)if(!rejected[root(o)].empty()){old_remap[o]=static_cast<int>(committed.size());audit_event(audit,baseline[o],"c1_surface_rollback");committed.push_back(std::move(baseline[o]));}
    for(int j=0;j<t;++j)if(rejected[root(b+j)].empty()){new_remap[j]=static_cast<int>(committed.size());audit_event(audit,trial[j],"c1_surface_commit");committed.push_back(std::move(trial[j]));}
    for(int i=0;i<n;++i){const int old=labels[i],next=trial_labels[i];if(old<0 && next<0)continue;const int group=root(old>=0?old:b+next);
        labels[i]=!rejected[group].empty()?(old>=0?old_remap[old]:-1):(next>=0?new_remap[next]:-1);}
    for(int g=0;g<b+t;++g)if(root(g)==g){++counts[rejected[g].empty()?"c1_surface:committed_groups":"c1_surface:rollback_groups"];for(const auto& reason:rejected[g])++counts["c1_surface:rejected_"+reason];
        counts["d4:max_group_models"]=std::max<std::uint64_t>(counts["d4:max_group_models"],group_models[g]);
        if(!config.stage_trace_prefix.empty()){std::ofstream stream(config.stage_trace_prefix+"_surface_transactions.jsonl",std::ios::app);stream<<nlohmann::json({{"group",g},{"models",group_models[g]},{"points",region_size[g]},{"before_energy",before[g]},{"after_energy",after[g]},{"reasons",rejected[g]}}).dump()<<'\n';}}
    baseline=std::move(committed);v6_sync(obs,baseline,labels);
    for(auto& model:baseline){if(!model.local_scope){Eigen::AlignedBox3d bounds;for(int i:model.points)bounds.extend(obs.points[i]);model.scope_center=bounds.center();model.scope_radius=0;
        for(int i:model.points)model.scope_radius=std::max(model.scope_radius,(obs.points[i]-model.scope_center).norm());model.scope_radius+=1e-12;model.local_scope=true;}audit_event(audit,model,"final");}
    counts["surface:final_models"]=baseline.size();counts["surface:graph_allocated_bytes"]=sizeof(int)*(graph.component.capacity()+graph.offsets.capacity()+graph.neighbors.capacity());
}

#include "surface_state_sweep_v6.inc"
void refine_surface_instances(Observations& obs,const Config& config,double threshold,double spacing,std::vector<PrimitiveModel>& models,
    std::vector<int>& labels,std::map<std::string,std::uint64_t>& counts,std::vector<CandidateAuditEntry>* audit=nullptr){
    if(!config.surface_transaction){refine_surface_instances_unchecked(obs,config,threshold,spacing,models,labels,counts,audit);return;}
    if(config.surface_state_sweep){v6_refine_surface_sweep(obs,config,threshold,spacing,models,labels,counts,audit);return;}
    if(!obs.transaction_graph)obs.transaction_graph=std::make_shared<SurfaceGraph>(surface_graph(obs,spacing,config));
    std::vector<PrimitiveModel> proposed;for(const auto& m:models)proposed.push_back(diagnostic_model(m,true));auto proposed_labels=labels;
    auto before_config=config;before_config.surface_transaction=false;before_config.exclusive_parameters=false;before_config.curved_parameter_versions=false;before_config.observed_domains=true;
    auto after_config=config;after_config.surface_transaction=false;
    if(!config.stage_trace_prefix.empty()){before_config.stage_trace_prefix+="_baseline";after_config.stage_trace_prefix+="_trial";}
    std::map<std::string,std::uint64_t> old_counts,new_counts;std::vector<CandidateAuditEntry> old_audit,new_audit;
    refine_surface_instances_unchecked(obs,before_config,threshold,spacing,models,labels,old_counts,audit?&old_audit:nullptr);
    refine_surface_instances_unchecked(obs,after_config,threshold,spacing,proposed,proposed_labels,new_counts,audit?&new_audit:nullptr);
    v6_trace_state(obs,before_config,"surface_transaction_final",models,labels);v6_trace_state(obs,after_config,"surface_transaction_final",proposed,proposed_labels);
    for(const auto& row:old_counts)counts["c1_surface:baseline:"+row.first]=row.second;for(const auto& row:new_counts)counts["c1_surface:trial:"+row.first]=row.second;
    if(audit){for(auto& event:old_audit){event.event="c1_baseline:"+event.event;audit->push_back(std::move(event));}for(auto& event:new_audit){event.event="c1_trial:"+event.event;audit->push_back(std::move(event));}}
    v6_commit_surface_transaction(obs,config,threshold,*obs.transaction_graph,models,labels,proposed,proposed_labels,counts,audit);
    v6_trace_state(obs,config,"surface_transaction",models,labels);
}
