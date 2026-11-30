void r2_test_v6(){
    Config cfg;enable_surface_experiment(cfg,"c3_final");ensure_v6(cfg.final_scale && !cfg.unified_scale,"final-only objective must leave initial competition unchanged");
    std::vector<Eigen::Vector3d> p,n;for(int z=0;z<12;++z)for(int a=0;a<80;++a){double t=2*kPi*a/80.;p.emplace_back(std::cos(t),std::sin(t),.1*z);n.emplace_back(std::cos(t),std::sin(t),0);}
    auto obs=obs_v6(p,n);PrimitiveModel m;m.type=PrimitiveType::Cylinder;m.coefficients={0,0,0,0,0,1,1};m.fit_threshold=.01;m.audit_id=50;m.points.resize(p.size());std::iota(m.points.begin(),m.points.end(),0);
    const auto good=v6_uncertainty(obs,m.points,m,.002);ensure_v6(std::isfinite(good.radius) && good.radius<.001,"full cylinder radius uncertainty must be small");
    auto short_points=p;for(std::size_t i=0;i<short_points.size();++i){const double t=.05*(i%80)/79.;short_points[i].x()=std::cos(t);short_points[i].y()=std::sin(t);}auto short_obs=obs_v6(short_points,n);
    const auto bad=v6_uncertainty(short_obs,m.points,m,.002);ensure_v6(bad.radius>10*good.radius,"short arcs must expose radius uncertainty instead of a misleading finite pseudo-inverse");
    p.emplace_back(1,0,1.05);n.emplace_back(std::sqrt(.99),0,.1);obs=obs_v6(p,n);m.points.push_back(static_cast<int>(p.size()-1));auto profile=v6_cylinder_profile(obs,m,.05,true);
    ensure_v6(v6_boundary_cost(obs,m,static_cast<int>(p.size()-1),profile)==0,"boundary-normal error without radial evidence must not remove exact cylinder points");
    p.back().x()=1.005;obs=obs_v6(p,n);profile=v6_cylinder_profile(obs,m,.05,true);ensure_v6(v6_boundary_cost(obs,m,static_cast<int>(p.size()-1),profile)>1,"observed radial and normal boundary evidence must penalize pollution");
    cfg.observed_domains=true;m.local_scope=true;m.scope_radius=.1;std::vector<PrimitiveModel> models{m};std::vector<int> labels(p.size(),0);synchronize_surface_models(obs,cfg,models,labels);
    for(int i:models[0].points)ensure_v6((p[i]-models[0].scope_center).norm()<=models[0].scope_radius,"final finite domain must contain every actual labeled support point");
}
