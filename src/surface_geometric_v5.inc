// Original implementation of local five-DOF cylinder / four-DOF sphere LM.
// No code from reference repositories is incorporated here.
struct GeometricFitInfo {
    double condition=std::numeric_limits<double>::infinity();
    double initial_loss=0,final_loss=0;
    int steps=0;
    int observable_rank=0;
    bool observable=false;
};

double signed_geometric_residual(const PrimitiveModel& m,const Eigen::Vector3d& p) {
    if(m.type==PrimitiveType::Plane)return vec3(m.coefficients,0).dot(p)+m.coefficients[3];
    auto q=(p-vec3(m.coefficients,0)).eval();
    if(m.type==PrimitiveType::Sphere)return q.norm()-m.coefficients[3];
    auto axis=vec3(m.coefficients,3);return (q-axis*q.dot(axis)).norm()-m.coefficients[6];
}

double huber_value(double e,double delta) {
    e=std::abs(e);return e<=delta?.5*e*e:delta*(e-.5*delta);
}

bool geometric_lm(const Observations& obs,const std::vector<int>& support,
                  const std::vector<double>* confidence,double noise,bool robust,
                  PrimitiveModel& model,GeometricFitInfo& info,bool observable_subspace=false) {
    if(support.size()<12 || !finite_coefficients(model))return false;
    const int d=model.type==PrimitiveType::Cylinder?5:model.type==PrimitiveType::Sphere?4:3;
    Eigen::Vector3d pivot=Eigen::Vector3d::Zero();
    for(int i:support)pivot+=obs.points[i];pivot/=static_cast<double>(support.size());
    double extent=0;for(int i:support)extent=std::max(extent,(obs.points[i]-pivot).norm());
    const double scale=std::max(extent,noise),delta=1.345*noise;
    auto objective=[&](const PrimitiveModel& m) {
        double sum=0;for(std::size_t j=0;j<support.size();++j) {
            const double e=signed_geometric_residual(m,obs.points[support[j]]);
            sum+=(confidence?(*confidence)[j]:1.)*(robust?huber_value(e,delta):.5*e*e);
        }return sum;
    };
    double loss=objective(model),lambda=1e-3;info.initial_loss=loss;
    for(int iteration=0;iteration<40;++iteration) {
        Eigen::MatrixXd h=Eigen::MatrixXd::Zero(d,d);Eigen::VectorXd g=Eigen::VectorXd::Zero(d);
        Eigen::Vector3d axis=Eigen::Vector3d::UnitZ(),origin=vec3(model.coefficients,0);
        if(model.type==PrimitiveType::Cylinder){axis=vec3(model.coefficients,3);origin+=axis*axis.dot(pivot-origin);}
        else if(model.type==PrimitiveType::Plane)axis=vec3(model.coefficients,0);
        const auto frame=perpendicular_frame(axis);
        for(std::size_t j=0;j<support.size();++j) {
            const auto p=obs.points[support[j]];Eigen::VectorXd jac(d);
            const double e=signed_geometric_residual(model,p);
            if(model.type==PrimitiveType::Cylinder) {
                auto q=(p-origin).eval();const double t=q.dot(axis);auto radial=(q-t*axis).eval();
                const double length=radial.norm();if(length<kEps)continue;radial/=length;
                const double u=radial.dot(frame.first),v=radial.dot(frame.second);
                jac<<-u,-v,-t*u/scale,-t*v/scale,-1.;
            } else if(model.type==PrimitiveType::Sphere) {
                auto q=(p-origin).eval();if(q.norm()<kEps)continue;q.normalize();jac<<-q.x(),-q.y(),-q.z(),-1.;
            } else {jac<<p.dot(frame.first)/scale,p.dot(frame.second)/scale,1.;}
            double w=confidence?(*confidence)[j]:1.;
            if(robust && std::abs(e)>delta)w*=delta/std::abs(e);
            h.noalias()+=w*jac*jac.transpose();g.noalias()+=w*jac*(e/scale);
        }
        Eigen::SelfAdjointEigenSolver<Eigen::MatrixXd> es(h);
        if(es.info()!=Eigen::Success || es.eigenvalues()[d-1]<=kEps)return false;
        info.condition=es.eigenvalues()[d-1]/std::max(es.eigenvalues()[0],kEps);
        info.observable=es.eigenvalues()[0]>1e-10*es.eigenvalues()[d-1];
        info.observable_rank=0;for(int k=0;k<d;++k)if(es.eigenvalues()[k]>(observable_subspace?1e-6:1e-10)*es.eigenvalues()[d-1])++info.observable_rank;
        if(!info.observable && !observable_subspace)return false;
        Eigen::MatrixXd damped=h;damped.diagonal().array()+=lambda*(h.diagonal().array()+1e-9);
        Eigen::VectorXd step;
        if(observable_subspace){
            step=Eigen::VectorXd::Zero(d);
            for(int k=0;k<d;++k)if(es.eigenvalues()[k]>1e-6*es.eigenvalues()[d-1]){
                const auto direction=es.eigenvectors().col(k);step-=direction*(direction.dot(g)/(es.eigenvalues()[k]+lambda*es.eigenvalues()[d-1]));}
            if(step.norm()>.1)step*=.1/step.norm();
        }else step=damped.ldlt().solve(-g);
        if(!step.allFinite())return false;
        auto trial=diagnostic_model(model,true);
        if(model.type==PrimitiveType::Cylinder) {
            auto direction=(axis+step[2]*frame.first+step[3]*frame.second).normalized().eval();
            auto center=(origin+scale*(step[0]*frame.first+step[1]*frame.second)).eval();
            if(!obs.v8_fit_mode)center-=direction*direction.dot(center);
            const double radius=model.coefficients[6]+scale*step[4];if(radius<=noise*.01){lambda*=10;continue;}
            trial.coefficients={center.x(),center.y(),center.z(),direction.x(),direction.y(),direction.z(),radius};
        } else if(model.type==PrimitiveType::Sphere) {
            auto center=(origin+scale*step.head<3>()).eval();const double radius=model.coefficients[3]+scale*step[3];
            if(radius<=noise*.01){lambda*=10;continue;}
            trial.coefficients={center.x(),center.y(),center.z(),radius};
        } else {
            auto direction=(axis+step[0]*frame.first+step[1]*frame.second).normalized().eval();
            trial.coefficients={direction.x(),direction.y(),direction.z(),model.coefficients[3]+scale*step[2]};
        }
        const double next=objective(trial);
        if(std::isfinite(next) && next<loss) {
            model.coefficients=std::move(trial.coefficients);loss=next;lambda=std::max(1e-12,lambda*.3);++info.steps;
            if(step.norm()<1e-9)break;
        } else {lambda*=10;if(lambda>1e12)break;}
    }
    info.final_loss=loss;return (info.observable || (observable_subspace && info.observable_rank>0)) && std::isfinite(loss);
}

