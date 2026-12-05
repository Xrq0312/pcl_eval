// Finite observed domains and lineage-aware support handling.
void v9_establish_lineage(PrimitiveModel&,std::size_t);
void v9_inherit(PrimitiveModel& model,const PrimitiveModel& original) {
    model.audit_id=original.audit_id;model.lineage_id=original.lineage_id;
    model.parent_model=original.parent_model;model.ancestor_ids=original.ancestor_ids;
    model.proposal_seeds=original.proposal_seeds;model.support_domain=original.support_domain;
    model.geometry_lineage=original.geometry_lineage;
    if(model.geometry_lineage && model.geometry_lineage->type!=model.type) {
        model.geometry_lineage.reset();v9_establish_lineage(model,static_cast<std::size_t>(std::max(0,original.audit_id)));
    }
    model.local_scope=original.local_scope;model.scope_center=original.scope_center;model.scope_radius=original.scope_radius;
}

std::shared_ptr<const SupportDomain> v9_domain(const PrimitiveModel& model,std::vector<int> core,std::vector<int> points) {
    auto domain=std::make_shared<SupportDomain>();
    std::sort(core.begin(),core.end());core.erase(std::unique(core.begin(),core.end()),core.end());
    std::sort(points.begin(),points.end());points.erase(std::unique(points.begin(),points.end()),points.end());
    std::set_intersection(core.begin(),core.end(),points.begin(),points.end(),std::back_inserter(domain->core));
    domain->points=std::move(points);
    std::uint64_t h=1469598103934665603ULL^static_cast<std::uint64_t>(model.lineage_id);
    for(int i:domain->points){h^=static_cast<std::uint64_t>(i)+1;h*=1099511628211ULL;}
    h^=0xffffffffffffffffULL;
    for(int i:domain->core){h^=static_cast<std::uint64_t>(i)+1;h*=1099511628211ULL;}
    domain->id=h?h:1;return domain;
}

void v9_establish_lineage(PrimitiveModel& model,std::size_t fallback_id) {
    if(model.geometry_lineage)return;
    auto lineage=std::make_shared<GeometryLineage>();
    std::uint64_t id=model.lineage_id>=0?static_cast<std::uint64_t>(model.lineage_id)+1:
        std::numeric_limits<std::uint64_t>::max()-fallback_id;
    for(double coefficient:model.coefficients){std::uint64_t bits=0;std::memcpy(&bits,&coefficient,sizeof(bits));id^=bits;id*=1099511628211ULL;}
    std::uint64_t gate_bits=0;std::memcpy(&gate_bits,&model.fit_threshold,sizeof(gate_bits));id^=gate_bits;id*=1099511628211ULL;
    id^=static_cast<std::uint64_t>(model.type)+1;lineage->id=id?id:1;
    lineage->type=model.type;lineage->coefficients=model.coefficients;lineage->fit_threshold=model.fit_threshold;
    model.geometry_lineage=std::move(lineage);
}

// Geometric evidence belongs to a validated parent family, while each child
// retains its own spatial extent and exclusive label. Parameter coincidence
// between unrelated parents never supplies shared minimum-support evidence.
std::vector<std::size_t> v9_family_support(const Observations& obs,const std::vector<PrimitiveModel>& models,
                                          const std::vector<std::vector<int>>& supports,double threshold) {
    std::vector<std::size_t> sizes(models.size(),0);std::vector<std::uint64_t> family(models.size(),0);
    std::map<std::uint64_t,std::size_t> totals;
    if(!(threshold>0))for(const auto& m:models)threshold=std::max(threshold,5.*m.fit_threshold);
    for(std::size_t m=0;m<models.size();++m) {
        sizes[m]=supports[m].size();const auto& parent=models[m].geometry_lineage;
        if(!parent || parent->type!=models[m].type || supports[m].empty())continue;
        PrimitiveModel inherited;inherited.type=parent->type;inherited.coefficients=parent->coefficients;inherited.fit_threshold=parent->fit_threshold;
        const auto sample=v6_spatial_sample(obs,supports[m]);bool consistent=true;
        for(int i:sample)if(std::abs(signed_geometric_residual(inherited,obs.points[i])-signed_geometric_residual(models[m],obs.points[i]))>.1*threshold ||
                           1.-std::abs(v7_prediction_normal(inherited,obs.points[i]).dot(v7_prediction_normal(models[m],obs.points[i])))>1.-std::cos(.03)) {consistent=false;break;}
        if(!consistent)continue;
        family[m]=parent->id;
        const double gate=std::min(parent->fit_threshold,.2*threshold);
        for(int i:supports[m])if(std::isfinite(residual(inherited,obs.points[i])) && residual(inherited,obs.points[i])<=gate)++totals[parent->id];
    }
    for(std::size_t m=0;m<models.size();++m)if(family[m])sizes[m]=std::max(sizes[m],totals[family[m]]);
    return sizes;
}

