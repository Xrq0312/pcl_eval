#include "../src/primitive_pipeline.cpp"
#include <iostream>

using namespace pcl_eval;
void check(bool value,const char* message){if(!value)throw std::runtime_error(message);}
PrimitiveModel plane(double z,const std::vector<int>& points,double tolerance=.01){
    PrimitiveModel m;m.type=PrimitiveType::Plane;m.coefficients={0,0,1,-z};m.points=points;m.fit_threshold=tolerance;return m;
}
Observations observations(const std::vector<Eigen::Vector3d>& points){
    Config cfg;std::vector<Eigen::Vector3d> normals(points.size(),Eigen::Vector3d::UnitZ());
    return prepare_observations(points,cfg,&normals,nullptr);
}
void support_tests(){
    auto obs=observations({{0,0,0},{1,0,0},{0,1,0},{0,0,.1},{1,0,.1},{0,1,.1}});
    Config cfg;cfg.stage=PipelineStage::SurfaceRefine;cfg.min_points=3;cfg.surface_legal_support=true;
    std::vector<PrimitiveModel> models{plane(0,{0,1,2,3,4,5})};std::vector<int> labels;std::map<std::string,std::uint64_t> counts;
    compete_surface_models(obs,cfg,models,labels,counts);
    check(models.size()==1 && models[0].points.size()==3,"stale merged support must pass final geometric threshold");
    check(labels[3]==-1,"out-of-threshold point cannot keep a label");
    cfg.min_points=4;cfg.surface_redistribute=true;
    models={plane(0,{0,1,2,3,4,5},1),plane(.1,{3,4},1)};
    compete_surface_models(obs,cfg,models,labels,counts);
    check(models.size()==1 && models[0].points.size()==6,"points owned by a retired model must return to a legal surviving model");
}
void graph_tests(){
    std::vector<Eigen::Vector3d> p;
    for(int i=0;i<24;++i)p.emplace_back(.001*(i%6),.001*(i/6),0);
    p.emplace_back(.03,.001,0);auto obs=observations(p);Config cfg;
    auto old=surface_graph(obs,.001,cfg);check(old.count==2,"fixture must contain a missing reverse-only KNN edge");
    cfg.surface_knn_union=true;auto fixed=surface_graph(obs,.001,cfg);check(fixed.count==1,"union KNN must include sparse-to-dense edges regardless of point index");
    cfg.compact_memory=true;auto compact=surface_graph(obs,.001,cfg);
    check(compact.neighbors.capacity()==compact.neighbors.size(),"compact KNN must allocate unique union edges rather than keep duplicate directed-edge capacity");
    check(compact.component==fixed.component,"compact graph must preserve components");
    for(std::size_t i=0;i<p.size();++i){
        std::vector<int> a(fixed.neighbors.begin()+fixed.offsets[i],fixed.neighbors.begin()+fixed.offsets[i+1]);
        std::vector<int> b(compact.neighbors.begin()+compact.offsets[i],compact.neighbors.begin()+compact.offsets[i+1]);
        std::sort(a.begin(),a.end());check(a==b,"compact graph must preserve deduplicated union adjacency");
    }
    std::reverse(p.begin(),p.end());obs=observations(p);
    check(surface_graph(obs,.001,cfg).count==1,"corrected connectivity must survive reversal of input order");
}
void transaction_tests(){
    std::vector<Eigen::Vector3d> p;
    for(int y=0;y<10;++y)for(int x=0;x<10;++x)p.emplace_back(.1*x,.1*y,0);
    for(int i=0;i<8;++i)p.emplace_back(.1*i,.5,100);
    auto obs=observations(p);std::vector<int> support(p.size());std::iota(support.begin(),support.end(),0);
    auto model=plane(0,support);auto original=model.coefficients;Config cfg;cfg.transactional_refit=true;cfg.refit_drift_guard=true;
    check(!refit_transaction(obs,cfg,support,.01,model),"old parameters cannot validate a contaminated new support on rollback");
    check(model.coefficients==original,"a drifted least-squares update must not overwrite the reliable model");
    auto failed=plane(0,support);failed.type=PrimitiveType::Cylinder;failed.coefficients={0,0,0,0,0,1,1};
    const auto saved=failed.coefficients;auto invalid_normals=obs;invalid_normals.normal_valid.assign(p.size(),0);
    cfg.refit_drift_guard=false;
    check(!refit_transaction(invalid_normals,cfg,support,.01,failed) && failed.coefficients==saved,
          "failed transactions must preserve old parameters while rejecting illegal new support");
    auto compact=diagnostic_model(model,true);check(compact.points.capacity()==0 && compact.diagnostic_support_points==support.size(),"diagnostic snapshots must not retain support arrays");
    check(diagnostic_model(compact,true).diagnostic_support_points==support.size(),"nested compact snapshots must preserve their logical support count");
    model.rmse=100;cfg.joint_threshold_policy="fixed";check(joint_threshold(obs,cfg,model,.01)==.01,"fixed policy must never inflate threshold");
    cfg.joint_threshold_policy="robust";check(joint_threshold(obs,cfg,model,.01)<=.01,"robust policy must resist outliers without threshold feedback");
}
void pool_test(){
    std::vector<Candidate> pool;
    for(int i=0;i<10;++i){auto m=plane(0,{0,1,2,3,4,5,6,7,8,9,10,11});m.score=100-i;pool.push_back({m});}
    auto m=plane(1,{12,13,14,15,16,17,18,19,20,21,22,23});m.score=50;pool.push_back({m});
    trim_pool(pool,2,true);check(pool.size()==2 && pool[1].model.coefficients[3]==-1,"duplicate hypotheses must not consume the entire pool");
}
void lazy_support_test(){
    std::vector<Eigen::Vector3d> points;
    for(int y=0;y<10;++y)for(int x=0;x<10;++x)points.emplace_back(.1*x,.1*y,y<8?0:1);
    auto obs=observations(points);Config cfg;cfg.compact_memory=true;cfg.min_points=3;
    std::vector<Candidate> candidates;
    for(int i=0;i<3;++i){auto model=plane(i==2?1:0,{});model.diagnostic_support_points=i==2?20:80;
        model.score=static_cast<double>(model.diagnostic_support_points);candidates.push_back({std::move(model)});}
    auto selected=select_models(std::move(candidates),cfg,100,&obs);
    check(selected.size()==2 && selected[0].points.size()==80 && selected[1].points.size()==20,
          "lazy candidate supports must preserve ranking, deduplication and actual point ownership");
}
void surface_graph_test(){
    std::vector<Eigen::Vector3d> p;for(int i=0;i<9;++i)p.emplace_back(i,0,0);auto obs=observations(p);
    SurfaceGraph graph;graph.offsets={0,1,3,5,7,9,11,13,15,16};
    graph.neighbors={1,0,2,1,3,2,4,3,5,4,6,5,7,6,8,7};
    std::vector<PrimitiveModel> models={plane(0,{0,1,2,6,7,8}),plane(0,{3,4,5})};
    std::vector<int> labels={0,0,0,1,1,1,0,0,0};Config cfg;cfg.min_points=3;
    std::map<std::string,std::uint64_t> counts;split_surface_support(obs,cfg,graph,models,labels,counts);
    check(models.size()==3 && labels[0]!=labels[8],"physical object connectivity must not imply surface-support connectivity");
}
void curvature_and_rescue_tests(){
    std::vector<Eigen::Vector3d> p,normals;
    for(int z=0;z<12;++z)for(int a=0;a<80;++a){
        const double t=2*kPi*a/80;p.emplace_back(std::cos(t),std::sin(t),.08*z);
        normals.emplace_back(std::cos(t),std::sin(t),0);
    }
    Config cfg;cfg.compact_memory=true;cfg.surface_knn_union=true;
    auto obs=prepare_observations(p,cfg,&normals,nullptr);auto graph=surface_graph(obs,.08,cfg);
    auto curvature=surface_curvatures(obs,graph);const auto k=curvature[6*80+20];
    check(k.allFinite() && k[0]<.05 && k[1]>.9 && k[1]<1.1,"normal differential must recover the cylinder's principal curvatures");
    p.clear();for(int layer=0;layer<2;++layer)for(int y=0;y<10;++y)for(int x=0;x<10;++x)p.emplace_back(.1*x,.1*y,3*layer);
    obs=observations(p);graph=surface_graph(obs,.1,cfg);curvature=surface_curvatures(obs,graph);
    check(curvature[55].allFinite() && curvature[55].norm()<1e-10,"constant normals must yield zero planar curvature");
    std::vector<int> old(100);std::iota(old.begin(),old.end(),0);
    std::vector<PrimitiveModel> models{plane(0,old)};std::vector<int> labels(200,-1);std::fill(labels.begin(),labels.begin()+100,0);
    cfg.stage=PipelineStage::SurfaceRefine;cfg.min_points=40;cfg.surface_legal_support=true;cfg.surface_redistribute=true;
    std::map<std::string,std::uint64_t> counts;
    rescue_surface_regions(obs,cfg,graph,.01,models,labels,counts);
    check(models.size()==2 && std::all_of(labels.begin(),labels.end(),[](int v){return v>=0;}),"independently validated residual hypotheses must recover an unassigned plane");
    check(std::all_of(labels.begin(),labels.begin()+100,[](int v){return v==0;}),"residual rescue must preserve existing ownership");
}
int main(int argc,char** argv){try{
    if(argc==3 && (std::string(argv[1])=="--memory-grid" || std::string(argv[1])=="--memory-grid-legacy")){
        const int n=std::stoi(argv[2]),w=1000,h=n/w;Observations obs;
        obs.points.resize(n);obs.pixel_to_point.resize(n);obs.grid_width=w;obs.grid_height=h;
        for(int i=0;i<n;++i){obs.points[i]=Eigen::Vector3d((i%w)*.001,(i/w)*.001,0);obs.pixel_to_point[i]=i;}
        Config cfg;cfg.compact_memory=std::string(argv[1])=="--memory-grid";auto graph=surface_graph(obs,.001,cfg);
        obs.normal_valid.assign(n,0);std::vector<int> all(n);std::iota(all.begin(),all.end(),0);
        auto sparse=plane(0,{});sparse.coefficients={0,1,0,0};evaluate_model(sparse,obs,all,.00001,0);
        std::vector<PrimitiveModel> diagnostics;for(int j=0;j<12;++j)diagnostics.push_back(diagnostic_model(sparse,true));
        std::size_t diagnostic_bytes=0;for(const auto& m:diagnostics)diagnostic_bytes+=4*m.points.capacity();
        std::cout<<"points="<<n<<" components="<<graph.count<<" graph_capacity_bytes="<<4ULL*(graph.component.capacity()+graph.offsets.capacity()+graph.neighbors.capacity())
                 <<" sparse_support="<<sparse.points.size()<<" sparse_capacity_bytes="<<4*sparse.points.capacity()<<" diagnostic_support_bytes="<<diagnostic_bytes<<'\n';return 0;
    }
    support_tests();graph_tests();transaction_tests();pool_test();lazy_support_test();surface_graph_test();curvature_and_rescue_tests();
    std::cout<<"ALL SURFACE INVARIANT TESTS PASSED\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
