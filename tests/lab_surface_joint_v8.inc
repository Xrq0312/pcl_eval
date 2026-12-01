void v8_joint_models(const Observations& obs,const Config& config,double threshold,const SurfaceGraph& graph,std::vector<PrimitiveModel>& models,std::map<std::string,std::uint64_t>& counts){
    (void)config;std::sort(models.begin(),models.end(),[](const PrimitiveModel& a,const PrimitiveModel& b){if(a.audit_id!=b.audit_id)return a.audit_id<b.audit_id;return a.coefficients<b.coefficients;});
    std::vector<unsigned char> used(models.size(),0);std::vector<int> mark(obs.points.size(),0);int epoch=0;
    for(std::size_t a=0;a<models.size();++a)if(!used[a])for(std::size_t b=a+1;b<models.size();++b){auto& x=models[a];auto& y=models[b];if(used[b] || x.type!=y.type || x.points.empty() || y.points.empty())continue;
        if(graph.component[x.points.front()]!=graph.component[y.points.front()])continue;
        std::vector<int> overlap;std::set_intersection(x.points.begin(),x.points.end(),y.points.begin(),y.points.end(),std::back_inserter(overlap));
        if(overlap.size()<24 || overlap.size()<.6*std::min(x.points.size(),y.points.size()))continue;++counts["v8_joint:overlap"];
        std::vector<int> joined;std::set_union(x.points.begin(),x.points.end(),y.points.begin(),y.points.end(),std::back_inserter(joined));
        ++epoch;for(int i:joined)mark[i]=epoch;std::vector<int> queue{joined.front()};mark[joined.front()]=-epoch;
        for(std::size_t j=0;j<queue.size();++j)for(int e=graph.offsets[queue[j]];e<graph.offsets[queue[j]+1];++e){int i=graph.neighbors[e];if(mark[i]==epoch){mark[i]=-epoch;queue.push_back(i);}}
        if(queue.size()!=joined.size()){++counts["v8_joint:disconnected"];continue;}
        const auto sample=v6_spatial_sample(obs,joined);std::vector<int> train,test;for(std::size_t j=0;j<sample.size();++j)(j%5?train:test).push_back(sample[j]);if(test.size()<6 || train.size()<24)continue;
        const double noise=.1*threshold;int corex=0,corey=0;
        for(int i:sample){const double rx=residual(x,obs.points[i]),ry=residual(y,obs.points[i]);corex+=rx<noise && ry>rx+3*noise;corey+=ry<noise && rx>ry+3*noise;}
        if(corex>=std::max<std::size_t>(24,sample.size()/20) && corey>=std::max<std::size_t>(24,sample.size()/20)){++counts["v8_joint:distinct_cores"];continue;}
        PrimitiveModel algebraic=x;bool fitted=x.type==PrimitiveType::Sphere?v8_sphere(obs,train,algebraic):refit_model(obs,train,algebraic);
        std::vector<PrimitiveModel> seeds{x,y};if(fitted)seeds.push_back(algebraic);PrimitiveModel best=x;double value=std::numeric_limits<double>::infinity();
        for(auto seed:seeds){GeometricFitInfo info;if(seed.type!=PrimitiveType::Plane)geometric_lm(obs,train,nullptr,noise,false,seed,info);const double loss=v8_squared_loss(obs,test,seed);if(loss<value){value=loss;best=std::move(seed);}}
        double separate=0;for(int i:test)separate+=std::min(std::pow(residual(x,obs.points[i]),2),std::pow(residual(y,obs.points[i]),2));separate/=test.size();
        const int dof=x.type==PrimitiveType::Plane?3:x.type==PrimitiveType::Sphere?4:5;const double neff=std::min<double>(64,sample.size());
        if(neff*(value-separate)/(noise*noise)>dof*std::log(neff)){++counts["v8_joint:multiple_better"];continue;}
        bool safe=true;for(const auto* source:{&x,&y}){std::vector<double> errors;double before=0,after=0;for(int i:v6_spatial_sample(obs,source->points)){const double r=residual(best,obs.points[i]);errors.push_back(r);after+=r*r;before+=std::pow(residual(*source,obs.points[i]),2);}
            if(surface_quantile(errors,.95)>std::max(source->fit_threshold,noise) || after>before+errors.size()*noise*noise)safe=false;}
        if(!safe){++counts["v8_joint:coverage_rejected"];continue;}
        best.audit_id=x.audit_id;best.parent_model=x.parent_model;best.points=std::move(joined);best.fit_threshold=std::min(x.fit_threshold,y.fit_threshold);best.proposal_source="v8_joint_geometry";x=std::move(best);y.points.clear();used[a]=used[b]=1;++counts["v8_joint:accepted"];break;
    }
    models.erase(std::remove_if(models.begin(),models.end(),[](const PrimitiveModel& m){return m.points.empty();}),models.end());
}