bool v9_clear_edge(const Observations& obs,const PrimitiveModel& model,int a,int b,double threshold) {
    const double wa=obs.normal_reliability.empty()?(obs.normal_valid[a]?1.:0.):obs.normal_reliability[a];
    const double wb=obs.normal_reliability.empty()?(obs.normal_valid[b]?1.:0.):obs.normal_reliability[b];
    if(wa>=.5 && wb>=.5 && std::abs(obs.normals[a].dot(obs.normals[b]))<std::cos(25.*kPi/180.))return false;
    const double noise=obs.input_noise.empty()?.025*threshold:std::max(static_cast<double>(obs.input_noise[a]),static_cast<double>(obs.input_noise[b]));
    return std::abs(signed_geometric_residual(model,obs.points[a])-signed_geometric_residual(model,obs.points[b]))<=std::max(4.*noise,.025*threshold);
}

// A grazing range image can sample one direction hundreds of times more
// coarsely than the other. Recover only image-adjacent links witnessed by the
// SAME established parent and by neighboring 3-D steps in that direction.
// Different parents and unsupported/depth-gap links never acquire an edge.
std::shared_ptr<SurfaceGraph> v9_extend_parent_graph(const Observations& obs,const SurfaceGraph& base,
                                                    const std::vector<const PrimitiveModel*>& models,double threshold) {
    if(obs.grid_width<=0 || obs.grid_height<=0 || base.count<=1 || models.empty())return {};
    std::vector<int> owner(obs.points.size(),-1);
    for(std::size_t m=0;m<models.size();++m)for(int i:models[m]->points)owner[i]=owner[i]==-1?static_cast<int>(m):-2;
    const int w=obs.grid_width,h=obs.grid_height;
    auto at=[&](int x,int y){return x<0 || x>=w || y<0 || y>=h?-1:obs.pixel_to_point[y*w+x];};
    std::vector<std::pair<int,int>> extra;
    for(int y=0;y<h;++y)for(int x=0;x<w;++x) {
        const int a=at(x,y);if(a<0 || owner[a]<0)continue;
        const auto& model=*models[owner[a]];
        for(const auto direction:{std::pair<int,int>{1,0},{0,1}}) {
            const int dx=direction.first,dy=direction.second,b=at(x+dx,y+dy);
            if(b<0 || owner[b]!=owner[a] || base.component[a]==base.component[b] ||
               !legal_refit_point(obs,model,a,model.fit_threshold) || !legal_refit_point(obs,model,b,model.fit_threshold) || !v9_clear_edge(obs,model,a,b,threshold))continue;
            double reference=std::numeric_limits<double>::infinity();
            for(const auto pair:{std::pair<int,int>{at(x-dx,y-dy),a},{b,at(x+2*dx,y+2*dy)}}) {
                const int u=pair.first,v=pair.second;
                if(u<0 || v<0 || owner[u]!=owner[a] || owner[v]!=owner[a] ||
                   !legal_refit_point(obs,model,u,model.fit_threshold) || !legal_refit_point(obs,model,v,model.fit_threshold) || !v9_clear_edge(obs,model,u,v,threshold))continue;
                const double distance=(obs.points[u]-obs.points[v]).norm();if(distance>kEps)reference=std::min(reference,distance);
            }
            if(std::isfinite(reference) && (obs.points[a]-obs.points[b]).norm()<=4.*reference)extra.emplace_back(a,b);
        }
    }
    if(extra.empty())return {};
    auto result=std::make_shared<SurfaceGraph>();result->offsets.resize(base.offsets.size());
    for(std::size_t i=0;i<obs.points.size();++i)result->offsets[i+1]=base.offsets[i+1]-base.offsets[i];
    for(const auto& edge:extra){++result->offsets[edge.first+1];++result->offsets[edge.second+1];}
    std::partial_sum(result->offsets.begin(),result->offsets.end(),result->offsets.begin());
    result->neighbors.resize(result->offsets.back());auto cursor=result->offsets;
    for(std::size_t i=0;i<obs.points.size();++i)for(int e=base.offsets[i];e<base.offsets[i+1];++e)result->neighbors[cursor[i]++]=base.neighbors[e];
    std::vector<int> parent(base.count);std::iota(parent.begin(),parent.end(),0);
    auto root=[&](int a){while(parent[a]!=a){parent[a]=parent[parent[a]];a=parent[a];}return a;};
    for(const auto& edge:extra) {
        result->neighbors[cursor[edge.first]++]=edge.second;result->neighbors[cursor[edge.second]++]=edge.first;
        const int a=root(base.component[edge.first]),b=root(base.component[edge.second]);if(a!=b)parent[std::max(a,b)]=std::min(a,b);
    }
    std::vector<int> remap(base.count,-1);result->component.resize(obs.points.size());
    for(std::size_t i=0;i<obs.points.size();++i){const int r=root(base.component[i]);if(remap[r]<0)remap[r]=result->count++;result->component[i]=remap[r];}
    return result;
}

