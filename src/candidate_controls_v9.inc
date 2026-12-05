// Shared input-only evidence. No model-specific fitting gate is a loss scale.
void v9_prepare_evidence(Observations& obs,const Config& config,double threshold) {
    obs.v9_soft_normals=config.v9_domains;
    if(!(config.v9_domains || config.v9_selection || config.v9_competition || config.v9_equivalence))return;
    obs.normal_reliability.assign(obs.points.size(),0.f);
    v6_estimate_noise(obs,threshold);
    std::vector<int> near;std::vector<float> distances;
    for(std::size_t i=0;i<obs.points.size();++i) {
        if(!obs.normal_valid[i])continue;
        const int count=obs.tree.nearestKSearch(static_cast<int>(i),24,near,distances);
        Eigen::Vector3d normals[2];double reliability=1.;bool valid=true;
        for(int level=0;level<2;++level) {
            const int n=std::min(count,level?24:12);if(n<6){valid=false;break;}
            Eigen::Vector3d mean=Eigen::Vector3d::Zero();for(int j=0;j<n;++j)mean+=obs.points[near[j]];mean/=n;
            Eigen::Matrix3d scatter=Eigen::Matrix3d::Zero();
            for(int j=0;j<n;++j){const auto d=(obs.points[near[j]]-mean).eval();scatter.noalias()+=d*d.transpose();}
            Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(scatter);
            if(eig.info()!=Eigen::Success || eig.eigenvalues()[1]<=kEps){valid=false;break;}
            normals[level]=eig.eigenvectors().col(0);
            reliability=std::min(reliability,std::clamp(1.-eig.eigenvalues()[0]/eig.eigenvalues()[1],0.,1.));
        }
        if(valid)obs.normal_reliability[i]=static_cast<float>(reliability*std::abs(normals[0].dot(normals[1]))*std::abs(normals[0].dot(obs.normals[i])));
    }
}

double v9_point_cost(const Observations& obs,const PrimitiveModel& model,int i,double threshold,double alignment) {
    if(!v9_domain_contains(model,i) || !legal_refit_point(obs,model,i,model.fit_threshold))return std::numeric_limits<double>::infinity();
    const double weight=obs.normal_reliability.empty()?(obs.normal_valid[i]?1.:0.):obs.normal_reliability[i];
    const double a=obs.normal_valid[i]?normal_alignment(model,obs.points[i],obs.normals[i]):1.;
    if(weight>=.5 && a<alignment)return std::numeric_limits<double>::infinity();
    const double sigma=obs.input_noise.empty()?.1*threshold:std::max(static_cast<double>(obs.input_noise[i]),.01*threshold);
    const double variance=std::max(0.,model.prediction_variance),base=sigma*sigma;
    const double r=residual(model,obs.points[i]);
    // Proper variance penalty prevents broad/uncertain models winning merely
    // by inflating a denominator. Weak analytic parameters are not zero variance.
    return .5*r*r/(base+variance)+.5*std::log1p(variance/base)+.2*weight*(1.-a);
}

void v9_prediction_evidence(const Observations& obs,PrimitiveModel& model,const std::vector<int>& support,double threshold) {
    const auto sample=v6_spatial_sample(obs,support);std::vector<double> errors;
    for(int i:sample)errors.push_back(residual(model,obs.points[i]));
    if(!errors.empty()) {
        const auto middle=errors.begin()+errors.size()/2;std::nth_element(errors.begin(),middle,errors.end());
        model.prediction_variance=std::pow(std::min(*middle,.2*threshold),2);
    }
    model.curvature_identifiable=model.type==PrimitiveType::Plane || geometry_is_observable(model,obs,sample,threshold);
    if(model.type!=PrimitiveType::Plane && model.curvature_identifiable)model.curvature_identifiable=std::isfinite(v6_uncertainty(obs,sample,model,.1*threshold).radius);
    model.curvature_assessed=true;
}

bool v9_support_evidence(const Observations& obs,PrimitiveModel& model,const std::vector<int>& support,double threshold,std::string* reason=nullptr) {
    if(!finite_coefficients(model))return fit_failure(reason,"support_nonfinite_parameters");
    if(support.size()<12)return fit_failure(reason,"support_below_12");
    if(model.type!=PrimitiveType::Plane && !(model.coefficients.back()>0))return fit_failure(reason,"support_nonpositive_radius");
    // A two-dimensional footprint is existence evidence even if curvature is
    // indistinguishable from a plane. Radius/normal-span checks are diagnostic.
    PrimitiveModel plane;plane.type=PrimitiveType::Plane;
    if(!geometry_is_observable(plane,obs,support,threshold,reason))return false;
    model.curvature_identifiable=geometry_is_observable(model,obs,support,threshold);
    if(model.type!=PrimitiveType::Plane && model.curvature_identifiable)model.curvature_identifiable=std::isfinite(v6_uncertainty(obs,v6_spatial_sample(obs,support),model,.1*threshold).radius);
    model.curvature_assessed=true;
    return true;
}

std::string v9_observability_reason(const Observations& obs,const PrimitiveModel& model,
                                    const std::vector<int>& points,double threshold) {
    std::string reason;
    if(geometry_is_observable(model,obs,points,threshold,&reason))return "geometry_check_passed";
    return reason;
}

