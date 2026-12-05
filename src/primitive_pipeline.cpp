#include "pcl_eval/primitive_pipeline.hpp"
#include "pcl_eval/robust_candidates.hpp"

#include <pcl/features/normal_3d_omp.h>
#include <pcl/features/integral_image_normal.h>
#include <pcl/kdtree/kdtree_flann.h>
#include <pcl/point_cloud.h>
#include <pcl/point_types.h>
#include <pcl/search/kdtree.h>

#include <Eigen/Eigenvalues>
#include <Eigen/Geometry>
#include <Eigen/SVD>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <deque>
#include <limits>
#include <numeric>
#include <random>
#include <stdexcept>
#include <unordered_set>
#include <utility>
#include <fstream>
#include <nlohmann/json.hpp>
#include <memory>
#include <set>
#include <tuple>
#include <cstring>

namespace pcl_eval {
namespace {

using Clock = std::chrono::steady_clock;
constexpr double kEps = 1e-12;
constexpr double kPi = 3.141592653589793238462643383279502884;

bool uses_joint_assignment(PipelineStage stage) {
    return stage == PipelineStage::JointOptimization ||
           stage == PipelineStage::BoundaryAware ||
           stage == PipelineStage::AdaptiveLocal ||
           stage == PipelineStage::BalancedSelection ||
           stage == PipelineStage::LocalPilot || stage == PipelineStage::LocalQuota ||
           stage == PipelineStage::SurfaceSplit || stage == PipelineStage::SurfaceRefine ||
           stage == PipelineStage::SurfaceRegions;
}

bool uses_adaptive_local(PipelineStage stage) {
    return stage == PipelineStage::AdaptiveLocal ||
           stage == PipelineStage::BalancedSelection;
}

int effective_min_points(const Config& config) {
    return uses_adaptive_local(config.stage)
        ? std::min(config.min_points, config.small_min_points)
        : config.min_points;
}

struct SurfaceGraph;
struct Observations {
    bool v9_soft_normals=false;
    std::vector<float> normal_reliability;
    std::vector<int> validation_order;
    int v8_fit_mode=0;
    std::shared_ptr<SurfaceGraph> transaction_graph;
    std::vector<float> input_noise;
    double energy_threshold=0;
    bool linear_energy=false;
    std::vector<PrimitiveModel> algebraic_shadow_models;
    std::vector<int> algebraic_shadow_labels;
    bool algebraic_shadow_ready=false;
    std::vector<Eigen::Vector3d> points;
    std::vector<Eigen::Vector3d> normals;
    std::vector<double> curvature;
    std::vector<unsigned char> normal_valid;
    int grid_width = 0;
    int grid_height = 0;
    std::vector<int> pixel_to_point;
    std::vector<int> point_to_pixel;
    pcl::PointCloud<pcl::PointXYZ>::Ptr cloud{new pcl::PointCloud<pcl::PointXYZ>};
    pcl::KdTreeFLANN<pcl::PointXYZ> tree;
};

struct Candidate {
    PrimitiveModel model;
};

bool v9_domain_contains(const PrimitiveModel& model,int i) {
    return !model.support_domain || std::binary_search(model.support_domain->points.begin(),model.support_domain->points.end(),i);
}
void v9_bound_candidate(Observations&,const Config&,double,double,PrimitiveModel&,
                        std::vector<CandidateAuditEntry>*);
double v9_point_cost(const Observations&,const PrimitiveModel&,int,double,double);
std::vector<std::size_t> v9_family_support(const Observations&,const std::vector<PrimitiveModel>&,
                                          const std::vector<std::vector<int>>&,double);

double seconds(Clock::time_point begin, Clock::time_point end) {
    return std::chrono::duration<double>(end - begin).count();
}

Eigen::Vector3d canonical_direction(Eigen::Vector3d value) {
    const double norm = value.norm();
    if (!(norm > kEps) || !value.allFinite()) return Eigen::Vector3d::Zero();
    value /= norm;
    for (int i = 0; i < 3; ++i) {
        if (std::abs(value[i]) > 1e-10) {
            if (value[i] < 0.0) value = -value;
            break;
        }
    }
    return value;
}

Eigen::Vector3d vec3(const std::vector<double>& c, std::size_t offset) {
    return Eigen::Vector3d(c[offset], c[offset + 1], c[offset + 2]);
}

void set_vec3(std::vector<double>& c, std::size_t offset, const Eigen::Vector3d& value) {
    c[offset] = value.x(); c[offset + 1] = value.y(); c[offset + 2] = value.z();
}

bool finite_coefficients(const PrimitiveModel& model) {
    return !model.coefficients.empty() &&
           std::all_of(model.coefficients.begin(), model.coefficients.end(),
                       [](double value) { return std::isfinite(value); });
}

double residual(const PrimitiveModel& model, const Eigen::Vector3d& point) {
    if (model.type == PrimitiveType::Plane) {
        return std::abs(vec3(model.coefficients, 0).dot(point) + model.coefficients[3]);
    }
    if (model.type == PrimitiveType::Sphere) {
        return std::abs((point - vec3(model.coefficients, 0)).norm() - model.coefficients[3]);
    }
    const Eigen::Vector3d origin = vec3(model.coefficients, 0);
    const Eigen::Vector3d axis = vec3(model.coefficients, 3);
    const Eigen::Vector3d delta = point - origin;
    return std::abs((delta - axis * axis.dot(delta)).norm() - model.coefficients[6]);
}

double normal_alignment(const PrimitiveModel& model, const Eigen::Vector3d& point,
                        const Eigen::Vector3d& normal) {
    Eigen::Vector3d expected;
    if (model.type == PrimitiveType::Plane) {
        expected = vec3(model.coefficients, 0);
    } else if (model.type == PrimitiveType::Sphere) {
        expected = point - vec3(model.coefficients, 0);
    } else {
        const Eigen::Vector3d origin = vec3(model.coefficients, 0);
        const Eigen::Vector3d axis = vec3(model.coefficients, 3);
        const Eigen::Vector3d delta = point - origin;
        expected = delta - axis * axis.dot(delta);
    }
    const double expected_norm = expected.norm();
    if (!(expected_norm > kEps)) return 0.0;
    return std::abs(expected.dot(normal) / expected_norm);
}

bool circle_from_three(const Eigen::Vector2d& a, const Eigen::Vector2d& b,
                       const Eigen::Vector2d& c, Eigen::Vector2d& center, double& radius) {
    Eigen::Matrix2d matrix;
    matrix.row(0) = 2.0 * (b - a).transpose();
    matrix.row(1) = 2.0 * (c - a).transpose();
    if (std::abs(matrix.determinant()) < 1e-10) return false;
    Eigen::Vector2d rhs(b.squaredNorm() - a.squaredNorm(),
                        c.squaredNorm() - a.squaredNorm());
    center = matrix.fullPivLu().solve(rhs);
    radius = (a - center).norm();
    return center.allFinite() && std::isfinite(radius) && radius > kEps;
}

bool sphere_from_four(const Eigen::Vector3d& p0, const Eigen::Vector3d& p1,
                      const Eigen::Vector3d& p2, const Eigen::Vector3d& p3,
                      Eigen::Vector3d& center, double& radius) {
    Eigen::Matrix3d matrix;
    matrix.row(0) = 2.0 * (p1 - p0).transpose();
    matrix.row(1) = 2.0 * (p2 - p0).transpose();
    matrix.row(2) = 2.0 * (p3 - p0).transpose();
    if (std::abs(matrix.determinant()) < 1e-12) return false;
    Eigen::Vector3d rhs(p1.squaredNorm() - p0.squaredNorm(),
                        p2.squaredNorm() - p0.squaredNorm(),
                        p3.squaredNorm() - p0.squaredNorm());
    center = matrix.fullPivLu().solve(rhs);
    radius = (p0 - center).norm();
    return center.allFinite() && std::isfinite(radius) && radius > kEps;
}

bool sphere_from_oriented_pair(const Eigen::Vector3d& p0, const Eigen::Vector3d& n0,
                               const Eigen::Vector3d& p1, const Eigen::Vector3d& n1,
                               Eigen::Vector3d& center, double& radius) {
    const double dot = n0.dot(n1);
    const double denominator = 1.0 - dot * dot;
    if (denominator < 1e-5) return false;
    const Eigen::Vector3d w = p0 - p1;
    const double d = n0.dot(w);
    const double e = n1.dot(w);
    const double s = (dot * e - d) / denominator;
    const double t = (e - dot * d) / denominator;
    const Eigen::Vector3d c0 = p0 + s * n0;
    const Eigen::Vector3d c1 = p1 + t * n1;
    center = 0.5 * (c0 + c1);
    radius = 0.5 * ((p0 - center).norm() + (p1 - center).norm());
    const double mismatch = (c0 - c1).norm();
    return center.allFinite() && std::isfinite(radius) && radius > kEps &&
           mismatch < std::max(0.2 * radius, 1e-5);
}

std::pair<Eigen::Vector3d, Eigen::Vector3d> perpendicular_frame(const Eigen::Vector3d& axis) {
    Eigen::Vector3d helper = std::abs(axis.z()) < 0.8 ? Eigen::Vector3d::UnitZ()
                                                       : Eigen::Vector3d::UnitY();
    Eigen::Vector3d x = canonical_direction(axis.cross(helper));
    Eigen::Vector3d y = axis.cross(x).normalized();
    return {x, y};
}

bool fit_failure(std::string*,const char*);
bool model_from_sample(PrimitiveType type, const Observations& obs,
                       const std::vector<int>& sample, double max_radius,
                       PrimitiveModel& model,std::string* reason=nullptr) {
    model = PrimitiveModel{};
    model.type = type;
    if (type == PrimitiveType::Plane) {
        if (sample.empty()) return fit_failure(reason,"plane_empty_sample");
        Eigen::Vector3d normal = obs.normal_valid[sample[0]]
            ? canonical_direction(obs.normals[sample[0]]) : Eigen::Vector3d::Zero();
        if (normal.isZero(kEps) && sample.size() >= 3) {
            normal = canonical_direction(
                (obs.points[sample[1]] - obs.points[sample[0]])
                    .cross(obs.points[sample[2]] - obs.points[sample[0]]));
        }
        if (normal.isZero(kEps)) return fit_failure(reason,"plane_degenerate_sample_normal");
        model.coefficients = {normal.x(), normal.y(), normal.z(),
                              -normal.dot(obs.points[sample[0]])};
    } else if (type == PrimitiveType::Sphere) {
        Eigen::Vector3d center;
        double radius = 0.0;
        bool ok = false;
        if (sample.size() >= 2 && obs.normal_valid[sample[0]] && obs.normal_valid[sample[1]]) {
            ok = sphere_from_oriented_pair(obs.points[sample[0]], obs.normals[sample[0]],
                                           obs.points[sample[1]], obs.normals[sample[1]],
                                           center, radius);
        }
        if (!ok && sample.size() >= 4) {
            ok = sphere_from_four(obs.points[sample[0]], obs.points[sample[1]],
                                  obs.points[sample[2]], obs.points[sample[3]], center, radius);
        }
        if (!ok) return fit_failure(reason,"sphere_degenerate_minimal_geometry");
        if(radius>max_radius)return fit_failure(reason,"sphere_sample_radius_above_scene_limit");
        model.coefficients = {center.x(), center.y(), center.z(), radius};
    } else {
        if (sample.size() < 3 || !obs.normal_valid[sample[0]] ||
            !obs.normal_valid[sample[1]] || !obs.normal_valid[sample[2]]) return fit_failure(reason,"cylinder_sample_normals_unavailable");
        Eigen::Matrix3d normals;
        for (int row = 0; row < 3; ++row) normals.row(row) = obs.normals[sample[row]].transpose();
        Eigen::JacobiSVD<Eigen::Matrix3d> svd(normals, Eigen::ComputeFullV);
        Eigen::Vector3d axis = canonical_direction(svd.matrixV().col(2));
        if (axis.isZero(kEps))return fit_failure(reason,"cylinder_sample_zero_axis");
        if(svd.singularValues()[1]<1e-3)return fit_failure(reason,"cylinder_sample_normal_rank");
        const auto frame = perpendicular_frame(axis);
        Eigen::Vector2d projected[3];
        for (int i = 0; i < 3; ++i) {
            projected[i] = {obs.points[sample[i]].dot(frame.first),
                            obs.points[sample[i]].dot(frame.second)};
        }
        Eigen::Vector2d center2;
        double radius = 0.0;
        if (!circle_from_three(projected[0], projected[1], projected[2], center2, radius))return fit_failure(reason,"cylinder_degenerate_projected_circle");
        if(radius>max_radius)return fit_failure(reason,"cylinder_sample_radius_above_scene_limit");
        Eigen::Vector3d origin = center2.x() * frame.first + center2.y() * frame.second;
        origin -= axis * axis.dot(origin);  // canonical closest point to world origin
        model.coefficients = {origin.x(), origin.y(), origin.z(),
                              axis.x(), axis.y(), axis.z(), radius};
    }
    return finite_coefficients(model) || fit_failure(reason,"sample_nonfinite_parameters");
}

void evaluate_model(PrimitiveModel& model, const Observations& obs,
                    const std::vector<int>& indices, double threshold,
                    double min_normal_alignment) {
    model.points.clear();
    // Support is sparse in many candidates. Never reserve N for every model.
    double score = 0.0;
    double squared_error = 0.0;
    for (int index : indices) {
        if(!v9_domain_contains(model,index))continue;
        if (model.local_scope &&
            (obs.points[index] - model.scope_center).norm() > model.scope_radius) continue;
        const double distance = residual(model, obs.points[index]);
        if (!(distance <= threshold)) continue;
        double alignment = 1.0;
        if (obs.normal_valid[index]) {
            alignment = normal_alignment(model, obs.points[index], obs.normals[index]);
            const double reliability=obs.normal_reliability.empty()?1.:obs.normal_reliability[index];
            if ((!obs.v9_soft_normals || reliability>=.5) && alignment < min_normal_alignment) continue;
        }
        const double normalized = distance / std::max(threshold, kEps);
        score += (1.0 - normalized * normalized) * (0.5 + 0.5 * alignment);
        squared_error += distance * distance;
        model.points.push_back(index);
    }
    model.score = score;
    model.rmse = model.points.empty()
        ? std::numeric_limits<double>::infinity()
        : std::sqrt(squared_error / static_cast<double>(model.points.size()));
}

PrimitiveModel diagnostic_model(const PrimitiveModel& model, bool compact) {
    if (!compact) return model;
    PrimitiveModel result;
    result.type=model.type; result.coefficients=model.coefficients;
    result.rmse=model.rmse; result.score=model.score; result.fit_threshold=model.fit_threshold;
    result.proposal_source=model.proposal_source; result.parent_model=model.parent_model;
    result.local_scope=model.local_scope; result.scope_center=model.scope_center;
    result.scope_radius=model.scope_radius; result.audit_id=model.audit_id;
    result.diagnostic_support_points=model.points.empty()?model.diagnostic_support_points:model.points.size();
    result.lineage_id=model.lineage_id;result.ancestor_ids=model.ancestor_ids;
    result.proposal_seeds=model.proposal_seeds;result.support_domain=model.support_domain;
    result.geometry_lineage=model.geometry_lineage;
    result.prediction_variance=model.prediction_variance;result.curvature_identifiable=model.curvature_identifiable;
    result.curvature_assessed=model.curvature_assessed;
    return result;
}

void audit_event(std::vector<CandidateAuditEntry>* entries, const PrimitiveModel& model,
                 const std::string& event, const std::vector<int>& sample={},std::int64_t winning_support=-1,
                 const std::string& reason={},const std::map<std::string,double>& metrics={}) {
    if(entries) entries->push_back({model.audit_id,event,diagnostic_model(model,true),sample,winning_support,metrics,reason});
}

void audit_assignment(std::vector<CandidateAuditEntry>* entries,const std::vector<PrimitiveModel>& models,
                      const std::vector<int>& labels,const std::string& event) {
    if(!entries)return;
    std::vector<std::int64_t> counts(models.size(),0);
    for(int label:labels)if(label>=0)++counts[label];
    for(std::size_t m=0;m<models.size();++m)audit_event(entries,models[m],event,{},counts[m]);
}

double sampled_residual_quantile(const Observations& obs, const std::vector<int>& points,
                                const PrimitiveModel& model, double q) {
    if (points.empty() || !finite_coefficients(model)) return std::numeric_limits<double>::infinity();
    std::vector<double> errors;
    const auto stride=std::max<std::size_t>(1,(points.size()+4095)/4096);
    for (std::size_t j=0;j<points.size();j+=stride) errors.push_back(residual(model,obs.points[points[j]]));
    const auto k=static_cast<std::size_t>(q*(errors.size()-1));
    std::nth_element(errors.begin(),errors.begin()+k,errors.end());
    return errors[k];
}

double joint_threshold(const Observations& obs, const Config& config,
                       const PrimitiveModel& model, double threshold) {
    if (config.joint_threshold_policy=="fixed") return threshold;
    if (config.joint_threshold_policy=="robust") {
        const double median=sampled_residual_quantile(obs,model.points,model,.5);
        std::vector<double> deviations;
        const auto stride=std::max<std::size_t>(1,(model.points.size()+4095)/4096);
        for(std::size_t j=0;j<model.points.size();j+=stride)
            deviations.push_back(std::abs(residual(model,obs.points[model.points[j]])-median));
        if(deviations.empty()) return threshold;
        const auto k=deviations.size()/2;
        std::nth_element(deviations.begin(),deviations.begin()+k,deviations.end());
        return std::clamp(median+3.0*1.4826*deviations[k],.1*threshold,threshold);
    }
    return std::clamp(4.0*model.rmse,threshold,3.0*threshold);
}

bool fit_failure(std::string* reason,const char* condition) {if(reason)*reason=condition;return false;}
bool refit_plane(const Observations& obs, const std::vector<int>& indices, PrimitiveModel& model,std::string* reason=nullptr) {
    if (indices.size() < 3) return fit_failure(reason,"plane_support_below_3");
    Eigen::Vector3d centroid = Eigen::Vector3d::Zero();
    for (int i : indices) centroid += obs.points[i];
    centroid /= static_cast<double>(indices.size());
    Eigen::Matrix3d covariance = Eigen::Matrix3d::Zero();
    for (int i : indices) {
        const Eigen::Vector3d delta = obs.points[i] - centroid;
        covariance.noalias() += delta * delta.transpose();
    }
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> solver(covariance);
    if (solver.info() != Eigen::Success) return fit_failure(reason,"plane_covariance_eigensolver");
    Eigen::Vector3d normal = canonical_direction(solver.eigenvectors().col(0));
    if (normal.isZero(kEps)) return fit_failure(reason,"plane_zero_normal");
    model.type = PrimitiveType::Plane;
    model.coefficients = {normal.x(), normal.y(), normal.z(), -normal.dot(centroid)};
    return true;
}

bool refit_sphere(const Observations& obs, const std::vector<int>& indices, PrimitiveModel& model,std::string* reason=nullptr) {
    if (indices.size() < 4) return fit_failure(reason,"sphere_support_below_4");
    Eigen::MatrixXd matrix(indices.size(), 4);
    Eigen::VectorXd rhs(indices.size());
    for (std::size_t row = 0; row < indices.size(); ++row) {
        const Eigen::Vector3d& p = obs.points[indices[row]];
        matrix.row(row) << 2.0 * p.transpose(), 1.0;
        rhs[row] = p.squaredNorm();
    }
    const Eigen::Vector4d solution = matrix.colPivHouseholderQr().solve(rhs);
    const Eigen::Vector3d center = solution.head<3>();
    const double radius_squared = solution[3] + center.squaredNorm();
    if (!center.allFinite())return fit_failure(reason,"sphere_nonfinite_center");
    if (!(radius_squared > kEps) || !std::isfinite(radius_squared)) return fit_failure(reason,"sphere_invalid_radius_squared");
    model.type = PrimitiveType::Sphere;
    model.coefficients = {center.x(), center.y(), center.z(), std::sqrt(radius_squared)};
    return true;
}

bool refit_cylinder(const Observations& obs, const std::vector<int>& indices,
                    PrimitiveModel& model,std::string* reason=nullptr) {
    if (indices.size() < 6) return fit_failure(reason,"cylinder_support_below_6");
    Eigen::Matrix3d normal_scatter = Eigen::Matrix3d::Zero();
    int valid_normals = 0;
    for (int i : indices) {
        if (!obs.normal_valid[i]) continue;
        const double weight=obs.v9_soft_normals && !obs.normal_reliability.empty()?obs.normal_reliability[i]:1.;
        if(weight<.5)continue;
        normal_scatter.noalias() += weight*obs.normals[i] * obs.normals[i].transpose();
        ++valid_normals;
    }
    if (valid_normals < 3) return fit_failure(reason,"cylinder_valid_normals_below_3");
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> solver(normal_scatter);
    if (solver.info() != Eigen::Success) return fit_failure(reason,"cylinder_normal_eigensolver");
    Eigen::Vector3d axis = canonical_direction(solver.eigenvectors().col(0));
    if (axis.isZero(kEps)) return fit_failure(reason,"cylinder_zero_axis");
    const auto frame = perpendicular_frame(axis);
    Eigen::MatrixXd matrix(indices.size(), 3);
    Eigen::VectorXd rhs(indices.size());
    for (std::size_t row = 0; row < indices.size(); ++row) {
        const Eigen::Vector3d& p = obs.points[indices[row]];
        const double x = p.dot(frame.first);
        const double y = p.dot(frame.second);
        matrix.row(row) << 2.0 * x, 2.0 * y, 1.0;
        rhs[row] = x * x + y * y;
    }
    const Eigen::Vector3d solution = matrix.colPivHouseholderQr().solve(rhs);
    const double radius_squared = solution[2] + solution.head<2>().squaredNorm();
    if (!solution.allFinite())return fit_failure(reason,"cylinder_nonfinite_circle_solution");
    if (!(radius_squared > kEps)) return fit_failure(reason,"cylinder_invalid_radius_squared");
    Eigen::Vector3d origin = solution.x() * frame.first + solution.y() * frame.second;
    origin -= axis * axis.dot(origin);
    model.type = PrimitiveType::Cylinder;
    model.coefficients = {origin.x(), origin.y(), origin.z(),
                          axis.x(), axis.y(), axis.z(), std::sqrt(radius_squared)};
    return finite_coefficients(model) || fit_failure(reason,"cylinder_nonfinite_parameters");
}

#ifdef PCL_EVAL_V8_LAB
bool v8_refit(const Observations&,const std::vector<int>&,PrimitiveModel&);
#endif
bool refit_model(const Observations& obs, const std::vector<int>& indices,
                 PrimitiveModel& model,std::string* reason=nullptr) {
    if(reason)reason->clear();
    #ifdef PCL_EVAL_V8_LAB
    if(obs.v8_fit_mode && model.type!=PrimitiveType::Plane)return v8_refit(obs,indices,model);
    #endif
    if (model.type == PrimitiveType::Plane) return refit_plane(obs, indices, model,reason);
    if (model.type == PrimitiveType::Sphere) return refit_sphere(obs, indices, model,reason);
    return refit_cylinder(obs, indices, model,reason);
}

bool geometry_is_observable(const PrimitiveModel& model, const Observations& obs,
                            const std::vector<int>& support, double threshold,std::string* reason=nullptr) {
    if (support.empty()) return fit_failure(reason,"empty_support");
    Eigen::AlignedBox3d bounds;
    Eigen::Matrix3d scatter = Eigen::Matrix3d::Zero();
    Eigen::Vector3d centroid = Eigen::Vector3d::Zero();
    int valid_normals = 0;
    for (int index : support) {
        bounds.extend(obs.points[index]);
        centroid += obs.points[index];
        if (obs.normal_valid[index]) {
            scatter.noalias() += obs.normals[index] * obs.normals[index].transpose();
            ++valid_normals;
        }
    }
    centroid /= static_cast<double>(support.size());
    Eigen::Matrix3d point_scatter = Eigen::Matrix3d::Zero();
    for (int index : support) {
        const Eigen::Vector3d delta = obs.points[index] - centroid;
        point_scatter.noalias() += delta * delta.transpose();
    }
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> point_solver(point_scatter);
    if (point_solver.info() != Eigen::Success) return fit_failure(reason,"position_scatter_eigensolver");
    if (model.type == PrimitiveType::Plane) {
        const auto values = point_solver.eigenvalues();
        // Range-image rows and other nearly one-dimensional strips can have
        // zero residual yet are not observable plane instances.
        const bool observable=values[1] / std::max(values[2], kEps) >= 0.002;
        return observable || fit_failure(reason,"plane_footprint_rank");
    }
    const double diameter = bounds.diagonal().norm();
    const double radius = model.coefficients.back();
    if (!(radius > threshold)) return fit_failure(reason,"radius_below_distance_gate");
    if(radius>std::max(6.0*diameter,20.0*threshold))return fit_failure(reason,"radius_above_support_scale");
    if (valid_normals < 6) return fit_failure(reason,"valid_normals_below_6");
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> solver(scatter);
    if (solver.info() != Eigen::Success) return fit_failure(reason,"normal_scatter_eigensolver");
    const auto eigenvalues = solver.eigenvalues();
    const double largest = std::max(eigenvalues[2], kEps);
    // A plane fitted as a huge sphere/cylinder has effectively rank-one normals.
    // Requiring measurable normal variation rejects that ill-conditioned fit.
    const bool observable=eigenvalues[1] / largest >= 0.012;
    return observable || fit_failure(reason,"normal_scatter_rank");
}

#include "surface_geometric_v5.inc"
#include "surface_initialization_v8.inc"
#include "surface_energy_v6.inc"
#include "surface_fitting_v6.inc"

enum class RefitOutcome { Fitted, Fallback, Invalid };
bool legal_refit_point(const Observations& obs,const PrimitiveModel& model,int i,double threshold) {
    if(!finite_coefficients(model) || !(threshold>0) || !v9_domain_contains(model,i))return false;
    const double r=residual(model,obs.points[i]);
    return std::isfinite(r) && r<=threshold && (!model.local_scope ||
        (obs.points[i]-model.scope_center).norm()<=model.scope_radius);
}
bool refit_transaction(const Observations& obs, const Config& config,
                       const std::vector<int>& support, double threshold, PrimitiveModel& model,
                       RefitOutcome* outcome=nullptr,std::string* reason=nullptr) {
    if(outcome)*outcome=RefitOutcome::Invalid;
    const bool old_valid=finite_coefficients(model);
    auto trial=diagnostic_model(model,true);
    bool fitted=refit_model(obs,support,trial,reason) && finite_coefficients(trial);
    if(!fitted && reason && reason->empty())*reason="nonfinite_refit_parameters";
    if(fitted && config.transactional_refit && config.refit_drift_guard && old_valid) {
        const double before=sampled_residual_quantile(obs,support,model,.8);
        const double after=sampled_residual_quantile(obs,support,trial,.8);
        if (!std::isfinite(after) || after>std::max(1.05*before,.1*threshold)) {fitted=false;if(reason)*reason="refit_drift_guard";}
    }
    if(!fitted){
        const double gate=model.fit_threshold>0?std::min(threshold,model.fit_threshold):threshold;
        if(!config.transactional_refit || !old_valid || support.empty() ||
           !std::all_of(support.begin(),support.end(),[&](int i){return legal_refit_point(obs,model,i,gate);}))return false;
        if(outcome)*outcome=RefitOutcome::Fallback;return true;
    }
    model.type=trial.type; model.coefficients=std::move(trial.coefficients);
    if(outcome)*outcome=RefitOutcome::Fitted;
    return true;
}

Observations prepare_observations(const std::vector<Eigen::Vector3d>& points,
                                  const Config& config,
                                  const std::vector<Eigen::Vector3d>* supplied,
                                  const OrganizedGrid* grid) {
    Observations obs;
    obs.points = points;
    obs.cloud->reserve(points.size());
    for (const auto& p : points) obs.cloud->push_back(pcl::PointXYZ(
        static_cast<float>(p.x()), static_cast<float>(p.y()), static_cast<float>(p.z())));
    obs.cloud->width = static_cast<std::uint32_t>(obs.cloud->size());
    obs.cloud->height = 1;
    obs.tree.setInputCloud(obs.cloud);
    obs.normals.resize(points.size(), Eigen::Vector3d::Zero());
    obs.curvature.resize(points.size(), 0.0);
    obs.normal_valid.resize(points.size(), 0);
    if (grid) {
        if (grid->width <= 0 || grid->height <= 0 ||
            grid->pixel_to_point.size() !=
                static_cast<std::size_t>(grid->width * grid->height))
            throw std::runtime_error("invalid organized grid dimensions");
        obs.grid_width = grid->width;
        obs.grid_height = grid->height;
        obs.pixel_to_point = grid->pixel_to_point;
        obs.point_to_pixel.assign(points.size(), -1);
        for (std::size_t pixel = 0; pixel < obs.pixel_to_point.size(); ++pixel) {
            const int index = obs.pixel_to_point[pixel];
            if (index < 0) continue;
            if (index >= static_cast<int>(points.size()) || obs.point_to_pixel[index] >= 0)
                throw std::runtime_error("organized grid contains an invalid or duplicate point index");
            obs.point_to_pixel[index] = static_cast<int>(pixel);
        }
        if (std::find(obs.point_to_pixel.begin(), obs.point_to_pixel.end(), -1) !=
            obs.point_to_pixel.end())
            throw std::runtime_error("organized grid does not reference every input point");
    }
    if (supplied) {
        if (supplied->size() != points.size()) throw std::runtime_error("supplied normal count mismatch");
        for (std::size_t i = 0; i < supplied->size(); ++i) {
            Eigen::Vector3d normal = (*supplied)[i];
            if (normal.allFinite() && normal.norm() > kEps) {
                obs.normals[i] = normal.normalized();
                obs.normal_valid[i] = 1;
            }
        }
    } else if (grid) {
        auto organized = pcl::make_shared<pcl::PointCloud<pcl::PointXYZ>>();
        organized->width = static_cast<std::uint32_t>(grid->width);
        organized->height = static_cast<std::uint32_t>(grid->height);
        organized->is_dense = false;
        const float nan = std::numeric_limits<float>::quiet_NaN();
        organized->points.assign(grid->pixel_to_point.size(), pcl::PointXYZ(nan, nan, nan));
        for (std::size_t pixel = 0; pixel < grid->pixel_to_point.size(); ++pixel) {
            const int index = grid->pixel_to_point[pixel];
            if (index < 0) continue;
            const auto& p = points[index];
            organized->points[pixel] = pcl::PointXYZ(static_cast<float>(p.x()),
                                                      static_cast<float>(p.y()),
                                                      static_cast<float>(p.z()));
        }
        pcl::IntegralImageNormalEstimation<pcl::PointXYZ, pcl::Normal> estimator;
        estimator.setNormalEstimationMethod(estimator.AVERAGE_3D_GRADIENT);
        estimator.setMaxDepthChangeFactor(0.02f);
        estimator.setNormalSmoothingSize(8.0f);
        estimator.setDepthDependentSmoothing(true);
        estimator.setInputCloud(organized);
        pcl::PointCloud<pcl::Normal> normals;
        estimator.compute(normals);
        for (std::size_t pixel = 0; pixel < grid->pixel_to_point.size(); ++pixel) {
            const int index = grid->pixel_to_point[pixel];
            if (index < 0) continue;
            const auto& value = normals[pixel];
            Eigen::Vector3d normal(value.normal_x, value.normal_y, value.normal_z);
            if (normal.allFinite() && normal.norm() > kEps) {
                obs.normals[index] = normal.normalized();
                obs.normal_valid[index] = 1;
                obs.curvature[index] = std::isfinite(value.curvature)
                    ? static_cast<double>(value.curvature) : 0.0;
            }
        }
    } else {
        pcl::NormalEstimationOMP<pcl::PointXYZ, pcl::Normal> estimator;
        if (config.threads > 0) estimator.setNumberOfThreads(static_cast<unsigned int>(config.threads));
        estimator.setInputCloud(obs.cloud);
        auto search = pcl::make_shared<pcl::search::KdTree<pcl::PointXYZ>>();
        estimator.setSearchMethod(search);
        estimator.setKSearch(std::max(6, config.normal_k));
        pcl::PointCloud<pcl::Normal> normals;
        estimator.compute(normals);
        for (std::size_t i = 0; i < normals.size(); ++i) {
            Eigen::Vector3d normal(normals[i].normal_x, normals[i].normal_y, normals[i].normal_z);
            if (normal.allFinite() && normal.norm() > kEps) {
                obs.normals[i] = normal.normalized();
                obs.normal_valid[i] = 1;
                obs.curvature[i] = std::isfinite(normals[i].curvature)
                    ? static_cast<double>(normals[i].curvature) : 0.0;
            }
        }
    }
    if (config.repair_invalid_normals) {
        auto invalid = pcl::make_shared<pcl::Indices>();
        for (std::size_t i = 0; i < points.size(); ++i)
            if (!obs.normal_valid[i]) invalid->push_back(static_cast<int>(i));
        if (!invalid->empty()) {
            pcl::NormalEstimationOMP<pcl::PointXYZ, pcl::Normal> estimator;
            if (config.threads > 0) estimator.setNumberOfThreads(static_cast<unsigned int>(config.threads));
            estimator.setInputCloud(obs.cloud);
            estimator.setIndices(invalid);
            estimator.setKSearch(std::max(6, config.normal_k));
            pcl::PointCloud<pcl::Normal> values;
            estimator.compute(values);
            for (std::size_t j = 0; j < invalid->size(); ++j) {
                const auto& value = values[j];
                Eigen::Vector3d normal(value.normal_x, value.normal_y, value.normal_z);
                if (normal.allFinite() && normal.norm() > kEps) {
                    const int i = (*invalid)[j];
                    obs.normals[i] = normal.normalized();
                    obs.normal_valid[i] = 1;
                    obs.curvature[i] = std::isfinite(value.curvature) ? value.curvature : 0.0;
                }
            }
        }
    }
    return obs;
}

std::vector<std::vector<int>> smooth_regions(Observations& obs, const Config& config,
                                             double threshold, double spacing) {
    const int n = static_cast<int>(obs.points.size());
    std::vector<int> seeds(n);
    std::iota(seeds.begin(), seeds.end(), 0);
    std::stable_sort(seeds.begin(), seeds.end(), [&](int a, int b) {
        if (obs.curvature[a] != obs.curvature[b]) return obs.curvature[a] < obs.curvature[b];
        return a < b;
    });
    std::vector<unsigned char> assigned(n, 0);
    std::vector<std::vector<int>> regions;
    const int k = std::max(6, config.region_k);
    const double minimum_alignment = std::cos(
        config.region_normal_angle_deg * kPi / 180.0);
    std::vector<int> neighbors(k);
    std::vector<float> squared(k);
    for (int seed : seeds) {
        if (assigned[seed] || !obs.normal_valid[seed]) continue;
        regions.emplace_back();
        std::deque<int> queue{seed};
        assigned[seed] = 1;
        while (!queue.empty()) {
            const int current = queue.front();
            queue.pop_front();
            regions.back().push_back(current);
            int found = 0;
            if (obs.grid_width > 0) {
                const int pixel = obs.point_to_pixel[current];
                const int x = pixel % obs.grid_width;
                const int y = pixel / obs.grid_width;
                neighbors.clear();
                squared.clear();
                neighbors.push_back(current);
                squared.push_back(0.0f);
                for (int dy = -2; dy <= 2; ++dy) {
                    for (int dx = -2; dx <= 2; ++dx) {
                        if ((dx == 0 && dy == 0) || std::abs(dx) + std::abs(dy) > 3) continue;
                        const int xx = x + dx, yy = y + dy;
                        if (xx < 0 || yy < 0 || xx >= obs.grid_width || yy >= obs.grid_height)
                            continue;
                        const int neighbor = obs.pixel_to_point[yy * obs.grid_width + xx];
                        if (neighbor < 0) continue;
                        neighbors.push_back(neighbor);
                        squared.push_back(static_cast<float>(
                            (obs.points[neighbor] - obs.points[current]).squaredNorm()));
                    }
                }
                found = static_cast<int>(neighbors.size());
            } else {
                found = obs.tree.nearestKSearch(current, k, neighbors, squared);
            }
            if (found < 2) continue;
            const double local_radius = obs.grid_width > 0
                ? std::max(25.0 * spacing, 15.0 * threshold)
                : std::max(2.0 * spacing,
                           1.6 * std::sqrt(static_cast<double>(squared[found - 1])));
            for (int j = 1; j < found; ++j) {
                const int neighbor = neighbors[j];
                if (assigned[neighbor] || !obs.normal_valid[neighbor]) continue;
                const Eigen::Vector3d delta = obs.points[neighbor] - obs.points[current];
                const double edge = delta.norm();
                if (edge > local_radius) continue;
                if (std::abs(obs.normals[current].dot(obs.normals[neighbor])) < minimum_alignment)
                    continue;
                const double tangent_error = std::min(
                    std::abs(delta.dot(obs.normals[current])),
                    std::abs(delta.dot(obs.normals[neighbor])));
                if (tangent_error > std::max(2.0 * threshold, 0.3 * edge)) continue;
                assigned[neighbor] = 1;
                queue.push_back(neighbor);
            }
        }
        if (static_cast<int>(regions.back().size()) < std::max(12, config.min_points / 3))
            regions.pop_back();
    }
    std::sort(regions.begin(), regions.end(), [](const auto& a, const auto& b) {
        if (a.size() != b.size()) return a.size() > b.size();
        return a.front() < b.front();
    });
    return regions;
}

double estimate_spacing(Observations& obs, std::uint64_t seed) {
    std::vector<int> order(obs.points.size());
    std::iota(order.begin(), order.end(), 0);
    std::mt19937_64 rng(seed ^ 0x8d58ac26afe12e47ULL);
    std::shuffle(order.begin(), order.end(), rng);
    if (order.size() > 4096) order.resize(4096);
    std::vector<double> distances;
    distances.reserve(order.size());
    std::vector<int> neighbors(2);
    std::vector<float> squared(2);
    for (int index : order) {
        if (obs.tree.nearestKSearch(index, 2, neighbors, squared) == 2 && squared[1] > 0.0f) {
            distances.push_back(std::sqrt(static_cast<double>(squared[1])));
        }
    }
    if (distances.empty()) throw std::runtime_error("cannot estimate nonzero point spacing");
    const auto middle = distances.begin() + static_cast<std::ptrdiff_t>(distances.size() / 2);
    std::nth_element(distances.begin(), middle, distances.end());
    return *middle;
}

std::vector<int> sample_distinct(const std::vector<int>& source, int count,
                                 std::mt19937_64& rng) {
    if (static_cast<int>(source.size()) < count) return {};
    std::vector<int> result;
    result.reserve(count);
    std::uniform_int_distribution<std::size_t> pick(0, source.size() - 1);
    for (int attempts = 0; static_cast<int>(result.size()) < count && attempts < count * 20; ++attempts) {
        const int value = source[pick(rng)];
        if (std::find(result.begin(), result.end(), value) == result.end()) result.push_back(value);
    }
    return static_cast<int>(result.size()) == count ? result : std::vector<int>{};
}

std::vector<int> sample_for_model(PrimitiveType type,const Observations& obs,
                                 const std::vector<int>& source,std::mt19937_64& rng) {
    auto sample=sample_distinct(source,type==PrimitiveType::Plane?1:type==PrimitiveType::Sphere?4:3,rng);
    if(type!=PrimitiveType::Plane || sample.empty() || obs.normal_valid[sample.front()])return sample;
    if(source.size()<3)return {};
    for(int attempts=0;sample.size()<3 && attempts<60;++attempts){const auto extra=sample_distinct(source,1,rng);
        if(!extra.empty() && std::find(sample.begin(),sample.end(),extra.front())==sample.end())sample.push_back(extra.front());}
    return sample.size()==3?sample:std::vector<int>{};
}

void trim_pool(std::vector<Candidate>& pool, int limit, bool deduplicate=false) {
    std::sort(pool.begin(), pool.end(), [](const Candidate& a, const Candidate& b) {
        if (a.model.score != b.model.score) return a.model.score > b.model.score;
        if (a.model.rmse != b.model.rmse) return a.model.rmse < b.model.rmse;
        return a.model.coefficients < b.model.coefficients;
    });
    if(deduplicate) {
        std::vector<Candidate> unique;
        for(auto& candidate:pool) {
            std::sort(candidate.model.points.begin(),candidate.model.points.end());
            bool duplicate=false;
            for(const auto& kept:unique) {
                if(candidate.model.type!=kept.model.type) continue;
                std::vector<int> overlap;
                std::set_intersection(candidate.model.points.begin(),candidate.model.points.end(),
                    kept.model.points.begin(),kept.model.points.end(),std::back_inserter(overlap));
                const auto smaller=std::min(candidate.model.points.size(),kept.model.points.size());
                if(smaller>=12 && overlap.size()>=.90*smaller) {duplicate=true;break;}
            }
            if(!duplicate) unique.push_back(std::move(candidate));
        }
        pool=std::move(unique);
    }
    if (static_cast<int>(pool.size()) > limit) pool.resize(limit);
}

#include "candidate_controls_v9.inc"

PrimitiveModel sphere_model(const candidates::SphereCandidate& value,
                            const std::string& source) {
    PrimitiveModel model;
    model.type = PrimitiveType::Sphere;
    model.coefficients = {value.center.x(), value.center.y(), value.center.z(),
                          value.radius};
    model.rmse = value.trimmed_rmse;
    model.proposal_source = source;
    return model;
}

PrimitiveModel cylinder_model(const candidates::CylinderCandidate& value,
                              const std::string& source) {
    PrimitiveModel model;
    model.type = PrimitiveType::Cylinder;
    const Eigen::Vector3d axis = canonical_direction(value.axis_direction);
    Eigen::Vector3d origin = value.axis_point - axis * axis.dot(value.axis_point);
    model.coefficients = {origin.x(), origin.y(), origin.z(),
                          axis.x(), axis.y(), axis.z(), value.radius};
    model.rmse = value.trimmed_rmse;
    model.proposal_source = source;
    return model;
}

void generate_adaptive_local_proposals(
    Observations& obs, const Config& config, double threshold,
    std::mt19937_64& rng, std::vector<Candidate>& output) {
    if (config.adaptive_local_anchors <= 0 || obs.points.empty()) return;
    const int scales[] = {24, 48, 96, 192, 384};
    const double minimum_alignment = std::cos(config.normal_angle_deg * kPi / 180.0);
    const int local_minimum = std::max(8, effective_min_points(config) / 2);
    std::uniform_int_distribution<int> anchor_pick(0, static_cast<int>(obs.points.size()) - 1);
    std::vector<int> neighbors;
    std::vector<float> squared;

    auto append = [&](PrimitiveModel model, int anchor, double scope_radius,
                      const std::vector<int>& local_indices) {
        model.local_scope = true;
        model.scope_center = obs.points[anchor];
        model.scope_radius = scope_radius;
        model.fit_threshold = threshold;
        evaluate_model(model, obs, local_indices, threshold, minimum_alignment);
        if (static_cast<int>(model.points.size()) < local_minimum) return;
        output.push_back({std::move(model)});
    };

    for (int iteration = 0; iteration < config.adaptive_local_anchors; ++iteration) {
        const int anchor = anchor_pick(rng);
        const int k = std::min(static_cast<int>(obs.points.size()), scales[iteration % 5]);
        neighbors.resize(k);
        squared.resize(k);
        const int found = obs.tree.nearestKSearch(anchor, k, neighbors, squared);
        if (found < local_minimum) continue;
        neighbors.resize(found);
        squared.resize(found);
        const double scope_radius = 1.25 * std::sqrt(
            std::max(0.0f, squared[static_cast<std::size_t>(found - 1)]));
        if (!(scope_radius > 0.0)) continue;
        const PrimitiveType type = iteration % 3 == 0 ? PrimitiveType::Plane
                                  : iteration % 3 == 1 ? PrimitiveType::Sphere
                                                       : PrimitiveType::Cylinder;
        const std::string prefix = "adaptive_k" + std::to_string(k) + ":";
        if (type == PrimitiveType::Plane) {
            PrimitiveModel model;
            model.type = type;
            if (refit_model(obs, neighbors, model))
                append(std::move(model), anchor, scope_radius, neighbors);
            continue;
        }
        std::vector<Eigen::Vector3d> local_points;
        std::vector<Eigen::Vector3d> local_normals;
        local_points.reserve(neighbors.size());
        local_normals.reserve(neighbors.size());
        for (int index : neighbors) {
            if (!obs.normal_valid[index]) continue;
            local_points.push_back(obs.points[index]);
            local_normals.push_back(obs.normals[index]);
        }
        if (local_points.size() < static_cast<std::size_t>(local_minimum)) continue;
        if (type == PrimitiveType::Sphere) {
            for (const auto& candidate : candidates::generate_sphere_candidates(
                     local_points, local_normals, 256)) {
                if (!candidate.valid) continue;
                append(sphere_model(candidate, prefix + candidates::to_string(candidate.estimator)),
                       anchor, scope_radius, neighbors);
            }
        } else {
            for (const auto& candidate : candidates::generate_cylinder_candidates(
                     local_points, local_normals, 256)) {
                if (!candidate.valid) continue;
                append(cylinder_model(candidate, prefix + candidates::to_string(candidate.estimator)),
                       anchor, scope_radius, neighbors);
            }
        }
    }
}

std::vector<Candidate> generate_proposals(
    Observations& obs, const Config& config, double threshold, double spacing,
    std::vector<PrimitiveModel>* screened,
    std::vector<PrimitiveModel>* refit_failed,
    std::vector<PrimitiveModel>* filtered,
    std::map<std::string, std::uint64_t>* counts,
    std::vector<CandidateAuditEntry>* audit=nullptr) {
    const int n = static_cast<int>(obs.points.size());
    std::vector<int> all(n);
    std::iota(all.begin(), all.end(), 0);
    std::mt19937_64 rng(config.seed);
    std::vector<int> pilot = all;
    std::shuffle(pilot.begin(), pilot.end(), rng);
    if(config.v9_pilot)obs.validation_order=pilot;
    if (static_cast<int>(pilot.size()) > config.pilot_size) pilot.resize(config.pilot_size);
    std::sort(pilot.begin(), pilot.end());
    Eigen::AlignedBox3d bounds;
    for (const auto& point : obs.points) bounds.extend(point);
    const double max_radius = config.v9_pilot?std::numeric_limits<double>::max():std::max(bounds.diagonal().norm() * 2.0, spacing * 10.0);
    const double minimum_alignment = std::cos(config.normal_angle_deg * kPi / 180.0);
    const int pilot_min = std::max(6, static_cast<int>(std::floor(
        config.min_points * static_cast<double>(pilot.size()) / n * 0.55)));
    std::vector<Candidate> pools[18];
    const bool local_pilot = config.stage == PipelineStage::LocalPilot ||
                             config.stage == PipelineStage::LocalQuota;
    const bool quota = config.stage == PipelineStage::LocalQuota;
    auto pool_limit = [&](int slot) {
        if (!quota) return config.proposal_pool_size;
        return std::max(1, slot < 3 ? config.proposal_pool_size / 2
                                   : config.proposal_pool_size / 10);
    };
    std::vector<Candidate> region_candidates;
    int audit_id=0;

    auto propose = [&](PrimitiveType type, const std::vector<int>& source,
                       const std::string& origin, int local_scale = -1) {
        auto count = [&](const char* event) { ++(*counts)[origin + ":" + event]; };
        count("attempted");
        PrimitiveModel model;
        const int id=audit_id++;
        model.type=type;model.audit_id=id;model.lineage_id=id;model.proposal_source=origin;
        auto sample = sample_for_model(type,obs,source,rng);
        if (sample.empty()) {audit_event(audit,model,"invalid_sample",{},-1,"minimal_sample_unavailable");count("invalid_sample"); return; }
        audit_event(audit,model,"sample_attempt",sample);
        std::string sample_reason;
        const bool valid=model_from_sample(type,obs,sample,max_radius,model,&sample_reason);
        model.audit_id=id;model.lineage_id=id;
        model.fit_threshold=threshold; model.proposal_source=origin;
        model.proposal_seeds=sample;
        if (!valid) {
            audit_event(audit,model,"invalid_model",sample,-1,sample_reason);
            count("invalid_model"); return;
        }
        audit_event(audit,model,"sampled",sample);
        model.proposal_source = origin;
        std::vector<int> validation;
        const bool verify_local = local_pilot && local_scale >= 0;
        if (verify_local) {
            // Deterministic, bounded neighborhood validation; sampled points
            // cannot validate their own minimal hypothesis. No extra RNG draws.
            const int stride = std::max(1, static_cast<int>(source.size()) / config.pilot_size);
            for (int i = 0; i < static_cast<int>(source.size()); i += stride) {
                if (std::find(sample.begin(), sample.end(), source[i]) == sample.end())
                    validation.push_back(source[i]);
                if (static_cast<int>(validation.size()) >= config.pilot_size) break;
            }
        }
        const auto& check_points = verify_local ? validation : pilot;
        if(config.v9_pilot) {
            if(!v9_pilot_check(obs,config,model,source,sample,threshold,minimum_alignment,audit)){count("pilot_rejected");return;}
        }else evaluate_model(model, obs, check_points, threshold, minimum_alignment);
        const int required = verify_local ? std::max(6, static_cast<int>(
            0.55 * std::min(config.min_points, static_cast<int>(source.size()) / 4) *
            validation.size() / source.size())) : pilot_min;
        if (!config.v9_pilot && static_cast<int>(model.points.size()) < required) {
            audit_event(audit,model,"pilot_rejected",{},-1,"pilot_support",{{"support",static_cast<double>(model.points.size())},{"required",static_cast<double>(required)}});
            count("pilot_rejected"); return;
        }
        std::string pilot_reason;
        if (!config.v9_pilot && model.points.size() >= 12 &&
            !geometry_is_observable(model, obs, model.points, threshold,audit?&pilot_reason:nullptr)) {
            audit_event(audit,model,"pilot_observability_rejected",{},-1,pilot_reason);
            count("observability_rejected"); return;
        }
        if(config.v9_pilot && model.type!=PrimitiveType::Plane && model.points.size()>=12) {
            model.curvature_assessed=true;model.curvature_identifiable=geometry_is_observable(model,obs,model.points,threshold);
            audit_event(audit,model,model.curvature_identifiable?"pilot_curvature_observed":"pilot_curvature_weak",{},-1,
                        model.curvature_identifiable?"":v9_observability_reason(obs,model,model.points,threshold));
        }
        count("pilot_passed");
        if (verify_local && !config.v9_pilot) {
            // Rank by estimated support in the global pilot, not local purity.
            model.score *= static_cast<double>(source.size()) / validation.size() * pilot.size() / n;
        }
        int slot = type == PrimitiveType::Plane ? 0 : type == PrimitiveType::Sphere ? 1 : 2;
        if (quota && local_scale >= 0) slot += 3 * (local_scale + 1);
        pools[slot].push_back({std::move(model)});
        audit_event(audit,pools[slot].back().model,"pool_seen");
        if (static_cast<int>(pools[slot].size()) > 2 * pool_limit(slot))
            v9_trim_pool(pools[slot], pool_limit(slot),config,obs,audit);
    };

    for (int iteration = 0; iteration < config.global_iterations; ++iteration) {
        const PrimitiveType type = iteration % 3 == 0 ? PrimitiveType::Plane
                                  : iteration % 3 == 1 ? PrimitiveType::Sphere
                                                       : PrimitiveType::Cylinder;
        propose(type, all, "global");
    }

    if (config.stage != PipelineStage::GlobalRansac) {
        if (uses_adaptive_local(config.stage)) {
            generate_adaptive_local_proposals(
                obs, config, threshold, rng, region_candidates);
        } else {
            const int scales[] = {64, 256, 1024, 4096, 16384};
            std::uniform_int_distribution<int> anchor_pick(0, n - 1);
            std::vector<int> neighbors;
            std::vector<float> squared;
            for (int iteration = 0; iteration < config.local_iterations; ++iteration) {
                const int anchor = anchor_pick(rng);
                const int k = std::min(n, scales[iteration % 5]);
                neighbors.resize(k); squared.resize(k);
                const int found = obs.tree.nearestKSearch(anchor, k, neighbors, squared);
                neighbors.resize(std::max(0, found));
                const PrimitiveType type = iteration % 3 == 0 ? PrimitiveType::Plane
                                          : iteration % 3 == 1 ? PrimitiveType::Sphere
                                                               : PrimitiveType::Cylinder;
                propose(type, neighbors, "local_k" + std::to_string(k), iteration % 5);
            }
        }

        // Region growing is deliberately only a proposal source.  The final
        // support is still re-evaluated globally, so the detector does not
        // inherit a hard segmentation boundary from this inexpensive cue.
        const auto regions = smooth_regions(obs, config, threshold, spacing);
        for (const auto& region : regions) {
            if (static_cast<int>(region.size()) < config.min_points) continue;
            for (PrimitiveType type : {PrimitiveType::Plane, PrimitiveType::Sphere,
                                       PrimitiveType::Cylinder}) {
                PrimitiveModel model;
                model.type = type; model.audit_id=audit_id++;model.lineage_id=model.audit_id;
                model.fit_threshold=threshold;
                model.proposal_source = "smooth_region";
                if(!region.empty())model.proposal_seeds={region.front()};
                std::string reason;
                audit_event(audit,model,"region_fit_attempt");
                if (!refit_transaction(obs,config,region,threshold,model,nullptr,&reason)) {audit_event(audit,model,"region_refit_rejected",{},-1,reason);continue;}
                evaluate_model(model, obs, region, threshold, minimum_alignment);
                if (static_cast<int>(model.points.size()) < config.min_points) {audit_event(audit,model,"region_support_rejected",{},-1,"support_below_minimum");continue;}
                std::string geometry_reason;
                if (!(config.v9_pilot?v9_support_evidence(obs,model,model.points,threshold,audit?&geometry_reason:nullptr):geometry_is_observable(model, obs, model.points, threshold,audit?&geometry_reason:nullptr))) {audit_event(audit,model,"region_geometry_rejected",{},-1,geometry_reason);continue;}
                region_candidates.push_back({std::move(model)});
                audit_event(audit,region_candidates.back().model,"region_accepted");
            }
        }
    }

    std::vector<Candidate> result;
    for (int slot = 0; slot < 18; ++slot) {
        auto& pool = pools[slot];
        v9_trim_pool(pool, pool_limit(slot),config,obs,audit);
        for (const auto& candidate : pool)
        {
            ++(*counts)[candidate.model.proposal_source + ":pool_retained"];
            audit_event(audit,candidate.model,"pool_kept");
        }
        region_candidates.insert(region_candidates.end(),
                                 std::make_move_iterator(pool.begin()),
                                 std::make_move_iterator(pool.end()));
    }
    const int candidate_minimum = effective_min_points(config);
    for (auto& candidate : region_candidates) {
        evaluate_model(candidate.model, obs, all, threshold, minimum_alignment);
        candidate.model.fit_threshold = threshold;
        if(config.v9_domains)v9_bound_candidate(obs,config,threshold,spacing,candidate.model,audit);
        if (screened != nullptr) screened->push_back(diagnostic_model(candidate.model,config.compact_memory));
        audit_event(audit,candidate.model,"screened");
        for (int pass = 0; pass < 2 &&
             static_cast<int>(candidate.model.points.size()) >= candidate_minimum; ++pass) {
            const auto support = config.v9_domains && candidate.model.support_domain && candidate.model.support_domain->core.size()>=12?
                candidate.model.support_domain->core:candidate.model.points;
            const auto before=candidate.model.coefficients;
            std::string reason;
            RefitOutcome proposal_outcome;
            if (!refit_transaction(obs,config,support,threshold,candidate.model,&proposal_outcome,&reason)) {
                if (refit_failed != nullptr) refit_failed->push_back(diagnostic_model(candidate.model,config.compact_memory));
                audit_event(audit,candidate.model,"refit_failed",{},-1,reason);
                break;
            }
            audit_event(audit,candidate.model,proposal_outcome==RefitOutcome::Fallback?"refit_fallback":before==candidate.model.coefficients?"refit_unchanged":"refit_updated",{},-1,reason);
            if(proposal_outcome==RefitOutcome::Fallback && (config.v9_lineage || config.v9_domains))break;
            candidate.model.proposal_source += "+refit";
            const bool adaptive = uses_joint_assignment(config.stage);
            const double adaptive_threshold = adaptive
                ? joint_threshold(obs,config,candidate.model,threshold)
                : threshold;
            candidate.model.fit_threshold = adaptive_threshold;
            evaluate_model(candidate.model, obs, all, adaptive_threshold, minimum_alignment);
            if(config.v9_domains)v9_bound_candidate(obs,config,threshold,spacing,candidate.model,audit);
        }
        std::string acceptance_reason;
        const bool enough_support=static_cast<int>(candidate.model.points.size())>=candidate_minimum;
        const bool finite=finite_coefficients(candidate.model);
        const bool acceptable=enough_support && finite &&
            (config.v9_pilot?v9_support_evidence(obs,candidate.model,candidate.model.points,threshold,audit?&acceptance_reason:nullptr):geometry_is_observable(candidate.model, obs, candidate.model.points, threshold,audit?&acceptance_reason:nullptr));
        if (acceptable)
        {
            audit_event(audit,candidate.model,"accepted");
            // Full support is reproducible from input and parameters. Keep its
            // count for ranking, materialize only one candidate at selection.
            if(config.compact_memory)candidate.model=diagnostic_model(candidate.model,true);
            result.push_back(std::move(candidate));
        }
        else {
            audit_event(audit,candidate.model,!enough_support?"filtered_support":!finite?"filtered_parameters":"filtered_observability",{},-1,
                        !enough_support?"support_below_minimum":!finite?"nonfinite_parameters":acceptance_reason);
            if (filtered != nullptr) filtered->push_back(diagnostic_model(candidate.model,config.compact_memory));
        }
    }
    std::uint64_t capacity=0,logical=0;
    for(const auto& candidate:result){capacity+=sizeof(int)*candidate.model.points.capacity();
        logical+=candidate.model.points.empty()?candidate.model.diagnostic_support_points:candidate.model.points.size();}
    (*counts)["memory:retained_candidate_index_bytes"]=capacity;
    (*counts)["memory:logical_candidate_support_points"]=logical;
    return result;
}

double support_iou(const std::vector<int>& a, const std::vector<int>& b) {
    std::size_t i = 0, j = 0, intersection = 0;
    while (i < a.size() && j < b.size()) {
        if (a[i] == b[j]) { ++intersection; ++i; ++j; }
        else if (a[i] < b[j]) ++i;
        else ++j;
    }
    const std::size_t union_size = a.size() + b.size() - intersection;
    return union_size ? static_cast<double>(intersection) / union_size : 0.0;
}

std::vector<PrimitiveModel> select_models(std::vector<Candidate> candidates,
                                          const Config& config, int point_count,const Observations* obs=nullptr,
                                          std::vector<CandidateAuditEntry>* audit=nullptr) {
    auto support_size=[](const PrimitiveModel& m){return m.points.empty()?m.diagnostic_support_points:m.points.size();};
    const bool balanced = config.stage == PipelineStage::BalancedSelection;
    auto quality = [&](const PrimitiveModel& model) {
        const double points = static_cast<double>(std::max<std::size_t>(1, support_size(model)));
        if (!balanced) return model.score / std::sqrt(points);
        const double threshold = model.fit_threshold > 0.0
            ? model.fit_threshold : config.distance_threshold;
        const double normalized_rmse = model.rmse / std::max(threshold, kEps);
        return model.score / points - 0.20 * normalized_rmse +
               0.015 * std::log1p(points);
    };
    std::sort(candidates.begin(), candidates.end(), [&](const Candidate& a, const Candidate& b) {
        const double qa = quality(a.model);
        const double qb = quality(b.model);
        if (qa != qb) return qa > qb;
        return a.model.rmse < b.model.rmse;
    });
    std::vector<unsigned char> covered(point_count, 0);
    std::vector<int> all;
    if(config.compact_memory){all.resize(point_count);std::iota(all.begin(),all.end(),0);}
    std::vector<PrimitiveModel> selected;
    int rank=0;
    for (auto& candidate : candidates) {
        audit_event(audit,candidate.model,"selection_rank_"+std::to_string(rank++));
        if (static_cast<int>(selected.size()) >= config.max_models) {
            audit_event(audit,candidate.model,"selection_model_limit");continue;
        }
        if (balanced) {
            const double count = static_cast<double>(
                std::max<std::size_t>(1, support_size(candidate.model)));
            const double threshold = candidate.model.fit_threshold > 0.0
                ? candidate.model.fit_threshold : config.distance_threshold;
            if (candidate.model.score / count < 0.65 ||
                candidate.model.rmse / std::max(threshold, kEps) > 0.60) continue;
        }
        if(candidate.model.points.empty() && candidate.model.diagnostic_support_points>0) {
            if(!obs)throw std::runtime_error("candidate support materialization requires observations");
            const auto expected=candidate.model.diagnostic_support_points;
            const double score=candidate.model.score,rmse=candidate.model.rmse;
            evaluate_model(candidate.model,*obs,all,candidate.model.fit_threshold,std::cos(config.normal_angle_deg*kPi/180.0));
            if(candidate.model.points.size()!=expected)throw std::runtime_error("candidate support changed during materialization");
            candidate.model.score=score;candidate.model.rmse=rmse;
        }
        bool duplicate = false;
        for (const auto& existing : selected) {
            const double overlap = support_iou(existing.points, candidate.model.points);
            const double duplicate_threshold = existing.type == candidate.model.type
                ? (balanced ? 0.55 : 0.72) : 0.72;
            if ((existing.type == candidate.model.type || balanced) &&
                overlap > duplicate_threshold) {
                duplicate = true;
                audit_event(audit,candidate.model,"selection_duplicate_of_"+std::to_string(existing.audit_id));
                break;
            }
        }
        if (duplicate) {
            if(config.compact_memory)std::vector<int>().swap(candidate.model.points);
            continue;
        }
        const int novel = static_cast<int>(std::count_if(
            candidate.model.points.begin(), candidate.model.points.end(),
            [&](int index) { return !covered[index]; }));
        if (novel < std::max(8, effective_min_points(config) / 2)) {
            audit_event(audit,candidate.model,"selection_novelty_rejected",{},novel);
            if(config.compact_memory)std::vector<int>().swap(candidate.model.points);
            continue;
        }
        if (balanced && novel < static_cast<int>(
                std::ceil(0.30 * candidate.model.points.size()))) {
            if(config.compact_memory)std::vector<int>().swap(candidate.model.points);
            continue;
        }
        for (int index : candidate.model.points) covered[index] = 1;
        selected.push_back(std::move(candidate.model));
        audit_event(audit,selected.back(),"selection_kept",{},novel);
    }
    return selected;
}

#include "surface_competition_v5.inc"
#include "surface_selection_v9.inc"

std::vector<int> assign_points(const Observations& obs,
                               const std::vector<PrimitiveModel>& models,
                               double threshold, double minimum_alignment,
                               double support_prior_weight,const Config* config=nullptr) {
    std::vector<int> labels(obs.points.size(), -1);
    for (std::size_t i = 0; i < obs.points.size(); ++i) {
        double best_cost = config && config->unified_outlier?1.:std::numeric_limits<double>::infinity();
        int best = -1;
        for (std::size_t m = 0; m < models.size(); ++m) {
            if(!v9_domain_contains(models[m],static_cast<int>(i)))continue;
            if (models[m].local_scope &&
                (obs.points[i] - models[m].scope_center).norm() > models[m].scope_radius)
                continue;
            const double model_threshold = models[m].fit_threshold > 0.0
                ? models[m].fit_threshold : threshold;
            const double distance = residual(models[m], obs.points[i]);
            if (!std::isfinite(distance) || distance > model_threshold) continue;
            double alignment = 1.0;
            if (obs.normal_valid[i]) {
                alignment = normal_alignment(models[m], obs.points[i], obs.normals[i]);
                const double reliability=obs.normal_reliability.empty()?1.:obs.normal_reliability[i];
                if (!(config && config->v9_competition) && (!obs.v9_soft_normals || reliability>=.5) && alignment < minimum_alignment) continue;
            }
            const double support_prior = std::log1p(
                static_cast<double>(models[m].points.size()));
            const double cost = config && config->v9_competition?v9_point_cost(obs,models[m],static_cast<int>(i),threshold,minimum_alignment):config && config->unified_scale?v6_energy_cost(obs,models[m],static_cast<int>(i),threshold,minimum_alignment):distance / std::max(model_threshold, kEps) +
                0.2 * (1.0 - alignment) - support_prior_weight * support_prior;
            if (cost < best_cost) { best_cost = cost; best = static_cast<int>(m); }
        }
        labels[i] = best;
    }
    return labels;
}

void compact_and_refit_unchecked(Observations& obs, const Config& config, double threshold,
                       double support_prior_weight, std::vector<PrimitiveModel>& models,
                       std::vector<int>& labels,std::vector<CandidateAuditEntry>* audit=nullptr) {
    std::vector<PrimitiveModel> kept;
    std::vector<int> remap(models.size(), -1);
    const int minimum_points = effective_min_points(config);
    for (std::size_t model_id = 0; model_id < models.size(); ++model_id) {
        std::vector<int> support;
        for (std::size_t i = 0; i < labels.size(); ++i)
            if (labels[i] == static_cast<int>(model_id)) support.push_back(static_cast<int>(i));
        if (static_cast<int>(support.size()) < minimum_points) {
            audit_event(audit,models[model_id],"joint_pruned_support",{},static_cast<std::int64_t>(support.size()));continue;
        }
        PrimitiveModel model = config.compact_memory?diagnostic_model(models[model_id],true):models[model_id];
        const double previous_threshold = model.fit_threshold > 0.0
            ? model.fit_threshold : threshold;
        audit_event(audit,model,"joint_refit_attempt");
        RefitOutcome outcome;
        std::string reason;
        if (!refit_transaction(obs,config,support,previous_threshold,model,&outcome,&reason)) {
            audit_event(audit,model,"joint_refit_failed",{},-1,reason);
            if(!config.transactional_refit || !finite_coefficients(models[model_id]))continue;
            model=diagnostic_model(models[model_id],true);
            support.erase(std::remove_if(support.begin(),support.end(),[&](int i){return !legal_refit_point(obs,model,i,previous_threshold);}),support.end());
            if(static_cast<int>(support.size())<minimum_points)continue;
            outcome=RefitOutcome::Fallback;
        }
        if(outcome==RefitOutcome::Fallback)audit_event(audit,model,"joint_refit_fallback",{},-1,reason);
        if(outcome==RefitOutcome::Fitted && config.geometric_refit!="algebraic" && model.type!=PrimitiveType::Plane) {
            const auto sampled=geometric_sample(support);std::vector<double> confidence;
            const double alignment=std::cos(config.normal_angle_deg*kPi/180.);
            if(config.geometric_refit=="confidence")for(int i:sampled) {
                double own=std::exp(-common_model_cost(obs,models[model_id],i,.1*threshold,alignment,&config)),total=std::exp(-1.);
                for(const auto& other:models)total+=std::exp(-common_model_cost(obs,other,i,.1*threshold,alignment,&config));
                confidence.push_back(own/total);
            }
            auto trial=diagnostic_model(model,true);
            std::string geometric_reason;
            std::map<std::string,double> geometric_metrics;
            if(config.controlled_sampling?
                v6_controlled_spatial_fit(obs,support,threshold,config,model,trial):
                (config.spatial_validation || config.adaptive_fitter || config.trust_update)?
                v6_fit_validated(obs,support,threshold,config,models[model_id],trial):
                geometric_refit_validated(obs,support,threshold,config.geometric_refit,model,trial,
                config.geometric_refit=="confidence"?&confidence:nullptr,&geometric_reason,audit?&geometric_metrics:nullptr)) {
                model.coefficients=std::move(trial.coefficients);audit_event(audit,model,"b2_"+config.geometric_refit+"_refit");
            } else audit_event(audit,model,"b2_"+config.geometric_refit+"_rollback",{},-1,geometric_reason.empty()?"spatial_fit_validation":geometric_reason,geometric_metrics);
        }
        if(outcome==RefitOutcome::Fitted)audit_event(audit,model,"joint_refit_pass");
        model.points = std::move(support);
        double squared = 0.0;
        for (int index : model.points) { const double r = residual(model, obs.points[index]); squared += r * r; }
        model.rmse = std::sqrt(squared / model.points.size());
        // A least-squares update can jump to a different basin, especially
        // for short cylinder arcs. Never keep a refit that no longer explains
        // the support under the tolerance that admitted it.
        if (config.max_refit_rmse_factor > 0.0 &&
            model.rmse > config.max_refit_rmse_factor * previous_threshold) {audit_event(audit,model,"joint_rmse_rejected",{},-1,"rmse_factor",{{"rmse",model.rmse},{"maximum",config.max_refit_rmse_factor*previous_threshold}});continue;}
        if (config.stage == PipelineStage::BalancedSelection &&
            model.rmse > 0.45 * previous_threshold) {audit_event(audit,model,"joint_quality_rejected",{},-1,"balanced_rmse",{{"rmse",model.rmse},{"maximum",.45*previous_threshold}});continue;}
        if(outcome==RefitOutcome::Fallback)model.fit_threshold=previous_threshold;
        else if (uses_joint_assignment(config.stage)) {
            model.fit_threshold = joint_threshold(obs,config,model,threshold);
        } else {
            model.fit_threshold = threshold;
        }
        if(config.v9_competition)v9_prediction_evidence(obs,model,model.points,threshold);
        remap[model_id] = static_cast<int>(kept.size());
        kept.push_back(std::move(model));
    }
    for (int& label : labels) label = label >= 0 ? remap[label] : -1;
    models = std::move(kept);
    const double minimum_alignment = std::cos(config.normal_angle_deg * kPi / 180.0);
    labels = assign_points(obs, models, threshold, minimum_alignment,
                           support_prior_weight,&config);
    v6_sync(obs,models,labels);
    audit_assignment(audit,models,labels,"joint_assignment");
}

std::vector<std::vector<int>> connected_components(const Observations& obs,
                                                   const std::vector<int>& support,
                                                   double radius) {
    std::unordered_set<int> allowed(support.begin(), support.end());
    std::unordered_set<int> visited;
    std::vector<std::vector<int>> components;
    std::vector<int> neighbors;
    std::vector<float> squared;
    for (int seed : support) {
        if (visited.count(seed)) continue;
        components.emplace_back();
        std::deque<int> queue{seed};
        visited.insert(seed);
        while (!queue.empty()) {
            const int current = queue.front(); queue.pop_front();
            components.back().push_back(current);
            neighbors.clear(); squared.clear();
            if (obs.grid_width > 0) {
                const int pixel = obs.point_to_pixel[current];
                const int x = pixel % obs.grid_width;
                const int y = pixel / obs.grid_width;
                for (int dy = -2; dy <= 2; ++dy) {
                    for (int dx = -2; dx <= 2; ++dx) {
                        if (dx == 0 && dy == 0) continue;
                        const int xx = x + dx, yy = y + dy;
                        if (xx < 0 || yy < 0 || xx >= obs.grid_width || yy >= obs.grid_height)
                            continue;
                        const int neighbor = obs.pixel_to_point[yy * obs.grid_width + xx];
                        if (neighbor < 0) continue;
                        const double edge = (obs.points[neighbor] - obs.points[current]).norm();
                        if (edge > radius) continue;
                        if (obs.normal_valid[current] && obs.normal_valid[neighbor] &&
                            std::abs(obs.normals[current].dot(obs.normals[neighbor])) < 0.75)
                            continue;
                        neighbors.push_back(neighbor);
                    }
                }
            } else {
                obs.tree.radiusSearch(current, radius, neighbors, squared);
            }
            for (int neighbor : neighbors) {
                if (allowed.count(neighbor) && !visited.count(neighbor)) {
                    visited.insert(neighbor);
                    queue.push_back(neighbor);
                }
            }
        }
        std::sort(components.back().begin(), components.back().end());
    }
    std::sort(components.begin(), components.end(), [](const auto& a, const auto& b) {
        if (a.size() != b.size()) return a.size() > b.size();
        return a.front() < b.front();
    });
    return components;
}

void split_disconnected(Observations& obs, const Config& config, double threshold,
                        double spacing, const std::vector<PrimitiveModel>& source_models,
                        const std::vector<int>& source_labels,
                        std::vector<PrimitiveModel>& output_models,
                        std::vector<int>& output_labels) {
    output_labels.assign(source_labels.size(), -1);
    const double radius = std::max(config.connectivity_spacing_factor * spacing,
                                   6.0 * threshold);
    for (std::size_t model_id = 0; model_id < source_models.size(); ++model_id) {
        std::vector<int> support;
        for (std::size_t i = 0; i < source_labels.size(); ++i)
            if (source_labels[i] == static_cast<int>(model_id)) support.push_back(static_cast<int>(i));
        auto components = connected_components(obs, support, radius);
        const std::size_t major_min = std::max<std::size_t>(
            static_cast<std::size_t>(config.min_points),
            static_cast<std::size_t>(std::ceil(0.10 * support.size())));
        std::size_t major_count = 0;
        std::vector<Eigen::AlignedBox3d> major_bounds;
        for (const auto& component : components) {
            if (component.size() >= major_min) {
                ++major_count;
                Eigen::AlignedBox3d component_bounds;
                for (int index : component) component_bounds.extend(obs.points[index]);
                major_bounds.push_back(component_bounds);
            }
        }
        bool well_separated = major_bounds.size() >= 2;
        if (well_separated) {
            Eigen::Vector3d gap = Eigen::Vector3d::Zero();
            for (int axis = 0; axis < 3; ++axis) {
                if (major_bounds[0].max()[axis] < major_bounds[1].min()[axis])
                    gap[axis] = major_bounds[1].min()[axis] - major_bounds[0].max()[axis];
                else if (major_bounds[1].max()[axis] < major_bounds[0].min()[axis])
                    gap[axis] = major_bounds[0].min()[axis] - major_bounds[1].max()[axis];
            }
            const double local_extent = std::min(
                major_bounds[0].diagonal().norm(), major_bounds[1].diagonal().norm());
            const double occlusion_gap_factor = obs.grid_width > 0 ? 16.0 : 3.0;
            well_separated = gap.norm() > std::max(
                occlusion_gap_factor * radius, 0.25 * local_extent);
        }
        // Connectivity is a boundary cue, not permission to explode a noisy
        // support into dozens of scan fragments. Split only when at least two
        // substantial components explain most of the parent model.
        const bool should_split = major_count >= 2 && well_separated;
        if (!should_split && static_cast<int>(support.size()) >= config.min_points) {
            PrimitiveModel model = source_models[model_id];
            model.points = support;
            const int new_id = static_cast<int>(output_models.size());
            for (int index : support) output_labels[index] = new_id;
            output_models.push_back(std::move(model));
            continue;
        }
        bool emitted = false;
        for (const auto& component : components) {
            if (component.size() < major_min) continue;
            PrimitiveModel model = source_models[model_id];
            if (!refit_model(obs, component, model)) continue;
            model.points = component;
            model.parent_model = static_cast<int>(model_id);
            model.proposal_source += "+component";
            double squared = 0.0;
            for (int index : component) { const double r = residual(model, obs.points[index]); squared += r * r; }
            model.rmse = std::sqrt(squared / component.size());
            const int new_id = static_cast<int>(output_models.size());
            for (int index : component) output_labels[index] = new_id;
            output_models.push_back(std::move(model));
            emitted = true;
        }
        if (!emitted && static_cast<int>(support.size()) >= config.min_points) {
            PrimitiveModel model = source_models[model_id];
            model.points = support;
            const int new_id = static_cast<int>(output_models.size());
            for (int index : support) output_labels[index] = new_id;
            output_models.push_back(std::move(model));
        }
    }
}

#include "surface_refinement.inc"
#include "surface_transactions_v6.inc"
#include "surface_transactions_final_v6.inc"

}  // namespace

std::string to_string(PrimitiveType type) {
    if (type == PrimitiveType::Plane) return "plane";
    if (type == PrimitiveType::Sphere) return "sphere";
    return "cylinder";
}

std::string to_string(PipelineStage stage) {
    if (stage == PipelineStage::SurfaceSplit) return "surface_split";
    if (stage == PipelineStage::SurfaceRefine) return "surface_refine";
    if (stage == PipelineStage::SurfaceRegions) return "surface_regions";
    if (stage == PipelineStage::GlobalRansac) return "global_ransac";
    if (stage == PipelineStage::GlobalLocal) return "global_local";
    if (stage == PipelineStage::JointOptimization) return "joint_opt";
    if (stage == PipelineStage::BoundaryAware) return "boundary_aware";
    if (stage == PipelineStage::AdaptiveLocal) return "adaptive_local";
    if (stage == PipelineStage::LocalPilot) return "local_pilot";
    if (stage == PipelineStage::LocalQuota) return "local_quota";
    return "balanced_select";
}

PipelineStage parse_stage(const std::string& value) {
    if (value == "surface_split") return PipelineStage::SurfaceSplit;
    if (value == "surface_refine") return PipelineStage::SurfaceRefine;
    if (value == "surface_regions") return PipelineStage::SurfaceRegions;
    if (value == "global_ransac") return PipelineStage::GlobalRansac;
    if (value == "global_local") return PipelineStage::GlobalLocal;
    if (value == "joint_opt") return PipelineStage::JointOptimization;
    if (value == "boundary_aware") return PipelineStage::BoundaryAware;
    if (value == "adaptive_local") return PipelineStage::AdaptiveLocal;
    if (value == "balanced_select") return PipelineStage::BalancedSelection;
    if (value == "local_pilot") return PipelineStage::LocalPilot;
    if (value == "local_quota") return PipelineStage::LocalQuota;
    throw std::runtime_error("unknown stage: " + value);
}

void enable_surface_experiment(Config& config,const std::string& name) {
    if(name=="baseline")return;
    if(name=="v9_lineage"){config.v9_lineage=true;return;}
    if(name=="v9_domains"){config.v9_domains=true;return;}
    if(name=="v9_selection"){config.v9_selection=true;return;}
    if(name=="v9_competition"){config.v9_competition=true;return;}
    if(name=="v9_equivalence"){config.v9_equivalence=true;return;}
    if(name=="v9_pool"){config.v9_pool=true;return;}
    if(name=="v9_pilot"){config.v9_pilot=true;return;}
    if(name=="v9_all") {
        for(const auto* flag:{"v9_lineage","v9_domains","v9_selection","v9_competition","v9_equivalence","v9_pool","v9_pilot"})enable_surface_experiment(config,flag);
        return;
    }
    if(name=="v8_measurement"){config.v8_final_fit=true;config.v8_measurement=true;return;}
    if(name=="v8_final"){config.v8_final_fit=true;return;}
    if(name=="d1_normals"){config.cylinder_boundary=true;config.v7_full_normal=true;return;}
    if(name=="d1_sampling"){config.cylinder_boundary=true;config.v7_anisotropic=true;return;}
    if(name=="d1_reliability"){config.cylinder_boundary=true;config.v7_reliability=true;return;}
    if(name=="d1_fusion"){config.cylinder_boundary=true;config.v7_fusion=true;return;}
    if(name=="d1_local"){config.cylinder_boundary=true;config.v7_local_competition=true;return;}
    if(name=="d2_exclusive"){config.v7_equivalence=1;return;}
    if(name=="d2_joint"){config.v7_equivalence=2;return;}
    if(name=="d3_types"){config.v7_type_validation=true;return;}
    if(name=="d4_transfers"){config.v7_transaction_dependency=1;return;}
    if(name=="d4_overlap"){config.v7_transaction_dependency=2;return;}
    if(name=="c1_transaction")config.joint_transaction=true;
    else if(name=="c2_exclusive")config.exclusive_parameters=true;
    else if(name=="c3_scale")config.unified_scale=true;
    else if(name=="c3_outlier")config.unified_outlier=true;
    else if(name=="c3_noise")config.local_noise=true;
    else if(name=="c3_complexity"){config.quality_selection=true;config.energy_complexity=true;}
    else if(name=="c4_spatial")config.spatial_validation=true;
    else if(name=="c4_adaptive"){config.spatial_validation=true;config.adaptive_fitter=true;}
    else if(name=="c4_trust"){config.spatial_validation=true;config.trust_update=true;}
    else if(name=="c5_boundary")config.cylinder_boundary=true;
    else if(name=="fixed_parameters")config.fixed_parameters=true;
    else if(name=="c3_final")config.final_scale=true;
    else if(name=="c3_linear")config.linear_energy=true;
    else if(name=="c4_uniform"){config.spatial_validation=true;config.controlled_sampling=true;}
    else if(name=="c4_block"){config.spatial_validation=true;config.controlled_sampling=true;config.blocked_validation=true;}
    else if(name=="c4_covariance")config.covariance_guard=true;
    else if(name=="c5_geometry"){config.cylinder_boundary=true;config.cylinder_geometric_boundary=true;}
    else if(name=="c1_support"){config.joint_transaction=true;config.transaction_full_support=true;}
    else if(name=="observed_domains")config.observed_domains=true;
    else if(name=="c2_curved_versions")config.curved_parameter_versions=true;
    else if(name=="c3_soft_normals")config.surface_soft_normal_gate=true;
    else if(name=="c1_surface"){config.surface_transaction=true;config.exclusive_parameters=true;config.curved_parameter_versions=true;config.observed_domains=true;}
    else if(name=="c1_state_sweep"){enable_surface_experiment(config,"c1_surface");config.surface_state_sweep=true;}
    else if(name=="b1_quality")config.quality_selection=true;
    else if(name=="b2_lm")config.geometric_refit="lm";
    else if(name=="b2_huber")config.geometric_refit="huber";
    else if(name=="b2_confidence")config.geometric_refit="confidence";
    else if(name=="b3_soft")config.soft_competition=true;
    else if(name=="b4_coaxial")config.coaxial_refit=true;
    else if(name=="b5_protect")config.protect_surface_models=true;
    else if(name=="legal_support")config.surface_legal_support=true;
    else if(name=="redistribute")config.surface_redistribute=true;
    else if(name=="knn_union")config.surface_knn_union=true;
    else if(name=="transactional"){config.transactional_refit=true;config.refit_drift_guard=true;}
    else if(name=="finite_transaction"){config.transactional_refit=true;config.refit_drift_guard=false;}
    else if(name=="no_support_prior")config.joint_support_prior=0.0;
    else if(name=="safe") {
        config.surface_legal_support=true;config.surface_redistribute=true;
        config.surface_knn_union=true;config.transactional_refit=true;config.refit_drift_guard=false;
    }
    else if(name=="recommended") {
        enable_surface_experiment(config,"compact_memory");
        enable_surface_experiment(config,"correctness");
        enable_surface_experiment(config,"no_support_prior");
        enable_surface_experiment(config,"surface_connectivity");
    }
    else if(name=="dedup_pool")config.deduplicate_pool=true;
    else if(name=="fixed_threshold")config.joint_threshold_policy="fixed";
    else if(name=="robust_threshold")config.joint_threshold_policy="robust";
    else if(name=="soft_boundary")config.surface_soft_boundary=true;
    else if(name=="rescue")config.surface_rescue=true;
    else if(name=="surface_connectivity")config.surface_connectivity=true;
    else if(name=="compact_memory")config.compact_memory=true;
    else if(name=="correctness") {
        config.surface_legal_support=true;config.surface_redistribute=true;
        config.surface_knn_union=true;config.transactional_refit=true;config.refit_drift_guard=true;
    } else throw std::runtime_error("unknown surface experiment: "+name);
}

PreparedNormals prepare_input_normals(const std::vector<Eigen::Vector3d>& points,
                                     const Config& config,
                                     const std::vector<Eigen::Vector3d>* supplied_normals,
                                     const OrganizedGrid* organized_grid) {
    if (points.size() < 4) throw std::runtime_error("at least four points are required");
    auto obs = prepare_observations(points, config, supplied_normals, organized_grid);
    PreparedNormals result;
    result.normals = std::move(obs.normals);
    result.spacing = estimate_spacing(obs, config.seed);
    result.distance_threshold = config.distance_threshold > 0.0
        ? config.distance_threshold : config.distance_spacing_factor * result.spacing;
    return result;
}

FitResult fit_primitives(const std::vector<Eigen::Vector3d>& points,
                         const Config& config,
                         const std::vector<Eigen::Vector3d>* supplied_normals,
                         const OrganizedGrid* organized_grid) {
    if (points.size() < 4) throw std::runtime_error("at least four points are required");
    if (config.min_points < 3 || config.small_min_points < 3 ||
        config.global_iterations < 0 || config.local_iterations < 0 ||
        config.adaptive_local_anchors < 0 || config.pilot_size < 1 ||
        config.proposal_pool_size < 1)
        throw std::runtime_error("invalid primitive fitting configuration");
    const auto total_begin = Clock::now();
    FitResult result;

    const auto normals_begin = Clock::now();
    Observations obs = prepare_observations(points, config, supplied_normals, organized_grid);
    result.spacing = estimate_spacing(obs, config.seed);
    result.distance_threshold = config.distance_threshold > 0.0
        ? config.distance_threshold
        : config.distance_spacing_factor * result.spacing;
    if (!(result.distance_threshold > 0.0) || !std::isfinite(result.distance_threshold))
        throw std::runtime_error("invalid inferred distance threshold");
    result.normals = obs.normals;
    obs.energy_threshold=result.distance_threshold;
    obs.linear_energy=config.linear_energy;
    if(config.local_noise)v6_estimate_noise(obs,result.distance_threshold);
    v9_prepare_evidence(obs,config,result.distance_threshold);
    result.timing.normals = seconds(normals_begin, Clock::now());

    const auto proposal_begin = Clock::now();
    // The same generation path and constants feed every downstream ablation.
    auto generation_config=config;generation_config.geometric_refit="algebraic";
    auto candidates = config.accepted_candidates_file.empty()?generate_proposals(
        obs, generation_config, result.distance_threshold, result.spacing,
        &result.screened_proposals, &result.refit_failed_proposals,
        &result.filtered_proposals, &result.proposal_counts,
        config.audit_candidates?&result.candidate_audit:nullptr):read_frozen_candidates(obs,config,result.distance_threshold);
    result.proposals.reserve(candidates.size());
    for (const auto& candidate : candidates) result.proposals.push_back(diagnostic_model(candidate.model,config.compact_memory));
    result.timing.proposals = seconds(proposal_begin, Clock::now());

    const auto selection_begin = Clock::now();
    std::vector<PrimitiveModel> reservoir;
    if(config.soft_competition)for(const auto& c:candidates)reservoir.push_back(diagnostic_model(c.model,true));
    auto models = config.v9_selection?v9_select_models(std::move(candidates),obs,config,result.distance_threshold,config.audit_candidates?&result.candidate_audit:nullptr):
        config.quality_selection?select_quality_models(candidates,obs,config,result.distance_threshold,config.audit_candidates?&result.candidate_audit:nullptr):
        select_models(std::move(candidates), config, static_cast<int>(points.size()),&obs,config.audit_candidates?&result.candidate_audit:nullptr);
    if(config.coaxial_refit)refine_coaxial_models(obs,config,result.distance_threshold,models,config.audit_candidates?&result.candidate_audit:nullptr);
    if(config.v9_equivalence) {
        if(!obs.transaction_graph)obs.transaction_graph=std::make_shared<SurfaceGraph>(surface_graph(obs,result.spacing,config));
        v9_equivalent_instances(obs,config,*obs.transaction_graph,result.distance_threshold,models,config.audit_candidates?&result.candidate_audit:nullptr);
    }
    if(config.v9_competition)for(auto& model:models)v9_prediction_evidence(obs,model,model.points,result.distance_threshold);
    std::uint64_t selected_bytes=0;for(const auto& model:models)selected_bytes+=sizeof(int)*model.points.capacity();
    result.proposal_counts["memory:selected_support_capacity_bytes"]=selected_bytes;
    for(const auto& model:models) {
        result.selected_models.push_back(diagnostic_model(model,config.compact_memory));
        audit_event(config.audit_candidates?&result.candidate_audit:nullptr,model,"selected");
    }
    const double minimum_alignment = std::cos(config.normal_angle_deg * kPi / 180.0);
    const bool joint_stage = uses_joint_assignment(config.stage);
    const double support_prior_weight = config.stage == PipelineStage::BalancedSelection
        ? 0.0 : (joint_stage ? config.joint_support_prior : 0.0);
    auto labels = assign_points(obs, models, result.distance_threshold, minimum_alignment,
                                support_prior_weight,&config);
    v6_sync(obs,models,labels);
    v6_trace_state(obs,config,"initial",models,labels);
    audit_assignment(config.audit_candidates?&result.candidate_audit:nullptr,models,labels,"initial_assignment");
    if(config.surface_state_sweep){for(const auto& m:models)obs.algebraic_shadow_models.push_back(diagnostic_model(m,true));obs.algebraic_shadow_labels=labels;obs.algebraic_shadow_ready=true;}
    result.timing.selection = seconds(selection_begin, Clock::now());

    const auto refinement_begin = Clock::now();
    if(config.fixed_parameters) {
        v6_sync(obs,models,labels);
        for(const auto& model:models)result.premerge_models.push_back(diagnostic_model(model,config.compact_memory));
        result.premerge_labels=labels;result.models=std::move(models);result.labels=std::move(labels);
        result.timing.refinement=seconds(refinement_begin,Clock::now());result.timing.total=seconds(total_begin,Clock::now());
        return result;
    }
    if(config.soft_competition) {
        soft_refine_models(obs,config,result.distance_threshold,reservoir,models,labels,config.audit_candidates?&result.candidate_audit:nullptr);
    } else {
    for (int pass = 0; pass < config.refinement_iterations; ++pass) {
        compact_and_refit(obs, config, result.distance_threshold, support_prior_weight,
                          models, labels,config.audit_candidates?&result.candidate_audit:nullptr);
        v6_trace_state(obs,config,"joint_"+std::to_string(pass),models,labels);
    }
    compact_and_refit(obs, config, result.distance_threshold, support_prior_weight,
                      models, labels,config.audit_candidates?&result.candidate_audit:nullptr);
    }
    for(const auto& model:models) {
        result.premerge_models.push_back(diagnostic_model(model,config.compact_memory));
        audit_event(config.audit_candidates?&result.candidate_audit:nullptr,model,"premerge");
    }
    result.premerge_labels = labels;
    if(config.surface_state_sweep){
        auto conservative=config;conservative.geometric_refit="algebraic";conservative.joint_transaction=false;conservative.surface_state_sweep=false;
        if(!config.stage_trace_prefix.empty())conservative.stage_trace_prefix+="_shadow_v4";
        std::vector<CandidateAuditEntry> shadow_audit;
        v6_trace_state(obs,conservative,"initial",obs.algebraic_shadow_models,obs.algebraic_shadow_labels);
        for(int pass=0;pass<config.refinement_iterations;++pass){compact_and_refit_unchecked(obs,conservative,result.distance_threshold,support_prior_weight,obs.algebraic_shadow_models,obs.algebraic_shadow_labels,config.audit_candidates?&shadow_audit:nullptr);v6_trace_state(obs,conservative,"joint_"+std::to_string(pass),obs.algebraic_shadow_models,obs.algebraic_shadow_labels);}
        compact_and_refit_unchecked(obs,conservative,result.distance_threshold,support_prior_weight,obs.algebraic_shadow_models,obs.algebraic_shadow_labels,config.audit_candidates?&shadow_audit:nullptr);
        v6_trace_state(obs,conservative,"pre_surface",obs.algebraic_shadow_models,obs.algebraic_shadow_labels);
        if(config.audit_candidates)for(auto& event:shadow_audit){event.event="c1_v4_joint:"+event.event;result.candidate_audit.push_back(std::move(event));}
    }
    v6_trace_state(obs,config,"pre_surface",models,labels);
    result.timing.refinement = seconds(refinement_begin, Clock::now());

    const auto connectivity_begin = Clock::now();
    if (config.stage == PipelineStage::GlobalLocal ||
        config.stage == PipelineStage::BoundaryAware) {
        split_disconnected(obs, config, result.distance_threshold, result.spacing,
                           models, labels, result.models, result.labels);
    } else if (config.stage == PipelineStage::SurfaceSplit ||
               config.stage == PipelineStage::SurfaceRefine ||
               config.stage == PipelineStage::SurfaceRegions) {
        refine_surface_instances(obs, config, result.distance_threshold, result.spacing,
                                 models, labels, result.proposal_counts,config.audit_candidates?&result.candidate_audit:nullptr);
        result.models = std::move(models);
        result.labels = std::move(labels);
    } else {
        result.models = std::move(models);
        result.labels = std::move(labels);
    }
    v6_sync(obs,result.models,result.labels);
    result.timing.connectivity = seconds(connectivity_begin, Clock::now());
    result.timing.total = seconds(total_begin, Clock::now());
    v6_trace_state(obs,config,"final",result.models,result.labels);
    return result;
}

}  // namespace pcl_eval
