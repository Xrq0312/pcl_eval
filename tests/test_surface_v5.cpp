#include "../src/primitive_pipeline.cpp"
#include <iostream>
#include <fstream>
using namespace pcl_eval;
void require_v5(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
PrimitiveModel cylinder_v5(double radius){PrimitiveModel m;m.type=PrimitiveType::Cylinder;m.coefficients={0,0,0,0,0,1,radius};m.fit_threshold=.08;return m;}

void quality_replacement_test(){
    std::vector<Eigen::Vector3d> p,n;
    for(int z=0;z<20;++z)for(int a=0;a<60;++a){double t=2*kPi*a/60.;p.emplace_back(std::cos(t),std::sin(t),z*.05);n.emplace_back(std::cos(t),std::sin(t),0);}
    Config cfg;cfg.compact_memory=true;cfg.min_points=30;cfg.max_models=1;cfg.normal_angle_deg=30;
    auto obs=prepare_observations(p,cfg,&n,nullptr);std::vector<int> all(p.size());std::iota(all.begin(),all.end(),0);
    auto bad=cylinder_v5(1.04);bad.audit_id=10;evaluate_model(bad,obs,all,.08,.8);bad.rmse=.04;bad.score=1e5;
    auto good=cylinder_v5(1);good.audit_id=11;evaluate_model(good,obs,all,.08,.8);good.rmse=.08;
    auto selected=select_quality_models({{diagnostic_model(bad,true)},{diagnostic_model(good,true)}},obs,cfg,.08,nullptr);
    require_v5(selected.size()==1 && selected[0].audit_id==11,"B1 must prefer accurate explanations even with fully overlapping supports and a large bad score");
    auto tilted=cylinder_v5(.9);auto direction=Eigen::Vector3d(.06,-.04,1).normalized().eval();
    tilted.coefficients={.05,-.03,0,direction.x(),direction.y(),direction.z(),.9};GeometricFitInfo convergence;
    require_v5(geometric_lm(obs,all,nullptr,.001,false,tilted,convergence),"five-DOF geometric fitting must converge from an offset and tilted axis");
    require_v5(std::abs(tilted.coefficients[6]-1.)<1e-7 && std::abs(tilted.coefficients[5])>1-1e-7 &&
        vec3(tilted.coefficients,0).norm()<1e-7 && convergence.final_loss<convergence.initial_loss,
        "geometric cylinder fitting must jointly correct direction, center and radius");
    auto labels=common_assign(obs,selected,cfg,.08);require_v5(std::count(labels.begin(),labels.end(),0)==static_cast<int>(p.size()),"common assignment must preserve exact legal support");
    p.emplace_back(8,8,8);n.emplace_back(0,0,1);obs=prepare_observations(p,cfg,&n,nullptr);
    require_v5(common_assign(obs,selected,cfg,.08).back()==-1,"unassigned label must remain available");
}

void coaxial_and_neighbour_tests(){
    Config cfg;cfg.compact_memory=true;cfg.min_points=30;
    std::vector<Eigen::Vector3d> p,n;std::vector<PrimitiveModel> models;
    for(int k=0;k<2;++k){auto m=cylinder_v5(1+.3*k);m.audit_id=k;
        for(int z=0;z<10;++z)for(int a=0;a<60;++a){const double t=2*kPi*a/60.;m.points.push_back(static_cast<int>(p.size()));p.emplace_back((1+.3*k)*std::cos(t),(1+.3*k)*std::sin(t),.1*z+2*k);n.emplace_back(std::cos(t),std::sin(t),0);}
        models.push_back(m);
    }
    auto obs=prepare_observations(p,cfg,&n,nullptr);refine_coaxial_models(obs,cfg,.08,models,nullptr);
    require_v5(models.size()==2 && std::abs(models[0].coefficients[6]-models[1].coefficients[6])>.25,"coaxial distinct radii must retain distinct models");
    for(int i:models[1].points)p[i].x()+=.5;
    obs=prepare_observations(p,cfg,&n,nullptr);models[1].coefficients[0]=.5;refine_coaxial_models(obs,cfg,.08,models,nullptr);
    require_v5(models[1].coefficients[0]==.5,"neighbouring noncoaxial cylinders must not be forced to share an axis");
    auto before=models[0].coefficients;std::vector<int> degenerate(30,0);GeometricFitInfo info;
    require_v5(!geometric_lm(obs,degenerate,nullptr,.001,true,models[0],info),"singular supports must fail observability");
    require_v5(models[0].coefficients==before,"failed optimization must preserve the caller model");
}

nlohmann::json fitting_counterexamples(){
    nlohmann::json rows=nlohmann::json::array();
    for(int seed:{1337,2027,7331})for(double arc:{.15,.5,1.5,6.28})for(double contamination:{0.,.1,.25}) {
        std::mt19937_64 rng(seed);std::normal_distribution<double> noise(0,.002);
        std::vector<Eigen::Vector3d> p,n;
        for(int i=0;i<1200;++i){const double t=arc*(i%60)/59.;const double r=i<static_cast<int>(1200*contamination)?1.08:1.;
            p.emplace_back(r*std::cos(t)+noise(rng),r*std::sin(t)+noise(rng),.05*(i/60)+noise(rng));n.emplace_back(std::cos(t),std::sin(t),0);}
        Config cfg;auto obs=prepare_observations(p,cfg,&n,nullptr);std::vector<int> support(p.size());std::iota(support.begin(),support.end(),0);
        auto algebraic=cylinder_v5(1);require_v5(refit_cylinder(obs,support,algebraic),"algebraic fixture must initialize");
        for(const std::string policy:{"algebraic","lm","huber","confidence"}) {
            auto fitted=algebraic;std::vector<double> confidence(support.size());
            for(std::size_t i=0;i<support.size();++i)confidence[i]=std::exp(-std::pow(residual(algebraic,p[i])/.01,2));
            const bool accepted=policy=="algebraic" || geometric_refit_validated(obs,support,.02,policy,algebraic,fitted,policy=="confidence"?&confidence:nullptr);
            GeometricFitInfo condition;auto probe=algebraic;geometric_lm(obs,geometric_sample(support),nullptr,.002,true,probe,condition);
            require_v5(finite_coefficients(fitted),"validated cylinder must be finite after rollback");
            rows.push_back({{"type","cylinder"},{"seed",seed},{"arc_radians",arc},{"contamination",contamination},{"policy",policy},{"accepted",accepted},
                {"radius_error",std::abs(fitted.coefficients[6]-1.)},{"axis_angle",std::acos(std::min(1.,std::abs(fitted.coefficients[5])))},
                {"condition",condition.condition},{"observable",condition.observable}});
        }
    }
    for(int seed:{1337,2027,7331})for(double span:{.4,kPi})for(double contamination:{0.,.1,.25}) {
        std::mt19937_64 rng(seed);std::normal_distribution<double> noise(0,.002);std::vector<Eigen::Vector3d> points,normals;
        for(int lat=1;lat<=20;++lat)for(int a=0;a<60;++a) {
            const double theta=2*kPi*a/60.,phi=span*lat/21.;Eigen::Vector3d normal(std::sin(phi)*std::cos(theta),std::sin(phi)*std::sin(theta),std::cos(phi));
            const double radius=points.size()<1200*contamination?1.08:1.;points.push_back(radius*normal+Eigen::Vector3d(noise(rng),noise(rng),noise(rng)));normals.push_back(normal);
        }
        Config config;auto observed=prepare_observations(points,config,&normals,nullptr);std::vector<int> all(points.size());std::iota(all.begin(),all.end(),0);
        PrimitiveModel algebraic;algebraic.type=PrimitiveType::Sphere;require_v5(refit_sphere(observed,all,algebraic),"sphere cap must have an algebraic initialization");
        for(const std::string policy:{"algebraic","lm","huber","confidence"}) {
            auto fitted=algebraic;std::vector<double> confidence(points.size());for(std::size_t j=0;j<points.size();++j)confidence[j]=std::exp(-std::pow(residual(algebraic,points[j])/.01,2));
            const bool accepted=policy=="algebraic" || geometric_refit_validated(observed,all,.02,policy,algebraic,fitted,policy=="confidence"?&confidence:nullptr);
            require_v5(finite_coefficients(fitted),"sphere cap must remain finite after validation/rollback");
            rows.push_back({{"type","sphere"},{"seed",seed},{"arc_radians",span},{"contamination",contamination},{"policy",policy},{"accepted",accepted},
                {"radius_error",std::abs(fitted.coefficients[3]-1.)},{"center_error",vec3(fitted.coefficients,0).norm()}});
        }
    }
    // Sphere/cylinder ambiguity and a tangent plane are explicit competitors.
    std::vector<Eigen::Vector3d> p,n;
    for(int lat=1;lat<20;++lat)for(int a=0;a<60;++a){const double t=2*kPi*a/60.,u=kPi*lat/20.;Eigen::Vector3d normal(std::sin(u)*std::cos(t),std::sin(u)*std::sin(t),std::cos(u));p.push_back(normal);n.push_back(normal);}
    Config cfg;cfg.compact_memory=true;cfg.min_points=30;auto obs=prepare_observations(p,cfg,&n,nullptr);
    PrimitiveModel sphere;sphere.type=PrimitiveType::Sphere;sphere.coefficients={.03,0,0,1.02};sphere.fit_threshold=.08;sphere.audit_id=50;
    std::vector<int> support(p.size());std::iota(support.begin(),support.end(),0);auto algebraic=sphere;refit_sphere(obs,support,algebraic);
    auto optimized=algebraic;require_v5(geometric_refit_validated(obs,support,.08,"lm",algebraic,optimized),"sphere geometric fit must converge on a complete noiseless sphere");
    require_v5(std::abs(optimized.coefficients[3]-1.)<1e-6,"geometric sphere must recover its radius");
    PrimitiveModel tangent;tangent.type=PrimitiveType::Plane;tangent.coefficients={1,0,0,-1};tangent.fit_threshold=.08;tangent.audit_id=51;
    auto cylinder=cylinder_v5(1);cylinder.audit_id=52;
    auto selected=select_quality_models({{algebraic},{tangent},{cylinder}},obs,cfg,.08,nullptr);
    require_v5(std::any_of(selected.begin(),selected.end(),[](const PrimitiveModel& m){return m.type==PrimitiveType::Sphere;}),"sphere explanation must survive tangent plane and cylinder competitors");
    return rows;
}
void tangent_and_protection_test(){
    Config cfg;enable_surface_experiment(cfg,"recommended");cfg.min_points=20;cfg.stage=PipelineStage::SurfaceRefine;cfg.protect_surface_models=true;
    std::vector<Eigen::Vector3d> p,n;
    for(int z=0;z<12;++z)for(int a=0;a<80;++a){double t=2*kPi*a/80.;p.emplace_back(std::cos(t),std::sin(t),.08*z);n.emplace_back(std::cos(t),std::sin(t),0);}
    const auto cylinder_points=p.size();
    for(int z=0;z<12;++z)for(int y=-20;y<=20;++y){p.emplace_back(1,.04*y,.08*z);n.emplace_back(1,0,0);}
    auto obs=prepare_observations(p,cfg,&n,nullptr);auto cylinder=cylinder_v5(1);cylinder.fit_threshold=.005;cylinder.audit_id=60;
    PrimitiveModel plane;plane.type=PrimitiveType::Plane;plane.coefficients={1,0,0,-1};plane.fit_threshold=.005;plane.audit_id=61;
    auto labels=common_assign(obs,{cylinder,plane},cfg,.02);
    const int cylinder_correct=static_cast<int>(std::count(labels.begin(),labels.begin()+cylinder_points,0));
    const int plane_correct=static_cast<int>(std::count(labels.begin()+cylinder_points,labels.end(),1));
    require_v5(cylinder_correct>.95*cylinder_points && plane_correct>.95*(p.size()-cylinder_points),"tangent surfaces must preserve both correct explanations");
    // No reliable normal information: robust patch fitting is made unobservable,
    // while the old exact cylinder remains a legitimate geometric explanation.
    obs.normal_valid.assign(p.size(),0);std::vector<int> all(cylinder_points);std::iota(all.begin(),all.end(),0);
    cylinder.points=all;cylinder.local_scope=true;cylinder.scope_center=Eigen::Vector3d(0,0,.4);cylinder.scope_radius=1.1;
    std::vector<PrimitiveModel> models{cylinder};labels.assign(p.size(),-1);std::fill(labels.begin(),labels.begin()+cylinder_points,0);
    std::map<std::string,std::uint64_t> counts;std::vector<CandidateAuditEntry> audit;
    refine_surface_instances(obs,cfg,.02,.08,models,labels,counts,&audit);
    require_v5(std::any_of(audit.begin(),audit.end(),[](const CandidateAuditEntry& e){return e.event=="b5_refit_rollback";}),"unobservable patch update must use protection rollback");
    require_v5(!models.empty(),"a failed reclassification must not delete the reliable original cylinder");
    for(std::size_t m=0;m<models.size();++m){require_v5(models[m].points.size()==static_cast<std::size_t>(std::count(labels.begin(),labels.end(),static_cast<int>(m))),"protected model support and labels must agree");
        for(int i:models[m].points){require_v5(residual(models[m],p[i])<=models[m].fit_threshold,"protected final support must remain legal");
            if(models[m].local_scope)require_v5((p[i]-models[m].scope_center).norm()<=models[m].scope_radius,"protected finite support domain must remain legal");}}
}
int main(int argc,char** argv){try{
    quality_replacement_test();coaxial_and_neighbour_tests();tangent_and_protection_test();auto report=fitting_counterexamples();
    if(argc==2){std::ofstream stream(argv[1]);stream<<report.dump(2);}
    std::cout<<"V5 invariants passed; "<<report.size()<<" paired fitting counterexamples\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
