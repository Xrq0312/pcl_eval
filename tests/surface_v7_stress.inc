nlohmann::json stress_segments_v7(const std::string& folder){
    nlohmann::json rows=nlohmann::json::array();
    for(int seed:{1337,2027,7331})for(int scenario=0;scenario<9;++scenario){
        std::mt19937_64 rng(seed);std::normal_distribution<double> noise(0,.002);std::vector<Eigen::Vector3d> p,n;std::vector<int> truth;std::vector<std::string> types;
        auto cylinder=[&](double radius,double offset,double zoffset,int na){const int id=static_cast<int>(types.size());types.push_back("cylinder");for(int z=0;z<20;++z)for(int a=0;a<na;++a){double t=2*kPi*a/na;if(scenario==6)t=.15*a/(na-1.);if(scenario==7)t=2*kPi*std::pow(a/static_cast<double>(na),3.);if(scenario==5 && t>2 && t<2.4)continue;double cx=radius*std::cos(t),cy=radius*std::sin(t),nt=t;if(scenario==8){double step=kPi/12,lo=std::floor(t/step)*step,w=(t-lo)/step;cx=radius*((1-w)*std::cos(lo)+w*std::cos(lo+step));cy=radius*((1-w)*std::sin(lo)+w*std::sin(lo+step));nt=lo+.5*step;}p.emplace_back(offset+cx+noise(rng),cy+noise(rng),z*.08+zoffset+noise(rng));n.emplace_back(std::cos(nt),std::sin(nt),0);truth.push_back(id);}};
        cylinder(1,0,0,60);
        if(scenario==0 || scenario==5)cylinder(1.3,0,2,60);
        else if(scenario==1)cylinder(.7,1.9,0,60);
        else if(scenario==2){const int id=types.size();types.push_back("plane");for(int z=0;z<20;++z)for(int y=-30;y<=30;++y){p.emplace_back(1+noise(rng),.04*y+noise(rng),.08*z+noise(rng));n.emplace_back(1,0,0);truth.push_back(id);}}
        else if(scenario==3){const int id=types.size();types.push_back("sphere");for(int b=1;b<20;++b)for(int a=0;a<60;++a){double t=2*kPi*a/60.,v=kPi*b/20.;Eigen::Vector3d normal(std::sin(v)*std::cos(t),std::sin(v)*std::sin(t),std::cos(v));p.push_back(Eigen::Vector3d(2.5,0,.8)+normal+Eigen::Vector3d(noise(rng),noise(rng),noise(rng)));n.push_back(normal);truth.push_back(id);}}
        else{for(int j=0;j<120;++j){double t=2*kPi*j/120.;p.emplace_back(1.08*std::cos(t),1.08*std::sin(t),.8);n.emplace_back(std::cos(t),std::sin(t),0);truth.push_back(-1);}}
        Config base;enable_surface_experiment(base,"recommended");base.seed=seed;base.min_points=30;base.small_min_points=12;base.distance_threshold=.02;base.global_iterations=400;base.local_iterations=0;base.adaptive_local_anchors=8;base.proposal_pool_size=96;base.pilot_size=256;base.stage=PipelineStage::SurfaceRefine;
        auto observed=prepare_observations(p,base,&n,nullptr);std::map<std::string,std::uint64_t> counts;auto candidates=generate_proposals(observed,base,.02,estimate_spacing(observed,seed),nullptr,nullptr,nullptr,&counts,nullptr);
        nlohmann::json saved={{"num_points",p.size()},{"config",{{"seed",seed},{"distance",.02}}},{"diagnostics",{{"proposals",nlohmann::json::array()}}}};
        for(const auto& candidate:candidates){const auto& m=candidate.model;nlohmann::json item={{"type",to_string(m.type)},{"coefficients",m.coefficients},{"rmse",m.rmse},{"score",m.score},{"fit_threshold",m.fit_threshold},{"points",m.points.empty()?m.diagnostic_support_points:m.points.size()},{"audit_id",m.audit_id},{"proposal_source",m.proposal_source}};
            if(m.local_scope){item["local_scope_center"]={m.scope_center.x(),m.scope_center.y(),m.scope_center.z()};item["local_scope_radius"]=m.scope_radius;}saved["diagnostics"]["proposals"].push_back(item);}
        const auto file=folder+"/synthetic_candidates_"+std::to_string(seed)+"_"+std::to_string(scenario)+".json";{std::ofstream stream(file);stream<<saved;}
        const std::map<std::string,std::vector<std::string>> experiments={
            {"v4",{}},{"lm",{}},{"c5",{"c5_boundary"}},
            {"d1_normals",{"d1_normals"}},{"d1_sampling",{"d1_sampling"}},
            {"d1_reliability",{"d1_reliability"}},{"d1_fusion",{"d1_fusion"}},{"d1_local",{"d1_local"}},
            {"d2_exclusive",{"d2_exclusive"}},{"d2_joint",{"d2_joint"}},{"d3_types",{"d3_types"}},
            {"d3_c2",{"c2_exclusive","observed_domains","c2_curved_versions","d3_types"}}};
        for(const auto& experiment:experiments){
            const std::string& policy=experiment.first;auto cfg=base;cfg.accepted_candidates_file=file;if(policy!="v4")cfg.geometric_refit="lm";
            for(const auto& flag:experiment.second)enable_surface_experiment(cfg,flag);
            ensure_v6(policy!="geometry" || (cfg.cylinder_boundary && cfg.cylinder_geometric_boundary),"geometry benchmark flag must activate");
            ensure_v6(policy!="surface_transaction" || cfg.surface_transaction,"surface transaction benchmark flag must activate");
            ensure_v6(policy!="state_sweep" || (cfg.surface_transaction && cfg.surface_state_sweep),"state sweep benchmark flag must activate");
            ensure_v6(policy!="final_soft" || (cfg.final_scale && cfg.surface_soft_normal_gate),"final common/soft benchmark flags must activate");
            ensure_v6(policy!="final_l1_soft" || (cfg.final_scale && cfg.linear_energy && cfg.surface_soft_normal_gate),"final L1 benchmark flags must activate");
            const auto result=fit_primitives(p,cfg,&n,nullptr);if(policy=="v4" && scenario<6)ensure_v6(!result.models.empty(),"clean synthetic fixtures must preserve nonzero accepted support counts and a detectable baseline");nlohmann::json models=nlohmann::json::array();for(const auto& m:result.models)models.push_back({{"type",to_string(m.type)},{"coefficients",m.coefficients},{"points",m.points.size()},{"rmse",m.rmse},{"fit_threshold",m.fit_threshold}});
            rows.push_back({{"experiment_flags",experiment.second},{"seed",seed},{"scenario",scenario},{"policy",policy},{"accepted_candidates",candidates.size()},{"truth",truth},{"types",types},{"labels",result.labels},{"models",models}});
        }
    }return rows;
}


