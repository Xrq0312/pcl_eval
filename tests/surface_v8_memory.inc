void v8_memory(const std::string& output){
    const int n=10000000;Observations obs;obs.points.reserve(n);obs.normals.reserve(n);obs.normal_valid.assign(n,1);std::vector<int> ids(n);std::iota(ids.begin(),ids.end(),0);
    const auto start=Clock::now();for(int i=0;i<n;++i){double theta=2*kPi*(i%4000)/4000.;obs.points.emplace_back(std::cos(theta),std::sin(theta),(i/4000)*.001);obs.normals.emplace_back(std::cos(theta),std::sin(theta),0);}
    const auto generated=Clock::now();const auto spatial_begin=Clock::now();const auto spatial=v6_spatial_sample(obs,ids);const double spatial_seconds=seconds(spatial_begin,Clock::now());json rows=json::array();
    // Each method searches only 4096 representatives, followed by ONE streaming
    // full-support verification; no repeated KD search and no point-cloud copy.
    for(int mode:{0,2,3}){const auto begin=Clock::now();const auto sampled=geometric_sample(ids);PrimitiveModel m;m.type=PrimitiveType::Cylinder;obs.v8_fit_mode=mode;
        bool ok=mode?refit_model(obs,ids,m):refit_model(obs,sampled,m);GeometricFitInfo info;geometric_lm(obs,sampled,nullptr,.001,false,m,info);const auto fitted=Clock::now();const double loss=v8_squared_loss(obs,ids,m);
        rows.push_back({{"mode",mode},{"success",ok},{"fit_seconds",seconds(begin,fitted)},{"stream_validation_seconds",seconds(fitted,Clock::now())},{"rmse",std::sqrt(loss)},{"representatives",sampled.size()}});}
    std::ofstream stream(output);stream<<json({{"points",n},{"coordinate_normal_support_bytes",24ULL*(obs.points.capacity()+obs.normals.capacity())+obs.normal_valid.capacity()+4ULL*ids.capacity()},{"generation_seconds",seconds(start,generated)},{"spatial_representative_seconds",spatial_seconds},{"spatial_representatives",spatial.size()},{"fits",rows},{"scope","10M support fitting, actual spatial representative selection and full streaming validation; excludes PCL normals/KD-tree, candidate generation and segmentation. The benchmark does not claim end-to-end 10M detector memory."}}).dump(2);
}
