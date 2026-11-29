// Included inside primitive_pipeline.cpp's private namespace: shares the exact
// primitive parameter conventions and fitting routines with the detector.
struct SurfaceGraph {
    std::vector<int> component, offsets, neighbors;
    int count = 0;
};

SurfaceGraph surface_graph(const Observations& obs, double spacing) {
    const int n = static_cast<int>(obs.points.size());
    std::vector<std::pair<int, int>> edges;
    std::vector<double> pitch(n, std::numeric_limits<double>::infinity());
    auto add = [&](int a, int b) {
        if (a < 0 || b < 0 || a == b) return;
        const double d = (obs.points[a] - obs.points[b]).norm();
        if (d > kEps) { pitch[a] = std::min(pitch[a], d); pitch[b] = std::min(pitch[b], d); }
        edges.emplace_back(a, b);
    };
    if (obs.grid_width > 0) {
        for (int y = 0; y < obs.grid_height; ++y) for (int x = 0; x < obs.grid_width; ++x) {
            const int a = obs.pixel_to_point[y * obs.grid_width + x];
            if (a < 0) continue;
            if (x + 1 < obs.grid_width) add(a, obs.pixel_to_point[y * obs.grid_width + x + 1]);
            if (y + 1 < obs.grid_height) {
                add(a, obs.pixel_to_point[(y + 1) * obs.grid_width + x]);
                if (x + 1 < obs.grid_width) add(a, obs.pixel_to_point[(y + 1) * obs.grid_width + x + 1]);
                if (x > 0) add(a, obs.pixel_to_point[(y + 1) * obs.grid_width + x - 1]);
            }
        }
    } else {
        std::vector<int> near(24); std::vector<float> distances(24);
        for (int a = 0; a < n; ++a) {
            const int found = obs.tree.nearestKSearch(a, std::min(24, n), near, distances);
            for (int j = 0; j < found; ++j) if (near[j] > a) add(a, near[j]);
        }
    }
    std::vector<int> parent(n); std::iota(parent.begin(), parent.end(), 0);
    auto root = [&](int a) { while (parent[a] != a) { parent[a] = parent[parent[a]]; a = parent[a]; } return a; };
    SurfaceGraph graph;
    graph.offsets.assign(n + 1, 0);
    std::vector<std::pair<int, int>> kept;
    kept.reserve(edges.size());
    for (const auto& edge : edges) {
        const int a = edge.first, b = edge.second;
        const double pa = std::isfinite(pitch[a]) ? pitch[a] : spacing;
        const double pb = std::isfinite(pitch[b]) ? pitch[b] : spacing;
        if ((obs.points[a] - obs.points[b]).norm() > 4.0 * std::max({pa, pb, spacing * 0.5})) continue;
        const int ra = root(a), rb = root(b);
        if (ra != rb) parent[std::max(ra, rb)] = std::min(ra, rb);
        ++graph.offsets[a + 1]; ++graph.offsets[b + 1];
        kept.push_back(edge);
    }
    std::partial_sum(graph.offsets.begin(), graph.offsets.end(), graph.offsets.begin());
    graph.neighbors.resize(2 * kept.size());
    auto cursor = graph.offsets;
    for (const auto& edge : kept) {
        graph.neighbors[cursor[edge.first]++] = edge.second;
        graph.neighbors[cursor[edge.second]++] = edge.first;
    }
    std::map<int, int> ids;
    graph.component.resize(n);
    for (int a = 0; a < n; ++a) {
        const int r = root(a);
        if (!ids.count(r)) ids[r] = static_cast<int>(ids.size());
        graph.component[a] = ids[r];
    }
    graph.count = static_cast<int>(ids.size());
    return graph;
}

void synchronize_surface_models(const Observations& obs, const Config& config,
                                std::vector<PrimitiveModel>& models, std::vector<int>& labels) {
    std::vector<std::vector<int>> supports(models.size());
    for (std::size_t i = 0; i < labels.size(); ++i)
        if (labels[i] >= 0) supports[labels[i]].push_back(static_cast<int>(i));
    std::vector<int> remap(models.size(), -1);
    std::vector<PrimitiveModel> kept;
    for (std::size_t m = 0; m < models.size(); ++m) {
        if (supports[m].size() < static_cast<std::size_t>(config.min_points)) continue;
        auto model = models[m]; model.points = std::move(supports[m]);
        double squared = 0;
        for (int i : model.points) { const double r = residual(model, obs.points[i]); squared += r * r; }
        model.rmse = std::sqrt(squared / model.points.size());
        model.score = static_cast<double>(model.points.size());
        remap[m] = static_cast<int>(kept.size()); kept.push_back(std::move(model));
    }
    for (int& label : labels) if (label >= 0) label = remap[label];
    models = std::move(kept);
}

std::vector<int> surface_subsample(const std::vector<int>& indices) {
    std::vector<int> sampled;
    const std::size_t stride = std::max<std::size_t>(1, (indices.size() + 4095) / 4096);
    for (std::size_t i = 0; i < indices.size(); i += stride) sampled.push_back(indices[i]);
    return sampled;
}

