// Included inside primitive_pipeline.cpp's private namespace: shares the exact
// primitive parameter conventions and fitting routines with the detector.
struct SurfaceGraph {
    std::vector<int> component, offsets, neighbors;
    int count = 0;
};

SurfaceGraph surface_graph_compact(const Observations& obs, double spacing, const Config& config) {
    const int n=static_cast<int>(obs.points.size());
    std::vector<double> pitch(n,std::numeric_limits<double>::infinity());
    auto enumerate=[&](auto&& visit) {
        if(obs.grid_width>0) {
            const int w=obs.grid_width,h=obs.grid_height;
            for(int y=0;y<h;++y) for(int x=0;x<w;++x) {
                const int a=obs.pixel_to_point[y*w+x]; if(a<0)continue;
                if(x+1<w) visit(a,obs.pixel_to_point[y*w+x+1]);
                if(y+1<h) for(int dx=-1;dx<=1;++dx)
                    if(x+dx>=0 && x+dx<w) visit(a,obs.pixel_to_point[(y+1)*w+x+dx]);
            }
        } else {
            std::vector<int> near(24),reverse(24);std::vector<float> distances(24),reverse_distances(24);
            for(int a=0;a<n;++a) {
                const int found=obs.tree.nearestKSearch(a,std::min(24,n),near,distances);
                for(int j=0;j<found;++j) {
                    const int b=near[j];if(b==a)continue;
                    if(b>a){visit(a,b);continue;}
                    if(config.surface_knn_union) {
                        // Retain descending asymmetric edges, but emit a
                        // mutual pair only once. Reverse queries trade time
                        // for exact CSR allocation without an N*K cache.
                        const int back=obs.tree.nearestKSearch(b,std::min(24,n),reverse,reverse_distances);
                        if(std::find(reverse.begin(),reverse.begin()+back,a)==reverse.begin()+back)visit(a,b);
                    }
                }
            }
        }
    };
    enumerate([&](int a,int b) {if(b<0 || a==b)return;const double d=(obs.points[a]-obs.points[b]).norm();
        if(d>kEps){pitch[a]=std::min(pitch[a],d);pitch[b]=std::min(pitch[b],d);}});
    auto legal=[&](int a,int b) {if(b<0 || a==b)return false;
        const double pa=std::isfinite(pitch[a])?pitch[a]:spacing,pb=std::isfinite(pitch[b])?pitch[b]:spacing;
        return (obs.points[a]-obs.points[b]).norm()<=4.0*std::max({pa,pb,.5*spacing});};
    SurfaceGraph graph;graph.offsets.assign(n+1,0);
    std::vector<int> parent(n);std::iota(parent.begin(),parent.end(),0);
    auto root=[&](int a){while(parent[a]!=a){parent[a]=parent[parent[a]];a=parent[a];}return a;};
    enumerate([&](int a,int b) {if(!legal(a,b))return;++graph.offsets[a+1];++graph.offsets[b+1];
        int ra=root(a),rb=root(b);if(ra!=rb)parent[std::max(ra,rb)]=std::min(ra,rb);});
    std::partial_sum(graph.offsets.begin(),graph.offsets.end(),graph.offsets.begin());
    graph.neighbors.resize(graph.offsets.back());
    auto cursor=graph.offsets;
    enumerate([&](int a,int b) {if(!legal(a,b))return;graph.neighbors[cursor[a]++]=b;graph.neighbors[cursor[b]++]=a;});
    // Deterministic row order; also tolerate duplicate links in external grids.
    // KNN mutual pairs already have exact capacity, without a full pair array.
    int read=0,write=0;
    for(int a=0;a<n;++a) {
        const int end=graph.offsets[a+1];
        auto first=graph.neighbors.begin()+read,last=graph.neighbors.begin()+end;
        std::sort(first,last);last=std::unique(first,last);
        graph.offsets[a]=write;
        for(auto it=first;it!=last;++it)graph.neighbors[write++]=*it;
        read=end;
    }
    graph.offsets[n]=write;graph.neighbors.resize(write);
    graph.component.resize(n);std::fill(cursor.begin(),cursor.end(),-1);
    for(int a=0;a<n;++a){const int r=root(a);if(cursor[r]<0)cursor[r]=graph.count++;graph.component[a]=cursor[r];}
    return graph;
}

