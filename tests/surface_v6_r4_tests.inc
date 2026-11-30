void surface_transaction_test_v6(){
    Config cfg;enable_surface_experiment(cfg,"recommended");cfg.min_points=24;std::vector<Eigen::Vector3d> p,n;
    for(int k=0;k<2;++k)for(int y=0;y<20;++y)for(int x=0;x<20;++x){p.emplace_back(.01*x,.01*y,.1*k);n.emplace_back(0,0,1);}
    auto obs=obs_v6(p,n);const auto graph=surface_graph(obs,.01,cfg);std::vector<PrimitiveModel> models;
    for(int k=0;k<2;++k){auto m=plane_v6(.1*k);m.audit_id=k;m.fit_threshold=.01;m.local_scope=true;m.scope_center=Eigen::Vector3d(.095,.095,.1*k);m.scope_radius=.5;models.push_back(m);}
    std::vector<int> labels(p.size());for(std::size_t i=0;i<labels.size();++i)labels[i]=i<400?0:1;v6_sync(obs,models,labels);const auto before=models;const auto original=labels;
    auto merged=plane_v6(.05);merged.audit_id=99;merged.fit_threshold=.1;merged.points.resize(p.size());std::iota(merged.points.begin(),merged.points.end(),0);std::vector<PrimitiveModel> trial{merged};std::vector<int> proposed(p.size(),0);std::map<std::string,std::uint64_t> counts;std::vector<CandidateAuditEntry> audit;
    v6_commit_surface_transaction(obs,cfg,.1,graph,models,labels,trial,proposed,counts,&audit);
    ensure_v6(models.size()==2 && labels==original && models[0].coefficients==before[0].coefficients && models[1].coefficients==before[1].coefficients,"surface transaction must reject a merge of distinct reliable planes and restore all ownership");
    ensure_v6(models[0].scope_center==before[0].scope_center && models[0].scope_radius==before[0].scope_radius && models[0].points==before[0].points && models[0].rmse==before[0].rmse,"surface rollback must restore the exact finite domain, support and RMSE");
    trial=before;trial[0].audit_id=100;trial[1].audit_id=101;proposed=original;v6_commit_surface_transaction(obs,cfg,.1,graph,models,labels,trial,proposed,counts,&audit);
    ensure_v6(models.size()==2 && models[0].audit_id==100 && models[1].audit_id==101 && labels==original,"core preservation must follow geometric recipients rather than require the old audit IDs");
    p.resize(400);n.resize(400);obs=obs_v6(p,n);const auto flat_graph=surface_graph(obs,.01,cfg);models={plane_v6(0),plane_v6(.001)};models[0].audit_id=1;models[1].audit_id=2;for(auto& m:models)m.fit_threshold=.01;
    labels.resize(400);for(int i=0;i<400;++i)labels[i]=i<200?0:1;v6_sync(obs,models,labels);trial={plane_v6(0)};trial[0].audit_id=3;trial[0].fit_threshold=.01;proposed.assign(400,0);v6_sync(obs,trial,proposed);
    v6_commit_surface_transaction(obs,cfg,.1,flat_graph,models,labels,trial,proposed,counts,&audit);
    ensure_v6(models.size()==1 && std::count(labels.begin(),labels.end(),0)==400,"sub-noise alternative old labels must not block a correct complete explanation");
    ensure_v6(std::any_of(audit.begin(),audit.end(),[](const CandidateAuditEntry& e){return e.event=="c1_surface_validation" && !e.metrics.empty();}),"joint acceptance must retain structured support and energy evidence");
    const auto accepted=labels;const auto accepted_model=models[0];trial.clear();proposed.assign(400,-1);v6_commit_surface_transaction(obs,cfg,.1,flat_graph,models,labels,trial,proposed,counts,&audit);
    ensure_v6(labels==accepted && models[0].audit_id==accepted_model.audit_id && models[0].coefficients==accepted_model.coefficients && models[0].scope_radius==accepted_model.scope_radius,"a later failed transaction must retain the already accepted complete state");
}