// Connectivity may pass through legal, currently unassigned points. Splitting
// exclusive labels alone would turn interleaved owners into hundreds of strips.
std::vector<std::vector<int>> v9_coherent_support(const Observations& obs,const SurfaceGraph& graph,
                                                const PrimitiveModel& model,const std::vector<int>& support,double threshold) {
    std::vector<unsigned char> marked(obs.points.size(),0),seen(obs.points.size(),0);
    for(int i:support)marked[i]=1;
    std::vector<std::vector<int>> parts;
    for(int seed:support)if(!seen[seed]) {
        std::vector<int> queue{seed},part;seen[seed]=1;
        for(std::size_t head=0;head<queue.size();++head) {
            const int i=queue[head];if(marked[i])part.push_back(i);
            for(int e=graph.offsets[i];e<graph.offsets[i+1];++e) {
                const int j=graph.neighbors[e];if(seen[j] || !legal_refit_point(obs,model,j,model.fit_threshold) || !v9_clear_edge(obs,model,i,j,threshold))continue;
                seen[j]=1;queue.push_back(j);
            }
        }
        std::sort(part.begin(),part.end());if(!part.empty())parts.push_back(std::move(part));
    }
    return parts;
}

void v9_bound_candidate(Observations& obs,const Config& config,double threshold,double spacing,
                        PrimitiveModel& model,std::vector<CandidateAuditEntry>* audit) {
    if(!obs.transaction_graph)obs.transaction_graph=std::make_shared<SurfaceGraph>(surface_graph(obs,spacing,config));
    const auto extended=v9_extend_parent_graph(obs,*obs.transaction_graph,{&model},threshold);
    const auto& graph=extended?*extended:*obs.transaction_graph;
    std::vector<unsigned char> legal(obs.points.size(),0),seen(obs.points.size(),0);
    for(int i:model.points)legal[i]=1;
    std::vector<int> best;int best_votes=-1;
    for(int seed:model.points)if(!seen[seed]) {
        std::vector<int> queue{seed};seen[seed]=1;int votes=0;
        for(std::size_t head=0;head<queue.size();++head) {
            const int i=queue[head];votes+=std::find(model.proposal_seeds.begin(),model.proposal_seeds.end(),i)!=model.proposal_seeds.end();
            for(int e=graph.offsets[i];e<graph.offsets[i+1];++e) {
                const int j=graph.neighbors[e];if(!legal[j] || seen[j] || !v9_clear_edge(obs,model,i,j,threshold))continue;
                seen[j]=1;queue.push_back(j);
            }
        }
        if(votes>best_votes || (votes==best_votes && queue.size()>best.size())){best_votes=votes;best=std::move(queue);}
    }
    std::sort(best.begin(),best.end());std::vector<int> core;
    for(int i:best) {
        const double w=obs.normal_reliability.empty()?1.:obs.normal_reliability[i];
        if(residual(model,obs.points[i])<=std::min(.2*threshold,.5*model.fit_threshold) &&
           (!obs.normal_valid[i] || (w>=.5 && normal_alignment(model,obs.points[i],obs.normals[i])>=std::cos(config.normal_angle_deg*kPi/180.))))core.push_back(i);
    }
    if(core.size()<12)core=best;
    const auto fitted_core=v6_spatial_sample(obs,core);
    model.points=best;model.support_domain=v9_domain(model,fitted_core,std::move(best));
    evaluate_model(model,obs,model.support_domain->points,model.fit_threshold,std::cos(config.normal_angle_deg*kPi/180.));
    v9_prediction_evidence(obs,model,core,threshold);
    audit_event(audit,model,"v9_domain_bounded",{},static_cast<std::int64_t>(model.points.size()),{},{{"core",static_cast<double>(core.size())}});
}

