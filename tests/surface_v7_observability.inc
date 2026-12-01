void v7_observability(const std::string& output){
    nlohmann::json rows=nlohmann::json::array();
    for(double arc:{.15,.5,2.})for(double initial_radius:{.2,1.,5.}){
        std::vector<Eigen::Vector3d> points,normals;for(int z=0;z<25;++z)for(int t=0;t<80;++t){const double angle=arc*(t/79.-.5);const double noise=.001*std::sin(t*37+z*13);points.emplace_back((1+noise)*std::cos(angle),(1+noise)*std::sin(angle),z*.02);normals.emplace_back(std::cos(angle),std::sin(angle),0);}
        auto obs=obs_v6(points,normals);std::vector<int> support(points.size());std::iota(support.begin(),support.end(),0);
        for(bool restricted:{false,true}){PrimitiveModel m;m.type=PrimitiveType::Cylinder;m.coefficients={1-initial_radius,0,0,0,0,1,initial_radius};m.fit_threshold=.01;GeometricFitInfo info;
            const bool ok=geometric_lm(obs,support,nullptr,.001,true,m,info,restricted);double sse=0;for(int i:support)sse+=std::pow(residual(m,obs.points[i]),2);auto uncertainty=v6_uncertainty(obs,support,m,.001);
            rows.push_back({{"arc",arc},{"initial_radius",initial_radius},{"restricted",restricted},{"success",ok},{"radius",m.coefficients[6]},{"radius_error",std::abs(m.coefficients[6]-1.)},{"visible_rmse",std::sqrt(sse/support.size())},{"rank",info.observable_rank},{"condition",info.condition},{"radius_sigma_linearized",uncertainty.radius},{"parameter_confidence",info.observable_rank<5?"low; null direction interval unbounded":"local linearized only"}});
            ensure_v6(!restricted || info.final_loss<=info.initial_loss,"subspace updates must decrease visible-domain loss");
        }
    }
    std::ofstream stream(output);stream<<rows.dump(2);
}
