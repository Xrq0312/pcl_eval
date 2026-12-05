#include "../src/primitive_pipeline.cpp"
#include "pcl_eval/cloud_io.hpp"
#include <filesystem>
#include <iostream>
using namespace pcl_eval;
namespace {
void check(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
PrimitiveModel plane(double z,double gate,int id=0){PrimitiveModel m;m.coefficients={0,0,1,-z};m.fit_threshold=gate;m.audit_id=id;m.lineage_id=id;return m;}
Observations grid(int width,int height) {
    Observations o;for(int y=0;y<height;++y)for(int x=0;x<width;++x)o.points.emplace_back(.01*x,.01*y,0);
    o.normals.assign(o.points.size(),Eigen::Vector3d::UnitZ());o.normal_valid.assign(o.points.size(),1);o.energy_threshold=.01;return o;
}
SurfaceGraph grid_graph(int w,int h) {
    SurfaceGraph g;g.count=1;g.component.assign(w*h,0);g.offsets.push_back(0);
    for(int y=0;y<h;++y)for(int x=0;x<w;++x){if(x)g.neighbors.push_back(y*w+x-1);if(x+1<w)g.neighbors.push_back(y*w+x+1);if(y)g.neighbors.push_back((y-1)*w+x);if(y+1<h)g.neighbors.push_back((y+1)*w+x);g.offsets.push_back(static_cast<int>(g.neighbors.size()));}return g;
}
void lineage_strips() {
    auto o=grid(50,50);auto graph=grid_graph(50,50);auto m=plane(0,.01,7);std::vector<int> labels(o.points.size(),-1);
    for(int i=0;i<2500;++i)if(i%2==0){m.points.push_back(i);labels[i]=0;}
    Config c;c.min_points=1000;c.v9_lineage=true;std::vector<PrimitiveModel> models{m};std::map<std::string,std::uint64_t> counts;
    split_surface_support(o,c,graph,models,labels,counts);
    check(models.size()==1 && models[0].points.size()==1250,"small strips deleted a supported parent face");
    check(models[0].lineage_id==7,"lineage lost after support split");
}
void anisotropic_parent_continuity() {
    auto o=grid(50,50);o.grid_width=50;o.grid_height=50;o.pixel_to_point.resize(2500);std::iota(o.pixel_to_point.begin(),o.pixel_to_point.end(),0);
    for(int i=0;i<2500;++i)o.points[i].y()*=100.;
    SurfaceGraph g;g.count=50;g.offsets.push_back(0);
    for(int i=0;i<2500;++i){g.component.push_back(i/50);if(i%50)g.neighbors.push_back(i-1);if(i%50<49)g.neighbors.push_back(i+1);g.offsets.push_back(static_cast<int>(g.neighbors.size()));}
    auto m=plane(0,.001,1);m.points.resize(2500);std::iota(m.points.begin(),m.points.end(),0);
    auto extended=v9_extend_parent_graph(o,g,{&m},.01);
    check(extended && extended->count==1,"directional sampling split an established plane into sub-threshold rows");
    for(int i=1250;i<2500;++i)o.points[i].y()+=1000.;
    extended=v9_extend_parent_graph(o,g,{&m},.01);
    check(extended && extended->count==2,"directional continuity bridged a real three-dimensional gap");
}
void supported_family_small_domains() {
    auto o=grid(20,60);auto g=grid_graph(20,60);
    g.neighbors.clear();g.offsets={0};g.component.clear();g.count=2;
    for(int i=0;i<1200;++i){g.component.push_back(i/600);if(i%20)g.neighbors.push_back(i-1);if(i%20<19)g.neighbors.push_back(i+1);if(i%600>=20)g.neighbors.push_back(i-20);if(i%600<580)g.neighbors.push_back(i+20);g.offsets.push_back(static_cast<int>(g.neighbors.size()));}
    for(int i=600;i<1200;++i)o.points[i].y()+=10.;
    auto m=plane(0,.001,7);m.points.resize(1200);std::iota(m.points.begin(),m.points.end(),0);
    Config c;c.v9_lineage=true;c.min_points=1000;std::vector<int> labels(1200,0);std::vector<PrimitiveModel> models{m};std::map<std::string,std::uint64_t> counts;
    split_surface_support(o,c,g,models,labels,counts);
    check(models.size()==2 && models[0].points.size()==600 && models[1].points.size()==600,"supported geometry family lost every small spatial domain");
    check(models[0].geometry_lineage==models[1].geometry_lineage,"split domains lost shared parameter evidence");
    models[0].geometry_lineage.reset();models[1].geometry_lineage.reset();models[1].lineage_id=8;
    std::vector<CandidateAuditEntry> audit;synchronize_surface_models(o,c,models,labels,&audit);
    check(models.empty(),"unrelated coincident parameters pooled minimum support without lineage evidence");
    check(audit.size()==2 && audit[0].event=="surface_synchronization_rejected" && audit[0].reason=="supported_family_below_minimum","final synchronization silently discarded a candidate's last supported fragment");
}
void finite_domains() {
    auto o=grid(10,10);for(int y=0;y<10;++y)for(int x=0;x<10;++x)o.points.emplace_back(10+.01*x,.01*y,0);
    o.normals.resize(200,Eigen::Vector3d::UnitZ());o.normal_valid.resize(200,1);
    auto g=grid_graph(10,10);auto second=grid_graph(10,10);
    const int offset=g.neighbors.size();g.component.resize(200,1);g.count=2;
    for(int j:second.neighbors)g.neighbors.push_back(j+100);
    for(std::size_t j=1;j<second.offsets.size();++j)g.offsets.push_back(offset+second.offsets[j]);
    o.transaction_graph=std::make_shared<SurfaceGraph>(g);auto m=plane(0,.01);m.points.resize(200);std::iota(m.points.begin(),m.points.end(),0);m.proposal_seeds={0};
    Config c;c.v9_domains=true;v9_bound_candidate(o,c,.01,.01,m,nullptr);
    check(m.points.size()==100 && !v9_domain_contains(m,150),"coplanar disconnected instance absorbed into domain");
    auto compact=diagnostic_model(m,true);check(compact.points.empty() && compact.support_domain==m.support_domain,"compact descriptor lost finite domain");
    std::vector<int> all(200);std::iota(all.begin(),all.end(),0);evaluate_model(compact,o,all,.01,.5);
    check(compact.points==m.points,"compact materialization expanded beyond domain");
    auto connected=grid(20,20);auto topology=grid_graph(20,20);auto growing=plane(0,.001,3);
    growing.points.resize(200);std::iota(growing.points.begin(),growing.points.end(),0);
    growing.support_domain=v9_domain(growing,growing.points,growing.points);
    SurfacePatch patch{growing,0};std::vector<int> visited(400,0);
    grow_surface_patch(connected,topology,patch,visited,1);
    check(patch.model.points.size()==400 && patch.model.support_domain->points==patch.model.points,"growth left a stale finite domain that fragments legal support");
}
void preserve_failed_curved_refit() {
    Observations o;for(int z=0;z<20;++z)for(int t=0;t<64;++t){const double a=2*kPi*t/64;o.points.emplace_back(std::cos(a),std::sin(a),.1*z);}
    const auto clean=o.points.size();for(int i=0;i<40;++i)o.points.emplace_back(3,3,.01*i);
    o.normals.assign(o.points.size(),Eigen::Vector3d::Zero());o.normal_valid.assign(o.points.size(),0);
    PrimitiveModel old;old.type=PrimitiveType::Cylinder;old.coefficients={0,0,0,0,0,1,1};old.fit_threshold=.002;old.audit_id=12;old.lineage_id=12;
    old.points.resize(o.points.size());std::iota(old.points.begin(),old.points.end(),0);
    Config c;c.v9_lineage=true;c.min_points=1000;PrimitiveModel result;std::vector<CandidateAuditEntry> audit;
    check(v9_fit_patch(o,c,old,.01,result,&audit),"credible old cylinder deleted after missing-normal fit failure");
    check(result.type==PrimitiveType::Cylinder && result.points.size()==clean && result.fit_threshold==old.fit_threshold,"failed refit retained contamination or changed old threshold");
    o.points.clear();
    for(int z=0;z<40;++z)for(int j=0;j<40;++j){const double t=-.005+.01*j/39;o.points.emplace_back(std::sin(t),1.-std::cos(t),.02*z/39);}
    o.normals.assign(o.points.size(),Eigen::Vector3d::Zero());o.normal_valid.assign(o.points.size(),0);
    old.coefficients={0,1,0,0,0,1,1};old.points.resize(o.points.size());std::iota(old.points.begin(),old.points.end(),0);
    check(v9_fit_patch(o,c,old,.01,result,&audit) && result.points.size()==old.points.size(),"weakly observed curve lost its supported finite explanation");
    check(result.type==PrimitiveType::Cylinder || std::any_of(audit.begin(),audit.end(),[](const CandidateAuditEntry& e){return e.event=="v9_curved_alternative_retained" && e.model.support_domain;}),"ambiguous curved interpretation was discarded");
    o=grid(40,40);for(auto& p:o.points)p*=.02/.39;
    old.coefficients={0,0,1,1,0,0,1};old.points.resize(o.points.size());std::iota(old.points.begin(),old.points.end(),0);audit.clear();
    check(v9_fit_patch(o,c,old,.01,result,&audit) && result.type==PrimitiveType::Plane,"distance-legal cylinder forced the wrong type over a better validated plane");
    check(std::any_of(audit.begin(),audit.end(),[](const CandidateAuditEntry& e){return e.event=="v9_curved_alternative_retained" && e.model.support_domain;}),"old curved alternative or its finite extent was discarded");
}
void mixed_support_keeps_fitted_face() {
    Observations o;
    for(int y=0;y<100;++y)for(int x=0;x<200;++x){o.points.emplace_back(.1*x/199,.04*y/99,0);o.normals.push_back(Eigen::Vector3d::UnitZ());}
    for(int t=0;t<20;++t)for(int x=0;x<100;++x){const double a=.6+.6*t/19;o.points.emplace_back(.1*x/99,.02*std::sin(a),.02*(1.-std::cos(a)));o.normals.emplace_back(0,std::sin(a),-std::cos(a));}
    o.normal_valid.assign(o.points.size(),1);
    PrimitiveModel old;old.type=PrimitiveType::Cylinder;old.coefficients={0,0,.02,1,0,0,.02};old.fit_threshold=.025;old.audit_id=15;old.lineage_id=15;
    old.points.resize(o.points.size());std::iota(old.points.begin(),old.points.end(),0);
    Config c;c.v9_lineage=true;c.min_points=1000;PrimitiveModel result;std::vector<PrimitiveModel> rest;
    check(v9_fit_patch(o,c,old,.01,result,nullptr,&rest) && result.type==PrimitiveType::Plane,"mixed-support tail rejected the correctly fitted plane");
    check(result.points.size()>=19000 && result.support_domain,"fitted plane did not retain its legal finite extent");
    check(rest.size()==1 && rest[0].type==PrimitiveType::Cylinder && rest[0].points.size()>=1000 && rest[0].support_domain,"trusted curved remainder was discarded");
    std::vector<int> overlap;std::set_intersection(result.points.begin(),result.points.end(),rest[0].points.begin(),rest[0].points.end(),std::back_inserter(overlap));
    check(overlap.empty(),"bounded old remainder overlaps the replacement face");
}
void trimmed_old_fragment_uses_family_evidence() {
    Observations o;
    for(int z=0;z<20;++z)for(int t=0;t<60;++t){const double a=2*kPi*t/60;o.points.emplace_back(std::cos(a),std::sin(a),.1*z);}
    for(int i=0;i<1000;++i)o.points.emplace_back(3.+.03*(i%11),3.+.03*((i/11)%13),3.+.03*(i/143));
    o.normals.assign(o.points.size(),Eigen::Vector3d::Zero());o.normal_valid.assign(o.points.size(),0);
    PrimitiveModel old;old.type=PrimitiveType::Cylinder;old.coefficients={0,0,0,0,0,1,1};old.fit_threshold=.002;old.audit_id=19;old.lineage_id=19;
    for(int i=0;i<600;++i)old.points.push_back(i);for(int i=1200;i<2200;++i)old.points.push_back(i);
    v9_establish_lineage(old,0);auto sibling=old;sibling.points.clear();for(int i=600;i<1200;++i)sibling.points.push_back(i);
    Config c;c.v9_lineage=true;c.min_points=1000;PrimitiveModel result;
    check(v9_fit_patch(o,c,old,.01,result,nullptr) && result.type==PrimitiveType::Cylinder && result.points.size()==600,"trimmed credible old fragment was independently pruned at 1000 points");
    check(result.geometry_lineage==sibling.geometry_lineage && result.coefficients==old.coefficients,"small fragment independently replaced its inherited parameter evidence");
    const auto support=v9_family_support(o,{result,sibling},{result.points,sibling.points},.01);
    check(support[0]==1200 && support[1]==1200,"trimmed fragments failed their final shared geometry support check");
}
void replacement_without_novelty() {
    auto o=grid(20,20);auto old=plane(.02,.1,1),better=plane(0,.1,2);
    old.points.resize(400);std::iota(old.points.begin(),old.points.end(),0);better.points=old.points;
    old.rmse=0;old.score=400;better.rmse=.01;better.score=399;
    Config c;c.v9_selection=true;c.max_models=1;c.min_points=20;
    const auto selected=v9_select_models({{old},{better}},o,c,.1,nullptr);
    check(selected.size()==1 && selected[0].audit_id==2,"more accurate zero-novelty candidate could not replace incumbent");
}
void comparable_competition() {
    auto o=grid(10,10);auto broad=plane(.02,.1,1),accurate=plane(.01,.011,2);
    Config c;c.v9_competition=true;
    const auto labels=assign_points(o,{broad,accurate},.1,.5,0,&c);
    check(std::all_of(labels.begin(),labels.end(),[](int i){return i==1;}),"wide gate still wins by its normalization scale");
    auto uncertain=accurate;uncertain.prediction_variance=1.;
    check(v9_point_cost(o,uncertain,0,.1,.5)>v9_point_cost(o,accurate,0,.1,.5),"uncertainty inflation has no penalty");
    broad.points.resize(100);std::iota(broad.points.begin(),broad.points.end(),0);accurate.points=broad.points;
    std::vector<PrimitiveModel> models{broad,accurate};std::vector<int> assigned;std::map<std::string,std::uint64_t> counts;
    c.min_points=3;c.stage=PipelineStage::SurfaceRefine;c.surface_redistribute=true;o.energy_threshold=.1;
    compete_surface_models(o,c,models,assigned,counts);
    check(models.size()==1 && models[0].audit_id==2 && models[0].prediction_variance>0,"competition did not calibrate uncertainty or retained the worse owner");
}
void unreliable_boundary_normals() {
    auto o=grid(20,20);o.v9_soft_normals=true;o.normal_reliability.assign(400,1.f);
    for(int i=380;i<400;++i){o.normals[i]=Eigen::Vector3d::UnitX();o.normal_reliability[i]=0.f;}
    auto model=plane(0,.001);std::vector<int> ids(400);std::iota(ids.begin(),ids.end(),0);
    evaluate_model(model,o,ids,.001,.9);
    check(model.points.size()==400,"unreliable boundary normals excluded geometrically valid support");
    GeometricFitInfo info;PrimitiveModel cylinder;cylinder.type=PrimitiveType::Cylinder;cylinder.coefficients={0,0,0,0,0,1,1};
    for(int i=0;i<400;++i)o.points[i]=Eigen::Vector3d(1,0,.01*i);
    check(!geometric_lm(o,ids,nullptr,.001,false,cylinder,info) && info.reason=="lm_rank_deficient_hessian","LM rejection did not identify the failed rank condition");
}
void whole_group_equivalence() {
    auto o=grid(20,20);auto graph=grid_graph(20,20);std::vector<PrimitiveModel> source;
    for(int j=0;j<4;++j){auto m=plane(j*1e-7,.001,j);m.points.resize(400);std::iota(m.points.begin(),m.points.end(),0);source.push_back(m);}
    Config c;c.v9_equivalence=true;c.min_points=20;
    auto models=source;v9_equivalent_instances(o,c,graph,.01,models,nullptr);
    check(models.size()==1 && models[0].ancestor_ids.size()==3,"equivalent group remained fragmented");
    std::reverse(source.begin(),source.end());v9_equivalent_instances(o,c,graph,.01,source,nullptr);
    check(source.size()==1 && source[0].coefficients==models[0].coefficients,"group result depends on input order");
    for(int i=0;i<400;++i)o.points.push_back(o.points[i]+Eigen::Vector3d(0,0,.004));
    o.normals.resize(800,Eigen::Vector3d::UnitZ());o.normal_valid.resize(800,1);
    auto a=plane(0,.01,1),b=plane(.004,.01,2);a.points.resize(800);std::iota(a.points.begin(),a.points.end(),0);b.points=a.points;
    std::vector<int> ca(400),cb(400);std::iota(ca.begin(),ca.end(),0);std::iota(cb.begin(),cb.end(),400);
    a.support_domain=v9_domain(a,ca,a.points);b.support_domain=v9_domain(b,cb,b.points);
    auto g=grid_graph(20,40);models={a,b};v9_equivalent_instances(o,c,g,.01,models,nullptr);
    check(models.size()==2,"distinct reliable cores were merged");
}
void shallow_curvature() {
    auto o=grid(20,20);PrimitiveModel sphere;sphere.type=PrimitiveType::Sphere;sphere.coefficients={0,0,1e6,1e6};sphere.fit_threshold=.001;
    std::vector<int> ids(o.points.size());std::iota(ids.begin(),ids.end(),0);
    check(v9_support_evidence(o,sphere,ids,.001) && !sphere.curvature_identifiable,"weak radius evidence deleted existing shallow support");
    for(int i=0;i<1200;++i)o.points.emplace_back(.001*i,0,10);
    o.normals.resize(o.points.size(),Eigen::Vector3d::UnitZ());o.normal_valid.resize(o.points.size(),1);
    ids.resize(o.points.size());std::iota(ids.begin(),ids.end(),0);
    Config c;c.min_points=390;c.pilot_size=32;std::vector<CandidateAuditEntry> audit;
    check(v9_pilot_check(o,c,sphere,ids,{0,1},.001,.5,&audit),"borderline pilot discarded a supported shallow sphere");
    check(audit.size()>2,"borderline pilot did not expand validation");
}
void snapshot_roundtrip() {
    auto o=grid(10,10);auto m=plane(0,.01,42);m.points={1,2,3,10,11,12};m.support_domain=v9_domain(m,{1,2,10,99},m.points);m.diagnostic_support_points=m.points.size();v9_establish_lineage(m,0);
    auto tighter=m;tighter.geometry_lineage.reset();tighter.fit_threshold=.001;v9_establish_lineage(tighter,0);
    check(tighter.geometry_lineage->id!=m.geometry_lineage->id,"different geometry evidence gates alias the same immutable record");
    auto entry=io::model_json(m,0);
    nlohmann::json j={{"num_points",100},{"config",{{"seed",1337},{"distance",.01}}},
        {"diagnostics",{{"proposals",nlohmann::json::array({entry})}}},{"support_domain_schema",1},
        {"support_domains",nlohmann::json::array({{{"id",m.support_domain->id},{"point_ranges",io::support_ranges(m.support_domain->points)},{"core_ranges",io::support_ranges(m.support_domain->core)}}})},
        {"geometry_lineage_schema",1},{"geometry_lineages",nlohmann::json::array({{{"id",m.geometry_lineage->id},{"type","plane"},{"coefficients",m.coefficients},{"fit_threshold",m.fit_threshold}}})}};
    const auto file=std::filesystem::temp_directory_path()/"pcl_eval_support_v9_roundtrip.json";
    {std::ofstream out(file);out<<j.dump();}Config c;c.accepted_candidates_file=file.string();
    auto loaded=read_frozen_candidates(o,c,.01);std::filesystem::remove(file);
    check(loaded.size()==1 && loaded[0].model.support_domain && loaded[0].model.support_domain->points==m.points,"frozen support domain round trip failed");
    check(!v9_domain_contains(loaded[0].model,50),"frozen support reconstructed by distance alone");
    check(loaded[0].model.geometry_lineage && loaded[0].model.support_domain->core==std::vector<int>({1,2,10}),"frozen parent evidence lost or retained a core outside its domain");
}
void pool_diversity() {
    auto o=grid(20,20);for(int i=0;i<400;++i)o.points.push_back(o.points[i]+Eigen::Vector3d(10,0,0));
    std::vector<Candidate> pool;
    for(int k=0;k<8;++k){auto m=plane(0,.01,k);m.points.resize(400);std::iota(m.points.begin(),m.points.end(),0);m.score=400-k;m.proposal_source="local";pool.push_back({m});}
    auto local=plane(0,.01,99);local.points.resize(400);std::iota(local.points.begin(),local.points.end(),400);local.score=20;local.proposal_source="local";pool.push_back({local});
    Config c;c.v9_pool=true;v9_trim_pool(pool,2,c,o,nullptr);
    check(pool.size()==2 && std::any_of(pool.begin(),pool.end(),[](const Candidate& x){return x.model.audit_id==99;}),"similar large candidates crowded out a spatially distinct face");
}
}
int main(){try{lineage_strips();anisotropic_parent_continuity();supported_family_small_domains();finite_domains();preserve_failed_curved_refit();mixed_support_keeps_fitted_face();trimmed_old_fragment_uses_family_evidence();replacement_without_novelty();comparable_competition();unreliable_boundary_normals();whole_group_equivalence();shallow_curvature();snapshot_roundtrip();pool_diversity();std::cout<<"v9 support domains, lineage, replacement, competition, equivalence, pilot and snapshots passed\n";return 0;}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
