#pragma once
#include "pcl_eval/primitive_pipeline.hpp"
#include <nlohmann/json.hpp>
#include <pcl/io/pcd_io.h>
#include <pcl/io/ply_io.h>
#include <pcl/point_types.h>

#include <Eigen/Core>

#include <algorithm>
#include <cctype>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace pcl_eval::io {
namespace fs = std::filesystem;
using json = nlohmann::json;
struct LoadedCloud {
    std::vector<Eigen::Vector3d> points;
    std::vector<Eigen::Vector3d> normals;
    bool has_normals = false;
};

inline pcl_eval::OrganizedGrid load_pixel_map(const fs::path& path, std::size_t point_count) {
    std::ifstream stream(path);
    if (!stream) throw std::runtime_error("cannot open pixel map: " + path.string());
    pcl_eval::OrganizedGrid grid;
    if (!(stream >> grid.width >> grid.height) || grid.width <= 0 || grid.height <= 0)
        throw std::runtime_error("invalid pixel map header: " + path.string());
    grid.pixel_to_point.resize(static_cast<std::size_t>(grid.width) * grid.height);
    std::vector<unsigned char> seen(point_count, 0);
    for (int& index : grid.pixel_to_point) {
        if (!(stream >> index)) throw std::runtime_error("truncated pixel map: " + path.string());
        if (index < -1 || index >= static_cast<int>(point_count))
            throw std::runtime_error("pixel map index out of range");
        if (index >= 0) {
            if (seen[index]) throw std::runtime_error("duplicate point in pixel map");
            seen[index] = 1;
        }
    }
    if (std::find(seen.begin(), seen.end(), 0) != seen.end())
        throw std::runtime_error("pixel map does not reference every input point");
    return grid;
}

