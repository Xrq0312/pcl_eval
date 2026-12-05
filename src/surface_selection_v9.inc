std::vector<PrimitiveModel> v9_select_models(std::vector<Candidate> candidates,const Observations& obs,
                                             const Config& config,double threshold,std::vector<CandidateAuditEntry>* audit) {
    std::stable_sort(candidates.begin(),candidates.end(),[](const Candidate& a,const Candidate& b) {
        if(a.model.rmse!=b.model.rmse)return a.model.rmse<b.model.rmse;
        if(a.model.score!=b.model.score)return a.model.score>b.model.score;
        return a.model.coefficients<b.model.coefficients;
    });
    const double alignment=std::cos(config.normal_angle_deg*kPi/180.),penalty=std::max(1.,.25*config.min_points);
    std::vector<int> all(obs.points.size());std::iota(all.begin(),all.end(),0);
    std::vector<PrimitiveModel> selected;
    std::vector<float> best(obs.points.size(),1.f),second(best),trial(best);
    std::vector<int> owner(obs.points.size(),-1);
    auto cost=[&](const PrimitiveModel& m,int i){return static_cast<float>(std::min(1.,v9_point_cost(obs,m,i,threshold,alignment)));};
    auto update=[&]() {
        std::fill(best.begin(),best.end(),1.f);std::fill(second.begin(),second.end(),1.f);std::fill(owner.begin(),owner.end(),-1);
        for(std::size_t m=0;m<selected.size();++m)for(int i:selected[m].points) {
            const auto c=cost(selected[m],i);
            if(c<best[i]){second[i]=best[i];best[i]=c;owner[i]=static_cast<int>(m);}else second[i]=std::min(second[i],c);
        }
    };
    for(auto& candidate:candidates) {
        auto model=std::move(candidate.model);
        if(model.points.empty())evaluate_model(model,obs,all,model.fit_threshold,alignment);
        v9_prediction_evidence(obs,model,model.points,threshold);
        if(model.points.size()<static_cast<std::size_t>(effective_min_points(config))) {
            audit_event(audit,model,"v9_selection_rejected",{},-1,"legal_support_below_minimum");continue;
        }
        std::fill(trial.begin(),trial.end(),1.f);double gain=0;int novel=0,improved=0;
        for(int i:model.points){trial[i]=cost(model,i);gain+=std::max(0.f,best[i]-trial[i]);novel+=owner[i]<0 && trial[i]<1.;improved+=owner[i]>=0 && trial[i]<best[i];}
        int replace=-1;double replacement_gain=-std::numeric_limits<double>::infinity();
        for(std::size_t m=0;m<selected.size();++m) {
            const bool duplicate=selected[m].type==model.type && support_iou(selected[m].points,model.points)>.72;
            if(!duplicate && selected.size()<static_cast<std::size_t>(config.max_models))continue;
            double loss=0;for(int i:selected[m].points)if(owner[i]==static_cast<int>(m))loss+=std::min(second[i],trial[i])-std::min(best[i],trial[i]);
            auto core=selected[m].support_domain?selected[m].support_domain->core:v6_spatial_sample(obs,selected[m].points);
            std::size_t protected_count=0,lost=0;
            for(int i:core)if(cost(selected[m],i)<.25f) {
                ++protected_count;const float alternative=owner[i]==static_cast<int>(m)?second[i]:best[i];
                lost+=std::min(alternative,trial[i])>cost(selected[m],i)+.1f;
            }
            if(protected_count>=12 && lost>.02*protected_count)continue;
            if(gain-loss>replacement_gain){replacement_gain=gain-loss;replace=static_cast<int>(m);}
        }
        const bool adding=selected.size()<static_cast<std::size_t>(config.max_models) && gain>penalty;
        if(replace>=0 && replacement_gain>1e-6 && (!adding || replacement_gain>gain-penalty)) {
            audit_event(audit,selected[replace],"v9_selection_replaced",{},model.audit_id,"better_complete_explanation",{{"net_gain",replacement_gain}});
            selected.erase(selected.begin()+replace);
        }else if(!adding) {
            audit_event(audit,model,"v9_selection_rejected",{},novel,"insufficient_addition_or_replacement_gain",{{"gain",gain},{"penalty",penalty},{"improved",static_cast<double>(improved)}});continue;
        }
        audit_event(audit,model,"v9_selection_kept",{},novel,{},{{"gain",gain},{"improved",static_cast<double>(improved)}});
        selected.push_back(std::move(model));update();
        // Retire a redundant explanation only after accounting for all points
        // that would lose their current best owner, including independent cores.
        for(int m=static_cast<int>(selected.size())-2;m>=0;--m) {
            double loss=0;for(int i:selected[m].points)if(owner[i]==m)loss+=second[i]-best[i];
            if(loss<=1e-6){audit_event(audit,selected[m],"v9_selection_redundant");selected.erase(selected.begin()+m);update();}
        }
    }
    return selected;
}