bool v9_fit_patch(const Observations& obs,const Config& config,const PrimitiveModel& original,
                   double threshold,PrimitiveModel& result,std::vector<CandidateAuditEntry>* audit,
                   std::vector<PrimitiveModel>* residual_models=nullptr) {
    const auto& points=original.points;
    const auto fit_points=config.v9_domains && original.support_domain && original.support_domain->core.size()>=12?
        original.support_domain->core:points;
    const double gate=std::min(original.fit_threshold,.2*threshold);
    const bool inherited_geometry=config.v9_lineage && static_cast<bool>(original.geometry_lineage);
    auto loss=[&](const PrimitiveModel& model,const std::vector<int>& ids) {
        std::vector<double> errors;errors.reserve(ids.size());
        for(int i:ids){const double r=residual(model,obs.points[i])/std::max(.3*threshold,kEps);errors.push_back(std::min(1.,r*r));}
        std::sort(errors.begin(),errors.end());
        const auto n=std::max<std::size_t>(1,errors.size()*4/5);
        return errors.empty()?1.:std::accumulate(errors.begin(),errors.begin()+n,0.)/n;
    };
    // A change of type must not erase the old model's independently supported
    // remainder. Its finite domain is frozen so it cannot grow back over the
    // newly fitted face during this refinement transaction.
    auto preserve_remainder=[&](const PrimitiveModel& primary) {
        if(!residual_models || primary.type==original.type || !finite_coefficients(original))return;
        auto remainder=diagnostic_model(original,true);
        for(int i:points)if(!std::binary_search(primary.points.begin(),primary.points.end(),i) &&
            legal_refit_point(obs,original,i,gate))remainder.points.push_back(i);
        if(remainder.points.empty() || (remainder.points.size()<static_cast<std::size_t>(config.min_points) && !inherited_geometry))return;
        auto retry=diagnostic_model(original,true);std::string reason;
        const auto sample=v6_spatial_sample(obs,remainder.points);
        if(remainder.points.size()>=static_cast<std::size_t>(config.min_points) && refit_model(obs,sample,retry,&reason) && finite_coefficients(retry) &&
           std::all_of(remainder.points.begin(),remainder.points.end(),[&](int i){return legal_refit_point(obs,retry,i,gate);}) &&
           loss(retry,sample)<=loss(original,sample)+1e-5) {
            remainder.coefficients=std::move(retry.coefficients);remainder.geometry_lineage.reset();
        }else if(remainder.points.size()>=static_cast<std::size_t>(config.min_points))audit_event(audit,remainder,"v9_remainder_refit_failed",{},-1,reason.empty()?"remainder_validation":reason);
        remainder.support_domain=v9_domain(remainder,sample,remainder.points);
        v9_establish_lineage(remainder,static_cast<std::size_t>(std::max(0,original.audit_id)));
        v9_prediction_evidence(obs,remainder,remainder.points,threshold);
        audit_event(audit,remainder,"v9_residual_model_retained",{},-1,"bounded_old_support_outside_new_type");
        residual_models->push_back(std::move(remainder));
    };
    PrimitiveModel fitted,alternative;bool has_alternative=false;
    std::set<PrimitiveType> fitted_types;
    if(fit_surface_patch(obs,fit_points,threshold,fitted,config,audit,original.audit_id,&fitted_types)) {
        v9_inherit(fitted,original);fitted.points.clear();
        for(int i:points)if(legal_refit_point(obs,fitted,i,fitted.fit_threshold))fitted.points.push_back(i);
        if(fitted.points.size()>=12) {
            fitted.support_domain=v9_domain(fitted,v6_spatial_sample(obs,fitted.points),fitted.points);
            if(original.type!=PrimitiveType::Plane && fitted.type!=original.type && !fitted_types.count(original.type)) {
                alternative=std::move(fitted);has_alternative=true;
                audit_event(audit,alternative,"v9_validated_type_alternative",{},-1,"original_curved_refit_failed");
                audit_event(audit,original,"v9_check_old_before_type_change",{},-1,"original_curved_refit_failed");
            }else {
                result=std::move(fitted);v9_prediction_evidence(obs,result,result.points,threshold);preserve_remainder(result);
                audit_event(audit,result,"v9_patch_refitted");return true;
            }
        }
        else audit_event(audit,fitted,"v9_patch_refit_validation_rejected",{},static_cast<std::int64_t>(fitted.points.size()),"legal_seed_support_below_twelve");
    }
    if(!finite_coefficients(original)){if(has_alternative){result=std::move(alternative);return true;}return false;}
    auto retained=diagnostic_model(original,true);std::vector<int> legal;
    for(int i:points)if(legal_refit_point(obs,original,i,gate))legal.push_back(i);
    if(legal.empty() || (legal.size()<static_cast<std::size_t>(config.min_points) && !inherited_geometry)) {
        audit_event(audit,original,"v9_old_model_rejected",{},static_cast<std::int64_t>(legal.size()),"legal_support_below_minimum");
        if(has_alternative){result=std::move(alternative);v9_prediction_evidence(obs,result,result.points,threshold);preserve_remainder(result);audit_event(audit,result,"v9_alternative_after_old_rejection");return true;}
        return false;
    }
    if(legal.size()!=points.size() && legal.size()>=static_cast<std::size_t>(config.min_points)) {
        auto retry=diagnostic_model(original,true);std::string reason;
        const auto sample=v6_spatial_sample(obs,legal);
        if(refit_model(obs,sample,retry,&reason) && finite_coefficients(retry) &&
           std::all_of(legal.begin(),legal.end(),[&](int i){return legal_refit_point(obs,retry,i,gate);})) {
            retained.coefficients=std::move(retry.coefficients);retained.geometry_lineage.reset();
            v9_establish_lineage(retained,static_cast<std::size_t>(std::max(0,original.audit_id)));audit_event(audit,retained,"v9_trimmed_refit");
        }else audit_event(audit,original,"v9_trimmed_refit_failed",{},-1,reason.empty()?"trimmed_support_validation":reason);
        audit_event(audit,retained,"v9_support_trimmed",{},static_cast<std::int64_t>(legal.size()));
    }
    else if(legal.size()!=points.size())audit_event(audit,retained,"v9_support_trimmed",{},static_cast<std::int64_t>(legal.size()),"inherited_parameters_pending_family_support_check");
    retained.points=std::move(legal);retained.fit_threshold=original.fit_threshold;
    if(config.v9_domains)retained.support_domain=v9_domain(retained,v6_spatial_sample(obs,retained.points),retained.points);
    v9_prediction_evidence(obs,retained,retained.points,threshold);
    if(has_alternative) {
        const auto sampled=v6_spatial_sample(obs,alternative.points);std::vector<int> train,holdout;
        for(std::size_t j=0;j<sampled.size();++j)(j%5==0?holdout:train).push_back(sampled[j]);
        PrimitiveModel comparison;std::string reason;
        if(train.size()>=12 && holdout.size()>=6 && fit_surface_type(obs,train,alternative.type,threshold,comparison,config,&reason)) {
            const double old_loss=loss(retained,holdout),new_loss=loss(comparison,holdout);
            const auto dof=[](PrimitiveType type){return type==PrimitiveType::Plane?3:type==PrimitiveType::Sphere?4:5;};
            const bool keep_old=old_loss+1e-5<new_loss ||
                (std::abs(old_loss-new_loss)<=1e-5 && (retained.curvature_identifiable || dof(retained.type)<=dof(alternative.type)));
            if(!keep_old) {
                if(!retained.support_domain)retained.support_domain=v9_domain(retained,v6_spatial_sample(obs,retained.points),retained.points);
                audit_event(audit,retained,"v9_curved_alternative_retained",{},-1,"better_validated_type_available",{{"old_loss",old_loss},{"new_loss",new_loss},{"tolerance",1e-5}});
                result=std::move(alternative);result.geometry_lineage.reset();v9_establish_lineage(result,static_cast<std::size_t>(std::max(0,original.audit_id)));
                v9_prediction_evidence(obs,result,result.points,threshold);preserve_remainder(result);
                audit_event(audit,result,"v9_validated_type_selected");return true;
            }
            audit_event(audit,retained,"v9_old_type_validation_passed",{},-1,{},{{"old_loss",old_loss},{"new_loss",new_loss}});
        }else {
            audit_event(audit,retained,"v9_type_validation_unavailable",{},-1,reason.empty()?"insufficient_independent_support":reason);
        }
    }
    result=std::move(retained);
    audit_event(audit,result,"v9_old_model_preserved");return true;
}

