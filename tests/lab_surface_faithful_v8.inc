// Anchored inverse radius with rationalized TRUE distance. At k=0 the
// residual has the finite planar limit q.n; no weak direction is frozen.
bool v8_local_curve_lm(const Observations& obs,const std::vector<int>& ids,PrimitiveModel& model){
    if(ids.size()<12 || model.type==PrimitiveType::Plane)return false;
    Eigen::Vector3d anchor=obs.points[ids.front()],delta=Eigen::Vector3d::Zero();for(int i:ids)delta+=obs.points[i]-anchor;anchor+=delta/ids.size();
    double scale=0;for(int i:ids)scale=std::max(scale,(obs.points[i]-anchor).norm());if(!(scale>0))return false;
    const bool cylinder=model.type==PrimitiveType::Cylinder;const int d=cylinder?5:4;
    Eigen::Vector3d axis=cylinder?vec3(model.coefficients,3):Eigen::Vector3d::UnitZ();
    auto radial=(anchor-vec3(model.coefficients,0)).eval();if(cylinder)radial-=axis*axis.dot(radial);if(radial.norm()==0)return false;
    Eigen::Vector3d normal=radial.normalized();const double radius=model.coefficients.back();double rho=(radius-radial.norm())/scale,k=scale/radius;
    auto residuals=[&](double r,double curvature,const Eigen::Vector3d& n,const Eigen::Vector3d& a){Eigen::VectorXd out(ids.size());
        for(std::size_t j=0;j<ids.size();++j){Eigen::Vector3d q=(obs.points[ids[j]]-anchor)/scale-r*n;if(cylinder)q-=a*q.dot(a);const double s=2*curvature*q.dot(n)+curvature*curvature*q.squaredNorm();out[j]=(2*q.dot(n)+curvature*q.squaredNorm())/(1+std::sqrt(std::max(0.,1+s)));}return out;};
    auto errors=residuals(rho,k,normal,axis);double loss=errors.squaredNorm(),lambda=1e-3;
    for(int iteration=0;iteration<60;++iteration){const auto frame=perpendicular_frame(normal);Eigen::MatrixXd jac(ids.size(),d);
        auto move=[&](const Eigen::VectorXd& step,double& r,double& curvature,Eigen::Vector3d& n,Eigen::Vector3d& a){r=rho+step[0];curvature=k+step[1];n=(normal+step[2]*frame.first+step[3]*frame.second).normalized();a=axis;
            if(cylinder){a=(axis+step[4]*normal.cross(axis)).normalized();a=(a-n*a.dot(n)).normalized();}};
        for(int col=0;col<d;++col){Eigen::VectorXd step=Eigen::VectorXd::Zero(d);step[col]=1e-6;double r,c;Eigen::Vector3d n,a;move(step,r,c,n,a);const auto plus=residuals(r,c,n,a);step[col]=-1e-6;move(step,r,c,n,a);jac.col(col)=(plus-residuals(r,c,n,a))/(2e-6);}
        Eigen::MatrixXd h=jac.transpose()*jac;Eigen::VectorXd g=jac.transpose()*errors;h.diagonal().array()+=lambda*(h.diagonal().array()+1e-12);const Eigen::VectorXd step=h.ldlt().solve(-g);if(!step.allFinite())break;
        double r,c;Eigen::Vector3d n,a;move(step,r,c,n,a);if(!(c>1e-12)){lambda*=10;continue;}const auto trial=residuals(r,c,n,a);const double value=trial.squaredNorm();
        if(value<loss){rho=r;k=c;normal=n;axis=a;errors=trial;loss=value;lambda=std::max(1e-14,lambda*.3);if(step.norm()<1e-12)break;}else{lambda*=10;if(lambda>1e14)break;}}
    const double R=scale/k;const Eigen::Vector3d center=anchor+scale*(rho-1/k)*normal;
    if(cylinder)model.coefficients={center.x(),center.y(),center.z(),axis.x(),axis.y(),axis.z(),R};else model.coefficients={center.x(),center.y(),center.z(),R};return finite_coefficients(model);
}
