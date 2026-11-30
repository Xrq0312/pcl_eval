#include "pcl_eval/cloud_io.hpp"
void frontend_evidence_v6(const std::string& sample,int seed,const std::string& prefix){
    const auto loaded=pcl_eval::io::load_cloud(std::filesystem::path(sample)/"points.ply");const auto grid=pcl_eval::io::load_pixel_map(std::filesystem::path(sample)/"pixel_map.txt",loaded.points.size());
    Config cfg;enable_surface_experiment(cfg,"recommended");cfg.stage=PipelineStage::SurfaceRefine;cfg.repair_invalid_normals=true;cfg.threads=4;cfg.min_points=1000;cfg.seed=seed;
    auto obs=prepare_observations(loaded.points,cfg,loaded.has_normals?&loaded.normals:nullptr,&grid);const double spacing=estimate_spacing(obs,cfg.seed);const auto graph=surface_graph(obs,spacing,cfg);
    std::filesystem::create_directories(std::filesystem::path(prefix).parent_path());std::ofstream normals(prefix+".normals.bin",std::ios::binary);
    for(const auto& normal:obs.normals){const double values[3]={normal.x(),normal.y(),normal.z()};normals.write(reinterpret_cast<const char*>(values),sizeof(values));}
    std::ofstream validity(prefix+".normal_valid.bin",std::ios::binary);validity.write(reinterpret_cast<const char*>(obs.normal_valid.data()),obs.normal_valid.size());
    std::ofstream components(prefix+".components.bin",std::ios::binary);components.write(reinterpret_cast<const char*>(graph.component.data()),sizeof(int)*graph.component.size());
    std::ofstream metadata(prefix+".json");metadata<<nlohmann::json({{"points",obs.points.size()},{"seed",seed},{"spacing",spacing},{"components",graph.count},{"normal_k",cfg.normal_k},{"scope","Input-only frontend dump for offline attribution; no GT opened."}}).dump(2);
}
