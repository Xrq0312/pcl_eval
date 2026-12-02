#ifdef CORRECTNESS_BASELINE
#include "../results/code_correctness_review/baseline/src/primitive_pipeline.cpp"
#include "../results/code_correctness_review/baseline/include/pcl_eval/cloud_io.hpp"
#else
#include "../src/primitive_pipeline.cpp"
#include "pcl_eval/cloud_io.hpp"
#endif
#include <iostream>
using namespace pcl_eval;
namespace {
void require_code(bool ok,const char* why){if(!ok)throw std::runtime_error(why);}
Observations make_review_observations(const std::vector<Eigen::Vector3d>& p){Observations o;o.points=p;o.normals.assign(p.size(),Eigen::Vector3d::UnitZ());o.normal_valid.assign(p.size(),1);return o;}
PrimitiveModel flat(double z,double gate=.1){PrimitiveModel m;m.type=PrimitiveType::Plane;m.coefficients={0,0,1,-z};m.fit_threshold=gate;return m;}
void consistent(const Observations& obs,const std::vector<PrimitiveModel>& models,const std::vector<int>& labels){
    std::vector<std::vector<int>> expected(models.size());for(std::size_t i=0;i<labels.size();++i){require_code(labels[i]>=-1 && labels[i]<static_cast<int>(models.size()),"invalid label");if(labels[i]>=0)expected[labels[i]].push_back(static_cast<int>(i));}
    for(std::size_t j=0;j<models.size();++j){const auto& m=models[j];require_code(m.points==expected[j],"labels and model support differ");double sum=0;for(int i:m.points){const double r=residual(m,obs.points[i]);sum+=r*r;}
        require_code(std::abs(m.rmse-(m.points.empty()?0:std::sqrt(sum/m.points.size())))<1e-12,"stale support RMSE");
        require_code(m.score==m.points.size() && m.diagnostic_support_points==m.points.size(),"stale support score/count");}
}
void assignment_state(){
    std::vector<Eigen::Vector3d> p;for(int y=0;y<10;++y)for(int x=0;x<10;++x)p.emplace_back(x,y,0);p.emplace_back(4.5,4.5,.05);auto obs=make_review_observations(p);
    auto m=flat(.02);m.points.resize(100);std::iota(m.points.begin(),m.points.end(),0);m.score=999;m.diagnostic_support_points=999;
    std::vector<PrimitiveModel> models{m};std::vector<int> labels(101,0);labels.back()=-1;Config c;c.stage=PipelineStage::JointOptimization;c.min_points=3;
    for(int pass=0;pass<3;++pass){compact_and_refit_unchecked(obs,c,.1,0,models,labels);require_code(labels.back()==0,"fixture must add a previously unassigned point");consistent(obs,models,labels);}
}
void synchronization(){
    auto obs=make_review_observations({{0,0,0},{1,0,.01},{0,1,.02},{1,1,.03}});std::vector<PrimitiveModel> models{flat(0)};std::vector<int> labels{0,0,-1,0};models[0].score=99;v6_sync(obs,models,labels);consistent(obs,models,labels);
    models[0].diagnostic_support_points=99;Config c;c.min_points=1;synchronize_surface_models(obs,c,models,labels);consistent(obs,models,labels);
}
void transaction_outcomes(){
    auto obs=make_review_observations({{0,0,0},{1,0,0},{0,1,0},{1,1,0},{2,0,0},{0,2,0}});std::vector<int> ids{0,1,2,3,4,5};Config c;c.transactional_refit=true;auto m=flat(.01);
#ifndef CORRECTNESS_BASELINE
    RefitOutcome outcome;require_code(refit_transaction(obs,c,ids,.1,m,&outcome) && outcome==RefitOutcome::Fitted,"new fit must report fitted");
#else
    require_code(refit_transaction(obs,c,ids,.1,m),"valid fit");
#endif
    require_code(std::abs(m.coefficients[3])<1e-12,"new fit did not commit");
    for(std::size_t i=0;i<ids.size();++i){double a=2*kPi*i/ids.size();obs.points[i]={std::cos(a),std::sin(a),.1*i};obs.normal_valid[i]=0;}
    m.type=PrimitiveType::Cylinder;m.coefficients={0,0,0,0,0,1,1};m.fit_threshold=.01;const auto before=m.coefficients;
#ifndef CORRECTNESS_BASELINE
    require_code(refit_transaction(obs,c,ids,.01,m,&outcome) && outcome==RefitOutcome::Fallback,"legal fallback must be explicit");
#else
    require_code(refit_transaction(obs,c,ids,.01,m),"legal fallback");
#endif
    require_code(m.coefficients==before,"fallback changed parameters");
    obs.points.back().x()=5;require_code(!refit_transaction(obs,c,ids,.01,m),"failed fit must not accept old parameters on illegal new support");require_code(m.coefficients==before,"failed transaction mutated old parameters");
    m.coefficients.clear();require_code(!refit_transaction(obs,c,ids,.01,m),"no usable old or new model must fail");
}
void fallback_support(){
    Observations obs;for(int i=0;i<8;++i){double a=2*kPi*i/8;obs.points.emplace_back(std::cos(a),std::sin(a),.1*i);}obs.points.emplace_back(3,0,0);obs.normals.assign(9,Eigen::Vector3d::Zero());obs.normal_valid.assign(9,0);
    PrimitiveModel m;m.type=PrimitiveType::Cylinder;m.coefficients={0,0,0,0,0,1,1};m.fit_threshold=.01;std::vector<PrimitiveModel> models{m};std::vector<int> labels(9,0);Config c;c.stage=PipelineStage::JointOptimization;c.min_points=6;c.transactional_refit=true;
    compact_and_refit_unchecked(obs,c,1.,0,models,labels);require_code(models.size()==1 && labels.back()==-1 && models[0].points.size()==8,"fallback must reject geometrically illegal support");require_code(models[0].fit_threshold==.01,"fallback must not enlarge fit threshold");consistent(obs,models,labels);
}
void plane_sampling(){
    auto obs=make_review_observations({{0,0,0},{1,0,0},{0,1,0},{1,1,0},{2,1,0},{1,2,0}});std::vector<int> source{0,1,2,3,4,5};
    for(int seed=0;seed<100;++seed){std::mt19937_64 a(seed),b(seed);const auto expected=sample_distinct(source,1,a);
#ifdef CORRECTNESS_BASELINE
        auto sample=sample_distinct(source,1,b);
#else
        auto sample=sample_for_model(PrimitiveType::Plane,obs,source,b);
#endif
        require_code(sample==expected && a()==b(),"valid-normal plane RNG consumption changed");}
    obs.normal_valid.assign(6,0);std::mt19937_64 rng(1337);bool found=false;
    for(int i=0;i<10;++i){
#ifdef CORRECTNESS_BASELINE
        auto sample=sample_distinct(source,1,rng);
#else
        auto sample=sample_for_model(PrimitiveType::Plane,obs,source,rng);
#endif
        PrimitiveModel m;found=found || (sample.size()==3 && model_from_sample(PrimitiveType::Plane,obs,sample,10,m));}
    require_code(found,"invalid-normal plane fallback is unreachable");
}
std::filesystem::path fixture_dir(){const auto path=std::filesystem::temp_directory_path()/"pcl_eval_code_correctness";std::filesystem::create_directories(path);return path;}
void partial_ply_normals(){
    pcl::PointCloud<pcl::PointNormal> cloud;for(int y=0;y<4;++y)for(int x=0;x<4;++x){pcl::PointNormal p;p.x=x;p.y=y;p.z=0;p.normal_x=1;p.normal_y=0;p.normal_z=0;cloud.push_back(p);}
    cloud[2].normal_x=0;cloud[5].normal_x=std::numeric_limits<float>::quiet_NaN();cloud[3].x=std::numeric_limits<float>::quiet_NaN();cloud.is_dense=false;const auto file=fixture_dir()/"partial.ply";pcl::io::savePLYFileBinary(file.string(),cloud);
    auto loaded=io::load_cloud(file);require_code(loaded.has_normals,"one invalid normal discards all supplied normals");require_code(loaded.points.size()==15 && loaded.normals.size()==15,"filtered point/normal index count mismatch");require_code(loaded.points[3].x()==0 && loaded.points[3].y()==1 && loaded.normals[3].x()==1,"point filtering shifted normal indices");
    Config c;c.repair_invalid_normals=true;auto repaired=prepare_observations(loaded.points,c,&loaded.normals,nullptr);
    for(std::size_t i=0;i<loaded.points.size();++i)if(loaded.normals[i].allFinite() && loaded.normals[i].norm()>0)require_code(repaired.normals[i]==Eigen::Vector3d::UnitX(),"normal repair overwrote a valid supplied normal");
    require_code(repaired.normal_valid[2] && repaired.normal_valid[4],"invalid supplied normals were not repaired in place");
}
void knn_graph(){
    std::vector<Eigen::Vector3d> p;for(int i=0;i<24;++i)p.emplace_back(.001*(i%6),.001*(i/6),0);p.emplace_back(.03,.001,0);
    for(int permutation=0;permutation<8;++permutation){Config c;c.surface_knn_union=true;std::vector<Eigen::Vector3d> normals(p.size(),Eigen::Vector3d::UnitZ());auto obs=prepare_observations(p,c,&normals,nullptr);auto full=surface_graph(obs,.001,c);c.compact_memory=true;auto compact=surface_graph(obs,.001,c);
        std::set<std::pair<int,int>> raw,actual;std::set<std::pair<int,int>> directed;std::vector<double> pitch(p.size(),1e100);
        std::vector<int> nn_indices;std::vector<float> distances;for(int i=0;i<static_cast<int>(p.size());++i){const int found=obs.tree.nearestKSearch(i,24,nn_indices,distances);for(int k=0;k<found;++k)if(nn_indices[k]!=i){int j=nn_indices[k];directed.insert({i,j});raw.insert(std::minmax(i,j));const double d=(p[i]-p[j]).norm();pitch[i]=std::min(pitch[i],d);pitch[j]=std::min(pitch[j],d);}}
        bool asymmetric=false;for(const auto& e:directed)asymmetric=asymmetric || !directed.count({e.second,e.first});require_code(asymmetric,"fixture must contain a directed-only KNN edge");
        std::set<std::pair<int,int>> expected;for(const auto& e:raw)if((p[e.first]-p[e.second]).norm()<=4*std::max({pitch[e.first],pitch[e.second],.0005}))expected.insert(e);
        for(int i=0;i<static_cast<int>(p.size());++i)for(int k=full.offsets[i];k<full.offsets[i+1];++k)actual.insert(std::minmax(i,full.neighbors[k]));
        require_code(actual==expected,"graph differs from independently constructed directed KNN union oracle");
        require_code(full.count==1 && compact.count==1,"reverse-only KNN edge missing from union");require_code(full.component==compact.component,"compact component IDs differ");
        for(std::size_t i=0;i<p.size();++i){auto a=std::vector<int>(full.neighbors.begin()+full.offsets[i],full.neighbors.begin()+full.offsets[i+1]);auto b=std::vector<int>(compact.neighbors.begin()+compact.offsets[i],compact.neighbors.begin()+compact.offsets[i+1]);std::sort(a.begin(),a.end());require_code(a==b,"compact KNN union adjacency differs");}
        std::rotate(p.begin(),p.begin()+3,p.end());}
}
void competition_reset(){
    Observations obs;for(int i=0;i<40;++i){double a=2*kPi*(i%32)/32;obs.points.emplace_back(std::cos(a),std::sin(a),0);obs.normals.push_back(i<32?Eigen::Vector3d(std::cos(a),std::sin(a),0):Eigen::Vector3d::UnitZ());}
    for(int i=0;i<80;++i){obs.points.emplace_back(.01*i,0,-1);obs.normals.push_back(Eigen::Vector3d::UnitZ());}obs.normal_valid.assign(120,1);
    PrimitiveModel cylinder;cylinder.type=PrimitiveType::Cylinder;cylinder.coefficients={0,0,0,0,0,1,1};cylinder.fit_threshold=.01;cylinder.points.resize(40);std::iota(cylinder.points.begin(),cylinder.points.end(),0);
    auto plane=flat(-1,1);plane.points.resize(120);std::iota(plane.points.begin(),plane.points.end(),0);Config c;c.stage=PipelineStage::SurfaceRefine;c.min_points=40;c.cylinder_boundary=true;c.surface_redistribute=true;c.surface_legal_support=true;std::vector<PrimitiveModel> models{cylinder,plane};std::vector<int> labels;std::map<std::string,std::uint64_t> counts;
    auto profile=v6_cylinder_profile(obs,cylinder,.01);require_code(v6_boundary_cost(obs,cylinder,32,profile)>0,"fixture must mark a retired cylinder's point ambiguous");compete_surface_models(obs,c,models,labels,counts,nullptr,.01);
    require_code(models.size()==1 && labels[32]==0 && models[0].points.size()==120,"retired cylinder ambiguity leaks into recompeting survivor");consistent(obs,models,labels);
}
void outputs(){
    auto obs=make_review_observations({{0,0,0},{1,0,0},{0,1,.01},{1,1,.02}});FitResult r;r.models={flat(0)};r.labels={0,0,-1,0};v6_sync(obs,r.models,r.labels);r.normals=obs.normals;r.premerge_models=r.models;r.premerge_labels=r.labels;Config c;const auto prefix=fixture_dir()/"output";io::write_outputs(prefix,obs.points,c,r);
    io::json j;{std::ifstream in(prefix.string()+"_primitives.json");in>>j;}require_code(j["models"][0]["points"]==3 && j["models"][0]["rmse"]==r.models[0].rmse,"JSON final statistics mismatch");
    std::ifstream csv(prefix.string()+"_models.csv");std::string line;std::getline(csv,line);std::getline(csv,line);std::istringstream row(line);std::string cell;for(int col=0;col<3;++col)std::getline(row,cell,',');require_code(std::stoi(cell)==3,"CSV support count mismatch");
    std::ifstream labels(prefix.string()+"_labels.csv");std::getline(labels,line);for(int expected:r.labels){std::getline(labels,line);require_code(std::stoi(line.substr(line.rfind(',')+1))==expected,"CSV label mismatch");}
    pcl::PointCloud<pcl::PointXYZRGB> segmented;pcl::io::loadPLYFile(prefix.string()+"_segmented.ply",segmented);require_code(segmented.size()==4 && segmented[2].r==70 && segmented[2].g==70 && segmented[2].b==70,"segmented PLY label/color mismatch");
    auto bad=r;bad.models[0].points={0,0,3};bool rejected=false;try{io::write_outputs(fixture_dir()/"invalid_output",obs.points,c,bad);}catch(const std::runtime_error&){rejected=true;}require_code(rejected,"writer must reject mismatched ownership before output");
    bad=r;bad.models[0].points.clear();bad.labels.assign(4,-1);rejected=false;try{io::write_outputs(fixture_dir()/"empty_stale_output",obs.points,c,bad);}catch(const std::runtime_error&){rejected=true;}require_code(rejected,"empty final model must not expose stale JSON diagnostic counts");
}
void output_failure(){
    auto obs=make_review_observations({{0,0,0},{1,0,0},{0,1,0},{1,1,0}});FitResult r;r.models={flat(0)};r.labels={0,0,0,0};v6_sync(obs,r.models,r.labels);r.normals=obs.normals;r.premerge_models=r.models;r.premerge_labels=r.labels;
    auto prefix=fixture_dir()/"blocked";std::filesystem::create_directories(prefix.string()+"_models.csv");bool failed=false;try{io::write_outputs(prefix,obs.points,Config{},r);}catch(const std::runtime_error&){failed=true;}require_code(failed,"writer silently reported success after failing to open model CSV");
}
}
int main(){int failed=0;for(const auto& test:std::vector<std::pair<std::string,void(*)()>>{{"assignment state",assignment_state},{"sync statistics",synchronization},{"transaction outcomes",transaction_outcomes},{"fallback support",fallback_support},{"plane sampling",plane_sampling},{"PLY partial normals",partial_ply_normals},{"asymmetric KNN equivalence",knn_graph},{"competition reset",competition_reset},{"output consistency",outputs},{"output failure reporting",output_failure}}){try{test.second();std::cout<<"PASS "<<test.first<<'\n';}catch(const std::exception& e){++failed;std::cout<<"FAIL "<<test.first<<": "<<e.what()<<'\n';}}std::cout<<"FAILED "<<failed<<" / 10\n";return failed?1:0;}