inline LoadedCloud load_cloud(const fs::path& path) {
    std::string extension = path.extension().string();
    std::transform(extension.begin(), extension.end(), extension.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    LoadedCloud result;
    if (extension == ".ply") {
        pcl::PointCloud<pcl::PointNormal> cloud;
        if (pcl::io::loadPLYFile(path.string(), cloud) < 0) {
            throw std::runtime_error("cannot load PLY: " + path.string());
        }
        result.points.reserve(cloud.size());
        result.normals.reserve(cloud.size());
        bool any_normals_valid = false;
        for (const auto& point : cloud) {
            const Eigen::Vector3d p(point.x, point.y, point.z);
            if (!p.allFinite()) continue;
            const Eigen::Vector3d n(point.normal_x, point.normal_y, point.normal_z);
            result.points.push_back(p);
            result.normals.push_back(n);
            any_normals_valid = any_normals_valid || (n.allFinite() && n.norm() > 1e-12);
        }
        result.has_normals = any_normals_valid &&
            result.normals.size() == result.points.size();
    } else if (extension == ".pcd") {
        pcl::PointCloud<pcl::PointXYZ> cloud;
        if (pcl::io::loadPCDFile(path.string(), cloud) < 0) {
            throw std::runtime_error("cannot load PCD: " + path.string());
        }
        result.points.reserve(cloud.size());
        for (const auto& point : cloud) {
            const Eigen::Vector3d p(point.x, point.y, point.z);
            if (p.allFinite()) result.points.push_back(p);
        }
    } else {
        std::ifstream stream(path);
        if (!stream) throw std::runtime_error("cannot open input: " + path.string());
        std::string line;
        while (std::getline(stream, line)) {
            std::replace(line.begin(), line.end(), ',', ' ');
            std::istringstream row(line);
            Eigen::Vector3d p;
            if (row >> p.x() >> p.y() >> p.z()) {
                if (p.allFinite()) result.points.push_back(p);
            }
        }
    }
    if (result.points.size() < 4)
        throw std::runtime_error("input has fewer than four finite points");
    return result;
}

inline json model_json(const pcl_eval::PrimitiveModel& model, int id) {
    json output = {
        {"id", id}, {"type", pcl_eval::to_string(model.type)},
        {"points", model.points.empty()?model.diagnostic_support_points:model.points.size()}, {"regions", 1}, {"rmse", model.rmse},
        {"score", model.score}, {"fit_threshold", model.fit_threshold},
        {"coefficients", model.coefficients},
        {"proposal_source", model.proposal_source}, {"parent_model", model.parent_model}, {"audit_id",model.audit_id}
    };
    if (model.local_scope) {
        output["local_scope_center"] = {
            model.scope_center.x(), model.scope_center.y(), model.scope_center.z()};
        output["local_scope_radius"] = model.scope_radius;
    }
    if(model.lineage_id>=0)output["lineage_id"]=model.lineage_id;
    if(!model.ancestor_ids.empty())output["ancestor_ids"]=model.ancestor_ids;
    if(!model.proposal_seeds.empty())output["proposal_seeds"]=model.proposal_seeds;
    if(model.support_domain)output["support_domain_id"]=model.support_domain->id;
    if(model.geometry_lineage)output["geometry_lineage_id"]=model.geometry_lineage->id;
    output["curvature_identifiable"]=model.curvature_assessed?json(model.curvature_identifiable):json(nullptr);
    output["curvature_assessed"]=model.curvature_assessed;
    output["prediction_variance"]=model.prediction_variance;
    return output;
}

inline json support_ranges(const std::vector<int>& points) {
    json ranges=json::array();
    for(std::size_t j=0;j<points.size();) {
        const int first=points[j];std::size_t end=j+1;
        while(end<points.size() && points[end]==points[end-1]+1)++end;
        ranges.push_back({first,end-j});j=end;
    }
    return ranges;
}

inline json model_array_json(const std::vector<pcl_eval::PrimitiveModel>& models) {
    json output = json::array();
    for (std::size_t i = 0; i < models.size(); ++i)
        output.push_back(model_json(models[i], static_cast<int>(i)));
    return output;
}

// Validate before opening any output: inconsistent state must not produce a
// mixture of CSV/JSON ownership claims or index outside the per-point arrays.
inline void validate_output_state(std::size_t n,const pcl_eval::FitResult& result) {
    if(result.labels.size()!=n || result.premerge_labels.size()!=n || result.normals.size()!=n)
        throw std::runtime_error("output point/label/normal count mismatch");
    auto validate=[&](const auto& models,const auto& labels,bool diagnostic){
        std::vector<std::size_t> counts(models.size(),0);std::vector<unsigned char> seen(n,0);
        for(int label:labels){if(label< -1 || label>=static_cast<int>(models.size()))throw std::runtime_error("output label out of range");if(label>=0)++counts[label];}
        for(std::size_t m=0;m<models.size();++m){const auto& model=models[m];
            if(diagnostic && model.points.empty()){
                if(model.diagnostic_support_points!=counts[m])throw std::runtime_error("output diagnostic support mismatch");continue;
            }
            if(!diagnostic && model.points.empty() && model.diagnostic_support_points!=0)
                throw std::runtime_error("output empty model has stale diagnostic support");
            if(model.points.size()!=counts[m])throw std::runtime_error("output model support count mismatch");
            for(int i:model.points){if(i<0 || i>=static_cast<int>(n) || labels[i]!=static_cast<int>(m) || seen[i])throw std::runtime_error("output model ownership mismatch");seen[i]=1;}
        }
    };
    validate(result.models,result.labels,false);validate(result.premerge_models,result.premerge_labels,true);
}

inline void write_outputs(const fs::path& prefix,
                   const std::vector<Eigen::Vector3d>& points,
                   const pcl_eval::Config& config,
                   const pcl_eval::FitResult& result,
                   const std::string& implementation = "independent-stage1-global-local",
                   const json& extra_config = json::object()) {
    validate_output_state(points.size(),result);
    if (!prefix.parent_path().empty()) fs::create_directories(prefix.parent_path());
    std::vector<int> region(points.size(), -1);

    std::ofstream labels(prefix.string() + "_labels.csv");
    if(!labels)throw std::runtime_error("cannot open labels CSV");
    labels << "point_index,x,y,z,normal_x,normal_y,normal_z,region_id,premerge_primitive_id,primitive_id\n";
    labels << std::setprecision(12);
    for (std::size_t i = 0; i < points.size(); ++i) {
        labels << i << ',' << points[i].x() << ',' << points[i].y() << ','
               << points[i].z() << ',' << result.normals[i].x() << ','
               << result.normals[i].y() << ',' << result.normals[i].z() << ','
               << region[i] << ','
               << result.premerge_labels[i] << ',' << result.labels[i] << '\n';
    }

    std::ofstream models(prefix.string() + "_models.csv");
    if(!models)throw std::runtime_error("cannot open models CSV");
    models << "primitive_id,type,points,merged_regions,rmse,coefficients\n";
    models << std::setprecision(12);
    for (std::size_t i = 0; i < result.models.size(); ++i) {
        const auto& model = result.models[i];
        models << i << ',' << pcl_eval::to_string(model.type) << ','
               << model.points.size() << ",1," << model.rmse << ",\"";
        for (std::size_t j = 0; j < model.coefficients.size(); ++j) {
            if (j) models << ' ';
            models << model.coefficients[j];
        }
        models << "\"\n";
    }

    const json premerge = model_array_json(result.premerge_models);
    const json final = model_array_json(result.models);
    json metadata = {
        {"implementation", implementation},
        {"config", {
            {"stage", pcl_eval::to_string(config.stage)},
            {"distance", result.distance_threshold}, {"spacing", result.spacing},
            {"min_points", config.min_points}, {"normal_k", config.normal_k},
            {"small_min_points", config.small_min_points},
            {"adaptive_local_anchors", config.adaptive_local_anchors},
            {"normal_angle_deg", config.normal_angle_deg},
            {"global_iterations", config.global_iterations},
            {"local_iterations", config.local_iterations}, {"seed", config.seed},
            {"max_refit_rmse_factor", config.max_refit_rmse_factor}
        }},
        {"num_points", points.size()},
        {"diagnostics", {
            {"proposal_counts", result.proposal_counts},
            {"screened_proposals", model_array_json(result.screened_proposals)},
            {"refit_failed_proposals", model_array_json(result.refit_failed_proposals)},
            {"filtered_proposals", model_array_json(result.filtered_proposals)},
            {"proposals", model_array_json(result.proposals)},
            {"selected_models", model_array_json(result.selected_models)}
        }},
        {"premerge_models", premerge}, {"models", final},
        {"failed_regions", json::array()},
        {"timing_seconds", {
            {"normals", result.timing.normals}, {"proposals", result.timing.proposals},
            {"selection", result.timing.selection}, {"refinement", result.timing.refinement},
            {"connectivity", result.timing.connectivity}, {"total", result.timing.total}
        }}
    };
    metadata["config"]["repair_invalid_normals"] = config.repair_invalid_normals;
    metadata["config"]["threads"] = config.threads;
    metadata["config"]["joint_support_prior"] = config.joint_support_prior;
    metadata["config"]["v9"]={{"lineage",config.v9_lineage},{"domains",config.v9_domains},
        {"selection",config.v9_selection},{"competition",config.v9_competition},{"equivalence",config.v9_equivalence},
        {"pool",config.v9_pool},{"pilot",config.v9_pilot}};
    metadata["config"]["v6"]={{"transaction",config.joint_transaction},{"exclusive",config.exclusive_parameters},
        {"scale",config.unified_scale},{"outlier",config.unified_outlier},{"local_noise",config.local_noise},
        {"complexity",config.energy_complexity},{"spatial_validation",config.spatial_validation},{"adaptive",config.adaptive_fitter},
        {"trust",config.trust_update},{"boundary",config.cylinder_boundary},{"fixed_parameters",config.fixed_parameters},
        {"final_scale",config.final_scale},{"linear_energy",config.linear_energy},{"controlled_sampling",config.controlled_sampling},
        {"blocked_validation",config.blocked_validation},{"covariance_guard",config.covariance_guard},{"boundary_geometry",config.cylinder_geometric_boundary},
        {"v8_measurement",config.v8_measurement},{"v8_final_fit",config.v8_final_fit},
        {"v7_full_normal",config.v7_full_normal},{"v7_anisotropic",config.v7_anisotropic},
        {"v7_reliability",config.v7_reliability},{"v7_fusion",config.v7_fusion},
        {"v7_local_competition",config.v7_local_competition},{"v7_equivalence",config.v7_equivalence},
        {"v7_type_validation",config.v7_type_validation},{"v7_transaction_dependency",config.v7_transaction_dependency},
        {"transaction_full_support",config.transaction_full_support},{"observed_domains",config.observed_domains},
        {"curved_parameter_versions",config.curved_parameter_versions},{"surface_soft_normal_gate",config.surface_soft_normal_gate},
        {"surface_transaction",config.surface_transaction},{"surface_state_sweep",config.surface_state_sweep}};
    metadata["config"]["v5"]={{"accepted_candidates",config.accepted_candidates_file},
        {"quality_selection",config.quality_selection},{"geometric_refit",config.geometric_refit},
        {"soft_competition",config.soft_competition},{"coaxial_refit",config.coaxial_refit},
        {"protect_surface_models",config.protect_surface_models}};
    metadata["config"]["surface_experiments"]={
        {"legal_support",config.surface_legal_support},{"redistribute",config.surface_redistribute},
        {"knn_union",config.surface_knn_union},{"transactional",config.transactional_refit},{"refit_drift_guard",config.refit_drift_guard},
        {"dedup_pool",config.deduplicate_pool},{"joint_threshold",config.joint_threshold_policy},
        {"soft_boundary",config.surface_soft_boundary},{"rescue",config.surface_rescue},
        {"surface_connectivity",config.surface_connectivity},{"compact_memory",config.compact_memory}};
    auto events=json::array();
    for(const auto& event:result.candidate_audit) {
        events.push_back({{"id",event.id},{"event",event.event},{"model",model_json(event.model,event.id)},{"sample",event.sample},
                          {"winning_support",event.winning_support}});
        if(!event.metrics.empty())events.back()["metrics"]=event.metrics;
        if(!event.reason.empty())events.back()["reason"]=event.reason;
    }
    metadata["diagnostics"]["candidate_audit"]=std::move(events);
    std::map<std::uint64_t,std::shared_ptr<const SupportDomain>> domains;
    std::map<std::uint64_t,std::shared_ptr<const GeometryLineage>> lineages;
    auto collect=[&](const PrimitiveModel& model){if(model.support_domain) {
        const auto& d=model.support_domain;const auto found=domains.find(d->id);
        if(found!=domains.end() && (found->second->points!=d->points || found->second->core!=d->core))throw std::runtime_error("conflicting support domain ID");
        domains[d->id]=d;
    }if(model.geometry_lineage) {
        const auto& g=model.geometry_lineage;const auto found=lineages.find(g->id);
        if(found!=lineages.end() && (found->second->type!=g->type || found->second->coefficients!=g->coefficients || found->second->fit_threshold!=g->fit_threshold))throw std::runtime_error("conflicting geometry lineage ID");
        lineages[g->id]=g;
    }};
    for(const auto* models:{&result.screened_proposals,&result.refit_failed_proposals,&result.filtered_proposals,
                           &result.proposals,&result.selected_models,&result.premerge_models,&result.models})for(const auto& model:*models)collect(model);
    for(const auto& event:result.candidate_audit)collect(event.model);
    if(!domains.empty()) {
        metadata["support_domain_schema"]=1;metadata["support_domains"]=json::array();
        for(const auto& entry:domains)metadata["support_domains"].push_back({{"id",entry.first},
            {"point_ranges",support_ranges(entry.second->points)},{"core_ranges",support_ranges(entry.second->core)}});
    }
    if(!lineages.empty()) {
        metadata["geometry_lineage_schema"]=1;metadata["geometry_lineages"]=json::array();
        for(const auto& entry:lineages)metadata["geometry_lineages"].push_back({{"id",entry.first},
            {"type",to_string(entry.second->type)},{"coefficients",entry.second->coefficients},{"fit_threshold",entry.second->fit_threshold}});
    }
    metadata["config"].update(extra_config);
    std::ofstream primitives(prefix.string() + "_primitives.json");
    if(!primitives)throw std::runtime_error("cannot open primitives JSON");
    primitives << std::setw(2) << metadata << '\n';
    labels.flush();models.flush();primitives.flush();
    if(!labels || !models || !primitives)throw std::runtime_error("cannot finish CSV/JSON output");

    pcl::PointCloud<pcl::PointXYZRGB> segmented;
    segmented.reserve(points.size());
    for (std::size_t i = 0; i < points.size(); ++i) {
        pcl::PointXYZRGB point;
        point.x = static_cast<float>(points[i].x());
        point.y = static_cast<float>(points[i].y());
        point.z = static_cast<float>(points[i].z());
        const int label = result.labels[i];
        if (label < 0) {
            point.r = 70; point.g = 70; point.b = 70;
        } else {
            const std::uint32_t hash = 0x9e3779b9u * static_cast<std::uint32_t>(label + 1);
            point.r = static_cast<std::uint8_t>(55 + (hash & 0x9f));
            point.g = static_cast<std::uint8_t>(55 + ((hash >> 8) & 0x9f));
            point.b = static_cast<std::uint8_t>(55 + ((hash >> 16) & 0x9f));
        }
        segmented.push_back(point);
    }
    segmented.width = static_cast<std::uint32_t>(segmented.size());
    segmented.height = 1;
    if (pcl::io::savePLYFileBinary(prefix.string() + "_segmented.ply", segmented) < 0)
        throw std::runtime_error("cannot write segmented PLY");
}

}  // namespace pcl_eval::io