double surface_quantile(std::vector<double> values, double q) {
    if (values.empty()) return std::numeric_limits<double>::infinity();
    const std::size_t k = std::min(values.size() - 1, static_cast<std::size_t>(q * (values.size() - 1)));
    std::nth_element(values.begin(), values.begin() + static_cast<std::ptrdiff_t>(k), values.end());
    return values[k];
}

bool fit_surface_type(const Observations& obs, const std::vector<int>& points,
                      PrimitiveType type, double threshold, PrimitiveModel& model) {
    auto sampled = surface_subsample(points);
    if (sampled.size() < 12) return false;
    model.type = type;
    auto core = sampled;
    for (int pass = 0; pass < 3; ++pass) {
        if (!refit_model(obs, core, model) || !finite_coefficients(model)) return false;
        std::vector<std::pair<double, int>> ranked;
        for (int i : sampled) ranked.emplace_back(residual(model, obs.points[i]), i);
        std::sort(ranked.begin(), ranked.end());
        core.clear();
        for (std::size_t j = 0; j < std::max<std::size_t>(12, ranked.size() * 4 / 5); ++j)
            core.push_back(ranked[j].second);
    }
    std::vector<double> errors;
    for (int i : sampled) errors.push_back(residual(model, obs.points[i]));
    const double median = surface_quantile(errors, 0.5);
    if (surface_quantile(errors, 0.8) > 0.20 * threshold) return false;
    model.fit_threshold = std::clamp(8.0 * median, 0.025 * threshold, 0.20 * threshold);
    if (!geometry_is_observable(model, obs, core, model.fit_threshold)) return false;
    model.rmse = surface_quantile(errors, 0.8);
    model.points = points;
    return true;
}

bool fit_surface_patch(const Observations& obs, const std::vector<int>& points,
                       double threshold, PrimitiveModel& best) {
    double best_cost = std::numeric_limits<double>::infinity();
    for (PrimitiveType type : {PrimitiveType::Plane, PrimitiveType::Sphere, PrimitiveType::Cylinder}) {
        PrimitiveModel model;
        if (!fit_surface_type(obs, points, type, threshold, model)) continue;
        const double dof = type == PrimitiveType::Plane ? 3 : type == PrimitiveType::Sphere ? 4 : 5;
        const double cost = std::log(std::max(model.rmse, 0.01 * threshold)) + 0.02 * dof;
        if (cost < best_cost) { best_cost = cost; best = std::move(model); }
    }
    return std::isfinite(best_cost);
}

struct SurfacePatch { PrimitiveModel model; int component = -1; };

void grow_surface_patch(const Observations& obs, const SurfaceGraph& graph,
                        SurfacePatch& patch, std::vector<int>& visited, int epoch) {
    std::vector<int> queue;
    auto admit = [&](int i) {
        if (visited[i] == epoch || graph.component[i] != patch.component) return;
        visited[i] = epoch;
        if (residual(patch.model, obs.points[i]) <= patch.model.fit_threshold) queue.push_back(i);
    };
    for (int i : patch.model.points) admit(i);
    for (std::size_t head = 0; head < queue.size(); ++head) {
        const int i = queue[head];
        for (int j = graph.offsets[i]; j < graph.offsets[i + 1]; ++j) admit(graph.neighbors[j]);
    }
    std::sort(queue.begin(), queue.end());
    patch.model.points = std::move(queue);
}

bool compatible_surface_parameters(const PrimitiveModel& a, const PrimitiveModel& b) {
    if (a.type != b.type) return false;
    const double tolerance = std::max(a.fit_threshold, b.fit_threshold);
    if (a.type == PrimitiveType::Plane)
        return std::abs(vec3(a.coefficients, 0).dot(vec3(b.coefficients, 0))) > std::cos(5.0 * kPi / 180.0);
    if (a.type == PrimitiveType::Sphere)
        return (vec3(a.coefficients, 0) - vec3(b.coefficients, 0)).norm() +
            std::abs(a.coefficients[3] - b.coefficients[3]) < std::max(0.02 * a.coefficients[3], 2 * tolerance);
    return std::abs(vec3(a.coefficients, 3).dot(vec3(b.coefficients, 3))) > std::cos(5.0 * kPi / 180.0) &&
        std::abs(a.coefficients[6] - b.coefficients[6]) < std::max(0.02 * a.coefficients[6], 2 * tolerance);
}

