// Test-only harness includes the exact selected commit, never alters it.
#include PIPELINE_SOURCE
#include <iostream>
using namespace pcl_eval;
int main(){try{
    nlohmann::json output=nlohmann::json::array();
    for(bool valid:{true,false}){
        Config c;c.stage=PipelineStage::SurfaceRefine;c.audit_candidates=true;enable_surface_experiment(c,"recommended");
        std::vector<Eigen::Vector3d> p,n;for(int y=0;y<16;++y)for(int x=0;x<16;++x){p.emplace_back(.01*x,.01*y,0);Eigen::Vector3d normal=Eigen::Vector3d::Zero();if(valid)normal=Eigen::Vector3d::UnitZ();n.push_back(normal);}
        auto obs=prepare_observations(p,c,&n,nullptr);std::vector<int> all(p.size());std::iota(all.begin(),all.end(),0);int rng_equal=0;
        if(valid)for(int seed=0;seed<100;++seed){std::mt19937_64 a(seed),b(seed);auto expected=sample_distinct(all,1,a);
#ifdef FIXED_COMMIT
            auto sample=sample_for_model(PrimitiveType::Plane,obs,all,b);
#else
            auto sample=sample_distinct(all,1,b);
#endif
            rng_equal+=sample==expected && a()==b();
        }
        std::vector<PrimitiveModel> screened,failed,filtered;std::map<std::string,std::uint64_t> counts;std::vector<CandidateAuditEntry> audit;
        auto candidates=generate_proposals(obs,c,.001,.01,&screened,&failed,&filtered,&counts,&audit);
        int sampled_plane=0,three_point_plane=0;for(const auto& e:audit)if(e.event=="sampled" && e.model.type==PrimitiveType::Plane){++sampled_plane;three_point_plane+=e.sample.size()==3;}
        output.push_back({{"valid_normals",valid},{"normal_rng_equal_seeds",rng_equal},{"sampled_planes",sampled_plane},{"three_point_sampled_planes",three_point_plane},{"accepted",candidates.size()},{"counts",counts},{"global_iterations",c.global_iterations},{"local_iterations",c.local_iterations},{"pool_size",c.proposal_pool_size}});
    }
    std::cout<<output.dump(2)<<'\n';return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