std::vector<int> geometric_sample(const std::vector<int>& support) {
    std::vector<int> points;const auto stride=std::max<std::size_t>(1,(support.size()+4095)/4096);
    for(std::size_t j=0;j<support.size();j+=stride)points.push_back(support[j]);return points;
}

double validation_loss(const Observations& obs,const std::vector<int>& points,
                       const PrimitiveModel& model,double noise) {
    if(points.empty() || !finite_coefficients(model))return std::numeric_limits<double>::infinity();
    double sum=0;for(int i:points)sum+=std::min(1.,std::pow(residual(model,obs.points[i])/(3*noise),2));
    return sum/points.size();
}

bool geometric_refit_validated(const Observations& obs,const std::vector<int>& support,double threshold,
                               const std::string& policy,const PrimitiveModel& algebraic,
                               PrimitiveModel& output,const std::vector<double>* weights=nullptr) {
    const auto sampled=geometric_sample(support);std::vector<int> train,holdout,half;
    std::vector<double> train_weights,half_weights;
    for(std::size_t j=0;j<sampled.size();++j) {
        if(j%5==0)holdout.push_back(sampled[j]);else {
            train.push_back(sampled[j]);train_weights.push_back(weights?(*weights)[j]:1.);
            if(j%2){half.push_back(sampled[j]);half_weights.push_back(weights?(*weights)[j]:1.);}
        }
    }
    if(train.size()<24 || holdout.size()<6 || half.size()<12)return false;
    auto initial=diagnostic_model(algebraic,true);
    if(!refit_model(obs,train,initial) || !finite_coefficients(initial))return false;
    auto trial=initial;GeometricFitInfo info,stability;
    const double noise=.1*threshold;
    const auto* confidence=policy=="confidence"?&train_weights:nullptr;
    if(!geometric_lm(obs,train,confidence,noise,policy!="lm",trial,info))return false;
    const double before=validation_loss(obs,holdout,initial,noise),after=validation_loss(obs,holdout,trial,noise);
    if(after>before+1e-5 || after>validation_loss(obs,holdout,algebraic,noise)+1e-5)return false;
    // Independent subsample stability in geometric prediction, not only a train RMSE.
    auto alternate=initial;
    if(!geometric_lm(obs,half,policy=="confidence"?&half_weights:nullptr,noise,policy!="lm",alternate,stability))return false;
    double variation=0;for(int i:holdout)variation+=std::abs(signed_geometric_residual(trial,obs.points[i])-signed_geometric_residual(alternate,obs.points[i]));
    if(variation/holdout.size()>noise)return false;
    if(trial.type!=PrimitiveType::Plane) {
        const int radius_index=trial.type==PrimitiveType::Cylinder?6:3;
        if(std::abs(trial.coefficients[radius_index]-alternate.coefficients[radius_index])>
           std::max(3*noise,.05*trial.coefficients[radius_index]))return false;
    }
    output=diagnostic_model(algebraic,true);output.coefficients=std::move(trial.coefficients);
    output.proposal_source+="+validated_"+policy;return true;
}
