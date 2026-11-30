// Sampling control: retain the exact v5 acceptance checks and loss, changing only
// representatives and, optionally, the held-out spatial partition.
bool v6_controlled_spatial_fit(const Observations& obs,const std::vector<int>& support,double threshold,const Config& config,
                               const PrimitiveModel& algebraic,PrimitiveModel& output) {
    const auto sampled=v6_spatial_sample(obs,support);std::vector<int> train,holdout,half;
    Eigen::AlignedBox3d bounds;for(int i:sampled)bounds.extend(obs.points[i]);const auto extent=bounds.diagonal().cwiseMax(1e-12).eval();
    for(std::size_t j=0;j<sampled.size();++j){bool validate=j%5==0;
        if(config.blocked_validation){const auto p=((obs.points[sampled[j]]-bounds.min()).cwiseQuotient(extent)*3.999).cast<int>().eval();const std::uint64_t block=p[0]+4*(p[1]+4*p[2]);validate=((block+1)*0x9e3779b97f4a7c15ULL)%5==0;}
        if(validate)holdout.push_back(sampled[j]);else{train.push_back(sampled[j]);if(j%2)half.push_back(sampled[j]);}}
    if(train.size()<24 || holdout.size()<6 || half.size()<12)return false;
    auto initial=diagnostic_model(algebraic,true);if(!refit_model(obs,train,initial) || !finite_coefficients(initial))return false;
    auto trial=initial;GeometricFitInfo info,stability;const double noise=.1*threshold;
    if(!geometric_lm(obs,train,nullptr,noise,config.geometric_refit!="lm",trial,info))return false;
    if(validation_loss(obs,holdout,trial,noise)>validation_loss(obs,holdout,initial,noise)+1e-5 ||
       validation_loss(obs,holdout,trial,noise)>validation_loss(obs,holdout,algebraic,noise)+1e-5)return false;
    auto alternate=initial;if(!geometric_lm(obs,half,nullptr,noise,config.geometric_refit!="lm",alternate,stability))return false;
    double variation=0;for(int i:holdout)variation+=std::abs(signed_geometric_residual(trial,obs.points[i])-signed_geometric_residual(alternate,obs.points[i]));
    if(variation/holdout.size()>noise)return false;
    const int radius_index=trial.type==PrimitiveType::Cylinder?6:3;
    if(std::abs(trial.coefficients[radius_index]-alternate.coefficients[radius_index])>std::max(3*noise,.05*trial.coefficients[radius_index]))return false;
    output=diagnostic_model(algebraic,true);output.coefficients=std::move(trial.coefficients);output.proposal_source+="+controlled_spatial_"+config.geometric_refit;return true;
}
struct V6Uncertainty {double condition=std::numeric_limits<double>::infinity(),radius=std::numeric_limits<double>::infinity(),axis=std::numeric_limits<double>::infinity();};
V6Uncertainty v6_uncertainty(const Observations& obs,const std::vector<int>& sample,const PrimitiveModel& model,double noise){
    V6Uncertainty result;const int d=model.type==PrimitiveType::Cylinder?5:4;Eigen::MatrixXd h=Eigen::MatrixXd::Zero(d,d);Eigen::Vector3d pivot=Eigen::Vector3d::Zero();
    for(int i:sample)pivot+=obs.points[i];pivot/=std::max<std::size_t>(1,sample.size());double scale=noise;for(int i:sample)scale=std::max(scale,(obs.points[i]-pivot).norm());
    const auto axis=model.type==PrimitiveType::Cylinder?vec3(model.coefficients,3):Eigen::Vector3d::UnitZ();const auto frame=perpendicular_frame(axis);
    auto origin=vec3(model.coefficients,0);if(model.type==PrimitiveType::Cylinder)origin+=axis*axis.dot(pivot-origin);
    for(int i:sample){const auto q=(obs.points[i]-origin).eval();Eigen::VectorXd jac(d);
        if(model.type==PrimitiveType::Cylinder){const double z=q.dot(axis);auto radial=(q-axis*z).eval();if(radial.norm()<kEps)continue;radial.normalize();const double u=radial.dot(frame.first),v=radial.dot(frame.second);jac<<-u,-v,-z*u/scale,-z*v/scale,-1.;}
        else{if(q.norm()<kEps)continue;const auto radial=q.normalized().eval();jac<<-radial.x(),-radial.y(),-radial.z(),-1.;}h.noalias()+=jac*jac.transpose();}
    Eigen::SelfAdjointEigenSolver<Eigen::MatrixXd> eig(h);if(eig.info()!=Eigen::Success || eig.eigenvalues()[d-1]<=0)return result;
    result.condition=eig.eigenvalues()[d-1]/std::max(eig.eigenvalues()[0],1e-30);if(eig.eigenvalues()[0]<=1e-10*eig.eigenvalues()[d-1])return result;
    const Eigen::MatrixXd covariance=noise*noise*eig.eigenvectors()*eig.eigenvalues().cwiseInverse().asDiagonal()*eig.eigenvectors().transpose();
    result.radius=std::sqrt(std::max(0.,covariance(d-1,d-1)));result.axis=model.type==PrimitiveType::Cylinder?std::sqrt(std::max(covariance(2,2),covariance(3,3)))/scale:std::sqrt(covariance.topLeftCorner(3,3).diagonal().maxCoeff());return result;
}
