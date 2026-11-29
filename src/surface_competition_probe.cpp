#include "pcl_eval/cloud_io.hpp"

int main(int argc,char** argv){try{
    using namespace pcl_eval;
    Config config;config.stage=PipelineStage::SurfaceRefine;
    std::filesystem::path input,output,pixels;
    for(int i=1;i<argc;++i){
        const std::string key=argv[i];
        auto value=[&](){if(++i>=argc)throw std::runtime_error("missing value");return std::string(argv[i]);};
        if(key=="--input")input=value();else if(key=="--output-prefix")output=value();
        else if(key=="--pixel-map")pixels=value();else if(key=="--distance")config.distance_threshold=std::stod(value());
        else if(key=="--min-points")config.min_points=std::stoi(value());
        else if(key=="--seed")config.seed=std::stoull(value());else if(key=="--threads")config.threads=std::stoi(value());
        else if(key=="--repair-invalid-normals")config.repair_invalid_normals=true;
        else if(key=="--surface-experiment")enable_surface_experiment(config,value());
        else if(key=="--joint-support-prior")config.joint_support_prior=std::stod(value());
        else throw std::runtime_error("unknown option: "+key);
    }
    if(input.empty() || output.empty() || !std::isfinite(config.joint_support_prior) || config.joint_support_prior<0)
        throw std::runtime_error("invalid prior probe arguments");
    const auto cloud=io::load_cloud(input);OrganizedGrid grid;
    if(!pixels.empty())grid=io::load_pixel_map(pixels,cloud.points.size());
    const auto result=fit_primitives(cloud.points,config,cloud.has_normals?&cloud.normals:nullptr,pixels.empty()?nullptr:&grid);
    io::write_outputs(output,cloud.points,config,result,"surface_refine-prior-ablation",{{"joint_support_prior",config.joint_support_prior}});
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
