// Fixed final ownership: a parameter-only measurement refinement. No normal
// gate, support deletion, label competition, or scene-dependent acceptance.
void v8_final_fit(const Observations& obs,const Config& config,double threshold,std::vector<PrimitiveModel>& models,
                  std::map<std::string,std::uint64_t>& counts){
    for(auto& m:models){if(m.type==PrimitiveType::Plane || m.points.size()<40)continue;
        const auto ids=v6_spatial_sample(obs,m.points);std::vector<int> train,test;
        for(std::size_t j=0;j<ids.size();++j)(j%5?train:test).push_back(ids[j]);if(train.size()<24 || test.size()<6)continue;
        ++counts["v8_final:attempts"];auto trial=diagnostic_model(m,true);GeometricFitInfo info;
        geometric_lm(obs,train,nullptr,.1*threshold,false,trial,info);
        if(config.v8_measurement){auto initialized=diagnostic_model(m,true);
            const bool fitted=m.type==PrimitiveType::Sphere?v8_sphere(obs,train,initialized):v8_refit_mode(obs,train,initialized,3);
            if(fitted){GeometricFitInfo alternate;geometric_lm(obs,train,nullptr,.1*threshold,false,initialized,alternate);
                if(v8_squared_loss(obs,test,initialized)<v8_squared_loss(obs,test,trial))trial=std::move(initialized);}}
        if(v8_squared_loss(obs,test,trial)>v8_squared_loss(obs,test,m))continue;
        double before=0,after=0,max_before=0,max_after=0;
        for(int i:m.points){const double a=residual(m,obs.points[i]),b=residual(trial,obs.points[i]);before+=a*a;after+=b*b;max_before=std::max(max_before,a);max_after=std::max(max_after,b);}
        if(after>=before || max_after>std::max(max_before,m.fit_threshold))continue;
        m.coefficients=std::move(trial.coefficients);m.rmse=std::sqrt(after/m.points.size());m.proposal_source+="+final_geometry";++counts["v8_final:accepted"];
    }
}
