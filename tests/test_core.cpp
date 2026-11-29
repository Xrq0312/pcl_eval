#include "pcl_eval/primitive_pipeline.hpp"

#include <Eigen/Core>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {

constexpr double kPi = 3.14159265358979323846;

void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

void add_plane(std::vector<Eigen::Vector3d>& points,
               std::vector<Eigen::Vector3d>& normals,
               double x_offset) {
    for (int iy = 0; iy < 18; ++iy) {
        for (int ix = 0; ix < 18; ++ix) {
            points.emplace_back(x_offset + 0.035 * ix, -0.3 + 0.035 * iy, 0.0);
            normals.emplace_back(0.0, 0.0, 1.0);
        }
    }
}

void add_sphere(std::vector<Eigen::Vector3d>& points,
                std::vector<Eigen::Vector3d>& normals) {
    const Eigen::Vector3d center(0.3, 2.0, 0.4);
    const double radius = 0.32;
    for (int latitude = 1; latitude < 18; ++latitude) {
        const double phi = kPi * latitude / 18.0;
        for (int longitude = 0; longitude < 32; ++longitude) {
            const double theta = 2.0 * kPi * longitude / 32.0;
            Eigen::Vector3d normal(std::sin(phi) * std::cos(theta),
                                   std::sin(phi) * std::sin(theta),
                                   std::cos(phi));
            points.push_back(center + radius * normal);
            normals.push_back(normal);
        }
    }
}

void add_cylinder(std::vector<Eigen::Vector3d>& points,
                  std::vector<Eigen::Vector3d>& normals) {
    const Eigen::Vector3d center(2.5, 2.0, 0.0);
    const double radius = 0.24;
    for (int iz = 0; iz < 20; ++iz) {
        const double z = -0.45 + 0.9 * iz / 19.0;
        for (int ia = 0; ia < 32; ++ia) {
            const double angle = 2.0 * kPi * ia / 32.0;
            Eigen::Vector3d normal(std::cos(angle), std::sin(angle), 0.0);
            points.push_back(center + Eigen::Vector3d(radius * normal.x(),
                                                       radius * normal.y(), z));
            normals.push_back(normal);
        }
    }
}

void test_global_local_pipeline() {
    std::vector<Eigen::Vector3d> points;
    std::vector<Eigen::Vector3d> normals;
    add_plane(points, normals, -2.0);
    add_plane(points, normals, 0.8);  // disjoint but exactly coplanar
    add_sphere(points, normals);
    add_cylinder(points, normals);

    pcl_eval::Config config;
    config.stage = pcl_eval::PipelineStage::GlobalLocal;
    config.distance_threshold = 0.008;
    config.min_points = 70;
    config.global_iterations = 1500;
    config.local_iterations = 1500;
    config.proposal_pool_size = 64;
    config.max_models = 12;
    config.seed = 41;

    const auto result = pcl_eval::fit_primitives(points, config, &normals);
    int planes = 0, spheres = 0, cylinders = 0;
    for (const auto& model : result.models) {
        if (model.type == pcl_eval::PrimitiveType::Plane) ++planes;
        if (model.type == pcl_eval::PrimitiveType::Sphere) ++spheres;
        if (model.type == pcl_eval::PrimitiveType::Cylinder) ++cylinders;
        require(std::isfinite(model.rmse), "model RMSE must be finite");
    }
    require(planes >= 2, "disconnected coplanar instances must stay separate");
    require(spheres >= 1, "sphere should be detected");
    require(cylinders >= 1, "cylinder should be detected");
    const int assigned = static_cast<int>(std::count_if(
        result.labels.begin(), result.labels.end(), [](int label) { return label >= 0; }));
    require(assigned > static_cast<int>(points.size() * 0.9), "expected >90% point coverage");

    const auto repeated = pcl_eval::fit_primitives(points, config, &normals);
    require(result.labels == repeated.labels, "fixed-seed labels must be deterministic");
}

void test_adaptive_candidate_lifecycle() {
    std::vector<Eigen::Vector3d> points;
    std::vector<Eigen::Vector3d> normals;
    add_plane(points, normals, -2.0);
    add_sphere(points, normals);
    add_cylinder(points, normals);
    pcl_eval::Config config;
    config.stage = pcl_eval::PipelineStage::AdaptiveLocal;
    config.distance_threshold = 0.008;
    config.min_points = 70;
    config.small_min_points = 20;
    config.global_iterations = 300;
    config.local_iterations = 0;
    config.adaptive_local_anchors = 128;
    config.proposal_pool_size = 32;
    config.max_models = 16;
    config.seed = 19;
    const auto result = pcl_eval::fit_primitives(points, config, &normals);
    require(!result.screened_proposals.empty(), "adaptive stage must export screened proposals");
    require(!result.proposals.empty(), "adaptive stage must retain valid proposals");
    require(!result.selected_models.empty(), "adaptive stage must select models");
    require(result.labels.size() == points.size(), "adaptive labels must cover the input array");
    const auto repeated = pcl_eval::fit_primitives(points, config, &normals);
    require(result.labels == repeated.labels,
            "adaptive stage labels must be deterministic for a fixed seed");
}

