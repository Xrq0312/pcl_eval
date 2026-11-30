// Local transactions retain only parameter descriptors and O(N) label/index state.
struct V6Connectivity {int count=0,largest=0,fragments=0;};
V6Connectivity v6_connectivity(const SurfaceGraph& graph,const std::vector<int>& points,
                              std::vector<int>& mark,std::vector<int>& seen,int epoch,int minimum) {
    V6Connectivity result;for(int i:points)mark[i]=epoch;
    for(int seed:points)if(seen[seed]!=epoch) {
        std::vector<int> queue{seed};seen[seed]=epoch;
        for(std::size_t h=0;h<queue.size();++h)for(int e=graph.offsets[queue[h]];e<graph.offsets[queue[h]+1];++e) {
            const int j=graph.neighbors[e];if(mark[j]==epoch && seen[j]!=epoch){seen[j]=epoch;queue.push_back(j);}
        }
        result.count+=static_cast<int>(queue.size());result.largest=std::max(result.largest,static_cast<int>(queue.size()));
        result.fragments+=queue.size()>=static_cast<std::size_t>(minimum);
    }return result;
}
void compact_and_refit(Observations& obs,const Config& config,double threshold,double prior,
                       std::vector<PrimitiveModel>& models,std::vector<int>& labels,
                       std::vector<CandidateAuditEntry>* audit=nullptr) {
    if(!config.joint_transaction){compact_and_refit_unchecked(obs,config,threshold,prior,models,labels,audit);return;}
    // Original cloud, normals and adjacency never change. Original labels and
    // finite parameter domains stay live until the corresponding group commits.
    v6_sync(obs,models,labels);
    if(!obs.transaction_graph)obs.transaction_graph=std::make_shared<SurfaceGraph>(surface_graph(obs,estimate_spacing(obs,config.seed),config));
    const auto& graph=*obs.transaction_graph;const int mcount=static_cast<int>(models.size()),n=static_cast<int>(labels.size());
    std::vector<PrimitiveModel> trial;for(const auto& model:models)trial.push_back(diagnostic_model(model,true));
    auto trial_labels=labels;compact_and_refit_unchecked(obs,config,threshold,prior,trial,trial_labels,audit);v6_sync(obs,trial,trial_labels);
    std::vector<int> trial_to_old(trial.size(),-1),old_to_trial(mcount,-1),parent(mcount);std::iota(parent.begin(),parent.end(),0);
    for(std::size_t t=0;t<trial.size();++t)for(int o=0;o<mcount;++o)if(models[o].audit_id==trial[t].audit_id){trial_to_old[t]=o;old_to_trial[o]=static_cast<int>(t);break;}
    auto root=[&](int a){while(parent[a]!=a){parent[a]=parent[parent[a]];a=parent[a];}return a;};
    auto unite=[&](int a,int b){if(a<0 || b<0)return;int ra=root(a),rb=root(b);if(ra!=rb)parent[std::max(ra,rb)]=std::min(ra,rb);};
    const double alignment=std::cos(config.normal_angle_deg*kPi/180.);
    for(int i=0;i<n;++i) {
        const int old=labels[i],next=trial_labels[i]>=0?trial_to_old[trial_labels[i]]:-1;unite(old,next);
        if(old>=0)for(int e=graph.offsets[i];e<graph.offsets[i+1];++e)unite(old,labels[graph.neighbors[e]]);
        // Include alternate legal recipients before a winner can be rolled back.
        if(next>=0 && old<0)for(std::size_t t=0;t<trial.size();++t)
            if(v6_energy_cost(obs,trial[t],i,threshold,alignment)<1.)unite(next,trial_to_old[t]);
    }
    std::vector<double> before(mcount,0),after(mcount,0);std::vector<int> region_count(mcount,0);
    for(int i=0;i<n;++i) {
        const int old=labels[i],next=trial_labels[i]>=0?trial_to_old[trial_labels[i]]:-1;
        const int group=old>=0?root(old):next>=0?root(next):-1;if(group<0)continue;
        before[group]+=old<0?1.:std::min(1.,v6_energy_cost(obs,models[old],i,threshold,alignment));
        after[group]+=trial_labels[i]<0?1.:std::min(1.,v6_energy_cost(obs,trial[trial_labels[i]],i,threshold,alignment));++region_count[group];
    }
    std::vector<std::string> reject(mcount);std::vector<int> mark(n,0),seen(n,0);int epoch=0;
    for(int o=0;o<mcount;++o) {
        const int group=root(o);if(after[group]>before[group]+1e-6*std::max(1,region_count[group]))reject[group]="energy";
        if(models[o].points.size()<static_cast<std::size_t>(config.min_points))continue;
        std::vector<int> core,preserved;
        for(int i:models[o].points) {
            const double distance=residual(models[o],obs.points[i]);
            if(distance>std::min(.25*threshold,.5*models[o].fit_threshold))continue;
            if(obs.normal_valid[i] && normal_alignment(models[o],obs.points[i],obs.normals[i])<std::cos(config.normal_angle_deg*kPi/540.))continue;
            double competitor=std::numeric_limits<double>::infinity();
            for(int j=0;j<mcount;++j)if(j!=o)competitor=std::min(competitor,residual(models[j],obs.points[i]));
            if(distance>.5*competitor || (config.transaction_full_support && distance+1e-6*threshold>=.5*competitor))continue;
            core.push_back(i);if(trial_labels[i]>=0 && trial_to_old[trial_labels[i]]==o)preserved.push_back(i);
        }
        if(core.size()<static_cast<std::size_t>(std::max(24,config.min_points/4)))continue;
        if(preserved.size()<.98*core.size()){reject[group]="core";continue;}
        const int minimum=std::max(24,config.min_points/8);
        const auto a=v6_connectivity(graph,core,mark,seen,++epoch,minimum),b=v6_connectivity(graph,preserved,mark,seen,++epoch,minimum);
        if(b.fragments>a.fragments || b.largest+.02*core.size()<a.largest)reject[group]="fragment";
        if(config.transaction_full_support) {
            const int t=old_to_trial[o];const std::vector<int> empty;
            const auto full_before=v6_connectivity(graph,models[o].points,mark,seen,++epoch,config.min_points);
            const auto full_after=v6_connectivity(graph,t>=0?trial[t].points:empty,mark,seen,++epoch,config.min_points);
            if(full_after.fragments>full_before.fragments || full_after.largest/static_cast<double>(std::max(1,full_after.count))+.02<full_before.largest/static_cast<double>(std::max(1,full_before.count)))reject[group]="support_fragment";
            if(!config.stage_trace_prefix.empty()){std::ofstream stream(config.stage_trace_prefix+"_transaction_evidence.jsonl",std::ios::app);stream<<nlohmann::json({{"id",models[o].audit_id},{"group",group},{"core",core.size()},{"retained",preserved.size()},{"before_energy",before[group]},{"after_energy",after[group]},{"before_support",full_before.count},{"after_support",full_after.count},{"before_lcc",full_before.largest},{"after_lcc",full_after.largest},{"before_fragments",full_before.fragments},{"after_fragments",full_after.fragments},{"rejection",reject[group]}}).dump()<<'\n';}
        }
    }
    std::vector<PrimitiveModel> committed;std::vector<int> remap(mcount,-1);
    for(int o=0;o<mcount;++o) {
        const int group=root(o),t=old_to_trial[o];const bool rollback=!reject[group].empty();
        if(!rollback && t<0){audit_event(audit,models[o],"c1_committed_retirement");continue;}
        auto model=diagnostic_model(rollback?models[o]:trial[t],true);remap[o]=static_cast<int>(committed.size());
        audit_event(audit,model,rollback?"c1_rollback_"+reject[group]:"c1_commit");committed.push_back(std::move(model));
    }
    for(int i=0;i<n;++i) {
        const int old=labels[i],next=trial_labels[i]>=0?trial_to_old[trial_labels[i]]:-1;
        const int group=old>=0?root(old):next>=0?root(next):-1;
        const int owner=group>=0 && !reject[group].empty()?old:next;labels[i]=owner>=0?remap[owner]:-1;
    }
    models=std::move(committed);v6_sync(obs,models,labels);
}
