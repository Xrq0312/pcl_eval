// Synthetic inputs are generated before any detection; truth is read only by the
// reporting section after the input-only fitting/segmentation calls complete.
nlohmann::json stress_fits_v6(){
    nlohmann::json rows=nlohmann::json::array();
    for(int seed:{1337,2027,7331})for(int resolution:{30,60,120})for(double arc:{.15,.6,2.5})for(double sigma:{.002,.01})for(int mode:{0,1,2,3}) {
        std::mt19937_64 rng(seed);std::normal_distribution<double> noise(0,sigma);std::vector<Eigen::Vector3d> points,normals;std::vector<bool> generated_contamination;
        for(int z=0;z<resolution/3;++z)for(int a=0;a<resolution;++a){
            double t=arc*a/(resolution-1.);if(mode==2)t=arc*std::pow(a/(resolution-1.),3.);
            if(mode==1 && t>.4*arc && t<.55*arc)continue;
            const bool polluted=mode==2 && (a+z*17)%10==0;generated_contamination.push_back(polluted);const double radius=polluted?1.08:1.;
            double x=radius*std::cos(t),y=radius*std::sin(t),normal_angle=t;if(mode==3){const double step=8*kPi/180.,lo=std::floor(t/step)*step,w=(t-lo)/step;x=(1-w)*std::cos(lo)+w*std::cos(lo+step);y=(1-w)*std::sin(lo)+w*std::sin(lo+step);normal_angle=lo+.5*step;}
            points.emplace_back(x+noise(rng),y+noise(rng),3.*z/(resolution/3.)+noise(rng));
            auto n=(Eigen::Vector3d(std::cos(normal_angle),std::sin(normal_angle),0)+Eigen::Vector3d(noise(rng),noise(rng),noise(rng))).eval();normals.push_back(n.normalized());
        }
        auto obs=obs_v6(points,normals);std::vector<int> support(points.size());std::iota(support.begin(),support.end(),0);
        PrimitiveModel initial;initial.type=PrimitiveType::Cylinder;initial.fit_threshold=.02;ensure_v6(refit_cylinder(obs,support,initial),"stress algebraic initialization must exist");
        const auto ev=v6_fit_evidence(obs,support,initial,.002);
        for(const std::string policy:{"algebraic","lm","huber","spatial","adaptive","trust","uniform","block","covariance"}){
            auto fitted=initial;bool accepted=true;Config cfg;cfg.spatial_validation=true;cfg.geometric_refit="lm";cfg.adaptive_fitter=policy=="adaptive" || policy=="covariance";cfg.trust_update=policy=="trust";cfg.covariance_guard=policy=="covariance";cfg.controlled_sampling=policy=="uniform" || policy=="block";cfg.blocked_validation=policy=="block";
            if(policy=="lm" || policy=="huber")accepted=geometric_refit_validated(obs,support,.02,policy,initial,fitted);
            else if(cfg.controlled_sampling)accepted=v6_controlled_spatial_fit(obs,support,.02,cfg,initial,fitted);else if(policy!="algebraic")accepted=v6_fit_validated(obs,support,.02,cfg,initial,fitted);
            ensure_v6(finite_coefficients(fitted),"stress fitting/rollback must remain finite");
            double clean_loss=0,all_loss=0;int clean=0,polluted=0,clean_kept=0,polluted_kept=0;
            for(std::size_t i=0;i<points.size();++i){const double truth_radius=std::hypot(points[i].x(),points[i].y());const double error=residual(fitted,points[i]);all_loss+=error*error;
                // Reporting only: identify deterministic generated contamination.
                const bool contamination=generated_contamination[i];if(contamination){++polluted;polluted_kept+=error<=.02;}else{++clean;clean_kept+=error<=.02;clean_loss+=error*error;}}
            double fresh_loss=0;int fresh_count=0;std::mt19937_64 fresh_rng(seed+901117);std::normal_distribution<double> fresh_noise(0,sigma);for(int z=0;z<20;++z)for(int a=0;a<60;++a){const double t=arc*a/59.;if(mode==1 && t>.4*arc && t<.55*arc)continue;const Eigen::Vector3d q(std::cos(t)+fresh_noise(fresh_rng),std::sin(t)+fresh_noise(fresh_rng),3.*z/20.+fresh_noise(fresh_rng));const double r=residual(fitted,q);fresh_loss+=r*r;++fresh_count;}const auto uncertainty=v6_uncertainty(obs,geometric_sample(support),fitted,.002);rows.push_back({{"fresh_ideal_validation_rmse",std::sqrt(fresh_loss/std::max(1,fresh_count))},{"shape","cylinder"},{"assumed_noise",.002},{"coefficients",fitted.coefficients},{"radius_sigma",uncertainty.radius},{"axis_sigma",uncertainty.axis},{"condition",uncertainty.condition},{"seed",seed},{"resolution",resolution},{"points",points.size()},{"arc",arc},{"sigma",sigma},{"mode",mode},{"policy",policy},{"accepted",accepted},
                {"radius_error",std::abs(fitted.coefficients[6]-1.)},{"axis_angle",std::acos(std::clamp(std::abs(fitted.coefficients[5]),0.,1.))},{"axis_offset",std::hypot(fitted.coefficients[0],fitted.coefficients[1])},
                {"clean_rmse",std::sqrt(clean_loss/std::max(1,clean))},{"support_rmse",std::sqrt(all_loss/points.size())},{"coverage",clean_kept/static_cast<double>(std::max(1,clean))},{"purity",clean_kept/static_cast<double>(std::max(1,clean_kept+polluted_kept))},
                {"input_arc",ev.arc},{"normal_reliability",ev.normal_reliability},{"contamination_evidence",ev.contamination}});
        }
    }return rows;
}
nlohmann::json stress_segments_v6(const std::string& folder){
    nlohmann::json rows=nlohmann::json::array();
    for(int seed:{1337,2027,7331})for(int scenario=0;scenario<6;++scenario){
        std::mt19937_64 rng(seed);std::normal_distribution<double> noise(0,.002);std::vector<Eigen::Vector3d> p,n;std::vector<int> truth;std::vector<std::string> types;
        auto cylinder=[&](double radius,double offset,double zoffset,int na){const int id=static_cast<int>(types.size());types.push_back("cylinder");for(int z=0;z<20;++z)for(int a=0;a<na;++a){double t=2*kPi*a/na;if(scenario==5 && t>2 && t<2.4)continue;p.emplace_back(offset+radius*std::cos(t)+noise(rng),radius*std::sin(t)+noise(rng),z*.08+zoffset+noise(rng));n.emplace_back(std::cos(t),std::sin(t),0);truth.push_back(id);}};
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
            {"v4",{}},{"lm",{}},{"c1",{"c1_transaction"}},{"c2",{"c2_exclusive"}},
            {"scale",{"c3_scale"}},{"outlier",{"c3_scale","c3_outlier"}},{"noise",{"c3_scale","c3_outlier","c3_noise"}},
            {"spatial",{"c4_spatial"}},{"adaptive",{"c4_adaptive"}},{"trust",{"c4_trust"}},{"boundary",{"c5_boundary"}},
            {"uniform",{"c4_uniform"}},{"block",{"c4_block"}},{"covariance",{"c4_adaptive","c4_covariance"}},
            {"geometry",{"c5_geometry"}},{"c1_support",{"c1_support"}},{"domain",{"c2_exclusive","observed_domains"}},
            {"curve",{"c2_exclusive","observed_domains","c2_curved_versions"}},
            {"final_soft",{"c3_final","c3_soft_normals"}},{"final_l1_soft",{"c3_final","c3_linear","c3_soft_normals"}},
            {"surface_transaction",{"c1_surface"}},{"state_sweep",{"c1_state_sweep"}}};
        for(const auto& experiment:experiments){
            const std::string& policy=experiment.first;auto cfg=base;cfg.accepted_candidates_file=file;if(policy!="v4")cfg.geometric_refit="lm";
            for(const auto& flag:experiment.second)enable_surface_experiment(cfg,flag);
            ensure_v6(policy!="geometry" || (cfg.cylinder_boundary && cfg.cylinder_geometric_boundary),"geometry benchmark flag must activate");
            ensure_v6(policy!="surface_transaction" || cfg.surface_transaction,"surface transaction benchmark flag must activate");
            ensure_v6(policy!="state_sweep" || (cfg.surface_transaction && cfg.surface_state_sweep),"state sweep benchmark flag must activate");
            ensure_v6(policy!="final_soft" || (cfg.final_scale && cfg.surface_soft_normal_gate),"final common/soft benchmark flags must activate");
            ensure_v6(policy!="final_l1_soft" || (cfg.final_scale && cfg.linear_energy && cfg.surface_soft_normal_gate),"final L1 benchmark flags must activate");
            const auto result=fit_primitives(p,cfg,&n,nullptr);if(policy=="v4")ensure_v6(!result.models.empty(),"clean synthetic fixtures must preserve nonzero accepted support counts and a detectable baseline");nlohmann::json models=nlohmann::json::array();for(const auto& m:result.models)models.push_back({{"type",to_string(m.type)},{"coefficients",m.coefficients},{"points",m.points.size()},{"rmse",m.rmse},{"fit_threshold",m.fit_threshold}});
            rows.push_back({{"experiment_flags",experiment.second},{"seed",seed},{"scenario",scenario},{"policy",policy},{"accepted_candidates",candidates.size()},{"truth",truth},{"types",types},{"labels",result.labels},{"models",models}});
        }
    }return rows;
}