void refine_surface_instances(Observations& obs, const Config& config, double threshold,
                              double spacing, std::vector<PrimitiveModel>& models,
                              std::vector<int>& labels, std::map<std::string, std::uint64_t>& counts) {
    const auto graph = surface_graph(obs, spacing);
    counts["surface:object_components"] = graph.count;
    // Partition every primitive by observed physical continuity. Normal jumps
    // do not split objects, so corners remain connected while empty gaps do not.
    std::map<std::pair<int, int>, std::vector<int>> groups;
    for (std::size_t i = 0; i < labels.size(); ++i) if (labels[i] >= 0)
        groups[{labels[i], graph.component[i]}].push_back(static_cast<int>(i));
    std::vector<SurfacePatch> patches;
    for (auto& group : groups) {
        if (group.second.size() < static_cast<std::size_t>(config.min_points)) continue;
        auto model = models[group.first.first];
        model.points = std::move(group.second);
        model.parent_model = group.first.first;
        model.proposal_source += "+physical_component";
        patches.push_back({std::move(model), group.first.second});
    }
    counts["surface:split_patches"] = patches.size();
    if (config.stage != PipelineStage::SurfaceSplit) {
        // Large-surface mode does not extrapolate a primitive from a tiny
        // winning fragment. Retain the configured behavior for small clouds.
        const std::size_t seed_minimum = static_cast<std::size_t>(std::max(
            config.min_points, std::min(1000, static_cast<int>(obs.points.size() / 100))));
        counts["surface:seed_minimum"] = seed_minimum;
        std::vector<SurfacePatch> fitted;
        for (const auto& patch : patches) {
            if (patch.model.points.size() < seed_minimum) continue;
            PrimitiveModel model;
            if (fit_surface_patch(obs, patch.model.points, threshold, model)) {
                model.proposal_source = "surface_robust_refit";
                if (model.type != patch.model.type) ++counts["surface:reclassified"];
                fitted.push_back({std::move(model), patch.component});
            }
        }
        if (config.stage == PipelineStage::SurfaceRegions) {
            const auto regions = smooth_regions(obs, config, threshold, spacing);
            int accepted = 0;
            for (const auto& region : regions) {
                if (region.size() < seed_minimum) continue;
                std::map<int, std::vector<int>> pieces;
                for (int i : region) pieces[graph.component[i]].push_back(i);
                for (auto& piece : pieces) {
                    if (piece.second.size() < seed_minimum) continue;
                    std::sort(piece.second.begin(), piece.second.end());
                    PrimitiveModel model;
                    if (fit_surface_patch(obs, piece.second, threshold, model)) {
                        model.proposal_source = "surface_region";
                        fitted.push_back({std::move(model), piece.first}); ++accepted;
                    }
                }
                if (accepted >= 96) break;
            }
            counts["surface:region_patches"] = accepted;
        }
        patches = std::move(fitted);
        std::vector<int> visited(obs.points.size(), 0);
        int epoch = 0;
        for (int pass = 0; pass < 2; ++pass) {
            for (auto& patch : patches) grow_surface_patch(obs, graph, patch, visited, ++epoch);
            // Shared spatial support is positive evidence of a fragmented
            // explanation. Each source patch must independently fit the union.
            for (std::size_t a = 0; a < patches.size(); ++a) {
                if (patches[a].model.points.empty()) continue;
                for (std::size_t b = a + 1; b < patches.size(); ++b) {
                    if (patches[b].model.points.empty() || patches[a].component != patches[b].component ||
                        !compatible_surface_parameters(patches[a].model, patches[b].model)) continue;
                    const auto& ap = patches[a].model.points; const auto& bp = patches[b].model.points;
                    std::vector<int> overlap;
                    std::set_intersection(ap.begin(), ap.end(), bp.begin(), bp.end(), std::back_inserter(overlap));
                    if (overlap.size() < std::max<std::size_t>(12, std::min(ap.size(), bp.size()) / 10)) continue;
                    std::vector<int> joined;
                    std::set_union(ap.begin(), ap.end(), bp.begin(), bp.end(), std::back_inserter(joined));
                    PrimitiveModel trial;
                    if (!fit_surface_type(obs, joined, patches[a].model.type, threshold, trial)) continue;
                    bool safe = true;
                    for (const auto* source : {&ap, &bp}) {
                        std::vector<double> errors;
                        for (int i : surface_subsample(*source)) errors.push_back(residual(trial, obs.points[i]));
                        if (surface_quantile(errors, 0.95) > trial.fit_threshold) safe = false;
                    }
                    if (!safe) continue;
                    trial.proposal_source = "surface_transactional_merge";
                    patches[a].model = std::move(trial);
                    patches[b].model.points.clear(); ++counts["surface:merged"];
                }
            }
        }
    }
    labels.assign(obs.points.size(), -1);
    std::vector<double> best(obs.points.size(), std::numeric_limits<double>::infinity());
    models.clear();
    for (auto& patch : patches) {
        if (patch.model.points.size() < static_cast<std::size_t>(config.min_points)) continue;
        const int id = static_cast<int>(models.size());
        for (int i : patch.model.points) {
            double cost = 0;
            if (config.stage != PipelineStage::SurfaceSplit) {
                cost = residual(patch.model, obs.points[i]) / patch.model.fit_threshold;
                if (obs.normal_valid[i]) cost += 0.05 * (1 - normal_alignment(patch.model, obs.points[i], obs.normals[i]));
            }
            if (cost < best[i]) { best[i] = cost; labels[i] = id; }
        }
        models.push_back(std::move(patch.model));
    }
    synchronize_surface_models(obs, config, models, labels);
    counts["surface:final_models"] = models.size();
}
