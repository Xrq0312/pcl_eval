// Keep the conservative context available before accepting any LM context.
// All three states use the very same accepted hypotheses and input frontend.
void v6_refine_surface_sweep(Observations& obs,const Config& config,double threshold,double spacing,
    std::vector<PrimitiveModel>& models,std::vector<int>& labels,std::map<std::string,std::uint64_t>& counts,std::vector<CandidateAuditEntry>* audit){
    if(!obs.algebraic_shadow_ready)throw std::logic_error("surface state sweep requires the frozen algebraic shadow");
    if(!obs.transaction_graph)obs.transaction_graph=std::make_shared<SurfaceGraph>(surface_graph(obs,spacing,config));
    auto conservative=std::move(obs.algebraic_shadow_models);auto conservative_labels=std::move(obs.algebraic_shadow_labels);obs.algebraic_shadow_ready=false;
    std::vector<PrimitiveModel> curve;for(const auto& m:models)curve.push_back(diagnostic_model(m,true));auto curve_labels=labels;
    auto plain=config;plain.surface_transaction=false;plain.surface_state_sweep=false;plain.exclusive_parameters=false;plain.curved_parameter_versions=false;plain.observed_domains=true;
    auto v4_config=plain;v4_config.geometric_refit="algebraic";auto curve_config=config;curve_config.surface_transaction=false;curve_config.surface_state_sweep=false;
    if(!config.stage_trace_prefix.empty()){plain.stage_trace_prefix+="_lm";v4_config.stage_trace_prefix+="_v4";curve_config.stage_trace_prefix+="_curve";}
    std::map<std::string,std::uint64_t> v4_counts,lm_counts,curve_counts;std::vector<CandidateAuditEntry> v4_audit,lm_audit,curve_audit;
    refine_surface_instances_unchecked(obs,v4_config,threshold,spacing,conservative,conservative_labels,v4_counts,audit?&v4_audit:nullptr);
    refine_surface_instances_unchecked(obs,plain,threshold,spacing,models,labels,lm_counts,audit?&lm_audit:nullptr);
    refine_surface_instances_unchecked(obs,curve_config,threshold,spacing,curve,curve_labels,curve_counts,audit?&curve_audit:nullptr);
    v6_trace_state(obs,v4_config,"surface_transaction_final",conservative,conservative_labels);v6_trace_state(obs,plain,"surface_transaction_final",models,labels);v6_trace_state(obs,curve_config,"surface_transaction_final",curve,curve_labels);
    for(const auto& row:v4_counts)counts["c1_sweep:v4:"+row.first]=row.second;for(const auto& row:lm_counts)counts["c1_sweep:lm:"+row.first]=row.second;for(const auto& row:curve_counts)counts["c1_sweep:curve:"+row.first]=row.second;
    if(audit){for(auto& e:v4_audit){e.event="c1_sweep_v4:"+e.event;audit->push_back(std::move(e));}for(auto& e:lm_audit){e.event="c1_sweep_lm:"+e.event;audit->push_back(std::move(e));}for(auto& e:curve_audit){e.event="c1_sweep_curve:"+e.event;audit->push_back(std::move(e));}}
    auto first_config=config;if(!config.stage_trace_prefix.empty())first_config.stage_trace_prefix+="_v4_to_lm";
    std::map<std::string,std::uint64_t> first_counts;std::vector<CandidateAuditEntry> first_audit;
    v6_commit_surface_transaction(obs,first_config,threshold,*obs.transaction_graph,conservative,conservative_labels,models,labels,first_counts,audit?&first_audit:nullptr);
    v6_trace_state(obs,first_config,"surface_transaction",conservative,conservative_labels);
    for(const auto& row:first_counts)counts["c1_sweep:step1:"+row.first]=row.second;
    if(audit)for(auto& e:first_audit){e.event="c1_sweep_step1:"+e.event;audit->push_back(std::move(e));}
    // Release the unused LM state before the second transaction. No coordinate
    // cloud or normals were cloned at either step.
    std::vector<PrimitiveModel>().swap(models);std::vector<int>().swap(labels);
    v6_commit_surface_transaction(obs,config,threshold,*obs.transaction_graph,conservative,conservative_labels,curve,curve_labels,counts,audit);
    models=std::move(conservative);labels=std::move(conservative_labels);v6_trace_state(obs,config,"surface_transaction",models,labels);
}