void v9_grow_patch(const Observations& obs,const Config& config,const SurfaceGraph& graph,
                    SurfacePatch& patch,double threshold,std::vector<CandidateAuditEntry>* audit) {
    const auto original=patch.model.points;
    std::vector<unsigned char> seen(obs.points.size(),0);std::vector<int> queue;
    auto admit=[&](int i,int from) {
        if(seen[i] || graph.component[i]!=patch.component)return;
        const double r=residual(patch.model,obs.points[i]);if(!std::isfinite(r) || r>patch.model.fit_threshold)return;
        if(patch.model.local_scope && (obs.points[i]-patch.model.scope_center).norm()>patch.model.scope_radius)return;
        const double w=obs.normal_reliability.empty()?0.:obs.normal_reliability[i];
        if(w>=.5 && normal_alignment(patch.model,obs.points[i],obs.normals[i])<std::cos(config.normal_angle_deg*kPi/180.))return;
        if(from>=0 && !v9_clear_edge(obs,patch.model,from,i,threshold))return;
        seen[i]=1;
        queue.push_back(i);
    };
    for(int i:original)admit(i,-1);
    for(std::size_t head=0;head<queue.size();++head)for(int e=graph.offsets[queue[head]];e<graph.offsets[queue[head]+1];++e)admit(graph.neighbors[e],queue[head]);
    std::sort(queue.begin(),queue.end());
    // Growth is a support transaction: validate the complete addition set,
    // including boundary normals, before replacing the immutable domain.
    std::vector<int> additions;std::set_difference(queue.begin(),queue.end(),original.begin(),original.end(),std::back_inserter(additions));
    const auto sample=v6_spatial_sample(obs,additions);std::size_t bad=0;
    for(int i:sample)if(residual(patch.model,obs.points[i])>.8*patch.model.fit_threshold)++bad;
    if(!sample.empty() && bad>.2*sample.size()) {
        audit_event(audit,patch.model,"v9_growth_rollback",{},static_cast<std::int64_t>(additions.size()),"added_support_residual_tail");return;
    }
    patch.model.points=std::move(queue);
    const auto core=patch.model.support_domain?patch.model.support_domain->core:v6_spatial_sample(obs,original);
    patch.model.support_domain=v9_domain(patch.model,core,patch.model.points);
    audit_event(audit,patch.model,"v9_growth_committed",{},static_cast<std::int64_t>(additions.size()));
}

