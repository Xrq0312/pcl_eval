#define PCL_EVAL_V8_LAB
#include "../src/primitive_pipeline.cpp"
#include "pcl_eval/cloud_io.hpp"
#include <iostream>
using namespace pcl_eval;
using json=nlohmann::json;
#include "lab_surface_faithful_v8.inc"
#include "lab_surface_joint_v8.inc"
#include "lab_surface_selection_v8.inc"
json fit_jobs(Observations& obs,const std::vector<int>& ids,PrimitiveType type,double noise,const json& initial=json()){
    json rows=json::array();
    for(int mode=0;mode<=3;++mode){if(type==PrimitiveType::Plane && mode)continue;if(type==PrimitiveType::Sphere && mode>1)continue;
        obs.v8_fit_mode=mode;PrimitiveModel m;m.type=type;
        bool ok=refit_model(obs,ids,m);if(!ok){rows.push_back({{"mode",mode},{"fit",false}});continue;}
        const auto before=m.coefficients;const double before_loss=v8_squared_loss(obs,ids,m);GeometricFitInfo info;
        const bool optimized=type==PrimitiveType::Plane || geometric_lm(obs,ids,nullptr,noise,false,m,info);
        json row={{"mode",mode},{"fit",true},{"lm",optimized},{"initial",before},{"coefficients",m.coefficients},{"initial_rmse",std::sqrt(before_loss)},{"rmse",std::sqrt(v8_squared_loss(obs,ids,m))},{"condition",info.condition},{"rank",info.observable_rank},{"steps",info.steps}};
        const auto uncertainty=type==PrimitiveType::Plane?V6Uncertainty{}:v6_uncertainty(obs,ids,m,noise);row["radius_sigma"]=uncertainty.radius;row["legacy_observable"]=geometry_is_observable(m,obs,ids,noise);
        if(type==PrimitiveType::Cylinder){auto e=v6_fit_evidence(obs,ids,m,noise);row["arc"]=e.arc;row["span"]=e.span;row["sagitta_over_noise"]=m.coefficients[6]*(1-std::cos(.5*std::min(e.arc,kPi)))/noise;}
        rows.push_back(row);
    }
    if(type!=PrimitiveType::Plane){obs.v8_fit_mode=type==PrimitiveType::Sphere?1:2;PrimitiveModel m;m.type=type;if(refit_model(obs,ids,m)){const double before=std::sqrt(v8_squared_loss(obs,ids,m));const bool ok=v8_local_curve_lm(obs,ids,m);rows.push_back({{"mode",5},{"fit",true},{"lm",ok},{"initial_rmse",before},{"rmse",std::sqrt(v8_squared_loss(obs,ids,m))},{"coefficients",m.coefficients}});}}
    if(initial.is_array()){
        obs.v8_fit_mode=0;PrimitiveModel m;m.type=type;m.coefficients=initial.get<std::vector<double>>();GeometricFitInfo info;
        const double before=std::sqrt(v8_squared_loss(obs,ids,m));const bool ok=geometric_lm(obs,ids,nullptr,noise,false,m,info);
        rows.push_back({{"mode",4},{"fit",true},{"lm",ok},{"initial_rmse",before},{"rmse",std::sqrt(v8_squared_loss(obs,ids,m))},{"coefficients",m.coefficients}});
    }return rows;
}
#include "surface_v8_unit.inc"
#include "surface_v8_memory.inc"
int main(int argc,char** argv){try{
    if(argc==3 && std::string(argv[1])=="--memory"){v8_memory(argv[2]);return 0;}
    if(argc==1){v8_unit_tests();std::cout<<"v8 fitting invariance, local curvature, joint order and zero-core tests passed\n";return 0;}
    if(argc!=4)throw std::runtime_error("surface_v8_tests batch|diagnose input.json output.json");
    json jobs;{std::ifstream in(argv[2]);in>>jobs;}json result=json::array();
    if(std::string(argv[1])=="batch")for(const auto& job:jobs){Observations obs;for(const auto& p:job["points"])obs.points.emplace_back(p[0],p[1],p[2]);
        if(job.contains("normals")){for(const auto& n:job["normals"])obs.normals.emplace_back(n[0],n[1],n[2]);obs.normal_valid.assign(obs.points.size(),1);}
        else {Config cfg;obs=prepare_observations(obs.points,cfg,nullptr,nullptr);}
        std::vector<int> ids(obs.points.size());std::iota(ids.begin(),ids.end(),0);const auto type=job["type"]=="sphere"?PrimitiveType::Sphere:job["type"]=="plane"?PrimitiveType::Plane:PrimitiveType::Cylinder;
        result.push_back({{"id",job["id"]},{"fits",fit_jobs(obs,ids,type,job["noise"],job.value("initial",json()))}});
    }
    else for(const auto& job:jobs){const std::string sample=job["sample"];auto loaded=io::load_cloud(std::filesystem::path(sample)/"points.ply");auto grid=io::load_pixel_map(std::filesystem::path(sample)/"pixel_map.txt",loaded.points.size());Config cfg;enable_surface_experiment(cfg,"recommended");cfg.seed=job["seed"];cfg.threads=4;cfg.repair_invalid_normals=true;
        auto obs=prepare_observations(loaded.points,cfg,loaded.has_normals?&loaded.normals:nullptr,&grid);json candidates;{std::ifstream in(job["candidate_file"].get<std::string>());in>>candidates;}
        std::vector<int> all(obs.points.size());std::iota(all.begin(),all.end(),0);
        for(const auto& face:job["faces"]){const auto type=face["type"]=="sphere"?PrimitiveType::Sphere:face["type"]=="plane"?PrimitiveType::Plane:PrimitiveType::Cylinder;
            auto truth=face["gt_indices"].get<std::vector<int>>();std::vector<unsigned char> mask(obs.points.size(),0);for(int i:truth)mask[i]=1;
            std::vector<int> candidate;double best=-1;std::int64_t audit=-1;json init;
            for(const auto& c:candidates["diagnostics"]["proposals"]){if(c["type"]!=face["type"])continue;PrimitiveModel m;m.type=type;m.coefficients=c["coefficients"].get<std::vector<double>>();
                if(c.contains("local_scope_center")){auto p=c["local_scope_center"];m.local_scope=true;m.scope_center=Eigen::Vector3d(p[0].get<double>(),p[1].get<double>(),p[2].get<double>());m.scope_radius=c["local_scope_radius"];}
                evaluate_model(m,obs,all,c["fit_threshold"],std::cos(25*kPi/180));std::size_t intersection=0;for(int i:m.points)intersection+=mask[i];const double iou=intersection/static_cast<double>(truth.size()+m.points.size()-intersection);
                if(iou>best){best=iou;candidate=std::move(m.points);audit=c["audit_id"];init=c["coefficients"];}}
            auto final=face["final_indices"].get<std::vector<int>>();json populations=json::array();
            for(const auto& item:std::vector<std::pair<std::string,std::vector<int>>>{{"gt_support",truth},{"candidate_support",candidate},{"final_support",final}}){
                auto ids=geometric_sample(item.second);std::size_t intersection=0;for(int i:item.second)intersection+=mask[i];
                populations.push_back({{"support",item.first},{"count",item.second.size()},{"coverage",intersection/static_cast<double>(truth.size())},{"purity",intersection/static_cast<double>(std::max<std::size_t>(1,item.second.size()))},{"fits",ids.size()>=12?fit_jobs(obs,ids,type,job["noise"],item.first=="candidate_support"?init:face.value("final_coefficients",json())):json::array()}});
            }result.push_back({{"sample",sample},{"seed",job["seed"]},{"gt",face["gt"]},{"type",face["type"]},{"truth",face["truth"]},{"candidate_iou",best},{"candidate_audit_id",audit},{"populations",populations}});
        }std::cout<<sample<<" diagnosed\n";
    }
    std::ofstream out(argv[3]);out<<result.dump(2);return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
