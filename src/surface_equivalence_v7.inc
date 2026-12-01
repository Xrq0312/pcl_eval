Eigen::Vector3d v7_prediction_normal(const PrimitiveModel& m,const Eigen::Vector3d& point){
    if(m.type==PrimitiveType::Plane)return vec3(m.coefficients,0);
    auto q=(point-vec3(m.coefficients,0)).eval();if(m.type==PrimitiveType::Cylinder){const auto axis=vec3(m.coefficients,3);q-=axis*q.dot(axis);}return q.normalized();
}
// Disjoint pair decisions deliberately avoid transitive closure. A model may
// participate in at most one relation in this pass, including a refitted union.
void v7_equivalent_models(const Observations& obs,const Config& config,double threshold,const SurfaceGraph& graph,
    std::vector<PrimitiveModel>& models,std::map<std::string,std::uint64_t>& counts,std::vector<CandidateAuditEntry>* audit){
    std::vector<unsigned char> used(models.size(),0);std::vector<int> mark(obs.points.size(),0);int epoch=0;
    (void)threshold;
    for(std::size_t a=0;a<models.size();++a)if(!used[a])for(std::size_t b=a+1;b<models.size();++b){
        if(used[b] || models[a].type!=models[b].type ||
           (models[a].parent_model>=0 && models[a].parent_model==models[b].parent_model) || models[a].audit_id==models[b].audit_id)continue;
        auto& x=models[a];auto& y=models[b];if(x.points.empty() || y.points.empty() || graph.component[x.points.front()]!=graph.component[y.points.front()])continue;
        std::vector<int> overlap;std::set_intersection(x.points.begin(),x.points.end(),y.points.begin(),y.points.end(),std::back_inserter(overlap));
        if(overlap.size()<24 || overlap.size()<.6*std::min(x.points.size(),y.points.size()))continue;
        ++counts["d2:overlap_pairs"];
        const double noise=.1*std::min(x.fit_threshold,y.fit_threshold);bool equivalent=true;
        for(const auto* source:{&x,&y}){const auto sample=v6_spatial_sample(obs,source->points);std::vector<double> difference,normal,error;
            for(int i:sample){difference.push_back(std::abs(signed_geometric_residual(x,obs.points[i])-signed_geometric_residual(y,obs.points[i])));
                normal.push_back(1.-std::abs(v7_prediction_normal(x,obs.points[i]).dot(v7_prediction_normal(y,obs.points[i]))));
                error.push_back(std::max(residual(x,obs.points[i]),residual(y,obs.points[i])));}
            if(surface_quantile(difference,.95)>noise || surface_quantile(normal,.95)>1-std::cos(.03) || surface_quantile(error,.95)>std::min(x.fit_threshold,y.fit_threshold))equivalent=false;
        }
        if(!equivalent){++counts["d2:distinguishable"];continue;}
        std::vector<int> joined;std::set_union(x.points.begin(),x.points.end(),y.points.begin(),y.points.end(),std::back_inserter(joined));
        ++epoch;for(int i:joined)mark[i]=epoch;std::vector<int> queue{joined.front()};mark[joined.front()]=-epoch;
        for(std::size_t head=0;head<queue.size();++head)for(int e=graph.offsets[queue[head]];e<graph.offsets[queue[head]+1];++e){int j=graph.neighbors[e];if(mark[j]==epoch){mark[j]=-epoch;queue.push_back(j);}}
        if(queue.size()!=joined.size()){++counts["d2:disconnected"];continue;}
        auto trial=diagnostic_model(x,true);double lx=0,ly=0;
        const auto sample=v6_spatial_sample(obs,joined);std::vector<int> train,holdout;
        for(std::size_t j=0;j<sample.size();++j){(j%5?train:holdout).push_back(sample[j]);lx+=residual(x,obs.points[sample[j]]);ly+=residual(y,obs.points[sample[j]]);}
        if(ly<lx)trial=diagnostic_model(y,true);
        if(config.v7_equivalence==2){if(!refit_model(obs,train,trial)){++counts["d2:refit_failed"];continue;}GeometricFitInfo info;geometric_lm(obs,train,nullptr,noise,true,trial,info);}
        bool safe=true;for(int i:holdout)if(residual(trial,obs.points[i])>std::min(x.fit_threshold,y.fit_threshold) || residual(trial,obs.points[i])>std::min(residual(x,obs.points[i]),residual(y,obs.points[i]))+noise)safe=false;
        if(!safe){++counts["d2:validation_failed"];continue;}
        trial.fit_threshold=std::min(x.fit_threshold,y.fit_threshold);trial.points=std::move(joined);trial.proposal_source="d2_finite_equivalence";
        audit_event(audit,y,"d2_exclusive_equivalent",{},x.audit_id);x=std::move(trial);y.points.clear();used[a]=used[b]=1;++counts["d2:exclusive_pairs"];break;
    }
    models.erase(std::remove_if(models.begin(),models.end(),[](const PrimitiveModel& m){return m.points.empty();}),models.end());
}