void v9_equivalent_instances(const Observations& obs,const Config& config,const SurfaceGraph& graph,
                              double threshold,std::vector<PrimitiveModel>& models,
                              std::vector<CandidateAuditEntry>* audit) {
    std::stable_sort(models.begin(),models.end(),[](const PrimitiveModel& a,const PrimitiveModel& b) {
        if(a.type!=b.type)return static_cast<int>(a.type)<static_cast<int>(b.type);
        if(a.coefficients!=b.coefficients)return a.coefficients<b.coefficients;
        if(a.points!=b.points)return a.points<b.points;
        return a.audit_id<b.audit_id;
    });
    std::vector<unsigned char> used(models.size(),0);std::vector<PrimitiveModel> result;
    for(std::size_t a=0;a<models.size();++a)if(!used[a]) {
        auto representative=models[a];std::vector<const PrimitiveModel*> members{&models[a]};used[a]=1;
        for(std::size_t b=a+1;b<models.size();++b)if(!used[b] && models[b].type==representative.type) {
            const auto& next=models[b];std::vector<int> overlap;
            std::set_intersection(representative.points.begin(),representative.points.end(),next.points.begin(),next.points.end(),std::back_inserter(overlap));
            if(overlap.size()<24 || overlap.size()<.6*std::min(representative.points.size(),next.points.size()))continue;
            auto proposed=members;proposed.push_back(&next);std::vector<int> joined;
            std::set_union(representative.points.begin(),representative.points.end(),next.points.begin(),next.points.end(),std::back_inserter(joined));
            PrimitiveModel trial;std::string reason;
            if(!fit_surface_type(obs,joined,representative.type,threshold,trial,config,&reason)) {
                audit_event(audit,next,"v9_equivalence_rejected",{},representative.audit_id,reason);continue;
            }
            const double noise=.1*threshold;bool safe=true;
            for(const auto* member:proposed) {
                const auto sample=member->support_domain?member->support_domain->core:v6_spatial_sample(obs,member->points);
                for(int i:sample) {
                    const double r=residual(trial,obs.points[i]);
                    if(r>std::min(member->fit_threshold,trial.fit_threshold) || r>residual(*member,obs.points[i])+noise ||
                       1.-std::abs(v7_prediction_normal(trial,obs.points[i]).dot(v7_prediction_normal(*member,obs.points[i])))>1.-std::cos(.03)) {safe=false;break;}
                }
                if(!safe)break;
            }
            // Every enlargement is checked against every original member,
            // rather than accepting the transitive closure of pair relations.
            if(!safe || v9_coherent_support(obs,graph,trial,joined,threshold).size()!=1) {
                audit_event(audit,next,"v9_equivalence_rejected",{},representative.audit_id,safe?"disconnected_visible_domain":"group_core_inconsistent");continue;
            }
            v9_inherit(trial,representative);trial.points=std::move(joined);
            trial.ancestor_ids.push_back(next.audit_id);
            trial.ancestor_ids.insert(trial.ancestor_ids.end(),next.ancestor_ids.begin(),next.ancestor_ids.end());
            std::sort(trial.ancestor_ids.begin(),trial.ancestor_ids.end());trial.ancestor_ids.erase(std::unique(trial.ancestor_ids.begin(),trial.ancestor_ids.end()),trial.ancestor_ids.end());
            trial.support_domain=v9_domain(trial,v6_spatial_sample(obs,trial.points),trial.points);
            if(trial.points.size()>=static_cast<std::size_t>(config.min_points)) {
                trial.geometry_lineage.reset();v9_establish_lineage(trial,static_cast<std::size_t>(std::max(0,trial.audit_id)));
            }
            v9_prediction_evidence(obs,trial,trial.points,threshold);
            audit_event(audit,next,"v9_equivalence_merged",{},representative.audit_id,{},{{"members",static_cast<double>(proposed.size())}});
            representative=std::move(trial);members=std::move(proposed);used[b]=1;
        }
        result.push_back(std::move(representative));
    }
    models=std::move(result);
}
