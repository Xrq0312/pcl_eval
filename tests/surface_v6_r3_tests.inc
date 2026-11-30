void r3_test_v6(){
    std::vector<Eigen::Vector3d> p={{0,0,0},{1,0,0},{0,1,0}},n(3,Eigen::Vector3d::UnitX());auto obs=obs_v6(p,n);obs.energy_threshold=.1;
    PrimitiveModel plane=plane_v6(0);plane.points={0,1,2};Config cfg;cfg.stage=PipelineStage::SurfaceRefine;cfg.min_points=3;cfg.final_scale=true;cfg.surface_legal_support=true;cfg.surface_redistribute=true;
    std::map<std::string,std::uint64_t> counts;auto models=std::vector<PrimitiveModel>{plane};std::vector<int> labels;compete_surface_models(obs,cfg,models,labels,counts);
    ensure_v6(models.empty(),"hard normal gating control must reject deliberately unreliable normals");
    cfg.surface_soft_normal_gate=true;models={plane};compete_surface_models(obs,cfg,models,labels,counts);
    ensure_v6(models.size()==1 && std::count(labels.begin(),labels.end(),0)==3,"final soft normals must retain exact legal geometry despite unreliable input normals");
    p.clear();n.clear();for(int z=0;z<30;++z)for(int a=0;a<100;++a){const double t=.8*(a/99.-.5);p.emplace_back(std::cos(t),std::sin(t),z*.03);n.emplace_back(std::cos(t),std::sin(t),0);}
    obs=obs_v6(p,n);PrimitiveModel seed;seed.type=PrimitiveType::Plane;seed.coefficients={1,0,0,-1};seed.fit_threshold=.1;seed.audit_id=70;seed.points.resize(p.size());std::iota(seed.points.begin(),seed.points.end(),0);
    cfg=Config{};cfg.curved_parameter_versions=true;cfg.compact_memory=true;cfg.min_points=24;PrimitiveModel chosen;std::vector<CandidateAuditEntry> audit;
    ensure_v6(v6_choose_parameters(obs,cfg,seed,.05,chosen,&audit) && chosen.type==PrimitiveType::Cylinder,"a reclassified curved type must remain one physical instance");
    ensure_v6(std::any_of(audit.begin(),audit.end(),[](const CandidateAuditEntry& e){return e.event=="c2_curved_lm_version";}),"a cylinder inferred from a plane must receive an independently validated geometric parameter version");
    auto offset=chosen;offset.fit_threshold=.01;offset.coefficients[6]=.995;obs.linear_energy=false;const double squared=v6_energy_cost(obs,offset,50,.01,.8);obs.linear_energy=true;const double absolute=v6_energy_cost(obs,offset,50,.01,.8);
    ensure_v6(std::abs(absolute-.5)<1e-8 && std::abs(squared-.25)<1e-8,"L1 ablation must change only the geometric loss shape at a fixed physical residual");
}

