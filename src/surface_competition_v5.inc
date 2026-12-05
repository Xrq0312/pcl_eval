// B1-B4 are downstream experiments. Accepted hypotheses remain input-only.
std::vector<Candidate> read_frozen_candidates(const Observations& obs,const Config& config,double threshold) {
    std::ifstream stream(config.accepted_candidates_file);if(!stream)throw std::runtime_error("cannot read accepted candidates");
    nlohmann::json saved;stream>>saved;
    if(saved.at("num_points").get<std::size_t>()!=obs.points.size() ||
       saved.at("config").at("seed").get<std::uint64_t>()!=config.seed ||
       std::abs(saved.at("config").at("distance").get<double>()-threshold)>1e-12)
        throw std::runtime_error("frozen candidate input/seed/threshold mismatch");
    std::vector<Candidate> result;
    std::map<std::uint64_t,std::shared_ptr<const SupportDomain>> domains;
    std::map<std::uint64_t,std::shared_ptr<const GeometryLineage>> lineages;
    if(saved.contains("geometry_lineages")) {
        if(saved.value("geometry_lineage_schema",0)!=1)throw std::runtime_error("unsupported geometry lineage schema");
        for(const auto& entry:saved.at("geometry_lineages")) {
            auto geometry=std::make_shared<GeometryLineage>();geometry->id=entry.at("id").get<std::uint64_t>();
            const auto type=entry.at("type").get<std::string>();
            if(type!="plane" && type!="sphere" && type!="cylinder")throw std::runtime_error("invalid frozen geometry type");
            geometry->type=type=="plane"?PrimitiveType::Plane:type=="sphere"?PrimitiveType::Sphere:PrimitiveType::Cylinder;
            geometry->coefficients=entry.at("coefficients").get<std::vector<double>>();geometry->fit_threshold=entry.at("fit_threshold").get<double>();
            if(geometry->coefficients.size()!=(geometry->type==PrimitiveType::Cylinder?7:4) || !(geometry->fit_threshold>0) ||
               !std::all_of(geometry->coefficients.begin(),geometry->coefficients.end(),[](double x){return std::isfinite(x);}))throw std::runtime_error("invalid frozen lineage parameters");
            if(!lineages.emplace(geometry->id,geometry).second)throw std::runtime_error("duplicate frozen geometry lineage ID");
        }
    }
    if(saved.contains("support_domains")) {
        if(saved.value("support_domain_schema",0)!=1)throw std::runtime_error("unsupported support domain schema");
        for(const auto& entry:saved.at("support_domains")) {
            auto domain=std::make_shared<SupportDomain>();domain->id=entry.at("id").get<std::uint64_t>();
            auto decode=[&](const nlohmann::json& ranges,std::vector<int>& indices) {
                for(const auto& range:ranges) {
                    const auto first=range.at(0).get<std::int64_t>(),count=range.at(1).get<std::int64_t>();
                    if(first<0 || count<=0 || first>=static_cast<std::int64_t>(obs.points.size()) || count>static_cast<std::int64_t>(obs.points.size())-first ||
                       (!indices.empty() && first<=indices.back()))throw std::runtime_error("invalid frozen support range");
                    for(std::int64_t i=first;i<first+count;++i)indices.push_back(static_cast<int>(i));
                }
            };
            decode(entry.at("point_ranges"),domain->points);decode(entry.at("core_ranges"),domain->core);
            if(!std::includes(domain->points.begin(),domain->points.end(),domain->core.begin(),domain->core.end()))throw std::runtime_error("frozen core outside support domain");
            if(!domains.emplace(domain->id,domain).second)throw std::runtime_error("duplicate frozen support domain ID");
        }
    }
    for(const auto& entry:saved.at("diagnostics").at("proposals")) {
        PrimitiveModel m;auto type=entry.at("type").get<std::string>();
        m.type=type=="plane"?PrimitiveType::Plane:type=="sphere"?PrimitiveType::Sphere:PrimitiveType::Cylinder;
        m.coefficients=entry.at("coefficients").get<std::vector<double>>();
        m.rmse=entry.at("rmse").get<double>();m.score=entry.at("score").get<double>();
        m.fit_threshold=entry.at("fit_threshold").get<double>();m.diagnostic_support_points=entry.at("points").get<std::size_t>();
        m.audit_id=entry.value("audit_id",-1);m.proposal_source=entry.at("proposal_source").get<std::string>();
        m.lineage_id=entry.value("lineage_id",static_cast<std::int64_t>(m.audit_id));
        m.ancestor_ids=entry.value("ancestor_ids",std::vector<int>{});m.proposal_seeds=entry.value("proposal_seeds",std::vector<int>{});
        m.curvature_assessed=entry.value("curvature_assessed",entry.contains("curvature_identifiable") && entry["curvature_identifiable"].is_boolean());
        if(entry.contains("curvature_identifiable") && entry["curvature_identifiable"].is_boolean())m.curvature_identifiable=entry["curvature_identifiable"].get<bool>();
        m.prediction_variance=entry.value("prediction_variance",0.);
        if(entry.contains("support_domain_id")) {
            const auto found=domains.find(entry.at("support_domain_id").get<std::uint64_t>());
            if(found==domains.end())throw std::runtime_error("missing frozen support domain");m.support_domain=found->second;
        }
        if(entry.contains("geometry_lineage_id")) {
            const auto found=lineages.find(entry.at("geometry_lineage_id").get<std::uint64_t>());
            if(found==lineages.end())throw std::runtime_error("missing frozen geometry lineage");m.geometry_lineage=found->second;
        }
        if(entry.contains("local_scope_center")) {
            m.local_scope=true;auto c=entry.at("local_scope_center").get<std::vector<double>>();
            m.scope_center=Eigen::Vector3d(c[0],c[1],c[2]);m.scope_radius=entry.at("local_scope_radius").get<double>();
        }
        if(!finite_coefficients(m))throw std::runtime_error("invalid frozen hypothesis");
        result.push_back({std::move(m)});
    }
    return result;
}

