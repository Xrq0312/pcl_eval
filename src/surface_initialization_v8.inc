// Independent implementation of centered QR sphere and Taubin's mean-gradient
// constrained circle fit. No normal or GT term enters the geometric objective.
bool v8_sphere(const Observations& obs,const std::vector<int>& ids,PrimitiveModel& m){
    if(ids.size()<4)return false;
    const auto anchor=obs.points[ids.front()];Eigen::Vector3d mean=Eigen::Vector3d::Zero();
    for(int i:ids)mean+=obs.points[i]-anchor;mean/=static_cast<double>(ids.size());mean+=anchor;
    double scale=0;for(int i:ids)scale=std::max(scale,(obs.points[i]-mean).norm());if(!(scale>0))return false;
    Eigen::MatrixXd a(ids.size(),4);Eigen::VectorXd b(ids.size());
    for(std::size_t j=0;j<ids.size();++j){const auto q=((obs.points[ids[j]]-mean)/scale).eval();a.row(j)<<2*q.transpose(),1.;b[j]=q.squaredNorm();}
    Eigen::ColPivHouseholderQR<Eigen::MatrixXd> qr(a);if(qr.rank()<4)return false;
    const Eigen::Vector4d x=qr.solve(b);const double r2=x[3]+x.head<3>().squaredNorm();if(!(r2>0) || !x.allFinite())return false;
    const Eigen::Vector3d c=mean+scale*x.head<3>();m.type=PrimitiveType::Sphere;m.coefficients={c.x(),c.y(),c.z(),scale*std::sqrt(r2)};return finite_coefficients(m);
}
bool v8_projected_circle(const Observations& obs,const std::vector<int>& ids,const Eigen::Vector3d& axis,PrimitiveModel& m){
    if(ids.size()<6)return false;const auto frame=perpendicular_frame(axis);const auto anchor=obs.points[ids.front()];
    Eigen::Vector3d mean=Eigen::Vector3d::Zero();for(int i:ids)mean+=obs.points[i]-anchor;mean/=static_cast<double>(ids.size());mean+=anchor;
    double scale2=0;for(int i:ids){const auto q=(obs.points[i]-mean).eval();scale2+=std::pow(q.dot(frame.first),2)+std::pow(q.dot(frame.second),2);}scale2/=ids.size();
    if(!(scale2>0))return false;const double scale=std::sqrt(scale2);
    // Mean z=1 and mean x=mean y=0: eliminate D=-A, whiten the
    // Taubin constraint 4*A^2+B^2+C^2=1 before a symmetric eigensolve.
    Eigen::Matrix3d scatter=Eigen::Matrix3d::Zero();
    for(int i:ids){const auto q=((obs.points[i]-mean)/scale).eval();const double x=q.dot(frame.first),y=q.dot(frame.second);Eigen::Vector3d row(.5*(x*x+y*y-1),x,y);scatter.noalias()+=row*row.transpose();}
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(scatter);if(eig.info()!=Eigen::Success)return false;
    const Eigen::Vector3d v=eig.eigenvectors().col(0);const double A=.5*v[0];if(std::abs(A)<1e-14)return false;
    const Eigen::Vector2d c(-v[1]/(2*A),-v[2]/(2*A));const double radius=scale*std::sqrt(1+c.squaredNorm());
    Eigen::Vector3d origin=mean+scale*(c.x()*frame.first+c.y()*frame.second);
    // Keep an axis point near the data, avoiding cancellation under translation.
    m.type=PrimitiveType::Cylinder;m.coefficients={origin.x(),origin.y(),origin.z(),axis.x(),axis.y(),axis.z(),radius};return finite_coefficients(m);
}
double v8_squared_loss(const Observations& obs,const std::vector<int>& ids,const PrimitiveModel& m){
    double sum=0;for(int i:ids){const double r=signed_geometric_residual(m,obs.points[i]);sum+=r*r;}return sum/std::max<std::size_t>(1,ids.size());
}
bool v8_refit_mode(const Observations& obs,const std::vector<int>& support,PrimitiveModel& model,int mode){
    // Existing callers can pass full supports; all new searches stay bounded.
    const auto ids=geometric_sample(support);
    if(model.type==PrimitiveType::Sphere)return mode==1?v8_sphere(obs,ids,model):refit_sphere(obs,support,model);
    if(mode==1)return refit_cylinder(obs,support,model);
    Eigen::Matrix3d scatter=Eigen::Matrix3d::Zero();int count=0;
    for(int i:ids)if(obs.normal_valid[i]){scatter.noalias()+=obs.normals[i]*obs.normals[i].transpose();++count;}
    if(count<3)return false;Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(scatter);if(eig.info()!=Eigen::Success)return false;
    const Eigen::Vector3d seed=canonical_direction(eig.eigenvectors().col(0));
    PrimitiveModel initial=model;if(!v8_projected_circle(obs,ids,seed,initial))return false;
    if(mode==2){model.coefficients=std::move(initial.coefficients);return true;}
    auto best=initial;double loss=v8_squared_loss(obs,ids,best);
    Eigen::Vector3d mean=Eigen::Vector3d::Zero();const auto anchor=obs.points[ids.front()];for(int i:ids)mean+=obs.points[i]-anchor;mean=anchor+mean/ids.size();
    Eigen::Matrix3d positions=Eigen::Matrix3d::Zero();for(int i:ids){const auto q=(obs.points[i]-mean).eval();positions.noalias()+=q*q.transpose();}
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> position_axes(positions);
    if(position_axes.info()==Eigen::Success)for(int j=0;j<3;++j){auto trial=initial;if(v8_projected_circle(obs,ids,canonical_direction(position_axes.eigenvectors().col(j)),trial)){
        const double value=v8_squared_loss(obs,ids,trial);if(value<loss){best=std::move(trial);loss=value;}}}
    const auto search_seed=vec3(best.coefficients,3);
    // A bounded coordinate search in a 0.2-radian cone, not a whole-cloud
    // search or extra RANSAC pool. Position geometry validates each direction.
    for(double step:{.1,.025,.00625}){const auto axis=vec3(best.coefficients,3);const auto frame=perpendicular_frame(axis);
        for(const auto& direction:{frame.first,frame.second})for(double sign:{-1.,1.}){
            const Eigen::Vector3d trial_axis=(axis+sign*step*direction).normalized();if(std::acos(std::clamp(std::abs(search_seed.dot(trial_axis)),0.,1.))>.2)continue;
            auto trial=initial;if(!v8_projected_circle(obs,ids,trial_axis,trial))continue;const double value=v8_squared_loss(obs,ids,trial);if(value<loss){best=std::move(trial);loss=value;}}
    }
    // Compare both initializations only after the same geometric-distance LM.
    double extent=0;const auto pivot=obs.points[ids.front()];for(int i:ids)extent=std::max(extent,(obs.points[i]-pivot).norm());
    const double noise=std::max(1e-12,extent*1e-4);GeometricFitInfo a,b;
    geometric_lm(obs,ids,nullptr,noise,false,initial,a);geometric_lm(obs,ids,nullptr,noise,false,best,b);
    model.coefficients=(v8_squared_loss(obs,ids,best)<v8_squared_loss(obs,ids,initial)?best:initial).coefficients;return true;
}

#ifdef PCL_EVAL_V8_LAB
bool v8_refit(const Observations& obs,const std::vector<int>& support,PrimitiveModel& model){return v8_refit_mode(obs,support,model,obs.v8_fit_mode);}
#endif
