bool v6_choose_parameters(const Observations& obs,const Config& config,const PrimitiveModel& original,
                           double threshold,PrimitiveModel& best,std::vector<CandidateAuditEntry>* audit) {
    const auto sampled=v6_spatial_sample(obs,original.points);std::vector<int> train,holdout;
    for(std::size_t j=0;j<sampled.size();++j)(j%5==0?holdout:train).push_back(sampled[j]);
    if(holdout.size()<6 || train.size()<24)return false;
    std::vector<PrimitiveModel> alternatives{diagnostic_model(original,true)};PrimitiveModel algebraic;
    if(fit_surface_patch(obs,train,threshold,algebraic,config))alternatives.push_back(std::move(algebraic));
    if(original.type!=PrimitiveType::Plane) {
        auto geometric=diagnostic_model(original,true);GeometricFitInfo info;
        if(geometric_lm(obs,train,nullptr,.1*threshold,true,geometric,info))alternatives.push_back(std::move(geometric));
    }
    if(config.curved_parameter_versions && alternatives.size()>1 && alternatives[1].type!=PrimitiveType::Plane) {
        // A plane seed may become a cylinder only here. Joint-stage LM could
        // never optimize that new curved type; include its geometric versions
        // without creating an additional physical instance.
        const auto initialization=diagnostic_model(alternatives[1],true);
        for(const std::string policy:{"lm","huber"}) {
            auto geometric=initialization;
            if(geometric_refit_validated(obs,train,threshold,policy,initialization,geometric)) {
                geometric.audit_id=original.audit_id;audit_event(audit,geometric,"c2_curved_"+policy+"_version");alternatives.push_back(std::move(geometric));
            } else audit_event(audit,original,"c2_curved_"+policy+"_rejected");
        }
    }
    double quality=std::numeric_limits<double>::infinity();bool accepted=false;
    for(std::size_t k=0;k<alternatives.size();++k) {
        auto& m=alternatives[k];std::vector<double> errors;double sum=0;
        if(config.v7_type_validation && original.type==PrimitiveType::Plane && !v7_observable_curvature(obs,original.points,threshold,m,config)){audit_event(audit,m,"d3_curvature_unobservable");continue;}
        for(int i:holdout) {
            const double r=residual(m,obs.points[i]);errors.push_back(r);
            const double normal=obs.normal_valid[i]?normal_alignment(m,obs.points[i],obs.normals[i]):1.;
            sum+=std::min(1.,std::pow(r/threshold,2))+.2*(1-normal);
        }
        const double q80=surface_quantile(errors,.8);if(q80>.2*threshold){audit_event(audit,m,"c2_reject_unreliable");continue;}
        const double loss=sum/holdout.size();
        if(loss+1e-5<quality) {
            m.fit_threshold=std::clamp(8*surface_quantile(errors,.5),.025*threshold,.20*threshold);
            m.audit_id=original.audit_id;m.parent_model=original.parent_model;
            m.local_scope=original.local_scope;m.scope_center=original.scope_center;m.scope_radius=original.scope_radius;
            m.proposal_source="c2_exclusive_"+std::to_string(k);best=diagnostic_model(m,true);quality=loss;accepted=true;
        }
    }
    if(accepted)audit_event(audit,best,"c2_one_parameter_version");return accepted;
}
struct V6CylinderBoundary {
    Eigen::Vector3d axis=Eigen::Vector3d::UnitZ(),origin=Eigen::Vector3d::Zero(),u=Eigen::Vector3d::UnitX(),v=Eigen::Vector3d::UnitY();
    double radius=0,zmin=0,step=0,normal50=0,normal95=0,tangent95=0,angle95=0;int angular_bins=0;bool valid=false,geometric_guard=false;
    bool full_normal=false,reliability=false,fusion=false,local=false;
    struct Cell {int points=0,core=0;double residual=0,squared=0,reliable=1;
        Eigen::Vector3d sum=Eigen::Vector3d::Zero();Eigen::Matrix3d outer=Eigen::Matrix3d::Zero();};std::map<std::pair<int,int>,Cell> cells;
    std::pair<int,int> key(const Eigen::Vector3d& p)const {
        const auto q=(p-origin).eval();double theta=std::atan2(q.dot(v),q.dot(u));if(theta<0)theta+=2*kPi;
        return {static_cast<int>(std::floor((q.dot(axis)-zmin)/step)),std::min(angular_bins-1,static_cast<int>(theta/(2*kPi)*angular_bins))};
    }
};
V6CylinderBoundary v6_cylinder_profile(const Observations& obs,const PrimitiveModel& m,double spacing,bool geometric_guard=false,const Config* config=nullptr) {
    V6CylinderBoundary p;if(m.type!=PrimitiveType::Cylinder || m.points.empty())return p;
    p.geometric_guard=geometric_guard;
    if(config){p.full_normal=config->v7_full_normal;p.reliability=config->v7_reliability;p.fusion=config->v7_fusion;p.local=config->v7_local_competition;}
    p.axis=vec3(m.coefficients,3);p.origin=vec3(m.coefficients,0);p.radius=m.coefficients[6];const auto frame=perpendicular_frame(p.axis);p.u=frame.first;p.v=frame.second;
    p.zmin=1e100;for(int i:m.points)p.zmin=std::min(p.zmin,(obs.points[i]-p.origin).dot(p.axis));
    p.step=std::max(4*spacing,.02*p.radius);p.angular_bins=std::clamp(static_cast<int>(std::ceil(2*kPi*p.radius/p.step)),16,4096);
    if(config && config->v7_anisotropic){
        std::vector<double> axial_pitch,arc_pitch;std::vector<int> ids;std::vector<float> distances;
        for(int i:v6_spatial_sample(obs,m.points)){
            const auto q=(obs.points[i]-p.origin).eval();auto radial=(q-p.axis*q.dot(p.axis)).normalized().eval();const auto tangent=p.axis.cross(radial).eval();
            double az=1e100,at=1e100;const int found=obs.tree.nearestKSearch(i,24,ids,distances);
            for(int j=1;j<found;++j){if(residual(m,obs.points[ids[j]])>m.fit_threshold)continue;const auto d=(obs.points[ids[j]]-obs.points[i]).eval();
                const double z=std::abs(d.dot(p.axis)),t=std::abs(d.dot(tangent));if(z>2*t && z>kEps)az=std::min(az,z);if(t>2*z && t>kEps)at=std::min(at,t);}
            if(az<1e99)axial_pitch.push_back(az);if(at<1e99)arc_pitch.push_back(at);
        }
        // Unsupported directions retain the legacy pitch; observed pitches are independent.
        if(axial_pitch.size()>=24)p.step=std::max(4*surface_quantile(axial_pitch,.5),1e-8*p.radius);
        if(arc_pitch.size()>=24)p.angular_bins=std::clamp(static_cast<int>(std::ceil(2*kPi*p.radius/(4*surface_quantile(arc_pitch,.5)))),16,4096);
    }
    std::vector<double> normal_errors,tangent_errors,angle_errors;
    for(int i:m.points) {
        auto& cell=p.cells[p.key(obs.points[i])];++cell.points;
        const auto q=(obs.points[i]-p.origin).eval();cell.sum+=q;cell.outer.noalias()+=q*q.transpose();
        const auto radial=(q-p.axis*q.dot(p.axis)).normalized().eval();
        const double tangential=obs.normal_valid[i]?std::abs(obs.normals[i].dot(p.axis.cross(radial))):1.;
        const double angle=obs.normal_valid[i]?std::acos(std::clamp(std::abs(obs.normals[i].dot(radial)),0.,1.)):kPi/2;
        const double axial=obs.normal_valid[i]?std::abs(obs.normals[i].dot(p.axis)):1.;
        if(axial<.05 && (!p.full_normal || (tangential<.05 && angle<.075)) && residual(m,obs.points[i])<.5*m.fit_threshold){const double r=signed_geometric_residual(m,obs.points[i]);++cell.core;cell.residual+=r;cell.squared+=r*r;normal_errors.push_back(axial);tangent_errors.push_back(tangential);angle_errors.push_back(angle);}
    }
    if(normal_errors.size()<24)return p;p.normal50=surface_quantile(normal_errors,.5);p.normal95=surface_quantile(normal_errors,.95);p.valid=true;
    p.tangent95=surface_quantile(tangent_errors,.95);p.angle95=surface_quantile(angle_errors,.95);
    for(auto& entry:p.cells)if(entry.second.core){entry.second.residual/=entry.second.core;entry.second.squared/=entry.second.core;}
    if(p.reliability || p.fusion)for(auto& entry:p.cells){
        Eigen::Vector3d normals[2];double planarity=1;bool valid=true;
        for(int scale=1;scale<=2;++scale){Eigen::Vector3d sum=Eigen::Vector3d::Zero();Eigen::Matrix3d outer=Eigen::Matrix3d::Zero();double count=0;
            for(int dz=-scale;dz<=scale;++dz)for(int dt=-scale;dt<=scale;++dt){auto it=p.cells.find({entry.first.first+dz,(entry.first.second+dt+p.angular_bins)%p.angular_bins});if(it==p.cells.end())continue;sum+=it->second.sum;outer+=it->second.outer;count+=it->second.points;}
            if(count<12){valid=false;break;}Eigen::Matrix3d covariance=outer/count-(sum/count)*(sum/count).transpose();Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(covariance);
            if(eig.info()!=Eigen::Success || eig.eigenvalues()[1]<=kEps){valid=false;break;}normals[scale-1]=eig.eigenvectors().col(0);planarity=std::min(planarity,std::clamp(1.-eig.eigenvalues()[0]/eig.eigenvalues()[1],0.,1.));}
        entry.second.reliable=valid?planarity*std::pow(std::abs(normals[0].dot(normals[1])),8):0.;
    }return p;
}
double v6_boundary_cost(const Observations& obs,const PrimitiveModel& m,int i,const V6CylinderBoundary& p) {
    if(!p.valid || !obs.normal_valid[i])return 0;const auto key=p.key(obs.points[i]);auto cell=p.cells.find(key);if(cell==p.cells.end())return 0;
    bool ambiguous=cell->second.core==0;
    for(int dz=-1;dz<=1;++dz)for(int dt=-1;dt<=1;++dt) {
        const auto neighbour=std::make_pair(key.first+dz,(key.second+dt+p.angular_bins)%p.angular_bins);
        if(!p.cells.count(neighbour))ambiguous=true;
    }
    if(!ambiguous)return 0;
    const double axial=std::abs(obs.normals[i].dot(p.axis));const double sigma=std::max(.01,3*(p.normal95-p.normal50));
    double penalty=std::max(0.,axial-p.normal95)/sigma;
    if(p.full_normal){const auto q=(obs.points[i]-p.origin).eval();const auto radial=(q-p.axis*q.dot(p.axis)).normalized().eval();
        const double tangent=std::abs(obs.normals[i].dot(p.axis.cross(radial))),angle=std::acos(std::clamp(std::abs(obs.normals[i].dot(radial)),0.,1.));
        penalty=std::max({penalty,std::max(0.,tangent-p.tangent95)/.03,std::max(0.,angle-p.angle95)/.05});}
    if(p.reliability)penalty*=cell->second.reliable;
    if(p.local && residual(m,obs.points[i])<.5*m.fit_threshold && normal_alignment(m,obs.points[i],obs.normals[i])>std::cos(.05))return 0;
    if(p.fusion){
        double mean=0,var=0,weight=0;int observed=0;
        for(int dz=-1;dz<=1;++dz)for(int dt=-1;dt<=1;++dt){auto it=p.cells.find({key.first+dz,(key.second+dt+p.angular_bins)%p.angular_bins});if(it==p.cells.end() || !it->second.core)continue;const auto& c=it->second;mean+=c.core*c.residual;var+=c.core*c.squared;weight+=c.core;++observed;}
        if(weight<12 || observed<3)return 0;mean/=weight;const double noise=std::max(.1*m.fit_threshold,std::sqrt(std::max(0.,var/weight-mean*mean)));
        const double radial=std::max(0.,std::abs(signed_geometric_residual(m,obs.points[i])-mean)/noise-3.);
        // Independent evidence with reliability weights; finite boundary alone never deletes.
        return cell->second.reliable*(penalty+radial)*std::min(1.,observed/6.);
    }
    if(p.geometric_guard) {
        // Predict smooth within-surface residual drift from observed core cells.
        // A bad boundary normal alone is insufficient evidence for deletion.
        Eigen::Matrix3d gram=Eigen::Matrix3d::Zero();Eigen::Vector3d cross=Eigen::Vector3d::Zero();double variance=0,weight=0;
        for(int dz=-1;dz<=1;++dz)for(int dt=-1;dt<=1;++dt){auto it=p.cells.find({key.first+dz,(key.second+dt+p.angular_bins)%p.angular_bins});if(it==p.cells.end() || !it->second.core)continue;
            const auto& c=it->second;const double w=c.core;Eigen::Vector3d x(1,dz,dt);gram.noalias()+=w*x*x.transpose();cross+=w*x*c.residual;variance+=w*std::max(0.,c.squared-c.residual*c.residual);weight+=w;}
        Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(gram);if(eig.info()!=Eigen::Success || eig.eigenvalues()[0]<=1e-8*eig.eigenvalues()[2])return 0;
        const Eigen::Vector3d prediction=gram.ldlt().solve(cross);const double floor=1e-12*std::max(1.,p.radius);
        const double uncertainty=std::max(floor,std::sqrt(variance/std::max(1.,weight)));
        const double discrepancy=std::abs(signed_geometric_residual(m,obs.points[i])-prediction[0]);
        penalty*=std::clamp((discrepancy-3*uncertainty)/(3*uncertainty),0.,1.);
    }
    if(cell->second.core)penalty+=std::max(0.,std::abs(signed_geometric_residual(m,obs.points[i])-cell->second.residual)-m.fit_threshold)/m.fit_threshold;
    return penalty;
}