double common_model_cost(const Observations& obs,const PrimitiveModel& m,int i,double noise,double min_alignment,const Config* config=nullptr) {
    if(config && config->unified_scale)return std::min(1.,v6_energy_cost(obs,m,i,10*noise,min_alignment));
    if(m.local_scope && (obs.points[i]-m.scope_center).norm()>m.scope_radius)return 1.;
    const double distance=residual(m,obs.points[i]);
    if(!std::isfinite(distance) || distance>m.fit_threshold)return 1.;
    const double alignment=obs.normal_valid[i]?normal_alignment(m,obs.points[i],obs.normals[i]):1.;
    if(alignment<min_alignment)return 1.;
    return std::min(1.,std::pow(distance/(3*noise),2)+.2*(1-alignment));
}

std::vector<PrimitiveModel> select_quality_models(const std::vector<Candidate>& candidates,const Observations& obs,
                                                 const Config& config,double threshold,
                                                 std::vector<CandidateAuditEntry>* audit) {
    const double noise=.1*threshold,alignment=std::cos(config.normal_angle_deg*kPi/180.);
    std::vector<int> pilot;const auto stride=std::max<std::size_t>(1,(obs.points.size()+8191)/8192);
    for(std::size_t i=0;i<obs.points.size();i+=stride)pilot.push_back(static_cast<int>(i));
    const double penalty=config.energy_complexity?5*std::log(static_cast<double>(pilot.size())):std::max(1.,.25*config.min_points*pilot.size()/obs.points.size());
    struct Active {int candidate;std::vector<float> costs;};std::vector<Active> active;
    std::vector<int> order(candidates.size());std::iota(order.begin(),order.end(),0);
    std::stable_sort(order.begin(),order.end(),[&](int a,int b){return candidates[a].model.rmse<candidates[b].model.rmse;});
    std::vector<float> best(pilot.size(),1.f),second(pilot.size(),1.f);std::vector<int> owner(pilot.size(),-1);
    auto update=[&]() {
        std::fill(best.begin(),best.end(),1.f);std::fill(second.begin(),second.end(),1.f);std::fill(owner.begin(),owner.end(),-1);
        for(std::size_t a=0;a<active.size();++a)for(std::size_t j=0;j<pilot.size();++j) {
            const float c=active[a].costs[j];
            if(c<best[j]){second[j]=best[j];best[j]=c;owner[j]=static_cast<int>(a);}else second[j]=std::min(second[j],c);
        }
    };
    for(int pass=0;pass<2;++pass)for(int id:order) {
        if(std::any_of(active.begin(),active.end(),[&](const Active& a){return a.candidate==id;}))continue;
        const auto& model=candidates[id].model;std::vector<float> costs(pilot.size());double gain=0;
        for(std::size_t j=0;j<pilot.size();++j){costs[j]=static_cast<float>(common_model_cost(obs,model,pilot[j],noise,alignment,&config));gain+=std::max(0.f,best[j]-costs[j]);}
        if(gain<=penalty){audit_event(audit,model,"b1_no_explanation_gain");continue;}
        int replace=-1;
        if(active.size()>=static_cast<std::size_t>(config.max_models)) {
            double smallest=std::numeric_limits<double>::infinity();
            for(std::size_t a=0;a<active.size();++a) {
                double loss=0;for(std::size_t j=0;j<pilot.size();++j)if(owner[j]==static_cast<int>(a))loss+=std::min(second[j],costs[j])-std::min(best[j],costs[j]);
                if(loss<smallest){smallest=loss;replace=static_cast<int>(a);}
            }
            if(gain<=smallest+penalty){audit_event(audit,model,"b1_replacement_not_better");continue;}
            audit_event(audit,candidates[active[replace].candidate].model,"b1_replaced_by_"+std::to_string(model.audit_id));
            active.erase(active.begin()+replace);
        }
        active.push_back({id,std::move(costs)});audit_event(audit,model,"b1_added");update();
        // Delete redundant hypotheses after every improving addition.
        for(int a=static_cast<int>(active.size())-1;a>=0;--a) {
            double loss=0;for(std::size_t j=0;j<pilot.size();++j)if(owner[j]==a)loss+=second[j]-best[j];
            if(loss<penalty){audit_event(audit,candidates[active[a].candidate].model,"b1_deleted_redundant");active.erase(active.begin()+a);update();}
        }
    }
    std::vector<int> all(obs.points.size());std::iota(all.begin(),all.end(),0);std::vector<PrimitiveModel> models;
    for(const auto& a:active) {
        auto m=diagnostic_model(candidates[a.candidate].model,true);const double score=m.score,rmse=m.rmse;
        evaluate_model(m,obs,all,m.fit_threshold,alignment);m.score=score;m.rmse=rmse;models.push_back(std::move(m));
    }
    return models;
}

