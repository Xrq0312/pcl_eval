#pragma once

#include <Eigen/Core>

#include <cstdint>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace pcl_eval {

enum class PrimitiveType { Plane, Sphere, Cylinder };
enum class PipelineStage {
    GlobalRansac, GlobalLocal, JointOptimization, BoundaryAware,
    AdaptiveLocal, BalancedSelection, LocalPilot, LocalQuota,
    SurfaceSplit, SurfaceRefine, SurfaceRegions
};

struct Config {
    PipelineStage stage = PipelineStage::GlobalLocal;
    double distance_threshold = 0.0;  // 0: infer from median point spacing
    double distance_spacing_factor = 0.35;
    double normal_angle_deg = 25.0;
    int normal_k = 24;
    int min_points = 40;
    int small_min_points = 20;
    int global_iterations = 1800;
    int local_iterations = 1800;
    int adaptive_local_anchors = 2048;
    int pilot_size = 4096;
    int proposal_pool_size = 96;
    int region_k = 12;
    double region_normal_angle_deg = 18.0;
    int max_models = 48;
    int refinement_iterations = 2;
    double joint_support_prior = 0.4;
    double max_refit_rmse_factor = 0.0;  // 0: disabled
    double connectivity_spacing_factor = 12.0;
    std::uint64_t seed = 1337;
    int threads = 0;
    bool repair_invalid_normals = false;
    // Independent switches for controlled surface_refine ablations. No GT input.
    bool surface_legal_support = false;
    bool surface_redistribute = false;
    bool surface_knn_union = false;
    bool transactional_refit = false;
    bool deduplicate_pool = false;
    std::string joint_threshold_policy = "legacy";
    bool surface_soft_boundary = false;
    bool surface_rescue = false;
    bool surface_connectivity = false;
    bool compact_memory = false;
    bool audit_candidates = false;
    bool refit_drift_guard = false;
    // v5 experiments operate after an optional frozen accepted-candidate input.
    std::string accepted_candidates_file;
    bool quality_selection = false;
    std::string geometric_refit = "algebraic";
    bool soft_competition = false;
    bool coaxial_refit = false;
    bool protect_surface_models = false;
    bool joint_transaction = false;
    bool exclusive_parameters = false;
    bool unified_scale = false;
    bool unified_outlier = false;
    bool local_noise = false;
    bool energy_complexity = false;
    bool spatial_validation = false;
    bool adaptive_fitter = false;
    bool trust_update = false;
    bool cylinder_boundary = false;
    bool fixed_parameters = false;
    bool final_scale = false;
    bool linear_energy = false;
    bool controlled_sampling = false;
    bool blocked_validation = false;
    bool covariance_guard = false;
    bool cylinder_geometric_boundary = false;
    bool transaction_full_support = false;
    bool observed_domains = false;
    bool curved_parameter_versions = false;
    bool surface_soft_normal_gate = false;
    bool surface_transaction = false;
    bool surface_state_sweep = false;
    bool v8_final_fit = false;
    bool v8_measurement=false;
    bool v7_full_normal = false;
    bool v7_anisotropic = false;
    bool v7_reliability = false;
    bool v7_fusion = false;
    bool v7_local_competition = false;
    int v7_equivalence = 0; // 1: exclusive representative, 2: validated union refit
    bool v7_type_validation = false;
    int v7_transaction_dependency = 0; // 0: adjacency, 1: transfers, 2: legal overlap
    std::string stage_trace_prefix;
    // v10 is an independent instance pipeline; legacy profiles remain intact.
    bool v10_instances = false, v10_regions = false, v10_local_state = false;
    bool v10_reservoir = false, v10_pool = false, v10_pilot = false;
    bool v10_weak_candidates = false, v10_measurement = false;
};

struct OrganizedGrid {
    int width = 0;
    int height = 0;
    // Row-major image cells; -1 marks an invalid depth pixel.
    std::vector<int> pixel_to_point;
};

struct DynamicSupportDomain {
    std::uint64_t version = 1;
    std::vector<int> core, frontier, boundary;
    // Observed anchors survive parameter changes; frontier is regenerated.
    std::vector<int> anchors;
};