SurfaceGraph surface_graph(const Observations& obs, double spacing, const Config& config) {
    if(config.compact_memory)return surface_graph_compact(obs,spacing,config);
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
            for (int j = 0; j < found; ++j) {
                if(config.surface_knn_union && near[j]!=a) add(std::min(a,near[j]),std::max(a,near[j]));
                else if(!config.surface_knn_union && near[j]>a) add(a,near[j]);
            }
        }
        if(config.surface_knn_union){std::sort(edges.begin(),edges.end());edges.erase(std::unique(edges.begin(),edges.end()),edges.end());}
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
                                std::vector<PrimitiveModel>& models, std::vector<int>& labels,
                                std::vector<CandidateAuditEntry>* audit=nullptr) {
    std::vector<std::vector<int>> supports(models.size());
    for (std::size_t i = 0; i < labels.size(); ++i)
        if (labels[i] >= 0) supports[labels[i]].push_back(static_cast<int>(i));
    std::vector<int> remap(models.size(), -1);
    std::vector<PrimitiveModel> kept;
    const auto family=config.v9_lineage?v9_family_support(obs,models,supports,obs.energy_threshold):std::vector<std::size_t>{};
    for (std::size_t m = 0; m < models.size(); ++m) {
        if (supports[m].empty() || (config.v9_lineage?family[m]:supports[m].size()) < static_cast<std::size_t>(config.min_points)) {
            audit_event(audit,models[m],"surface_synchronization_rejected",{},static_cast<std::int64_t>(supports[m].size()),
                supports[m].empty()?"empty_exclusive_support":config.v9_lineage?"supported_family_below_minimum":"exclusive_support_below_minimum",
                {{"validated_support",static_cast<double>(config.v9_lineage?family[m]:supports[m].size())},{"required",static_cast<double>(config.min_points)}});
            continue;
        }
        auto model = config.compact_memory?diagnostic_model(models[m],true):models[m]; model.points = std::move(supports[m]);
        double squared = 0;
        for (int i : model.points) { const double r = residual(model, obs.points[i]); squared += r * r; }
        model.rmse = std::sqrt(squared / model.points.size());
        if(config.observed_domains) {
            Eigen::AlignedBox3d bounds;for(int i:model.points)bounds.extend(obs.points[i]);
            model.scope_center=bounds.center();model.scope_radius=0;
            for(int i:model.points)model.scope_radius=std::max(model.scope_radius,(obs.points[i]-model.scope_center).norm());
            model.scope_radius+=1e-12;model.local_scope=true;
        }
        model.score = static_cast<double>(model.points.size());
        model.diagnostic_support_points=model.points.size();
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
                      PrimitiveType type, double threshold, PrimitiveModel& model, const Config& config,
                      std::string* reason=nullptr) {
    auto sampled = surface_subsample(points);
    if (sampled.size() < 12) return fit_failure(reason,"surface_sample_below_12");
    model.type = type;
    auto core = sampled;
    for (int pass = 0; pass < 3; ++pass) {
        if (!refit_transaction(obs,config,core,threshold,model,nullptr,reason) || !finite_coefficients(model)) return false;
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
    model.rmse=surface_quantile(errors,.8);
    if (model.rmse > 0.20 * threshold) return fit_failure(reason,"surface_q80_above_0.2_distance_gate");
    model.fit_threshold = std::clamp(8.0 * median, 0.025 * threshold, 0.20 * threshold);
    if (!(config.v9_pilot?v9_support_evidence(obs,model,core,model.fit_threshold,reason):geometry_is_observable(model, obs, core, model.fit_threshold,reason)))return false;
    model.points = points;
    return true;
}

#include "surface_types_v7.inc"
bool fit_surface_patch(const Observations& obs, const std::vector<int>& points,
                       double threshold, PrimitiveModel& best, const Config& config,
                       std::vector<CandidateAuditEntry>* audit=nullptr,int parent_id=-1,
                       std::set<PrimitiveType>* fitted_types=nullptr) {
    double best_cost = std::numeric_limits<double>::infinity();
    bool plane_available=false;
    for (PrimitiveType type : {PrimitiveType::Plane, PrimitiveType::Sphere, PrimitiveType::Cylinder}) {
        PrimitiveModel model;
        model.type=type;model.audit_id=parent_id;model.lineage_id=parent_id;std::string reason;
        if (!fit_surface_type(obs, points, type, threshold, model,config,&reason)) {
            std::map<std::string,double> metrics={{"support",static_cast<double>(points.size())},{"distance_gate",threshold}};
            if(reason=="surface_q80_above_0.2_distance_gate"){metrics["q80"]=model.rmse;metrics["maximum_q80"]=.2*threshold;}
            audit_event(audit,model,"surface_type_rejected",{},-1,reason,metrics);continue;
        }
        if(type==PrimitiveType::Plane)plane_available=true;
        if(config.v7_type_validation && plane_available && !v7_observable_curvature(obs,points,threshold,model,config))continue;
        if(fitted_types)fitted_types->insert(type);
        const double dof = type == PrimitiveType::Plane ? 3 : type == PrimitiveType::Sphere ? 4 : 5;
        const double cost = std::log(std::max(model.rmse, 0.01 * threshold)) + 0.02 * dof;
        if (cost < best_cost) { best_cost = cost; best = std::move(model); }
    }
    return std::isfinite(best_cost);
}

#include "surface_domains_v6.inc"
#include "surface_equivalence_v7.inc"
struct SurfacePatch { PrimitiveModel model; int component = -1; bool grow = true; };

#include "surface_support_v9.inc"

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
    if(patch.model.support_domain)patch.model.support_domain=v9_domain(patch.model,patch.model.support_domain->core,patch.model.points);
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

void compete_surface_models(const Observations& obs, const Config& config,
                            std::vector<PrimitiveModel>& models, std::vector<int>& labels,
                            std::map<std::string,std::uint64_t>& counts,
                            const std::vector<Eigen::Vector2d>* curvature=nullptr,double spacing=1.0,
                            std::vector<CandidateAuditEntry>* audit=nullptr) {
    std::vector<unsigned char> active(models.size(),1);
    if(config.v9_competition)for(auto& model:models)v9_prediction_evidence(obs,model,model.points,obs.energy_threshold);
    std::vector<double> best(obs.points.size());
    std::vector<V6CylinderBoundary> boundaries;
    if(config.cylinder_boundary)for(const auto& model:models)boundaries.push_back(v6_cylinder_profile(obs,model,spacing,config.cylinder_geometric_boundary,&config));
    std::vector<unsigned char> ambiguous(config.cylinder_boundary?obs.points.size():0,0);
    for(;;) {
        std::fill(ambiguous.begin(),ambiguous.end(),0);
        labels.assign(obs.points.size(),-1);std::fill(best.begin(),best.end(),curvature || config.unified_outlier?1.0:std::numeric_limits<double>::infinity());
        for(std::size_t m=0;m<models.size();++m) if(active[m]) {
            const auto& model=models[m];
            for(int i:model.points) {
                if(config.protect_surface_models && model.local_scope &&
                   (obs.points[i]-model.scope_center).norm()>model.scope_radius)continue;
                double cost=0;
                if(config.stage!=PipelineStage::SurfaceSplit) {
                    const double r=residual(model,obs.points[i]);
                    if((config.surface_legal_support || config.surface_redistribute) &&
                       (!(model.fit_threshold>0) || !std::isfinite(r) || r>model.fit_threshold)) {
                        ++counts["surface:illegal_support_rejected"];continue;
                    }
                    cost=r/model.fit_threshold;
                    if(obs.normal_valid[i])cost+=.05*(1-normal_alignment(model,obs.points[i],obs.normals[i]));
                    if(config.unified_scale || config.final_scale)cost=v6_energy_cost(obs,model,i,obs.energy_threshold>0?obs.energy_threshold:std::max(config.distance_threshold,model.fit_threshold),config.surface_soft_normal_gate?-1.:std::cos(config.normal_angle_deg*kPi/180.));
                    if(config.v9_competition)cost=v9_point_cost(obs,model,i,obs.energy_threshold,std::cos(config.normal_angle_deg*kPi/180.));
                }
                if(config.cylinder_boundary){const double penalty=v6_boundary_cost(obs,model,i,boundaries[m]);if(penalty>0){ambiguous[i]=1;cost+=penalty;}}
                if(curvature) {
                    const auto k=(*curvature)[i];
                    if(k.allFinite()) {
                        Eigen::Vector2d expected=Eigen::Vector2d::Zero();
                        if(model.type==PrimitiveType::Sphere)expected.setConstant(1.0/model.coefficients[3]);
                        if(model.type==PrimitiveType::Cylinder)expected[1]=1.0/model.coefficients[6];
                        // A 1 mrad normal-difference floor prevents numerical
                        // curvature on a plane from becoming a constant penalty.
                        cost+=2.0*(k-expected).norm()/(k.norm()+expected.norm()+.001/std::max(spacing,kEps));
                    }
                }
                if(cost<best[i]){best[i]=cost;labels[i]=static_cast<int>(m);}
            }
        }
        if(config.cylinder_boundary)for(std::size_t i=0;i<labels.size();++i)if(ambiguous[i] && best[i]>=1.)labels[i]=-1;
        if(!config.surface_redistribute)break;
        std::vector<int> support(models.size(),0);std::vector<std::vector<int>> owned(config.v9_lineage?models.size():0);
        for(std::size_t i=0;i<labels.size();++i)if(labels[i]>=0){++support[labels[i]];if(config.v9_lineage)owned[labels[i]].push_back(static_cast<int>(i));}
        const auto family=config.v9_lineage?v9_family_support(obs,models,owned,obs.energy_threshold):std::vector<std::size_t>{};
        int retire=-1;
        for(std::size_t m=0;m<models.size();++m) if(active[m] && (support[m]==0 || (config.v9_lineage?family[m]:static_cast<std::size_t>(support[m]))<static_cast<std::size_t>(config.min_points)) &&
            (retire<0 || support[m]<support[retire])) retire=static_cast<int>(m);
        if(retire<0)break;
        audit_event(audit,models[retire],"surface_retired",{},support[retire],"exclusive_support_below_minimum");
        active[retire]=0;++counts["surface:retired_and_recompeted"];
    }
    synchronize_surface_models(obs,config,models,labels,audit);
}

std::vector<Eigen::Vector2d> surface_curvatures(const Observations& obs,const SurfaceGraph& graph) {
    std::vector<Eigen::Vector2d> result(obs.points.size(),Eigen::Vector2d::Constant(std::numeric_limits<double>::quiet_NaN()));
    for(std::size_t i=0;i<obs.points.size();++i) {
        if(!obs.normal_valid[i])continue;
        const auto normal=obs.normals[i];const auto frame=perpendicular_frame(normal);
        Eigen::Matrix2d gram=Eigen::Matrix2d::Zero(),cross=Eigen::Matrix2d::Zero();int count=0;
        for(int e=graph.offsets[i];e<graph.offsets[i+1];++e) {
            const int j=graph.neighbors[e];if(!obs.normal_valid[j])continue;
            auto nj=obs.normals[j];if(normal.dot(nj)<0)nj=-nj;
            const auto delta=obs.points[j]-obs.points[i];const double length=delta.norm();if(length<=kEps)continue;
            Eigen::Vector2d x(delta.dot(frame.first),delta.dot(frame.second));
            Eigen::Vector2d y((nj-normal).dot(frame.first),(nj-normal).dot(frame.second));
            const double weight=1.0/(length*length);
            gram.noalias()+=weight*x*x.transpose();cross.noalias()+=weight*y*x.transpose();++count;
        }
        if(count<4)continue;
        Eigen::SelfAdjointEigenSolver<Eigen::Matrix2d> condition(gram);
        if(condition.info()!=Eigen::Success || condition.eigenvalues()[0]<.01*condition.eigenvalues()[1])continue;
        const Eigen::Matrix2d derivative=cross*gram.inverse();
        const Eigen::Matrix2d shape=.5*(derivative+derivative.transpose());
        Eigen::SelfAdjointEigenSolver<Eigen::Matrix2d> fit(shape);if(fit.info()!=Eigen::Success)continue;
        auto k=fit.eigenvalues().cwiseAbs().eval();if(k[0]>k[1])std::swap(k[0],k[1]);result[i]=k;
    }
    return result;
}

std::vector<std::vector<int>> induced_surface_components(const SurfaceGraph& graph,const std::vector<int>& labels,int wanted) {
    std::vector<unsigned char> seen(labels.size(),0);std::vector<std::vector<int>> components;
    for(std::size_t seed=0;seed<labels.size();++seed) {
        if(seen[seed] || labels[seed]!=wanted)continue;
        std::vector<int> queue{static_cast<int>(seed)};seen[seed]=1;
        for(std::size_t head=0;head<queue.size();++head) {
            const int i=queue[head];
            for(int e=graph.offsets[i];e<graph.offsets[i+1];++e) {
                const int j=graph.neighbors[e];if(seen[j] || labels[j]!=wanted)continue;
                seen[j]=1;queue.push_back(j);
            }
        }
        std::sort(queue.begin(),queue.end());components.push_back(std::move(queue));
    }
    return components;
}

void split_surface_support(const Observations& obs,const Config& config,const SurfaceGraph& graph,
                           std::vector<PrimitiveModel>& models,std::vector<int>& labels,
                           std::map<std::string,std::uint64_t>& counts,std::vector<CandidateAuditEntry>* audit=nullptr) {
    std::vector<PrimitiveModel> split;
    auto original_labels=labels;labels.assign(labels.size(),-1);
    for(std::size_t m=0;m<models.size();++m) {
        if(config.v9_lineage && models[m].points.size()>=static_cast<std::size_t>(config.min_points))v9_establish_lineage(models[m],m);
        auto components=config.v9_lineage?v9_coherent_support(obs,graph,models[m],models[m].points,obs.energy_threshold):
            induced_surface_components(graph,original_labels,static_cast<int>(m));
        if(components.size()>1)counts["surface:disconnected_supports"]+=components.size()-1;
        for(auto& support:components) {
            if(support.empty() || (support.size()<static_cast<std::size_t>(config.min_points) && !(config.v9_lineage && models[m].geometry_lineage))){audit_event(audit,models[m],"surface_component_rejected",{},static_cast<std::int64_t>(support.size()),"coherent_instance_support_below_minimum");continue;}
            auto model=diagnostic_model(models[m],true);model.points=std::move(support);
            const int id=static_cast<int>(split.size());for(int i:model.points)labels[i]=id;
            split.push_back(std::move(model));
        }
    }
    models=std::move(split);synchronize_surface_models(obs,config,models,labels,audit);
}

void rescue_surface_regions(Observations& obs,const Config& config,const SurfaceGraph& graph,double threshold,
                            std::vector<PrimitiveModel>& models,std::vector<int>& labels,
                            std::map<std::string,std::uint64_t>& counts) {
    auto components=induced_surface_components(graph,labels,-1);
    std::mt19937_64 rng(config.seed^0xd1b54a32d192ed03ULL);
    const double alignment=std::cos(config.normal_angle_deg*kPi/180.0);
    for(const auto& component:components) {
        if(component.size()<static_cast<std::size_t>(config.min_points))continue;
        ++counts["surface:rescue_regions"];
        std::vector<int> train,holdout;
        for(std::size_t j=0;j<component.size();++j)(j%4==0?holdout:train).push_back(component[j]);
        std::vector<Candidate> pool;
        Eigen::AlignedBox3d bounds;for(int i:component)bounds.extend(obs.points[i]);
        const double radius_bound=2.0*bounds.diagonal().norm();
        for(int attempt=0;attempt<600;++attempt) {
            const auto type=attempt%3==0?PrimitiveType::Plane:attempt%3==1?PrimitiveType::Sphere:PrimitiveType::Cylinder;
            const auto sample=sample_for_model(type,obs,train,rng);PrimitiveModel candidate;
            if(!model_from_sample(type,obs,sample,radius_bound,candidate))continue;
            evaluate_model(candidate,obs,train,.20*threshold,alignment);
            if(candidate.points.size()<static_cast<std::size_t>(.75*config.min_points))continue;
            PrimitiveModel fitted;
            if(!fit_surface_type(obs,candidate.points,type,threshold,fitted,config))continue;
            auto validation=diagnostic_model(fitted,true);
            evaluate_model(validation,obs,holdout,fitted.fit_threshold,alignment);
            if(validation.points.size()<static_cast<std::size_t>(std::max(12,config.min_points/8)))continue;
            // Holdout points never participate in minimal sampling or refitting.
            evaluate_model(fitted,obs,component,fitted.fit_threshold,alignment);
            if(fitted.points.size()<static_cast<std::size_t>(config.min_points))continue;
            fitted.proposal_source="residual_holdout_ransac";
            pool.push_back({std::move(fitted)});
            if(pool.size()>24)trim_pool(pool,12,true);
        }
        trim_pool(pool,12,true);
        counts["surface:rescue_candidates"]+=pool.size();
        for(auto& candidate:pool)models.push_back(std::move(candidate.model));
    }
    compete_surface_models(obs,config,models,labels,counts);
}

#include "surface_final_fit_v8.inc"
void refine_surface_instances_unchecked(Observations& obs, const Config& config, double threshold,
                              double spacing, std::vector<PrimitiveModel>& models,
                              std::vector<int>& labels, std::map<std::string, std::uint64_t>& counts,
                              std::vector<CandidateAuditEntry>* audit=nullptr) {
    auto graph_owner=obs.transaction_graph?obs.transaction_graph:std::make_shared<SurfaceGraph>(surface_graph(obs,spacing,config));
    if(config.v9_lineage)for(std::size_t m=0;m<models.size();++m)if(models[m].points.size()>=static_cast<std::size_t>(config.min_points))v9_establish_lineage(models[m],m);
    if(config.v9_lineage || config.v9_domains) {
        std::vector<const PrimitiveModel*> parents;for(const auto& model:models)parents.push_back(&model);
        if(const auto extended=v9_extend_parent_graph(obs,*graph_owner,parents,threshold))graph_owner=extended;
    }
    const auto& graph=*graph_owner;
    counts["surface:graph_allocated_bytes"]=sizeof(int)*(graph.component.capacity()+graph.offsets.capacity()+graph.neighbors.capacity());
    counts["surface:object_components"] = graph.count;
    // Partition every primitive by observed physical continuity. Normal jumps
    // do not split objects, so corners remain connected while empty gaps do not.
    std::map<std::pair<int, int>, std::vector<int>> groups;
    for (std::size_t i = 0; i < labels.size(); ++i) if (labels[i] >= 0)
        groups[{labels[i], graph.component[i]}].push_back(static_cast<int>(i));
    std::vector<SurfacePatch> patches;
    for (auto& group : groups) {
        if (group.second.size() < static_cast<std::size_t>(config.min_points) && !(config.v9_lineage && models[group.first.first].geometry_lineage)) {audit_event(audit,models[group.first.first],"surface_physical_component_rejected",{},static_cast<std::int64_t>(group.second.size()),"physical_instance_support_below_minimum");continue;}
        auto model = config.compact_memory?diagnostic_model(models[group.first.first],true):models[group.first.first];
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
        for (auto& patch : patches) {
            if (patch.model.points.size() < seed_minimum) {
                if(config.v9_lineage && patch.model.geometry_lineage) {
                    auto inherited=patch.model;
                    inherited.points.erase(std::remove_if(inherited.points.begin(),inherited.points.end(),[&](int i){return !legal_refit_point(obs,inherited,i,std::min(inherited.fit_threshold,.2*threshold));}),inherited.points.end());
                    if(!inherited.points.empty()){audit_event(audit,inherited,"v9_inherited_small_patch");fitted.push_back({std::move(inherited),patch.component});}
                }else audit_event(audit,patch.model,"surface_seed_rejected",{},-1,"support_below_seed_minimum",{{"required",static_cast<double>(seed_minimum)}});
                continue;
            }
            PrimitiveModel model;
            if(config.v9_lineage || config.v9_domains) {
                std::vector<PrimitiveModel> residuals;
                if(v9_fit_patch(obs,config,patch.model,threshold,model,audit,&residuals)) {
                    fitted.push_back({std::move(model),patch.component});
                    for(auto& residual:residuals)fitted.push_back({std::move(residual),patch.component,false});
                }
                else audit_event(audit,patch.model,"surface_refit_rejected",{},-1,"no_valid_new_or_old_support");
                continue;
            }
            if(config.exclusive_parameters) {
                if(v6_choose_parameters(obs,config,patch.model,threshold,model,audit)) {
                    model.points=std::move(patch.model.points);fitted.push_back({std::move(model),patch.component});
                } else audit_event(audit,patch.model,"c2_no_reliable_version");
                continue;
            }
            if(config.protect_surface_models) {
                std::vector<int> train,holdout;const auto sample=surface_subsample(patch.model.points);
                for(std::size_t j=0;j<sample.size();++j)(j%5==0?holdout:train).push_back(sample[j]);
                const bool fitted_ok=fit_surface_patch(obs,train,threshold,model,config);
                const double old_loss=validation_loss(obs,holdout,patch.model,.1*threshold);
                const double new_loss=fitted_ok?validation_loss(obs,holdout,model,.1*threshold):1.;
                // Keep both hypotheses when independently credible. Final legal
                // competition and support connectivity decide actual ownership.
                if(old_loss<1.) {
                    auto original=patch.model;original.proposal_source+="+protected_original";
                    fitted.push_back({std::move(original),patch.component});
                    audit_event(audit,patch.model,"b5_original_preserved");
                }
                if(fitted_ok && new_loss<=old_loss+1e-5) {
                    model.audit_id=patch.model.audit_id;model.points=patch.model.points;model.proposal_source="b5_validated_patch";
                    fitted.push_back({std::move(model),patch.component});audit_event(audit,fitted.back().model,"b5_refit_accepted");
                } else audit_event(audit,patch.model,"b5_refit_rollback");
                continue;
            }
            if (fit_surface_patch(obs, patch.model.points, threshold, model,config,audit,patch.model.audit_id)) {
                if(config.v9_equivalence || config.v9_competition || config.v9_pilot)v9_inherit(model,patch.model);
                model.audit_id=patch.model.audit_id;
                model.proposal_source = "surface_robust_refit";
                audit_event(audit,model,"surface_refitted");
                if (model.type != patch.model.type) ++counts["surface:reclassified"];
                fitted.push_back({std::move(model), patch.component});
            } else audit_event(audit,patch.model,"surface_refit_rejected");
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
                    if (fit_surface_patch(obs, piece.second, threshold, model,config)) {
                        model.proposal_source = "surface_region";
                        fitted.push_back({std::move(model), piece.first}); ++accepted;
                    }
                }
                if (accepted >= 96) break;
            }
            counts["surface:region_patches"] = accepted;
        }
        patches = std::move(fitted);
        if(!config.stage_trace_prefix.empty()){std::vector<const PrimitiveModel*> ptr;for(const auto& patch:patches)ptr.push_back(&patch.model);v6_trace_models(config,"surface_fitted",ptr);}
        std::vector<int> visited(obs.points.size(), 0);
        int epoch = 0;
        for (int pass = 0; pass < 2; ++pass) {
            for (auto& patch : patches) {
                if(!patch.grow)continue;
                if(config.v9_domains)v9_grow_patch(obs,config,graph,patch,threshold,audit);
                else grow_surface_patch(obs, graph, patch, visited, ++epoch);
            }
            if(!config.stage_trace_prefix.empty()){std::vector<const PrimitiveModel*> ptr;for(const auto& patch:patches)ptr.push_back(&patch.model);v6_trace_models(config,"surface_grow_"+std::to_string(pass),ptr);}
            // Shared spatial support is positive evidence of a fragmented
            // explanation. Each source patch must independently fit the union.
            for (std::size_t a = 0; a < patches.size(); ++a) {
                if (patches[a].model.points.empty()) continue;
                for (std::size_t b = a + 1; b < patches.size(); ++b) {
                    if (!patches[a].grow || !patches[b].grow || patches[b].model.points.empty() || patches[a].component != patches[b].component ||
                        !compatible_surface_parameters(patches[a].model, patches[b].model)) continue;
                    const auto& ap = patches[a].model.points; const auto& bp = patches[b].model.points;
                    std::vector<int> overlap;
                    std::set_intersection(ap.begin(), ap.end(), bp.begin(), bp.end(), std::back_inserter(overlap));
                    if (overlap.size() < std::max<std::size_t>(12, std::min(ap.size(), bp.size()) / 10)) continue;
                    std::vector<int> joined;
                    std::set_union(ap.begin(), ap.end(), bp.begin(), bp.end(), std::back_inserter(joined));
                    PrimitiveModel trial;
                    if (!fit_surface_type(obs, joined, patches[a].model.type, threshold, trial,config)) continue;
                    bool safe = true;
                    for (const auto* source : {&ap, &bp}) {
                        std::vector<double> errors;
                        for (int i : surface_subsample(*source)) errors.push_back(residual(trial, obs.points[i]));
                        if (surface_quantile(errors, 0.95) > trial.fit_threshold) safe = false;
                    }
                    if (!safe) continue;
                    trial.audit_id=patches[a].model.audit_id;
                    if(config.v9_lineage || config.v9_domains || config.v9_equivalence || config.v9_competition || config.v9_pilot)v9_inherit(trial,patches[a].model);
                    if(trial.support_domain || config.v9_domains)trial.support_domain=v9_domain(trial,v6_spatial_sample(obs,trial.points),trial.points);
                    trial.proposal_source = "surface_transactional_merge";
                    audit_event(audit,trial,"surface_merged");
                    audit_event(audit,patches[b].model,"surface_merged_into",{},trial.audit_id,"validated_union");
                    patches[a].model = std::move(trial);
                    std::vector<int>().swap(patches[b].model.points); ++counts["surface:merged"];
                }
            }
        }
    }
    models.clear();
    for (auto& patch : patches) {
        if (patch.model.points.empty() || (patch.model.points.size() < static_cast<std::size_t>(config.min_points) && !(config.v9_lineage && patch.model.geometry_lineage))) {audit_event(audit,patch.model,"surface_final_support_rejected",{},static_cast<std::int64_t>(patch.model.points.size()),"support_below_minimum");continue;}
        models.push_back(std::move(patch.model));
    }
    if(config.v7_equivalence)v7_equivalent_models(obs,config,threshold,graph,models,counts,audit);
    if(config.v9_equivalence)v9_equivalent_instances(obs,config,graph,threshold,models,audit);
    std::vector<Eigen::Vector2d> curvature;
    if(config.surface_soft_boundary)curvature=surface_curvatures(obs,graph);
    if(!config.stage_trace_prefix.empty()){std::vector<const PrimitiveModel*> ptr;for(const auto& model:models)ptr.push_back(&model);v6_trace_models(config,"surface_merged",ptr);}
    compete_surface_models(obs,config,models,labels,counts,config.surface_soft_boundary?&curvature:nullptr,spacing,audit);
    v6_trace_state(obs,config,"surface_competed",models,labels);
    if(config.surface_connectivity)split_surface_support(obs,config,graph,models,labels,counts,audit);
    if(config.surface_rescue)rescue_surface_regions(obs,config,graph,threshold,models,labels,counts);
    if(config.v8_final_fit)v8_final_fit(obs,config,threshold,models,counts);
    for(const auto& model:models)audit_event(audit,model,"final");
    counts["surface:final_models"] = models.size();
}