// Additional pilot points are deterministic and consume no proposal RNG draws.
bool v9_pilot_check(const Observations& obs,const Config& config,PrimitiveModel& model,
                    const std::vector<int>& source,const std::vector<int>& sample,
                    double threshold,double alignment,std::vector<CandidateAuditEntry>* audit) {
    std::vector<int> local_order;
    if(source.size()!=obs.points.size() || obs.validation_order.empty()) {
    std::vector<std::pair<std::uint64_t,int>> order;order.reserve(source.size());
    for(int i:source) {
        std::uint64_t h=static_cast<std::uint64_t>(i)+config.seed+0x9e3779b97f4a7c15ULL;
        h=(h^(h>>30))*0xbf58476d1ce4e5b9ULL;h=(h^(h>>27))*0x94d049bb133111ebULL;
        order.emplace_back(h^(h>>31),i);
    }
    std::sort(order.begin(),order.end());
    for(const auto& entry:order)local_order.push_back(entry.second);
    }
    const auto& order=local_order.empty()?obs.validation_order:local_order;
    const int required=source.size()==obs.points.size()?std::min(config.min_points,static_cast<int>(source.size())):
        std::min(config.min_points,std::max(6,static_cast<int>(source.size())/4));
    for(std::size_t budget=std::min<std::size_t>(config.pilot_size,order.size());;budget=std::min(order.size(),std::max(budget+1,budget*4))) {
        std::vector<int> validation;validation.reserve(budget);
        for(std::size_t j=0;j<budget;++j)if(std::find(sample.begin(),sample.end(),order[j])==sample.end())validation.push_back(order[j]);
        std::sort(validation.begin(),validation.end());evaluate_model(model,obs,validation,threshold,alignment);
        const double n=static_cast<double>(validation.size()),k=static_cast<double>(model.points.size());
        const double p=n?k/n:0.,z=1.96,den=1.+z*z/std::max(1.,n);
        const double center=(p+z*z/(2.*std::max(1.,n)))/den;
        const double half=z*std::sqrt(p*(1.-p)/std::max(1.,n)+z*z/(4.*std::max(1.,n*n)))/den;
        const double lower=std::max(0.,center-half)*order.size(),upper=std::min(1.,center+half)*order.size();
        const bool full=budget==order.size();
        audit_event(audit,model,"v9_pilot_validation",{},static_cast<std::int64_t>(k),{},
                    {{"tested",n},{"support_lower",lower},{"support_upper",upper},{"required",static_cast<double>(required)}});
        // Minimal samples are not counted as independent validation support.
        if(full || lower>=required || upper<required) {
            const bool keep=full?k>=std::max(0,required-static_cast<int>(sample.size())):upper>=required;
            if(n>0)model.score*=static_cast<double>(source.size())/n*std::min<std::size_t>(config.pilot_size,obs.points.size())/obs.points.size();
            audit_event(audit,model,keep?"pilot_passed":"pilot_rejected",{},static_cast<std::int64_t>(k),keep?"":"support_upper_bound_below_minimum");
            return keep;
        }
    }
}

void v9_trim_pool(std::vector<Candidate>& pool,int limit,const Config& config,const Observations& obs,
                   std::vector<CandidateAuditEntry>* audit) {
    if(!config.v9_pool) {
        std::set<int> before;for(const auto& c:pool)before.insert(c.model.audit_id);
        trim_pool(pool,limit,config.deduplicate_pool);
        for(const auto& c:pool)before.erase(c.model.audit_id);
        for(int id:before){PrimitiveModel m;m.audit_id=id;audit_event(audit,m,"pool_evicted",{},-1,config.deduplicate_pool?"capacity_or_duplicate":"capacity");}
        return;
    }
    std::stable_sort(pool.begin(),pool.end(),[](const Candidate& a,const Candidate& b){
        if(a.model.score!=b.model.score)return a.model.score>b.model.score;
        if(a.model.rmse!=b.model.rmse)return a.model.rmse<b.model.rmse;
        return a.model.coefficients<b.model.coefficients;
    });
    using Key=std::tuple<int,int,int,std::string>;
    std::map<Key,std::vector<Candidate>> buckets;
    Eigen::AlignedBox3d bounds;for(const auto& p:obs.points)bounds.extend(p);
    const double cell=std::max(bounds.diagonal().norm()/16.,kEps);
    for(auto& c:pool) {
        Eigen::Vector3d center=Eigen::Vector3d::Zero();const auto& ids=c.model.points;
        if(ids.empty())continue;for(int i:ids)center+=obs.points[i];center/=ids.size();
        if(c.model.proposal_source.find("local")!=std::string::npos && !c.model.proposal_seeds.empty())center=obs.points[c.model.proposal_seeds.front()];
        const auto q=((center-bounds.min())/cell).array().floor().cast<int>().matrix().eval();
        auto& bucket=buckets[{q.x(),q.y(),q.z(),c.model.proposal_source}];bool duplicate=false;
        for(const auto& existing:bucket) {
            if(existing.model.type!=c.model.type)continue;
            std::vector<int> overlap;std::set_intersection(ids.begin(),ids.end(),existing.model.points.begin(),existing.model.points.end(),std::back_inserter(overlap));
            if(overlap.size()<.9*std::max(ids.size(),existing.model.points.size()))continue;
            bool equivalent=true;const double gate=std::min(c.model.fit_threshold,existing.model.fit_threshold);
            for(int i:overlap)if(std::abs(residual(c.model,obs.points[i])-residual(existing.model,obs.points[i]))>.1*gate){equivalent=false;break;}
            if(equivalent){duplicate=true;audit_event(audit,c.model,"pool_duplicate",{},existing.model.audit_id,"same_domain_equivalent_geometry");break;}
        }
        if(!duplicate)bucket.push_back(std::move(c));
    }
    pool.clear();
    for(std::size_t round=0;;++round) {
        bool any=false;for(auto& bucket:buckets)if(round<bucket.second.size()) {
            any=true;auto& c=bucket.second[round];
            if(static_cast<int>(pool.size())<limit)pool.push_back(std::move(c));
            else audit_event(audit,c.model,"pool_evicted",{},-1,"diversity_capacity");
        }
        if(!any)break;
    }
}