void test_local_validation_stages() {
    std::vector<Eigen::Vector3d> points, normals;
    add_plane(points, normals, -2.0);
    add_sphere(points, normals);
    add_cylinder(points, normals);
    for (const auto stage : {pcl_eval::PipelineStage::LocalPilot,
                            pcl_eval::PipelineStage::LocalQuota}) {
        pcl_eval::Config config;
        config.stage = stage;
        config.distance_threshold = 0.008;
        config.min_points = 40;
        config.global_iterations = 0;
        config.local_iterations = 600;
        config.seed = 19;
        const auto result = pcl_eval::fit_primitives(points, config, &normals);
        std::uint64_t attempts = 0, outcomes = 0, retained = 0;
        for (const auto& entry : result.proposal_counts) {
            // Allocation telemetry is not a RANSAC sampling outcome.
            if (entry.first.rfind("memory:", 0) == 0) continue;
            if (entry.first.find(":attempted") != std::string::npos) attempts += entry.second;
            else if (entry.first.find(":pool_retained") != std::string::npos) retained += entry.second;
            else outcomes += entry.second;
        }
        require(attempts == 600 && outcomes == attempts, "all sampling outcomes must be accounted for");
        require(retained > 0 && retained <= 3 * config.proposal_pool_size,
                "local pools must retain candidates within the baseline budget");
        require(!result.proposals.empty(), "locally verified proposals must survive full-cloud validation");
        for (const auto& model : result.models)
            require(model.points.size() >= static_cast<std::size_t>(config.min_points),
                    "local validation must not relax final support");
        const auto repeated = pcl_eval::fit_primitives(points, config, &normals);
        require(result.labels == repeated.labels && result.proposal_counts == repeated.proposal_counts,
                "local stages must be deterministic");
        require(pcl_eval::parse_stage(pcl_eval::to_string(stage)) == stage,
                "experimental stages must round trip through CLI names");
    }
}

void test_large_surface_stages() {
    std::vector<Eigen::Vector3d> points, normals;
    add_plane(points, normals, -2.0);
    add_plane(points, normals, 0.8);
    add_sphere(points, normals);
    add_cylinder(points, normals);
    const int ends[] = {0, 324, 648, 1192, 1832};
    const pcl_eval::PrimitiveType kinds[] = {pcl_eval::PrimitiveType::Plane,
        pcl_eval::PrimitiveType::Plane, pcl_eval::PrimitiveType::Sphere, pcl_eval::PrimitiveType::Cylinder};
    for (auto stage : {pcl_eval::PipelineStage::SurfaceSplit, pcl_eval::PipelineStage::SurfaceRefine,
                       pcl_eval::PipelineStage::SurfaceRegions}) {
        pcl_eval::Config config;
        config.stage = stage; config.distance_threshold = 0.008; config.min_points = 70;
        config.global_iterations = 1500; config.local_iterations = 1500;
        config.proposal_pool_size = 64; config.seed = 41;
        const auto result = pcl_eval::fit_primitives(points, config, &normals);
        for (int g = 0; g < 4; ++g) {
            bool complete = false;
            for (std::size_t m = 0; m < result.models.size(); ++m) {
                if (result.models[m].type != kinds[g]) continue;
                int intersection = 0;
                for (int i = ends[g]; i < ends[g+1]; ++i) intersection += result.labels[i] == static_cast<int>(m);
                if (intersection >= .95 * (ends[g+1]-ends[g]) &&
                    intersection >= .95 * result.models[m].points.size()) complete = true;
            }
            require(complete, "large surface must have >=95% coverage and purity, including disconnected coplanar planes");
        }
        for (std::size_t m = 0; m < result.models.size(); ++m) {
            std::vector<int> support;
            for (std::size_t i = 0; i < result.labels.size(); ++i)
                if (result.labels[i] == static_cast<int>(m)) support.push_back(static_cast<int>(i));
            require(support == result.models[m].points, "surface model support must equal final label ownership");
        }
        const auto repeated = pcl_eval::fit_primitives(points, config, &normals);
        require(result.labels == repeated.labels, "surface stages must remain deterministic");
        require(pcl_eval::parse_stage(pcl_eval::to_string(stage)) == stage, "surface stage must round-trip");
    }
}

}  // namespace

int main() {
    try {
        test_global_local_pipeline();
        test_adaptive_candidate_lifecycle();
        test_local_validation_stages();
        test_large_surface_stages();
        std::cout << "ALL CORE TESTS PASSED\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "TEST FAILURE: " << error.what() << '\n';
        return 1;
    }
}
