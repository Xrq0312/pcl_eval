bool v8_select_type(const Observations& obs,const std::vector<int>& points,double threshold,PrimitiveModel& best,const Config& config){
    const auto sample=v6_spatial_sample(obs,points);std::vector<int> train,test;Eigen::AlignedBox3d bounds;for(int i:sample)bounds.extend(obs.points[i]);
    const auto extent=bounds.diagonal().cwiseMax(1e-12).eval();std::set<int> cells;
    for(int i:sample){const auto p=((obs.points[i]-bounds.min()).cwiseQuotient(extent)*3.999).cast<int>().eval();const int cell=p[0]+4*p[1]+16*p[2];cells.insert(cell);((cell*37+11)%5?train:test).push_back(i);}
    if(train.size()<24 || test.size()<6)return false;double score=std::numeric_limits<double>::infinity();bool accepted=false;
    for(auto type:{PrimitiveType::Plane,PrimitiveType::Sphere,PrimitiveType::Cylinder}){PrimitiveModel m;if(!fit_surface_type(obs,train,type,threshold,m,config))continue;
        if(type!=PrimitiveType::Plane){GeometricFitInfo info;geometric_lm(obs,train,nullptr,.1*threshold,false,m,info);}
        const int dof=type==PrimitiveType::Plane?3:type==PrimitiveType::Sphere?4:5;double sse=0;
        for(int i:test)sse+=std::min(1.,std::pow(residual(m,obs.points[i])/threshold,2));
        const double neff=std::max<double>(dof+2,cells.size());
        // Common tolerance and physical noise .1T; adaptive legal gates never
        // divide the model-selection score. Blocks approximate correlation.
        const double value=sse/test.size()+.01*dof*std::log(neff)/neff;
        if(value<score){score=value;best=std::move(m);best.points=points;accepted=true;}
    }return accepted;
}
