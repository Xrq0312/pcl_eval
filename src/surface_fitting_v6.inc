std::vector<int> v6_spatial_sample(const Observations& obs,const std::vector<int>& support) {
    Eigen::AlignedBox3d bounds;for(int i:support)bounds.extend(obs.points[i]);
    const auto extent=bounds.diagonal().cwiseMax(1e-12).eval();
    std::map<std::uint64_t,std::pair<double,int>> cells;
    for(int i:support) {
        auto coordinate=((obs.points[i]-bounds.min()).cwiseQuotient(extent)*31.999).eval();Eigen::Vector3i voxel=coordinate.cast<int>();
        const auto key=static_cast<std::uint64_t>(voxel[0]+32*(voxel[1]+32*voxel[2]));
        const double distance=(coordinate-voxel.cast<double>()-Eigen::Vector3d::Constant(.5)).squaredNorm();
        auto found=cells.find(key);if(found==cells.end() || distance<found->second.first)cells[key]={distance,i};
    }
    std::vector<std::pair<std::uint64_t,int>> order;for(const auto& cell:cells)order.emplace_back(cell.first*0x9e3779b97f4a7c15ULL,cell.second.second);
    std::sort(order.begin(),order.end());std::vector<int> sample;
    for(std::size_t j=0;j<std::min<std::size_t>(4096,order.size());++j)sample.push_back(order[j].second);return sample;
}
#include "surface_fit_controls_v6.inc"
struct V6FitEvidence {
    double arc=0,span=0,normal_reliability=0,contamination=0;
    // Measurement evidence, not an existence or support-deletion predicate.
    double sagitta=0,curvature_snr=0;
};
V6FitEvidence v6_fit_evidence(const Observations& obs,const std::vector<int>& sample,const PrimitiveModel& model,double noise) {
    V6FitEvidence e;if(sample.empty())return e;Eigen::Matrix3d scatter=Eigen::Matrix3d::Zero();std::vector<double> angles;
    const auto axis=model.type==PrimitiveType::Cylinder?vec3(model.coefficients,3):Eigen::Vector3d::UnitZ();const auto frame=perpendicular_frame(axis);
    double low=1e100,high=-1e100;
    for(int i:sample) {
        if(obs.normal_valid[i])scatter+=obs.normals[i]*obs.normals[i].transpose();
        const auto q=(obs.points[i]-vec3(model.coefficients,0)).eval();const double z=q.dot(axis);low=std::min(low,z);high=std::max(high,z);
        angles.push_back(std::atan2(q.dot(frame.second),q.dot(frame.first)));e.contamination+=residual(model,obs.points[i])>3*noise;
    }
    e.span=high-low;e.contamination/=sample.size();std::sort(angles.begin(),angles.end());double gap=2*kPi+angles.front()-angles.back();
    for(std::size_t j=1;j<angles.size();++j)gap=std::max(gap,angles[j]-angles[j-1]);e.arc=2*kPi-gap;
    if(model.type==PrimitiveType::Cylinder){e.sagitta=model.coefficients[6]*(1-std::cos(.5*std::min(e.arc,kPi)));e.curvature_snr=e.sagitta/std::max(noise,std::numeric_limits<double>::min());}
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(scatter);if(eig.info()==Eigen::Success)e.normal_reliability=eig.eigenvalues()[0]/std::max(kEps,eig.eigenvalues()[1]);return e;
}
bool v6_fit_validated(const Observations& obs,const std::vector<int>& support,double threshold,const Config& config,
                      const PrimitiveModel& original,PrimitiveModel& output) {
    const auto sample=config.spatial_validation?v6_spatial_sample(obs,support):geometric_sample(support);
    if(sample.size()<40)return false;Eigen::AlignedBox3d bounds;for(int i:sample)bounds.extend(obs.points[i]);
    const auto extent=bounds.diagonal().cwiseMax(1e-12).eval();std::vector<int> train,validation,half;
    for(std::size_t j=0;j<sample.size();++j) {
        auto p=((obs.points[sample[j]]-bounds.min()).cwiseQuotient(extent)*3.999).cast<int>().eval();
        const std::uint64_t block=static_cast<std::uint64_t>(p[0]+4*(p[1]+4*p[2]));const auto hash=(block+1)*0x9e3779b97f4a7c15ULL;
        if(hash%5==0)validation.push_back(sample[j]);else{train.push_back(sample[j]);if(hash%2)half.push_back(sample[j]);}
    }
    if(validation.size()<8 || train.size()<24 || half.size()<12)return false;
    const double noise=.1*threshold;auto algebraic=diagnostic_model(original,true);
    if(!refit_model(obs,train,algebraic))return false;
    auto best=diagnostic_model(original,true);double best_loss=validation_loss(obs,validation,best,noise);bool changed=false;
    const auto evidence=v6_fit_evidence(obs,train,original,noise);
    const bool unobservable=original.type==PrimitiveType::Cylinder && (evidence.arc<.3 || evidence.span<3*noise || evidence.normal_reliability>.05);
    std::vector<std::string> policies=config.adaptive_fitter?std::vector<std::string>{"algebraic","lm","huber"}:std::vector<std::string>{config.geometric_refit};
    for(const auto& policy:policies) {
        if(unobservable && policy!="algebraic")continue;
        auto trial=algebraic;GeometricFitInfo info,alternate_info;
        if(policy!="algebraic" && !geometric_lm(obs,train,nullptr,noise,policy!="lm",trial,info))continue;
        if(config.adaptive_fitter && policy!="algebraic" && info.condition>1e8)continue;
        if(config.covariance_guard) {
            const auto uncertainty=v6_uncertainty(obs,train,trial,noise);const int r=trial.type==PrimitiveType::Cylinder?6:3;
            if(!config.stage_trace_prefix.empty()){std::ofstream stream(config.stage_trace_prefix+"_fit_evidence.jsonl",std::ios::app);stream<<nlohmann::json({{"id",original.audit_id},{"policy",policy},{"condition",uncertainty.condition},{"radius_sigma",uncertainty.radius},{"axis_sigma",uncertainty.axis},{"noise",noise},{"arc",evidence.arc},{"span",evidence.span}}).dump()<<'\n';}
            if(uncertainty.radius>std::max(3*noise,.05*original.coefficients[r]) || uncertainty.axis>(trial.type==PrimitiveType::Cylinder?.05:std::max(3*noise,.05*original.coefficients[r])))continue;
        }
        auto alternate=diagnostic_model(original,true);if(!refit_model(obs,half,alternate))continue;
        if(policy!="algebraic" && !geometric_lm(obs,half,nullptr,noise,policy!="lm",alternate,alternate_info))continue;
        const int radius_index=original.type==PrimitiveType::Cylinder?6:3;
        if(std::abs(trial.coefficients[radius_index]-alternate.coefficients[radius_index])>std::max(3*noise,.05*original.coefficients[radius_index]))continue;
        double prediction=0;for(int i:validation)prediction+=std::abs(signed_geometric_residual(trial,obs.points[i])-signed_geometric_residual(alternate,obs.points[i]));
        if(prediction/validation.size()>noise)continue;
        for(double fraction:{1.,.5,.25,.125}) {
            auto bounded=diagnostic_model(original,true);for(std::size_t k=0;k<bounded.coefficients.size();++k)bounded.coefficients[k]+=(trial.coefficients[k]-bounded.coefficients[k])*fraction;
            if(original.type==PrimitiveType::Cylinder) {
                auto axis=vec3(bounded.coefficients,3).normalized().eval();for(int k=0;k<3;++k)bounded.coefficients[k+3]=axis[k];
                const double angle=std::acos(std::clamp(std::abs(axis.dot(vec3(original.coefficients,3))),0.,1.));
                if((config.trust_update || unobservable) && angle>std::min(.05,3*noise/std::max(evidence.span,noise)))continue;
            }
            if((config.trust_update || unobservable) && std::abs(bounded.coefficients[radius_index]-original.coefficients[radius_index])>std::max(3*noise,.02*original.coefficients[radius_index]))continue;
            const double loss=validation_loss(obs,validation,bounded,noise);
            if(loss+1e-5<best_loss){best=std::move(bounded);best_loss=loss;changed=true;}
            if(!config.trust_update)break;
        }
    }
    if(changed){output=std::move(best);output.proposal_source+="+v6_spatial_validated";}return changed;
}
