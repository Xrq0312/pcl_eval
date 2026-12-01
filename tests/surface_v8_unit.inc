void v8_require(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
void v8_unit_tests(){
    v8_require(v6_core_recipient({})==-1 && v6_core_recipient({0,0})==-1 && v6_core_recipient({0,4,2})==1,"zero votes must have no recipient without any experiment flag");
    {
        Observations data;for(int layer=0;layer<2;++layer)for(int j=0;j<100;++j){data.points.emplace_back(.01*(j%10),.01*(j/10),.05*layer);data.normals.push_back(Eigen::Vector3d::UnitZ());data.normal_valid.push_back(1);}
        auto plane=[](double z,int id){PrimitiveModel m;m.type=PrimitiveType::Plane;m.coefficients={0,0,1,-z};m.fit_threshold=.01;m.audit_id=id;return m;};
        SurfaceGraph g;g.component.resize(200);g.offsets.push_back(0);for(int i=0;i<200;++i){g.component[i]=i/100;if(i%100)g.neighbors.push_back(i-1);if(i%100!=99)g.neighbors.push_back(i+1);g.offsets.push_back(static_cast<int>(g.neighbors.size()));}
        std::vector<PrimitiveModel> before{plane(.002,1),plane(.05,2)},after{plane(0,101),plane(.07,102)};std::vector<int> labels(200);for(int i=0;i<200;++i)labels[i]=i/100;const auto proposed=labels;v6_sync(data,before,labels);v6_sync(data,after,proposed);
        Config config;config.min_points=24;std::map<std::string,std::uint64_t> counts;v6_commit_surface_transaction(data,config,.01,g,before,labels,after,proposed,counts,nullptr);
        v8_require(std::any_of(before.begin(),before.end(),[](const PrimitiveModel& m){return m.audit_id==101;}),"zero-core recipient fix must preserve independent valid update with all experiment flags disabled");
        v8_require(counts["c1_surface:rejected_merged_distinct_cores"]==0,"zero core votes must not manufacture a distinct-core merge relation");
    }
    Observations obs;std::vector<int> ids;const Eigen::Vector3d shift(1e8,-2e8,3e8);
    for(int z=0;z<25;++z)for(int t=0;t<80;++t){const double a=.6*(t/79.-.5);obs.points.emplace_back(shift+Eigen::Vector3d(std::cos(a),std::sin(a),.05*z));obs.normals.emplace_back(std::cos(a),std::sin(a),0);obs.normal_valid.push_back(1);ids.push_back(static_cast<int>(ids.size()));}
    PrimitiveModel cylinder;cylinder.type=PrimitiveType::Cylinder;
    v8_require(v8_projected_circle(obs,ids,Eigen::Vector3d::UnitZ(),cylinder),"Taubin fit must exist");v8_require(std::abs(cylinder.coefficients[6]-1)<1e-5,"Taubin translation invariance");
    v8_require(v8_local_curve_lm(obs,ids,cylinder) && std::sqrt(v8_squared_loss(obs,ids,cylinder))<1e-6,"anchored LM must preserve translated exact cylinder");
    {
        Observations flat;std::vector<int> support;const double R=1e6;
        for(int z=0;z<12;++z)for(int y=0;y<40;++y){const double t=2.*y/39.-1.;flat.points.emplace_back(-t*t/(R+std::sqrt(R*R-t*t)),t,.1*z);support.push_back(static_cast<int>(support.size()));}
        PrimitiveModel almost_plane;almost_plane.type=PrimitiveType::Cylinder;almost_plane.coefficients={-R,0,0,0,0,1,R};
        v8_require(v8_local_curve_lm(flat,support,almost_plane) && std::sqrt(v8_squared_loss(flat,support,almost_plane))<1e-8,"local curvature distance must remain finite near the planar limit without deleting support");
    }
    for(std::size_t j=0;j<obs.points.size();++j){const double z=.7*(j%25/24.-.5),t=.6*(j%80/79.-.5),r=std::sqrt(1-z*z);obs.points[j]=shift+Eigen::Vector3d(r*std::cos(t),r*std::sin(t),z);}
    PrimitiveModel sphere;sphere.type=PrimitiveType::Sphere;v8_require(v8_sphere(obs,ids,sphere) && std::abs(sphere.coefficients[3]-1)<1e-5,"normalized sphere QR must recover translated sphere");
    // Biased equivalent sphere versions share finite observations; original
    // prediction equivalence is deliberately not required by joint fitting.
    obs.points.clear();obs.normals.clear();obs.normal_valid.clear();for(int b=1;b<15;++b)for(int t=0;t<40;++t){const double theta=2*kPi*t/40.,phi=kPi*b/15.;Eigen::Vector3d n(std::sin(phi)*std::cos(theta),std::sin(phi)*std::sin(theta),std::cos(phi));obs.points.push_back(n);obs.normals.push_back(n);obs.normal_valid.push_back(1);}
    ids.resize(obs.points.size());std::iota(ids.begin(),ids.end(),0);sphere.coefficients={0,0,0,1};sphere.points=ids;sphere.fit_threshold=.01;sphere.audit_id=10;auto other=sphere;other.audit_id=20;other.coefficients={.003,0,0,1.002};
    SurfaceGraph graph;graph.component.assign(ids.size(),0);graph.offsets.push_back(0);for(std::size_t j=0;j<ids.size();++j){if(j)graph.neighbors.push_back(static_cast<int>(j-1));if(j+1<ids.size())graph.neighbors.push_back(static_cast<int>(j+1));graph.offsets.push_back(static_cast<int>(graph.neighbors.size()));}
    Config cfg;std::map<std::string,std::uint64_t> counts;std::vector<PrimitiveModel> a{sphere,other},b{other,sphere};v8_joint_models(obs,cfg,.1,graph,a,counts);v8_joint_models(obs,cfg,.1,graph,b,counts);
    v8_require(a.size()==1 && b.size()==1 && a[0].coefficients==b[0].coefficients && a[0].points==b[0].points,"joint fitting must be invariant to candidate order");
    other.coefficients={.8,0,0,1};const auto original_points=obs.points;for(const auto& p:original_points)obs.points.push_back(p+Eigen::Vector3d(.8,0,0));
    ids.resize(obs.points.size());std::iota(ids.begin(),ids.end(),0);sphere.points=ids;other.points=ids;graph.component.assign(ids.size(),0);graph.offsets.clear();graph.neighbors.clear();graph.offsets.push_back(0);for(std::size_t j=0;j<ids.size();++j){if(j)graph.neighbors.push_back(static_cast<int>(j-1));if(j+1<ids.size())graph.neighbors.push_back(static_cast<int>(j+1));graph.offsets.push_back(static_cast<int>(graph.neighbors.size()));}a={sphere,other};v8_joint_models(obs,cfg,.01,graph,a,counts);v8_require(a.size()==2,"distinguishable geometry must not merge on support IoU");
    obs.points=original_points;ids.resize(obs.points.size());std::iota(ids.begin(),ids.end(),0);sphere.points=ids;PrimitiveModel typed;v8_require(v8_select_type(obs,ids,.05,typed,cfg) && typed.type==PrimitiveType::Sphere,"common-scale selection must preserve clear sphere curvature");
}