struct PrimitiveModel {
    PrimitiveType type = PrimitiveType::Plane;
    // plane: nx ny nz d, n.p + d = 0
    // sphere: cx cy cz r
    // cylinder: axis_point xyz, axis_direction xyz, radius
    std::vector<double> coefficients;
    std::vector<int> points;
    double rmse = 0.0;
    double score = 0.0;
    double fit_threshold = 0.0;
    std::string proposal_source;
    int parent_model = -1;
    // Adaptive local proposals keep a spatial scope so a small face is not
    // immediately expanded across every coplanar/disconnected surface.
    bool local_scope = false;
    Eigen::Vector3d scope_center = Eigen::Vector3d::Zero();
    double scope_radius = 0.0;
    std::size_t diagnostic_support_points = 0;
    int audit_id = -1;
    std::shared_ptr<const DynamicSupportDomain> candidate_domain;
    bool curvature_identifiable = true;
};

struct GeometryHypothesis {
    std::uint64_t id = 0, version = 1;
    PrimitiveModel model; // descriptor only; support belongs to instances
    std::vector<int> evidence;
};
struct SupportFragment {
    std::uint64_t id = 0, instance_id = 0;
    std::vector<int> points;
};
struct SurfaceInstance {
    std::uint64_t id = 0, geometry_id = 0;
    DynamicSupportDomain domain;
    std::vector<std::uint64_t> fragments;
};
struct CandidateRecord {
    int audit_id = -1;
    std::string state, reason;
};
struct SurfaceState {
    int schema = 1;
    std::vector<GeometryHypothesis> geometries;
    std::vector<SurfaceInstance> instances;
    std::vector<SupportFragment> fragments;
    std::vector<CandidateRecord> candidates;
};

struct CandidateAuditEntry {
    int id = -1;
    std::string event;
    PrimitiveModel model;
    std::vector<int> sample;
    std::int64_t winning_support = -1;
    std::map<std::string,double> metrics;
};

struct Timing {
    double normals = 0.0;
    double proposals = 0.0;
    double selection = 0.0;
    double refinement = 0.0;
    double connectivity = 0.0;
    double total = 0.0;
};

struct FitResult {
    std::shared_ptr<const SurfaceState> surface_state;
    std::vector<CandidateRecord> surface_candidates;
    std::map<std::string, std::uint64_t> proposal_counts;
    std::vector<CandidateAuditEntry> candidate_audit;
    // Proposal lifecycle snapshots for offline failure attribution. These are
    // detector outputs only: no ground truth is consumed by the fitter.
    std::vector<PrimitiveModel> screened_proposals;
    std::vector<PrimitiveModel> refit_failed_proposals;
    std::vector<PrimitiveModel> filtered_proposals;
    std::vector<PrimitiveModel> proposals;
    std::vector<PrimitiveModel> selected_models;
    std::vector<PrimitiveModel> premerge_models;
    std::vector<PrimitiveModel> models;
    std::vector<int> premerge_labels;
    std::vector<int> labels;
    std::vector<Eigen::Vector3d> normals;
    double spacing = 0.0;
    double distance_threshold = 0.0;
    Timing timing;
};

struct PreparedNormals {
    std::vector<Eigen::Vector3d> normals;
    double spacing = 0.0;
    double distance_threshold = 0.0;
};

// Shared input-only frontend for independent detector comparisons. No GT is read.
PreparedNormals prepare_input_normals(
    const std::vector<Eigen::Vector3d>& points, const Config& config,
    const std::vector<Eigen::Vector3d>* supplied_normals = nullptr,
    const OrganizedGrid* organized_grid = nullptr);

FitResult fit_primitives(
    const std::vector<Eigen::Vector3d>& points,
    const Config& config,
    const std::vector<Eigen::Vector3d>* supplied_normals = nullptr,
    const OrganizedGrid* organized_grid = nullptr);

std::string to_string(PrimitiveType type);
std::string to_string(PipelineStage stage);
PipelineStage parse_stage(const std::string& value);
void enable_surface_experiment(Config& config, const std::string& name);

}  // namespace pcl_eval

