// Model-level common-domain validation. Spatial cells, rather than raw point
// count, supply the effective sample count. No pointwise curvature label cost.
bool v7_observable_curvature(const Observations& obs,const std::vector<int>& support,
                            double threshold,const PrimitiveModel& curved,const Config& config) {
    if(curved.type==PrimitiveType::Plane)return true;
    const auto sample=v6_spatial_sample(obs,support);if(sample.size()<40)return false;
    Eigen::AlignedBox3d bounds;for(int i:sample)bounds.extend(obs.points[i]);
    const auto extent=bounds.diagonal().cwiseMax(1e-12).eval();
    std::vector<int> train,validation,half;std::set<int> blocks;
    for(int i:sample){const auto q=((obs.points[i]-bounds.min()).cwiseQuotient(extent)*3.999).cast<int>().eval();const int block=q[0]+4*q[1]+16*q[2];blocks.insert(block);
        if((block*37+11)%5==0)validation.push_back(i);else{train.push_back(i);if(block%2)half.push_back(i);}}
    if(train.size()<24 || validation.size()<8 || half.size()<12 || blocks.size()<8)return false;
    auto plain_config=config;plain_config.v7_type_validation=false;
    PrimitiveModel plane;if(!fit_surface_type(obs,train,PrimitiveType::Plane,threshold,plane,plain_config)){
        // The ordinary plane legal gate can reject a clearly curved patch.
        plane.type=PrimitiveType::Plane;if(!refit_model(obs,train,plane))return false;
    }
    auto fit=diagnostic_model(curved,true),alternate=fit;
    if(!refit_model(obs,train,fit) || !refit_model(obs,half,alternate))return false;
    GeometricFitInfo info;geometric_lm(obs,train,nullptr,.1*threshold,true,fit,info);
    geometric_lm(obs,half,nullptr,.1*threshold,true,alternate,info);
    std::vector<double> errors,separation;double plane_sse=0,curve_sse=0,variation=0;
    for(int i:validation){const double a=residual(plane,obs.points[i]),b=residual(fit,obs.points[i]);errors.push_back(b);separation.push_back(std::abs(a-b));plane_sse+=a*a;curve_sse+=b*b;variation+=std::abs(signed_geometric_residual(fit,obs.points[i])-signed_geometric_residual(alternate,obs.points[i]));}
    const double noise=std::max(.01*threshold,1.4826*surface_quantile(errors,.5));
    const double neff=static_cast<double>(blocks.size());const int extra=curved.type==PrimitiveType::Cylinder?2:1;
    const double gain=neff*std::log(std::max(noise*noise,plane_sse/validation.size())/std::max(noise*noise,curve_sse/validation.size()));
    const int r=curved.type==PrimitiveType::Cylinder?6:3;
    const double radius=fit.coefficients[r],other=alternate.coefficients[r];
    const auto uncertainty=v6_uncertainty(obs,train,fit,noise);
    const double sigma=uncertainty.radius*std::sqrt(std::max(1.,train.size()/neff));
    return gain>extra*std::log(neff) && surface_quantile(separation,.8)>3*noise &&
        variation/validation.size()<noise && std::abs(radius-other)<.1*radius && sigma<radius/3;
}