std::vector<int> common_assign(const Observations& obs,const std::vector<PrimitiveModel>& models,const Config& config,double threshold) {
    std::vector<int> labels(obs.points.size(),-1);const double alignment=std::cos(config.normal_angle_deg*kPi/180.);
    for(std::size_t i=0;i<obs.points.size();++i) {
        double best=1.;for(std::size_t m=0;m<models.size();++m) {
            const double cost=common_model_cost(obs,models[m],static_cast<int>(i),.1*threshold,alignment,&config);
            if(cost<best){best=cost;labels[i]=static_cast<int>(m);}
        }
    }return labels;
}

void soft_refine_models(const Observations& obs,const Config& config,double threshold,
                        const std::vector<PrimitiveModel>& reservoir,std::vector<PrimitiveModel>& models,
                        std::vector<int>& labels,std::vector<CandidateAuditEntry>* audit) {
    const double noise=.1*threshold,alignment=std::cos(config.normal_angle_deg*kPi/180.);
    // Inactive hypotheses remain descriptors. Probe their explanation gain,
    // including points currently occupied by other models, before each pass.
    for(int pass=0;pass<4;++pass) {
        std::vector<Candidate> all;for(const auto& m:models)all.push_back({diagnostic_model(m,true)});
        for(const auto& m:reservoir)if(std::none_of(models.begin(),models.end(),[&](const PrimitiveModel& a){return a.audit_id==m.audit_id;}))all.push_back({m});
        auto active=select_quality_models(all,obs,config,threshold,audit);
        for(const auto& m:active)if(std::none_of(models.begin(),models.end(),[&](const PrimitiveModel& a){return a.audit_id==m.audit_id;}))audit_event(audit,m,"b3_reactivated");
        models=std::move(active);
        std::vector<std::vector<int>> supports(models.size());std::vector<std::vector<double>> weights(models.size());
        std::vector<std::uint64_t> seen(models.size(),0);
        const double temperature=std::pow(.5,pass);
        for(std::size_t i=0;i<obs.points.size();++i) {
            std::vector<std::pair<int,double>> preference;double total=std::exp(-1./temperature);
            for(std::size_t m=0;m<models.size();++m) {
                const double cost=common_model_cost(obs,models[m],static_cast<int>(i),noise,alignment,&config);
                if(cost<1.){const double p=std::exp(-cost/temperature);preference.emplace_back(static_cast<int>(m),p);total+=p;}
            }
            for(auto entry:preference) {
                const int m=entry.first;const double w=preference.size()==1?1.:entry.second/total;
                if(w<.05)continue;
                const std::uint64_t count=++seen[m];
                const auto hash=(static_cast<std::uint64_t>(i)+1)*0x9e3779b97f4a7c15ULL^(static_cast<std::uint64_t>(m)+1)*0xbf58476d1ce4e5b9ULL;
                const auto slot=supports[m].size()<4096?supports[m].size():hash%count;
                if(slot>=4096)continue;
                if(slot==supports[m].size()){supports[m].push_back(static_cast<int>(i));weights[m].push_back(w);}
                else {supports[m][slot]=static_cast<int>(i);weights[m][slot]=w;}
            }
        }
        for(std::size_t m=0;m<models.size();++m)if(supports[m].size()>=24) {
            auto trial=diagnostic_model(models[m],true);
            if(geometric_refit_validated(obs,supports[m],threshold,"confidence",models[m],trial,&weights[m])) {
                audit_event(audit,trial,"b3_weighted_refit");models[m].coefficients=std::move(trial.coefficients);
            } else audit_event(audit,models[m],"b3_rollback");
        }
    }
    labels=common_assign(obs,models,config,threshold);
}

