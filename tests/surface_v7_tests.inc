void v7_test(){
    std::vector<Eigen::Vector3d> points,normals;
    for(int z=0;z<30;++z)for(int t=0;t<120;++t){double angle=2*kPi*t/120;points.emplace_back(std::cos(angle),std::sin(angle),z*.04);normals.emplace_back(std::cos(angle),std::sin(angle),0);}
    PrimitiveModel cylinder;cylinder.type=PrimitiveType::Cylinder;cylinder.coefficients={0,0,0,0,0,1,1};cylinder.fit_threshold=.01;cylinder.parent_model=1;cylinder.audit_id=12;
    cylinder.points.resize(points.size());std::iota(cylinder.points.begin(),cylinder.points.end(),0);
    points.emplace_back(1,0,1.18);normals.emplace_back(std::cos(.2),std::sin(.2),0);cylinder.points.push_back(static_cast<int>(points.size()-1));
    auto obs=obs_v6(points,normals);Config cfg;cfg.v7_full_normal=true;
    auto legacy=v6_cylinder_profile(obs,cylinder,.04),full=v6_cylinder_profile(obs,cylinder,.04,false,&cfg);
    const int pollution=static_cast<int>(points.size()-1);
    ensure_v6(v6_boundary_cost(obs,cylinder,pollution,legacy)==0,"axial-only control must miss tangential pollution");
    ensure_v6(v6_boundary_cost(obs,cylinder,pollution,full)>1,"full normal must detect tangent-only boundary pollution");
    ensure_v6(v6_boundary_cost(obs,cylinder,15*120,full)==0,"reliable seam interior must be protected");
    ensure_v6(v7_observable_curvature(obs,cylinder.points,.05,cylinder,cfg),"well observed cylinder curvature must survive");
    // Same support, different parents, compensating parameters inside the noise.
    auto second=cylinder;second.parent_model=2;second.coefficients[0]=1e-5;second.audit_id=23;
    cfg.min_points=24;cfg.v7_equivalence=1;cfg.compact_memory=true;cfg.surface_knn_union=true;
    const auto graph=surface_graph(obs,.06,cfg);std::map<std::string,std::uint64_t> counts;
    std::vector<PrimitiveModel> models{cylinder,second};v7_equivalent_models(obs,cfg,.05,graph,models,counts,nullptr);
    ensure_v6(models.size()==1,"equivalent cross-parent predictions must select one explanation");
    auto unknown=cylinder;unknown.parent_model=-1;auto other_unknown=second;other_unknown.parent_model=-1;models={unknown,other_unknown};v7_equivalent_models(obs,cfg,.05,graph,models,counts,nullptr);
    ensure_v6(models.size()==1,"missing parent metadata must fall back to distinct source audit identities");
    second.coefficients[6]=1.1;models={cylinder,second};v7_equivalent_models(obs,cfg,.05,graph,models,counts,nullptr);
    ensure_v6(models.size()==2,"coaxial distinguishable radii must remain independent");
    // A third equivalent model cannot join through a transitive relation.
    second=cylinder;second.parent_model=2;second.audit_id=23;auto third=cylinder;third.parent_model=3;third.audit_id=34;models={cylinder,second,third};
    v7_equivalent_models(obs,cfg,.05,graph,models,counts,nullptr);ensure_v6(models.size()==2,"equivalence must not chain through a union");
    points.clear();normals.clear();for(int y=0;y<45;++y)for(int x=0;x<45;++x){points.emplace_back(x*.01,y*.01,1e-5*std::sin(x*13+y*7));normals.emplace_back(0,0,1);}
    obs=obs_v6(points,normals);PrimitiveModel huge;huge.type=PrimitiveType::Cylinder;huge.coefficients={0,0,10000,0,1,0,10000};huge.fit_threshold=.01;huge.points.resize(points.size());std::iota(huge.points.begin(),huge.points.end(),0);
    ensure_v6(!v7_observable_curvature(obs,huge.points,.05,huge,cfg),"unobservable curvature must not upgrade a noisy plane");
}
void v7_dependency_test(){
    std::vector<Eigen::Vector3d> p,n;for(int k=0;k<2;++k)for(int y=0;y<10;++y)for(int x=0;x<10;++x){p.emplace_back(.01*x,.01*y,.05*k);n.emplace_back(0,0,1);}
    auto obs=obs_v6(p,n);SurfaceGraph graph;graph.component.assign(200,0);graph.offsets.push_back(0);
    // Deliberately include a spatial-neighbour edge across two model regions.
    for(int i=0;i<200;++i){if(i>0)graph.neighbors.push_back(i-1);if(i<199)graph.neighbors.push_back(i+1);graph.offsets.push_back(static_cast<int>(graph.neighbors.size()));}
    for(int mode:{0,1,2}){Config cfg;cfg.min_points=24;cfg.v7_transaction_dependency=mode;std::vector<PrimitiveModel> before{plane_v6(.002),plane_v6(.05)},after{plane_v6(0),plane_v6(.07)};
        for(auto& m:before)m.fit_threshold=.01;for(auto& m:after)m.fit_threshold=.01;after[0].audit_id=101;after[1].audit_id=102;
        std::vector<int> labels(200);for(int i=0;i<200;++i)labels[i]=i/100;const auto proposed=labels;v6_sync(obs,before,labels);v6_sync(obs,after,proposed);
        std::map<std::string,std::uint64_t> counts;v6_commit_surface_transaction(obs,cfg,.01,graph,before,labels,after,proposed,counts,nullptr);
        ensure_v6(before.size()==2,"local transaction must preserve independent instances");
        const bool retained=std::any_of(before.begin(),before.end(),[](const PrimitiveModel& m){return m.audit_id==101;});
        ensure_v6(retained==(mode!=0),"adjacency rollback must be isolated by transfer or legal-overlap dependencies");
    }
}
