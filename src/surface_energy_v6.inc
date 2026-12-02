// Shared physical scale. Search/legality gates remain separate from this loss.
void v6_estimate_noise(Observations& obs,double threshold) {
    obs.input_noise.assign(obs.points.size(),static_cast<float>(.01*threshold));
    std::vector<int> near(12);std::vector<float> distances(12);
    for(std::size_t i=0;i<obs.points.size();++i) {
        if(!obs.normal_valid[i])continue;
        const int found=obs.tree.nearestKSearch(static_cast<int>(i),12,near,distances);std::vector<double> errors;
        for(int j=1;j<found;++j)errors.push_back(std::abs((obs.points[near[j]]-obs.points[i]).dot(obs.normals[i])));
        if(errors.empty())continue;const auto k=errors.size()*2/3;std::nth_element(errors.begin(),errors.begin()+k,errors.end());
        obs.input_noise[i]=static_cast<float>(std::clamp(errors[k]/std::sqrt(2.),.01*threshold,threshold));
    }
}
double v6_energy_cost(const Observations& obs,const PrimitiveModel& model,int i,double threshold,double alignment) {
    if(model.local_scope && (obs.points[i]-model.scope_center).norm()>model.scope_radius)return std::numeric_limits<double>::infinity();
    const double r=residual(model,obs.points[i]);if(!std::isfinite(r) || r>model.fit_threshold)return std::numeric_limits<double>::infinity();
    const double a=obs.normal_valid[i]?normal_alignment(model,obs.points[i],obs.normals[i]):1.;
    if(a<alignment)return std::numeric_limits<double>::infinity();
    double cost=obs.linear_energy?r/threshold:std::pow(r/threshold,2);
    if(!obs.input_noise.empty()) {
        const double noise=obs.input_noise[i];auto rho=[](double x){return 2*(std::sqrt(1+x*x)-1);};
        cost=rho(r/noise)/std::max(rho(threshold/noise),kEps);
    }
    return cost+.2*(1-a);
}
void v6_sync(const Observations& obs,std::vector<PrimitiveModel>& models,const std::vector<int>& labels) {
    for(auto& model:models)model.points.clear();
    for(std::size_t i=0;i<labels.size();++i)if(labels[i]>=0)models[labels[i]].points.push_back(static_cast<int>(i));
    for(auto& model:models){double sum=0;for(int i:model.points){const double r=residual(model,obs.points[i]);sum+=r*r;}
        model.rmse=model.points.empty()?0:std::sqrt(sum/model.points.size());model.diagnostic_support_points=model.points.size();model.score=static_cast<double>(model.points.size());}
}
void v6_trace_models(const Config& config,const std::string& stage,const std::vector<const PrimitiveModel*>& models) {
    if(config.stage_trace_prefix.empty())return;
    const auto prefix=config.stage_trace_prefix+"_stage_"+stage;std::ofstream indices(prefix+".supports.bin",std::ios::binary);
    nlohmann::json metadata=nlohmann::json::array();
    for(const auto* m:models) {
        const auto count=static_cast<std::uint64_t>(m->points.size());indices.write(reinterpret_cast<const char*>(&count),sizeof(count));
        indices.write(reinterpret_cast<const char*>(m->points.data()),sizeof(int)*m->points.size());
        metadata.push_back({{"id",m->audit_id},{"type",to_string(m->type)},{"coefficients",m->coefficients},{"fit_threshold",m->fit_threshold},
            {"points",count},{"rmse",std::isfinite(m->rmse)?m->rmse:0.},{"source",m->proposal_source},
            {"local_scope",m->local_scope},{"scope_center",{m->scope_center.x(),m->scope_center.y(),m->scope_center.z()}},{"scope_radius",m->scope_radius}});
    }
    std::ofstream json(prefix+".json");json<<metadata.dump(2);
}
void v6_trace_state(const Observations&,const Config& config,const std::string& stage,const std::vector<PrimitiveModel>& models,const std::vector<int>& labels) {
    if(config.stage_trace_prefix.empty())return;std::vector<const PrimitiveModel*> pointers;for(const auto& m:models)pointers.push_back(&m);v6_trace_models(config,stage,pointers);
    std::ofstream stream(config.stage_trace_prefix+"_stage_"+stage+".labels.bin",std::ios::binary);
    stream.write(reinterpret_cast<const char*>(labels.data()),sizeof(int)*labels.size());
}
