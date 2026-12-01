#include "../src/primitive_pipeline.cpp"
#include <iostream>
using namespace pcl_eval;
void ensure_v6(bool condition,const char* message){if(!condition)throw std::runtime_error(message);}
Observations obs_v6(const std::vector<Eigen::Vector3d>& p,const std::vector<Eigen::Vector3d>& n){Config cfg;return prepare_observations(p,cfg,&n,nullptr);}
PrimitiveModel plane_v6(double z){PrimitiveModel m;m.type=PrimitiveType::Plane;m.coefficients={0,0,1,-z};m.fit_threshold=.1;m.audit_id=7;return m;}
void transaction_test_v6(){
    std::vector<Eigen::Vector3d> p,n;
    for(int y=0;y<10;++y)for(int x=0;x<10;++x){p.emplace_back(x*.1,y*.1,0);n.emplace_back(0,0,1);}
    for(int i=0;i<8;++i){p.emplace_back(i*.1,.5,.05);n.emplace_back(0,0,1);}
    auto obs=obs_v6(p,n);Config cfg;cfg.stage=PipelineStage::SurfaceRefine;cfg.compact_memory=true;cfg.min_points=3;
    cfg.joint_transaction=true;cfg.joint_support_prior=0;cfg.surface_knn_union=true;
    auto model=plane_v6(0);model.local_scope=true;model.scope_center=Eigen::Vector3d(.5,.5,0);model.scope_radius=1.;
    std::vector<PrimitiveModel> models{model};std::vector<int> labels(p.size(),0);v6_sync(obs,models,labels);const auto before=models[0];const auto before_labels=labels;
    std::vector<CandidateAuditEntry> audit;compact_and_refit(obs,cfg,.01,0,models,labels,&audit);
    ensure_v6(models.size()==1 && models[0].coefficients==before.coefficients && labels==before_labels,"harmful joint updates must restore coefficients and all labels");
    ensure_v6(models[0].local_scope && models[0].scope_center==before.scope_center && models[0].scope_radius==before.scope_radius && models[0].points==before.points,
        "rollback must preserve the finite support domain and actual support indices");
    ensure_v6(std::abs(models[0].rmse-before.rmse)<1e-12,"rollback RMSE must agree with restored labels");
    ensure_v6(std::any_of(audit.begin(),audit.end(),[](const CandidateAuditEntry& e){return e.event.find("c1_rollback_")==0;}),"rejection reason must be recorded");
}
void fixed_export_test_v6(){std::vector<Eigen::Vector3d> p,n;for(int y=0;y<10;++y)for(int x=0;x<10;++x){p.emplace_back(x*.1,y*.1,0);n.emplace_back(0,0,1);}Config cfg;enable_surface_experiment(cfg,"recommended");cfg.fixed_parameters=true;cfg.min_points=10;cfg.global_iterations=24;cfg.local_iterations=0;cfg.adaptive_local_anchors=0;auto result=fit_primitives(p,cfg,&n,nullptr);ensure_v6(result.labels.size()==p.size() && result.premerge_labels.size()==p.size(),"fixed-parameter ablation must remain exportable");}
void energy_test_v6(){
    std::vector<Eigen::Vector3d> p{{0,0,.008},{0,0,.02}},n(2,Eigen::Vector3d::UnitZ());auto obs=obs_v6(p,n);Config cfg;
    cfg.unified_scale=true;cfg.unified_outlier=true;auto model=plane_v6(0);model.fit_threshold=.03;
    const double cost=v6_energy_cost(obs,model,0,.01,.8);ensure_v6(cost<1,"common scale must not truncate competition at 0.3 times the search tolerance");
    model.fit_threshold=.02;ensure_v6(std::abs(cost-v6_energy_cost(obs,model,0,.01,.8))<1e-12,"wider legal gates must not improve model preference");
    auto labels=assign_points(obs,{model},.01,.8,0,&cfg);ensure_v6(labels[0]==0 && labels[1]==-1,"outlier cost must be independent of per-model legal gate");
}
void exclusive_and_boundary_test_v6(){
    std::vector<Eigen::Vector3d> p,n;for(int z=0;z<20;++z)for(int a=0;a<80;++a){double t=2*kPi*a/80.;p.emplace_back(std::cos(t),std::sin(t),.05*z);n.emplace_back(std::cos(t),std::sin(t),0);}
    auto obs=obs_v6(p,n);PrimitiveModel cylinder;cylinder.type=PrimitiveType::Cylinder;cylinder.coefficients={0,0,0,0,0,1,1};cylinder.fit_threshold=.01;cylinder.audit_id=21;
    cylinder.points.resize(p.size());std::iota(cylinder.points.begin(),cylinder.points.end(),0);Config cfg;cfg.min_points=24;cfg.compact_memory=true;
    PrimitiveModel chosen;std::vector<CandidateAuditEntry> audit;
    ensure_v6(v6_choose_parameters(obs,cfg,cylinder,.05,chosen,&audit),"one reliable parameter interpretation must survive");
    ensure_v6(chosen.audit_id==cylinder.audit_id && chosen.fit_threshold<=.01 && std::count_if(audit.begin(),audit.end(),[](const CandidateAuditEntry& e){return e.event=="c2_one_parameter_version";})==1,
        "parameter alternatives must produce exactly one instance version with a recalibrated legal gate");
    auto profile=v6_cylinder_profile(obs,cylinder,.05);ensure_v6(profile.valid,"cylinder interior profile must be observable");
    ensure_v6(v6_boundary_cost(obs,cylinder,10*80,profile)==0 && v6_boundary_cost(obs,cylinder,10*80+79,profile)==0,"periodic angle seam must not become an artificial boundary");
    p.emplace_back(1,0,1.05);n.emplace_back(std::sqrt(.99),0,.1);obs=obs_v6(p,n);cylinder.points.push_back(static_cast<int>(p.size()-1));
    profile=v6_cylinder_profile(obs,cylinder,.05);ensure_v6(v6_boundary_cost(obs,cylinder,static_cast<int>(p.size()-1),profile)>1,"locally ambiguous axial-normal pollution must receive an outlier-competing penalty");
}
void spatial_test_v6(){
    std::vector<Eigen::Vector3d> p,n;for(int y=0;y<80;++y)for(int x=0;x<80;++x){p.emplace_back(x*.01+((x*37+y*13)%17)*1e-5,y*.01,0);n.emplace_back(0,0,1);}
    auto obs=obs_v6(p,n);std::vector<int> support(p.size());std::iota(support.begin(),support.end(),0);auto a=v6_spatial_sample(obs,support);
    std::reverse(support.begin(),support.end());auto b=v6_spatial_sample(obs,support);std::sort(a.begin(),a.end());std::sort(b.begin(),b.end());
    ensure_v6(a==b && a.size()<=4096,"spatial sampling must be bounded and invariant to support order");
}
#include "surface_v6_stress.inc"
#include "surface_v6_memory.inc"
#include "surface_v6_r2_tests.inc"
#include "surface_v6_r3_tests.inc"
#include "surface_v6_r4_tests.inc"
#include "surface_v6_frontend.inc"
#include "surface_v7_tests.inc"
#include "surface_v7_observability.inc"
#include "surface_v7_stress.inc"
int main(int argc,char** argv){try{if(argc==3 && std::string(argv[1])=="--v7-stress"){std::ofstream stream(argv[2]);stream<<stress_segments_v7(std::filesystem::path(argv[2]).parent_path().string());return 0;}if(argc==3 && std::string(argv[1])=="--v7-observability"){v7_observability(argv[2]);return 0;}if(argc==5 && std::string(argv[1])=="--frontend"){frontend_evidence_v6(argv[2],std::stoi(argv[3]),argv[4]);return 0;}if(argc==3 && std::string(argv[1])=="--stress-seg"){auto rows=stress_segments_v6(argv[2]);std::ofstream stream(std::string(argv[2])+"/synthetic_segments.json");stream<<rows;std::cout<<rows.size()<<" corrected segmentation results\n";return 0;}if(argc==3 && std::string(argv[1])=="--memory"){memory_probe_v6(argv[2]);return 0;}if(argc==2){const std::string folder=argv[1];auto fits=stress_fits_v6();{std::ofstream stream(folder+"/synthetic_fits.json");stream<<fits.dump(2);}auto segments=stress_segments_v6(folder);{std::ofstream stream(folder+"/synthetic_segments.json");stream<<segments;}std::cout<<fits.size()<<" fit results and "<<segments.size()<<" segmentation results\n";return 0;}v7_test();v7_dependency_test();surface_transaction_test_v6();r3_test_v6();r2_test_v6();transaction_test_v6();fixed_export_test_v6();energy_test_v6();exclusive_and_boundary_test_v6();spatial_test_v6();std::cout<<"V6 joint transaction, exclusive instance, common scale, periodic boundary and spatial validation tests passed\n";return 0;}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}