void refine_coaxial_models(const Observations& obs,const Config&,double threshold,
                           std::vector<PrimitiveModel>& models,std::vector<CandidateAuditEntry>* audit) {
    // Pairwise constraint proposals do not transitively force a whole group.
    for(std::size_t a=0;a<models.size();++a)for(std::size_t b=a+1;b<models.size();++b) {
        if(models[a].type!=PrimitiveType::Cylinder || models[b].type!=PrimitiveType::Cylinder)continue;
        auto u=vec3(models[a].coefficients,3),v=vec3(models[b].coefficients,3);
        if(u.dot(v)<0)v=-v;
        if(u.dot(v)<std::cos(5*kPi/180.))continue;
        const auto delta=(vec3(models[b].coefficients,0)-vec3(models[a].coefficients,0)).eval();
        if((delta-u*delta.dot(u)).norm()>threshold)continue;
        std::vector<int> support=models[a].points;support.insert(support.end(),models[b].points.begin(),models[b].points.end());
        std::sort(support.begin(),support.end());support.erase(std::unique(support.begin(),support.end()),support.end());
        std::vector<int> train,holdout;for(std::size_t j=0;j<support.size();++j)(j%5==0?holdout:train).push_back(support[j]);
        if(train.size()<48 || holdout.size()<12)continue;
        Eigen::Matrix3d scatter=Eigen::Matrix3d::Zero();
        for(int i:train)if(obs.normal_valid[i]) {
            const double e=std::min(residual(models[a],obs.points[i]),residual(models[b],obs.points[i]));
            const double w=std::min(1.,.1345*threshold/std::max(e,kEps));
            scatter+=w*obs.normals[i]*obs.normals[i].transpose();
        }
        Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> es(scatter);if(es.info()!=Eigen::Success)continue;
        auto axis=canonical_direction(es.eigenvectors().col(0));auto frame=perpendicular_frame(axis);
        // Fit a common transverse center and two radii with alternating robust radial updates.
        auto center=(.5*(vec3(models[a].coefficients,0)+vec3(models[b].coefficients,0))).eval();center-=axis*axis.dot(center);
        double radii[2]={models[a].coefficients[6],models[b].coefficients[6]};
        for(int iteration=0;iteration<12;++iteration) {
            Eigen::Matrix4d h=Eigen::Matrix4d::Zero();Eigen::Vector4d g=Eigen::Vector4d::Zero();
            for(int i:train) {
                auto q=(obs.points[i]-center).eval();q-=axis*q.dot(axis);const double distance=q.norm();if(distance<kEps)continue;
                const int k=std::abs(distance-radii[0])<std::abs(distance-radii[1])?0:1;
                const double e=distance-radii[k],w=std::min(1.,.1345*threshold/std::max(std::abs(e),kEps));
                Eigen::Vector4d jac(-q.dot(frame.first)/distance,-q.dot(frame.second)/distance,k==0?-1.:0.,k==1?-1.:0.);
                h+=w*jac*jac.transpose();g+=w*jac*e;
            }
            h.diagonal().array()+=1e-9;const Eigen::Vector4d step=h.ldlt().solve(-g);if(!step.allFinite())break;
            center+=step[0]*frame.first+step[1]*frame.second;radii[0]+=step[2];radii[1]+=step[3];
            if(step.norm()<1e-10)break;
        }
        if(radii[0]<=0 || radii[1]<=0)continue;
        PrimitiveModel ta=diagnostic_model(models[a],true),tb=diagnostic_model(models[b],true);
        ta.coefficients={center.x(),center.y(),center.z(),axis.x(),axis.y(),axis.z(),radii[0]};tb.coefficients=ta.coefficients;tb.coefficients[6]=radii[1];
        double old_loss=0,new_loss=0;int count[2]={0,0};Eigen::Vector2d angular[2]={Eigen::Vector2d::Zero(),Eigen::Vector2d::Zero()};
        double axial_min[2]={1e100,1e100},axial_max[2]={-1e100,-1e100};
        for(int i:holdout) {
            const double da=residual(ta,obs.points[i]),db=residual(tb,obs.points[i]);const int k=da<db?0:1;
            old_loss+=std::min({1.,std::pow(residual(models[a],obs.points[i])/(.3*threshold),2),std::pow(residual(models[b],obs.points[i])/(.3*threshold),2)});
            new_loss+=std::min(1.,std::pow(std::min(da,db)/(.3*threshold),2));
            auto q=(obs.points[i]-center).eval();const double theta=std::atan2(q.dot(frame.second),q.dot(frame.first));angular[k]+=Eigen::Vector2d(std::cos(theta),std::sin(theta));
            const double z=q.dot(axis);axial_min[k]=std::min(axial_min[k],z);axial_max[k]=std::max(axial_max[k],z);++count[k];
        }
        // Distinct radii require evidence for both modes; single-cylinder alternative pays 5 DOF.
        const double mean_radius=.5*(radii[0]+radii[1]);double single_loss=0;
        for(int i:holdout){auto q=(obs.points[i]-center).eval();q-=axis*q.dot(axis);single_loss+=std::min(1.,std::pow((q.norm()-mean_radius)/(.3*threshold),2));}
        bool geometry=true;for(int k=0;k<2;++k)geometry=geometry && count[k]>=6 && angular[k].norm()/std::max(1,count[k])<.995 && axial_max[k]-axial_min[k]>threshold;
        for(int k=0;k<2;++k) {
            double before=0,after=0;int checked=0;
            const auto& old=models[k==0?a:b];const auto& trial=k==0?ta:tb;
            for(std::size_t j=0;j<old.points.size();j+=5) {
                const int i=old.points[j];if(!std::binary_search(holdout.begin(),holdout.end(),i))continue;
                before+=huber_value(residual(old,obs.points[i]),.1345*threshold);
                after+=huber_value(residual(trial,obs.points[i]),.1345*threshold);++checked;
            }
            geometry=geometry && checked>=6 && after<=before+1e-12;
        }
        const double complexity=std::log(static_cast<double>(holdout.size()));
        if(geometry && new_loss<=old_loss && new_loss+6*complexity<single_loss+5*complexity) {
            models[a].coefficients=std::move(ta.coefficients);models[b].coefficients=std::move(tb.coefficients);
            audit_event(audit,models[a],"b4_shared_axis");audit_event(audit,models[b],"b4_shared_axis");
        } else audit_event(audit,models[a],"b4_constraint_rejected");
    }
}
