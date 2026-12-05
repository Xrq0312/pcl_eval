#include "../src/primitive_pipeline.cpp"
#include "pcl_eval/cloud_io.hpp"
#include <iostream>
using namespace pcl_eval;
namespace {
void check(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
PrimitiveModel plane(double z=0.,int id=1) {
    PrimitiveModel m;m.type=PrimitiveType::Plane;m.coefficients={0,0,1,-z};m.fit_threshold=.1;m.audit_id=id;m.score=100;return m;
}
Observations grid(int w=24,int h=24) {
    std::vector<Eigen::Vector3d> points,normals;
    for(int y=0;y<h;++y)for(int x=0;x<w;++x){points.emplace_back(.01*x,.01*y,0);normals.push_back(Eigen::Vector3d::UnitZ());}
    Config c;c.threads=1;auto obs=prepare_observations(points,c,&normals,nullptr);
    v10_prepare(obs,c,.1,.01);return obs;
}
FitResult run(Observations& obs,std::vector<PrimitiveModel> models,const std::string& flag="v10_instances") {
    Config c;enable_surface_experiment(c,flag);c.min_points=1000;c.small_min_points=12;c.compact_memory=true;
    std::vector<Candidate> candidates;FitResult out;out.normals=obs.normals;out.distance_threshold=.1;out.spacing=.01;
    for(auto& m:models){m.points.resize(obs.points.size());std::iota(m.points.begin(),m.points.end(),0);m.diagnostic_support_points=m.points.size();candidates.push_back({m});out.proposals.push_back(diagnostic_model(m,true));}
    v10_pipeline(obs,c,std::move(candidates),out);io::validate_output_state(obs.points.size(),out);return out;
}
void binary_oracle() {
    std::mt19937 rng(17);
    for(int trial=0;trial<200;++trial) {
        const int n=6;std::vector<std::vector<double>> unary(n,std::vector<double>(3));std::vector<int> labels(n);
        for(int i=0;i<n;++i){labels[i]=rng()%3;for(auto& c:unary[i])c=double(rng()%100)/17.;}
        std::vector<V10Pair> pairs;for(int i=0;i<n-1;++i)pairs.push_back({i,i+1,double(rng()%20)/11.});
        pairs.push_back({0,5,.7});const int alpha=trial%3;
        auto energy=[&](const std::vector<int>& l){double value=0;for(int i=0;i<n;++i)value+=unary[i][l[i]];for(const auto& e:pairs)value+=e.weight*(l[e.a]!=l[e.b]);return value;};
        double best=1e30;for(int mask=0;mask<(1<<n);++mask){auto l=labels;for(int i=0;i<n;++i)if(mask&(1<<i))l[i]=alpha;best=std::min(best,energy(l));}
        const auto moved=v10_alpha_move(unary,pairs,labels,alpha);check(std::abs(energy(moved)-best)<1e-8,"alpha move differs from exhaustive binary oracle");
    }
}
void fragments_not_instances() {
    auto obs=grid(101,101);auto out=run(obs,{plane()});check(out.models.size()==1,"one plane became multiple instances");
    std::vector<V10Track> tracks(1);tracks[0].model=plane();tracks[0].id=1;tracks[0].geometry=7;
    std::vector<int> labels(obs.points.size(),-1);
    for(int i=0;i<static_cast<int>(labels.size());++i)if((i%101)%2==0 && (i/101)%2==0){labels[i]=0;tracks[0].model.points.push_back(i);}
    for(int r=0;r<static_cast<int>(obs.v10->regions.size());++r)tracks[0].regions.push_back(r);
    // A deliberately disconnected ownership mask must only add fragments.
    auto g=std::make_shared<SurfaceGraph>();g->count=1;g->component.assign(labels.size(),0);g->offsets.assign(labels.size()+1,0);obs.v10->graph=g;
    FitResult result;result.normals=obs.normals;result.premerge_labels=labels;result.premerge_models={tracks[0].model};
    Config c;v10_export(obs,c,tracks,labels,result);io::validate_output_state(labels.size(),result);
    check(result.models.size()==1 && result.surface_state->fragments.size()==2601,"fragments were promoted to output instances");
    check(result.models[0].points.size()==2601,"small fragments lost shared geometry support");
}
void separate_and_small() {
    auto obs=grid(8,8);for(int i=32;i<64;++i)obs.points[i].y()+=10.;
    Config c;v10_prepare(obs,c,.1,.01);auto out=run(obs,{plane()},"v10_local_state");
    check(out.models.size()==2,"disconnected equal geometry was merged");
    check(out.surface_state->geometries.size()==1,"independent instances cannot share geometry");
    for(const auto& m:out.models)check(m.points.size()==32,"small independent face dropped under 1000 points");
}
void scale_outlier_and_normals() {
    auto obs=grid();const auto noise=obs.v10->noise;auto a=plane(),b=plane(.008);b.fit_threshold=100;
    check(v10_cost(obs,a,0)<v10_cost(obs,b,0),"large model gate improved competition cost");
    check(!std::isfinite(v10_cost(obs,b,0)),"expensive legal point was forcibly assigned");
    obs.normals[0]=Eigen::Vector3d::UnitX();obs.v10->reliability[0]=0;
    check(v10_cost(obs,a,0)==0.,"unreliable normal removed positional support");
    v10_bound_candidate(obs,b,false);check(obs.v10->noise==noise,"candidate changed input noise scale");
    auto out=run(obs,{b});check(out.models.empty(),"unexplained cloud forced into a model");
}
void domains_expand_and_parameters_revalidate() {
    auto obs=grid();auto m=plane();m.points={0,1,24,25};V10Track t;t.id=1;t.geometry=1;t.model=m;
    for(int i:m.points)t.regions.push_back(obs.v10->region[i]);std::sort(t.regions.begin(),t.regions.end());t.regions.erase(std::unique(t.regions.begin(),t.regions.end()),t.regions.end());
    std::vector<int> labels(obs.points.size(),-1);for(int i:m.points)labels[i]=0;
    v10_refresh(obs,t,labels,0,true);check(!t.domain.frontier.empty(),"dynamic domain has no expansion frontier");
    const auto anchors=t.domain.anchors;const auto version=t.domain.version;t.model=plane(.05);t.model.points=m.points;
    v10_refresh(obs,t,labels,0,true);check(t.domain.core.empty() && t.domain.version>version,"parameter update retained stale core/cache");
    check(t.domain.anchors==anchors,"observed anchors lost on parameter update");
}
void transactions_and_region_competition() {
    auto obs=grid();std::vector<V10Track> tracks(2);std::vector<int> labels(obs.points.size(),0);
    for(int m=0;m<2;++m){tracks[m].id=m+1;tracks[m].geometry=m+1;tracks[m].model=plane(m?.0001:0.,m+1);
        for(int r=0;r<static_cast<int>(obs.v10->regions.size());++r)tracks[m].regions.push_back(r);}
    for(int i=0;i<static_cast<int>(labels.size());++i)if(i%19==0)labels[i]=1;
    v10_sync(obs,tracks,labels,false);auto before=labels;std::vector<int> window{0,1,2},bad(3,1);
    check(!v10_accept_labels(obs,tracks,labels,window,bad) && labels==before,"rejected transaction partially changed labels");
    std::map<std::string,std::uint64_t> counts;v10_region_moves(obs,tracks,labels,counts);
    check(std::count(labels.begin(),labels.end(),1)==0,"noise-level duplicate kept an artificial region");
    check(counts["v10:region_commits"]>0,"regional optimizer made no accepted move");
    check(obs.v10->regions.size()>1,"test did not exercise a region graph");
}
void directional_sampling_and_real_gap() {
    auto obs=grid(20,20);obs.grid_width=20;obs.grid_height=20;obs.pixel_to_point.resize(400);std::iota(obs.pixel_to_point.begin(),obs.pixel_to_point.end(),0);
    for(auto& p:obs.points)p.y()*=100.;Config c;v10_prepare(obs,c,.1,.01);
    check(obs.v10->graph->count==1,"grazing sampling created independent row instances");
    for(int i=200;i<400;++i)obs.points[i].y()+=1000.;v10_prepare(obs,c,.1,.01);
    check(obs.v10->graph->count==2,"directional graph bridged a real gap");
}
void order_and_output() {
    auto obs=grid();auto a=plane(),b=plane(.0001,2);auto x=run(obs,{a,b},"v10_regions"),y=run(obs,{b,a},"v10_regions");
    check(x.labels==y.labels && x.models.size()==y.models.size(),"candidate permutation changed ownership");
    auto saved=std::make_shared<SurfaceState>(*x.surface_state);saved->fragments[0].instance_id=999;x.surface_state=saved;
    bool refused=false;try{io::validate_output_state(obs.points.size(),x);}catch(const std::exception&){refused=true;}check(refused,"writer accepted invalid fragment ownership");
}
void independent_switches() {
    Config a,b;enable_surface_experiment(a,"v10_pilot");enable_surface_experiment(b,"v10_local_state");
    check(a.min_points==b.min_points && a.normal_angle_deg==b.normal_angle_deg && !a.v10_weak_candidates && !a.v10_pool,"pilot changed observability/normal/pool policy");
    auto obs=grid();auto m=plane();std::vector<int> source(obs.points.size());std::iota(source.begin(),source.end(),0);
    check(v10_pilot(obs,a,m,source,{0},.1,.9),"valid independent pilot rejected plane");
    a.pilot_size=8;a.small_min_points=3;auto uncertain=plane(.2);
    check(v10_pilot(obs,a,uncertain,source,{0},.1,.9) && uncertain.points.empty() &&
          uncertain.proposal_source.find("pilot_deferred")!=std::string::npos,
          "bounded inconclusive pilot did not defer without inventing support");
}
void distinct_planes_and_measurement() {
    auto obs=grid(24,24);for(int i=288;i<576;++i)obs.points[i].z()=.02;
    Config c;v10_prepare(obs,c,.1,.01);
    auto before=run(obs,{plane(0,1),plane(.02,2)},"v10_local_state");
    auto after=run(obs,{plane(0,1),plane(.02,2)},"v10_measurement");
    check(before.models.size()==2,"true distinct geometric support was merged");
    check(before.labels==after.labels && before.models.size()==after.models.size(),"measurement changed fixed ownership");
    for(std::size_t m=0;m<before.models.size();++m)check(before.models[m].type==after.models[m].type &&
        before.models[m].points==after.models[m].points && after.models[m].rmse<=before.models[m].rmse+1e-12,"measurement changed type/support or increased RMSE");
}
void snapshot_roundtrip() {
    auto obs=grid();auto model=plane();model.points.resize(obs.points.size());std::iota(model.points.begin(),model.points.end(),0);
    v10_bound_candidate(obs,model,false);const auto saved=model.candidate_domain;
    const auto file=std::filesystem::temp_directory_path()/("pcl_eval_v10_"+std::to_string(Clock::now().time_since_epoch().count())+".json");
    nlohmann::json document={{"num_points",obs.points.size()},{"config",{{"seed",1337},{"distance",.1}}},
        {"diagnostics",{{"proposals",nlohmann::json::array({io::model_json(model,0)})}}}};
    {std::ofstream stream(file);stream<<document;}
    Config config;config.v10_instances=true;config.accepted_candidates_file=file.string();
    auto candidates=read_frozen_candidates(obs,config,.1);std::filesystem::remove(file);
    check(candidates.size()==1 && candidates[0].model.candidate_domain &&
        candidates[0].model.candidate_domain->core==saved->core && candidates[0].model.candidate_domain->anchors==saved->anchors,"candidate domain did not survive snapshot roundtrip");
}
void sphere_competition() {
    std::vector<Eigen::Vector3d> points,normals;
    for(int y=0;y<24;++y)for(int x=0;x<24;++x){const double theta=.8+.4*y/23.,phi=-.2+.4*x/23.;
        Eigen::Vector3d n(std::sin(theta)*std::cos(phi),std::sin(theta)*std::sin(phi),std::cos(theta));
        points.push_back(n*(1.+((y*24+x)%19==0?.0001:0.)));normals.push_back(n);}
    Config c;c.threads=1;auto obs=prepare_observations(points,c,&normals,nullptr);v10_prepare(obs,c,.01,.01);
    std::vector<V10Track> tracks(2);std::vector<int> labels(points.size(),0);
    for(int m=0;m<2;++m){tracks[m].id=m+1;tracks[m].geometry=m+1;tracks[m].model.type=PrimitiveType::Sphere;
        tracks[m].model.coefficients={0,0,0,1.+m*.0001};tracks[m].model.fit_threshold=.01;
        for(int r=0;r<static_cast<int>(obs.v10->regions.size());++r)tracks[m].regions.push_back(r);}
    for(int i=0;i<static_cast<int>(labels.size());++i)if(i%19==0)labels[i]=1;
    v10_sync(obs,tracks,labels,false);std::map<std::string,std::uint64_t> counts;v10_region_moves(obs,tracks,labels,counts);
    check(std::count(labels.begin(),labels.end(),1)==0,"5 percent noise-level sphere advantage fractured the surface");
}
void memory_probe(const std::string& destination) {
    const int n=1000000;Observations obs;obs.v10=std::make_shared<V10Input>();auto& in=*obs.v10;
    in.spacing=.01;in.threshold=.1;in.noise.assign(n,.001f);in.reliability.assign(n,1.f);in.weight.assign(n,1.f/64);in.region.resize(n);
    obs.points.resize(n);obs.normals.assign(n,Eigen::Vector3d::UnitZ());obs.normal_valid.assign(n,1);
    in.regions.resize((n+63)/64);in.graph=std::make_shared<SurfaceGraph>();auto& g=*in.graph;g.count=1;g.component.assign(n,0);g.offsets.push_back(0);
    for(int i=0;i<n;++i){obs.points[i]={.01*(i%1000),.01*(i/1000),0};in.region[i]=i/64;in.regions[i/64].push_back(i);
        if(i%1000)g.neighbors.push_back(i-1);if(i%1000<999)g.neighbors.push_back(i+1);
        if(i>=1000)g.neighbors.push_back(i-1000);if(i<n-1000)g.neighbors.push_back(i+1000);g.offsets.push_back(static_cast<int>(g.neighbors.size()));}
    std::vector<V10Track> tracks(1);tracks[0].id=1;tracks[0].geometry=1;tracks[0].model=plane();
    for(int r=0;r<static_cast<int>(in.regions.size());++r)tracks[0].regions.push_back(r);
    std::vector<int> labels(n,0);v10_sync(obs,tracks,labels,false);
    std::map<std::string,std::uint64_t> counts;v10_region_moves(obs,tracks,labels,counts);
    check(tracks[0].model.points.size()==n && tracks.size()==1,"million point support changed instance count");
    nlohmann::json report={{"points",n},{"edges",g.neighbors.size()},{"regions",in.regions.size()},
        {"instances",tracks.size()},{"dense_point_model_table",false},{"scope","Actual 1M input graph, immutable evidence, quadrature regions, labels, domains and region dispatch; excludes PCL tree/proposal generation."}};
    std::ofstream stream(destination);stream<<report.dump(2);check(bool(stream),"cannot write memory evidence");
}
void generated_frontend_without_normals() {
    std::vector<Eigen::Vector3d> points;for(int y=0;y<20;++y)for(int x=0;x<20;++x)points.emplace_back(.01*x,.01*y,0.);
    for(const auto* flag:{"v10_instances","v10_reservoir","v10_pool","v10_pilot","v10_weak_candidates","v10_all"}) {
        Config c;enable_surface_experiment(c,"recommended");enable_surface_experiment(c,flag);
        c.distance_threshold=.01;c.min_points=40;c.small_min_points=12;c.global_iterations=120;c.local_iterations=30;c.threads=1;c.repair_invalid_normals=true;
        auto out=fit_primitives(points,c);io::validate_output_state(points.size(),out);
        check(out.surface_state && out.models.size()==1 && out.models.front().type==PrimitiveType::Plane &&
              out.models.front().points.size()==points.size(),"full-generation input without normals failed an independent v10 switch");
    }
}
void geometry_and_support_commit_together() {
    auto obs=grid();obs.points.back().z()=.004;obs.v10->noise.assign(obs.points.size(),.001f);
    std::vector<V10Track> tracks(1);tracks[0].id=1;tracks[0].geometry=1;tracks[0].model=plane(.002);
    for(int r=0;r<static_cast<int>(obs.v10->regions.size());++r)tracks[0].regions.push_back(r);
    std::vector<int> labels(obs.points.size(),0);v10_sync(obs,tracks,labels,false);
    Config c;std::map<std::string,std::uint64_t> counts;
    check(v10_geometry_move(obs,c,tracks,labels,0,PrimitiveType::Plane,counts),"joint parameter/support proposal was rejected by stale support");
    v10_sync(obs,tracks,labels,false);
    check(labels.back()==-1 && tracks[0].model.points.size()+1==obs.points.size(),"parameter update did not atomically release invalid support");
    check(std::abs(tracks[0].model.coefficients[3])<.001,"joint geometry update failed to recover plane");
}
void union_merge_requires_new_geometry() {
    auto obs=grid();obs.v10->noise.assign(obs.points.size(),.001f);
    std::vector<V10Track> tracks(2);std::vector<int> labels(obs.points.size());
    for(int m=0;m<2;++m){tracks[m].model=plane(m?.001:-.001,m+1);tracks[m].id=m+1;tracks[m].geometry=m+1;
        for(int r=0;r<static_cast<int>(obs.v10->regions.size());++r)tracks[m].regions.push_back(r);}
    for(int i=0;i<static_cast<int>(labels.size());++i)labels[i]=i%24<12?0:1;
    v10_sync(obs,tracks,labels,false);Config c;std::map<std::string,std::uint64_t> counts;
    check(v10_joint_merge(obs,c,tracks,labels,0,1,counts),"nonoverlapping ownership blocked joint union hypothesis");
    check(tracks[0].model.points.size()==obs.points.size() && tracks[1].model.points.empty(),"joint merge did not commit complete support");
    check(std::abs(tracks[0].model.coefficients[3])<1e-10,"merge reused old parameters instead of fitting union");
}
void weak_fragment_cannot_replace_reliable_geometry() {
    std::vector<Eigen::Vector3d> points,normals;
    for(int y=0;y<20;++y)for(int x=0;x<20;++x){const double u=(x-10)*.0001,v=(y-10)*.0001;
        Eigen::Vector3d p(u,v,std::sqrt(1.-u*u-v*v));points.push_back(p);normals.push_back(p);}
    Config c;c.threads=1;auto obs=prepare_observations(points,c,&normals,nullptr);v10_prepare(obs,c,.1,.0001);
    std::vector<V10Track> tracks(1);tracks[0].id=1;tracks[0].geometry=99;tracks[0].model.type=PrimitiveType::Sphere;
    tracks[0].model.coefficients={0,0,0,1.0001};tracks[0].model.fit_threshold=.1;
    for(int r=0;r<static_cast<int>(obs.v10->regions.size());++r)tracks[0].regions.push_back(r);
    std::vector<int> labels(points.size(),0);v10_sync(obs,tracks,labels,false);const auto coefficients=tracks[0].model.coefficients;
    std::map<std::string,std::uint64_t> counts;
    check(!v10_geometry_move(obs,c,tracks,labels,0,PrimitiveType::Sphere,counts) && tracks[0].model.coefficients==coefficients,
          "unobservable fragment detached an independently reliable geometry source");
}
}
int main(int argc,char** argv){try {
    if(argc==3 && std::string(argv[1])=="--memory"){memory_probe(argv[2]);return 0;}
    binary_oracle();fragments_not_instances();separate_and_small();scale_outlier_and_normals();
    domains_expand_and_parameters_revalidate();transactions_and_region_competition();
    directional_sampling_and_real_gap();order_and_output();independent_switches();distinct_planes_and_measurement();snapshot_roundtrip();sphere_competition();generated_frontend_without_normals();geometry_and_support_commit_together();union_merge_requires_new_geometry();weak_fragment_cannot_replace_reliable_geometry();
    std::cout<<"v10 cut oracle, instance/fragment, small face, domain, region, rollback, gap, order and output checks passed\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
