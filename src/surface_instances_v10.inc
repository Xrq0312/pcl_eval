// Opt-in instance pipeline. Included after the legacy surface helpers so the
// baseline fitting routines remain the single implementation of geometry.
#include "surface_graph_cut_v10.inc"

struct V10Input {
    std::shared_ptr<SurfaceGraph> graph;
    std::vector<float> noise,reliability,weight;
    std::vector<int> region;
    std::vector<int> validation_order;
    std::vector<std::vector<int>> regions;
    double threshold=0,spacing=0;
};

// Add only locally witnessed directional sampling links, independently of any
// candidate/ownership. Missing pixels and large depth jumps never get links.
void v10_directional_graph(const Observations& obs,SurfaceGraph& graph) {
    if(obs.grid_width<=0 || graph.count<=1)return;
    const int w=obs.grid_width,h=obs.grid_height,n=static_cast<int>(obs.points.size());
    auto at=[&](int x,int y){return x<0 || y<0 || x>=w || y>=h?-1:obs.pixel_to_point[y*w+x];};
    std::vector<std::pair<int,int>> extra;
    for(int y=0;y<h;++y)for(int x=0;x<w;++x)for(const auto d:{std::pair<int,int>{1,0},{0,1}}) {
        const int a=at(x,y),b=at(x+d.first,y+d.second);if(a<0 || b<0 || graph.component[a]==graph.component[b])continue;
        if(obs.normal_valid[a] && obs.normal_valid[b] && std::abs(obs.normals[a].dot(obs.normals[b]))<std::cos(25.*kPi/180.))continue;
        double pitch=std::numeric_limits<double>::infinity();
        for(const auto p:{std::pair<int,int>{at(x-d.first,y-d.second),a},{b,at(x+2*d.first,y+2*d.second)}})
            if(p.first>=0 && p.second>=0)pitch=std::min(pitch,(obs.points[p.first]-obs.points[p.second]).norm());
        if(pitch>kEps && std::isfinite(pitch) && (obs.points[a]-obs.points[b]).norm()<=4.*pitch)extra.emplace_back(a,b);
    }
    if(extra.empty())return;
    std::vector<int> parent(n);std::iota(parent.begin(),parent.end(),0);
    auto root=[&](int a){while(parent[a]!=a){parent[a]=parent[parent[a]];a=parent[a];}return a;};
    auto unite=[&](int a,int b){a=root(a);b=root(b);if(a!=b)parent[std::max(a,b)]=std::min(a,b);};
    auto offsets=graph.offsets;
    for(const auto p:extra){++offsets[p.first+1];++offsets[p.second+1];}
    // offsets originally contains cumulative degrees; add cumulative extras.
    for(int i=1,addition=0;i<=n;++i){addition+=offsets[i]-graph.offsets[i];offsets[i]=graph.offsets[i]+addition;}
    std::vector<int> neighbors(offsets.back());auto cursor=offsets;
    for(int a=0;a<n;++a)for(int e=graph.offsets[a];e<graph.offsets[a+1];++e){const int b=graph.neighbors[e];neighbors[cursor[a]++]=b;unite(a,b);}
    for(const auto p:extra){neighbors[cursor[p.first]++]=p.second;neighbors[cursor[p.second]++]=p.first;unite(p.first,p.second);}
    graph.offsets=std::move(offsets);graph.neighbors=std::move(neighbors);
    std::vector<int> ids(n,-1);graph.count=0;
    for(int i=0;i<n;++i){const int r=root(i);if(ids[r]<0)ids[r]=graph.count++;graph.component[i]=ids[r];}
}

double v10_edge(const Observations& obs,int a,int b) {
    const auto& in=*obs.v10;
    const double q=std::min(in.reliability[a],in.reliability[b]);
    const double align=obs.normal_valid[a] && obs.normal_valid[b]?std::abs(obs.normals[a].dot(obs.normals[b])):1.;
    if(q>=.5 && align<std::cos(25.*kPi/180.))return 0.;
    const double distance=(obs.points[a]-obs.points[b]).norm();
    return (.25+.75*q)*std::exp(-distance/std::max(4.*in.spacing,kEps))*(1.-q*(1.-align));
}

void v10_prepare(Observations& obs,const Config& config,double threshold,double spacing) {
    auto in=std::make_shared<V10Input>();obs.v10=in;in->threshold=threshold;in->spacing=spacing;
    auto graph_config=config;graph_config.compact_memory=true;graph_config.surface_knn_union=true;
    in->graph=std::make_shared<SurfaceGraph>(surface_graph(obs,spacing,graph_config));
    v10_directional_graph(obs,*in->graph);
    const int n=static_cast<int>(obs.points.size());in->reliability.assign(n,0.f);
    if(config.v10_pilot) {
        in->validation_order.resize(n);std::iota(in->validation_order.begin(),in->validation_order.end(),0);
        auto key=[&](int i){std::uint64_t x=static_cast<std::uint64_t>(i)^config.seed;x^=x>>30;x*=0xbf58476d1ce4e5b9ULL;x^=x>>27;return x;};
        std::sort(in->validation_order.begin(),in->validation_order.end(),[&](int a,int b){return key(a)<key(b);});
    }
    v6_estimate_noise(obs,threshold);in->noise=std::move(obs.input_noise);
    std::vector<int> near;std::vector<float> distances;
    for(int i=0;i<n;++i) {
        if(!obs.normal_valid[i])continue;
        const int count=obs.tree.nearestKSearch(i,std::min(24,n),near,distances);
        Eigen::Vector3d directions[2];double q=1.;bool valid=true;
        for(int level=0;level<2;++level) {
            const int k=std::min(count,level?24:12);if(k<6){valid=false;break;}
            Eigen::Vector3d mean=Eigen::Vector3d::Zero();for(int j=0;j<k;++j)mean+=obs.points[near[j]];mean/=k;
            Eigen::Matrix3d scatter=Eigen::Matrix3d::Zero();
            for(int j=0;j<k;++j){const Eigen::Vector3d d=obs.points[near[j]]-mean;scatter.noalias()+=d*d.transpose();}
            Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(scatter);
            if(eig.info()!=Eigen::Success || eig.eigenvalues()[1]<=kEps){valid=false;break;}
            directions[level]=eig.eigenvectors().col(0);q=std::min(q,std::clamp(1.-eig.eigenvalues()[0]/eig.eigenvalues()[1],0.,1.));
        }
        if(valid)in->reliability[i]=static_cast<float>(q*std::abs(directions[0].dot(directions[1]))*std::abs(directions[0].dot(obs.normals[i])));
    }
    in->region.assign(n,-1);in->weight.resize(n);const auto& graph=*in->graph;
    // Quadrature cells only: boundaries can be split into individual points.
    for(int seed=0;seed<n;++seed)if(in->region[seed]<0) {
        const int id=static_cast<int>(in->regions.size());std::vector<int> queue{seed};in->region[seed]=id;
        for(std::size_t h=0;h<queue.size() && queue.size()<64;++h)for(int e=graph.offsets[queue[h]];e<graph.offsets[queue[h]+1] && queue.size()<64;++e) {
            const int j=graph.neighbors[e];if(in->region[j]>=0 || v10_edge(obs,queue[h],j)<=0.)continue;
            in->region[j]=id;queue.push_back(j);
        }
        for(int i:queue)in->weight[i]=1.f/static_cast<float>(queue.size());
        in->regions.push_back(std::move(queue));
    }
}

double v10_cost(const Observations& obs,const PrimitiveModel& m,int i) {
    if(!finite_coefficients(m) || !(m.fit_threshold>0))return std::numeric_limits<double>::infinity();
    if(m.coefficients.size()!=(m.type==PrimitiveType::Cylinder?7U:4U) ||
       (m.type!=PrimitiveType::Plane && !(m.coefficients.back()>0)))return std::numeric_limits<double>::infinity();
    if(m.local_scope && (obs.points[i]-m.scope_center).norm()>m.scope_radius)return std::numeric_limits<double>::infinity();
    const double r=residual(m,obs.points[i]);if(!std::isfinite(r) || r>m.fit_threshold)return std::numeric_limits<double>::infinity();
    const double sigma=obs.v10->noise[i],q=obs.v10->reliability[i];
    const double align=obs.normal_valid[i]?normal_alignment(m,obs.points[i],obs.normals[i]):1.;
    const double c=std::pow(r/(3.*sigma),2)+.2*q*(1.-align);
    return c<1.?c:std::numeric_limits<double>::infinity();
}

void v10_bound_candidate(const Observations& obs,PrimitiveModel& model,bool update) {
    auto domain=std::make_shared<DynamicSupportDomain>();
    if(update && model.candidate_domain){domain->anchors=model.candidate_domain->anchors;domain->version=model.candidate_domain->version+1;}
    // Preserve the stable candidate fit/ranking path. Noise eligibility belongs
    // to actual instance ownership, not to residual-ranked fitting evidence.
    model.curvature_identifiable=model.type==PrimitiveType::Plane || geometry_is_observable(model,obs,model.points,obs.v10->threshold);
    const auto sample=v6_spatial_sample(obs,model.points);
    for(int i:sample)if(v10_cost(obs,model,i)<.25)domain->core.push_back(i);else domain->boundary.push_back(i);
    if(domain->anchors.empty())domain->anchors=domain->core;
    std::set<int> front;
    for(int i:domain->core)for(int e=obs.v10->graph->offsets[i];e<obs.v10->graph->offsets[i+1];++e)front.insert(obs.v10->graph->neighbors[e]);
    domain->frontier.assign(front.begin(),front.end());model.candidate_domain=std::move(domain);
    model.diagnostic_support_points=model.points.size();
}

bool v10_pilot(const Observations& obs,const Config& config,PrimitiveModel& model,const std::vector<int>& source,
               const std::vector<int>& sample,double threshold,double alignment) {
    std::vector<int> local;
    const bool global=source.size()==obs.points.size() && !obs.v10->validation_order.empty();
    // Fixed permutation independent of proposal RNG; only validation work varies.
    if(!global){local=source;std::sort(local.begin(),local.end(),[&](int a,int b){
        auto key=[&](int i){std::uint64_t x=static_cast<std::uint64_t>(i)^config.seed;x^=x>>30;x*=0xbf58476d1ce4e5b9ULL;x^=x>>27;return x;};
        return key(a)<key(b);
    });}
    const auto& order=global?obs.v10->validation_order:local;if(order.empty())return false;
    std::size_t checked=0,hits=0,position=0;
    const std::size_t cap=std::min(order.size(),4*static_cast<std::size_t>(config.pilot_size));
    for(std::size_t budget=std::min<std::size_t>(config.pilot_size,order.size());;budget=std::min(cap,budget*4)) {
        for(;checked<budget && position<order.size();++position){const int i=order[position];
            if(std::find(sample.begin(),sample.end(),i)!=sample.end())continue;++checked;
            hits+=residual(model,obs.points[i])<=threshold && (!obs.normal_valid[i] || normal_alignment(model,obs.points[i],obs.normals[i])>=alignment);}
        if(!checked)return false;
        const double fraction=static_cast<double>(hits)/checked,margin=2.*std::sqrt(std::max(.001,fraction*(1.-fraction))/checked);
        const double required=static_cast<double>(std::min(config.small_min_points,static_cast<int>(source.size())))/source.size();
        if(fraction-margin>=required)return true;
        if(fraction+margin<required || position==order.size())return fraction>=required;
        // Inconclusive is permission to enter the bounded candidate pool, not
        // evidence of a surface or competitive eligibility. Do not scan the
        // whole cloud separately for every minimal hypothesis.
        if(budget==cap){model.proposal_source+="+pilot_deferred";return true;}
    }
}

void v10_trim_pool(std::vector<Candidate>& pool,int limit,const Observations& obs) {
    std::stable_sort(pool.begin(),pool.end(),[](const Candidate& a,const Candidate& b){
        if(a.model.score!=b.model.score)return a.model.score>b.model.score;return a.model.audit_id<b.model.audit_id;});
    std::set<std::tuple<std::string,int,int>> bins;std::vector<Candidate> kept,overflow;
    for(auto& c:pool){const int region=c.model.points.empty()?-1:obs.v10->region[c.model.points.front()];
        const auto bin=std::make_tuple(c.model.proposal_source,region,static_cast<int>(c.model.type));
        if(bins.insert(bin).second && static_cast<int>(kept.size())<limit)kept.push_back(std::move(c));else overflow.push_back(std::move(c));}
    for(auto& c:overflow)if(static_cast<int>(kept.size())<limit)kept.push_back(std::move(c));pool=std::move(kept);
}

struct V10Track {
    PrimitiveModel model;
    std::uint64_t id=0,geometry=0,version=1;
    std::int64_t owned_count=0;
    DynamicSupportDomain domain;
    std::vector<int> regions;
    std::vector<int> ancestors;
};
bool v10_contains(const Observations& obs,const V10Track& track,int i) {
    return std::binary_search(track.regions.begin(),track.regions.end(),obs.v10->region[i]);
}

bool v10_footprint(const Observations& obs,const std::vector<int>& points) {
    if(points.size()<12)return false;
    const auto sample=v6_spatial_sample(obs,points);Eigen::Vector3d mean=Eigen::Vector3d::Zero();
    for(int i:sample)mean+=obs.points[i];mean/=static_cast<double>(sample.size());
    Eigen::Matrix3d scatter=Eigen::Matrix3d::Zero();for(int i:sample){const Eigen::Vector3d d=obs.points[i]-mean;scatter.noalias()+=d*d.transpose();}
    Eigen::SelfAdjointEigenSolver<Eigen::Matrix3d> eig(scatter/static_cast<double>(sample.size()));
    return eig.info()==Eigen::Success && eig.eigenvalues()[1]>std::pow(.1*obs.v10->spacing,2);
}

std::vector<std::vector<int>> v10_components(const Observations& obs,const std::vector<int>& points) {
    const auto& graph=*obs.v10->graph;std::unordered_set<int> remaining(points.begin(),points.end());
    std::vector<std::vector<int>> result;
    for(int seed:points)if(remaining.erase(seed)) {
        std::vector<int> queue{seed};for(std::size_t h=0;h<queue.size();++h)
            for(int e=graph.offsets[queue[h]];e<graph.offsets[queue[h]+1];++e){const int j=graph.neighbors[e];if(remaining.erase(j))queue.push_back(j);}
        std::sort(queue.begin(),queue.end());result.push_back(std::move(queue));
    }
    return result;
}

void v10_refresh(const Observations& obs,V10Track& track,const std::vector<int>& labels,int id,bool grow) {
    const auto& graph=*obs.v10->graph;auto& domain=track.domain;
    ++domain.version;domain.core.clear();domain.frontier.clear();domain.boundary.clear();
    std::set<int> front,regions(track.regions.begin(),track.regions.end());
    for(int i:track.model.points) {
        bool boundary=false;
        for(int e=graph.offsets[i];e<graph.offsets[i+1];++e){const int j=graph.neighbors[e];
            if(labels[j]!=id){boundary=true;front.insert(j);if(grow && v10_edge(obs,i,j)>0. && std::isfinite(v10_cost(obs,track.model,j)))regions.insert(obs.v10->region[j]);}}
        if(v10_cost(obs,track.model,i)<.25 && !boundary)domain.core.push_back(i);else domain.boundary.push_back(i);
    }
    domain.frontier.assign(front.begin(),front.end());track.regions.assign(regions.begin(),regions.end());
    if(domain.anchors.empty())domain.anchors=v6_spatial_sample(obs,domain.core.empty()?track.model.points:domain.core);
}

void v10_sync(const Observations& obs,std::vector<V10Track>& tracks,const std::vector<int>& labels,bool grow) {
    std::vector<std::size_t> sizes(tracks.size(),0);for(int id:labels)if(id>=0)++sizes[id];
    for(std::size_t m=0;m<tracks.size();++m){auto& points=tracks[m].model.points;
        if(points.capacity()>2*sizes[m]+64)std::vector<int>().swap(points);else points.clear();points.reserve(sizes[m]);}
    for(std::size_t i=0;i<labels.size();++i)if(labels[i]>=0)tracks[labels[i]].model.points.push_back(static_cast<int>(i));
    for(std::size_t m=0;m<tracks.size();++m){auto& t=tracks[m];double sum=0;
        for(int i:t.model.points){const double r=residual(t.model,obs.points[i]);sum+=r*r;}
        t.model.rmse=t.model.points.empty()?0.:std::sqrt(sum/t.model.points.size());t.model.score=static_cast<double>(t.model.points.size());
        t.owned_count=static_cast<std::int64_t>(t.model.points.size());
        t.model.diagnostic_support_points=t.model.points.size();v10_refresh(obs,t,labels,static_cast<int>(m),grow);}
}

// One local state evaluator: data + observed cut boundaries + instance and
// geometry complexity. The window includes unchanged halo neighbors in B.
double v10_energy(const Observations& obs,const std::vector<V10Track>& tracks,const std::vector<int>& global,
                  const std::vector<int>& points,const std::vector<int>& labels,
                  const std::map<int,PrimitiveModel>& replacements={}) {
    std::unordered_map<int,int> local;local.reserve(points.size());
    for(std::size_t k=0;k<points.size();++k)local.emplace(points[k],labels[k]);
    std::vector<std::int64_t> counts;for(const auto& t:tracks)counts.push_back(t.owned_count);
    double energy=0;const auto& graph=*obs.v10->graph;
    auto label=[&](int i){auto p=local.find(i);return p==local.end()?global[i]:p->second;};
    for(std::size_t k=0;k<points.size();++k){const int i=points[k],m=labels[k];
        if(global[i]>=0)--counts[global[i]];if(m>=0)++counts[m];
        if(m<0)energy+=obs.v10->weight[i];else {
            if(m>=static_cast<int>(tracks.size()) || !v10_contains(obs,tracks[m],i))return std::numeric_limits<double>::infinity();
            auto r=replacements.find(m);const auto& model=r==replacements.end()?tracks[m].model:r->second;
            const double c=v10_cost(obs,model,i);if(!std::isfinite(c))return std::numeric_limits<double>::infinity();energy+=obs.v10->weight[i]*c;
        }
        for(int e=graph.offsets[i];e<graph.offsets[i+1];++e){const int j=graph.neighbors[e];
            if(local.count(j) && j<i)continue;if(m==label(j))continue;
            const double weight=.2*v10_edge(obs,i,j)*std::min(obs.v10->weight[i],obs.v10->weight[j]);
            energy+=weight;
            // Extra cuts between equal geometric explanations are artificial
            // fragmentation. Separate physical components have no such edges.
            const int other=label(j);if(m>=0 && other>=0 && tracks[m].geometry==tracks[other].geometry)energy+=1.25*weight;
        }
    }
    std::set<std::uint64_t> geometry;
    for(std::size_t m=0;m<tracks.size();++m)if(counts[m]>0){energy+=.25;geometry.insert(tracks[m].geometry);}
    return energy+.25*geometry.size();
}

bool v10_accept_labels(const Observations& obs,std::vector<V10Track>& tracks,std::vector<int>& labels,
                       const std::vector<int>& window,const std::vector<int>& next) {
    std::vector<int> old;for(int i:window)old.push_back(labels[i]);
    const double before=v10_energy(obs,tracks,labels,window,old),after=v10_energy(obs,tracks,labels,window,next);
    if(!(after+1e-9<before))return false;
    // Changing a label may transfer a core to an equivalent explanation; no
    // model identity is protected. Unsupported points remain unassigned.
    for(std::size_t k=0;k<window.size();++k){const int old_id=labels[window[k]],new_id=next[k];
        if(old_id>=0)--tracks[old_id].owned_count;if(new_id>=0)++tracks[new_id].owned_count;labels[window[k]]=new_id;}
    return true;
}

void v10_region_moves(const Observations& obs,std::vector<V10Track>& tracks,std::vector<int>& labels,
                      std::map<std::string,std::uint64_t>& counts) {
    const auto& in=*obs.v10;const auto& graph=*in.graph;
    std::vector<std::vector<int>> available(in.regions.size());
    for(std::size_t m=0;m<tracks.size();++m)if(!tracks[m].model.points.empty())for(int r:tracks[m].regions) {
        // A broad geometric range is not actual competition. Prune candidates
        // that cannot explain any point at the common noise/outlier scale.
        bool explains=false;for(int i:in.regions[r])if(std::isfinite(v10_cost(obs,tracks[m].model,i))){explains=true;break;}
        if(explains)available[r].push_back(static_cast<int>(m));
    }
    // Connected small windows, at most 64 cells / 4096 points. A tile is never
    // joined to another merely because their models are scene-adjacent.
    std::vector<unsigned char> problem(in.regions.size(),0),done(in.regions.size(),0);
    for(std::size_t r=0;r<in.regions.size();++r) {
        if(available[r].size()>1)problem[r]=1;
        else for(int i:in.regions[r])if((labels[i]<0 && !available[r].empty()) ||
            (labels[i]>=0 && v10_cost(obs,tracks[labels[i]].model,i)>.75)){problem[r]=1;break;}
    }
    for(int seed=0;seed<static_cast<int>(in.regions.size());++seed)if(problem[seed] && !done[seed]) {
        std::vector<int> cells{seed};done[seed]=1;
        for(std::size_t h=0;h<cells.size() && cells.size()<64;++h)for(int i:in.regions[cells[h]])
            for(int e=graph.offsets[i];e<graph.offsets[i+1] && cells.size()<64;++e){const int r=in.region[graph.neighbors[e]];
                if(problem[r] && !done[r]){done[r]=1;cells.push_back(r);}}
        std::set<int> candidate_set{-1};std::vector<int> points;
        for(int r:cells){points.insert(points.end(),in.regions[r].begin(),in.regions[r].end());candidate_set.insert(available[r].begin(),available[r].end());}
        std::sort(points.begin(),points.end());std::vector<int> candidates(candidate_set.begin(),candidate_set.end());
        std::unordered_map<int,int> node;std::vector<std::vector<int>> nodes;
        for(int r:cells) {
            bool mixed=false;const int first=labels[in.regions[r].front()];
            for(int i:in.regions[r])if(labels[i]!=first)mixed=true;
            for(int m:available[r]){int legal=0;for(int i:in.regions[r])legal+=std::isfinite(v10_cost(obs,tracks[m].model,i));if(legal && legal!=static_cast<int>(in.regions[r].size()))mixed=true;}
            if(mixed)for(int i:in.regions[r]){node[i]=static_cast<int>(nodes.size());nodes.push_back({i});}
            else {const int id=static_cast<int>(nodes.size());for(int i:in.regions[r])node[i]=id;nodes.push_back(in.regions[r]);}
        }
        const double illegal=1e12;std::vector<std::vector<double>> unary(nodes.size(),std::vector<double>(candidates.size(),0.));
        std::vector<int> current(nodes.size());std::map<std::pair<int,int>,double> edge_weights;
        for(std::size_t k=0;k<nodes.size();++k) {
            current[k]=static_cast<int>(std::find(candidates.begin(),candidates.end(),labels[nodes[k].front()])-candidates.begin());
            for(int i:nodes[k])for(std::size_t c=0;c<candidates.size();++c){const int m=candidates[c];
                const double value=m<0?1.:v10_contains(obs,tracks[m],i)?v10_cost(obs,tracks[m].model,i):illegal;
                unary[k][c]+=in.weight[i]*(std::isfinite(value)?value:illegal);
            }
            for(int i:nodes[k])for(int e=graph.offsets[i];e<graph.offsets[i+1];++e){const int j=graph.neighbors[e];
                const double w=.2*v10_edge(obs,i,j)*std::min(in.weight[i],in.weight[j]);auto other=node.find(j);
                if(other==node.end()){for(std::size_t c=0;c<candidates.size();++c)if(candidates[c]!=labels[j])unary[k][c]+=w;}
                else if(other->second!=static_cast<int>(k) && i<j)edge_weights[std::minmax(static_cast<int>(k),other->second)]+=w;
            }
        }
        std::vector<V10Pair> pairs;for(const auto& e:edge_weights)pairs.push_back({e.first.first,e.first.second,e.second});
        bool changed=true;for(int pass=0;pass<4 && changed;++pass){changed=false;
            for(int alpha=0;alpha<static_cast<int>(candidates.size());++alpha){const auto trial=v10_alpha_move(unary,pairs,current,alpha);
                std::vector<int> next;for(int i:points)next.push_back(candidates[trial[node.at(i)]]);
                ++counts["v10:region_proposals"];
                if(v10_accept_labels(obs,tracks,labels,points,next)){current=trial;changed=true;++counts["v10:region_commits"];}
            }
        }
    }
    v10_sync(obs,tracks,labels,true);
}

bool v10_geometry_move(const Observations& obs,const Config& config,std::vector<V10Track>& tracks,
                        std::vector<int>& labels,int id,PrimitiveType type,
                        std::map<std::string,std::uint64_t>& counts) {
    auto& track=tracks[id];
    const auto sample=v6_spatial_sample(obs,track.domain.core.size()>=24?track.domain.core:track.model.points);
    std::vector<int> train,test;for(std::size_t j=0;j<sample.size();++j)(j%5?train:test).push_back(sample[j]);
    if(train.size()<12 || test.size()<3)return false;
    PrimitiveModel trial=diagnostic_model(track.model,true);trial.type=type;trial.candidate_domain.reset();
    ++counts["v10:geometry_proposals"];
    if(!refit_model(obs,train,trial) || !finite_coefficients(trial))return false;
    if(config.geometric_refit!="algebraic" && type!=PrimitiveType::Plane){GeometricFitInfo info;auto fitted=trial;
        if(geometric_lm(obs,train,nullptr,.1*obs.v10->threshold,false,fitted,info))trial=std::move(fitted);}
    trial.fit_threshold=track.model.fit_threshold;
    trial.curvature_identifiable=type==PrimitiveType::Plane || geometry_is_observable(trial,obs,train,obs.v10->threshold);
    // A tiny instance may inherit reliable geometry; it may not replace that
    // source by a new unobservable curved fit merely to reduce its own RMSE.
    if(!trial.curvature_identifiable)return false;
    double old_test=0,new_test=0;
    std::vector<int> window=track.model.points;
    window.insert(window.end(),track.domain.frontier.begin(),track.domain.frontier.end());
    std::sort(window.begin(),window.end());window.erase(std::unique(window.begin(),window.end()),window.end());
    std::vector<int> owners,next;owners.reserve(window.size());next.reserve(window.size());
    for(int i:window) {
        const int old=labels[i];owners.push_back(old);int proposed=old;
        if(old==id || old<0) {
            if(v10_contains(obs,track,i) && std::isfinite(v10_cost(obs,trial,i)))proposed=id;
            else if(old==id)proposed=-1;
        }
        next.push_back(proposed);
    }
    const double before=v10_energy(obs,tracks,labels,window,owners);
    double after=v10_energy(obs,tracks,labels,window,next,{{id,trial}});
    const bool shared=std::any_of(tracks.begin(),tracks.end(),[&](const V10Track& other){return other.id!=track.id && !other.model.points.empty() && other.geometry==track.geometry;});
    if(shared)after+=.25; // copy-on-write adds an independent geometry
    for(int i:test){old_test+=residual(track.model,obs.points[i]);new_test+=residual(trial,obs.points[i]);}
    if(!(after+1e-9<before) || new_test>old_test+1e-12)return false;
    if(type!=track.model.type) {
        double noise=0;for(int i:test)noise+=obs.v10->noise[i];
        if(old_test-new_test<=noise)return false;
    }
    track.model.coefficients=std::move(trial.coefficients);track.model.type=type;track.model.curvature_identifiable=trial.curvature_identifiable;
    track.model.candidate_domain.reset();
    for(std::size_t k=0;k<window.size();++k){const int old=labels[window[k]],proposed=next[k];
        if(old>=0)--tracks[old].owned_count;if(proposed>=0)++tracks[proposed].owned_count;labels[window[k]]=proposed;}
    // Copy-on-write: unrelated spatial instances keep their geometry.
    ++track.version;track.geometry=track.id|(std::uint64_t(track.version)<<32);
    // Only this instance and previously unassigned frontier points changed.
    // Rebuild its state locally rather than scanning the entire cloud after
    // every geometry proposal (other instances retain identical ownership).
    track.model.points.clear();double square=0;
    for(int i:window)if(labels[i]==id){track.model.points.push_back(i);const double r=residual(track.model,obs.points[i]);square+=r*r;}
    track.model.diagnostic_support_points=track.model.points.size();track.model.score=static_cast<double>(track.model.points.size());
    track.model.rmse=track.model.points.empty()?0.:std::sqrt(square/track.model.points.size());
    v10_refresh(obs,track,labels,id,true);
    ++counts["v10:geometry_commits"];return true;
}

bool v10_distinguishable(const Observations& obs,const PrimitiveModel& a,const PrimitiveModel& b,const std::vector<int>& points) {
    const auto sample=v6_spatial_sample(obs,points);int independent=0;
    for(int i:sample)if(residual(a,obs.points[i])-residual(b,obs.points[i])>obs.v10->noise[i])++independent;
    return independent>=3 && independent>=static_cast<int>(sample.size()/5);
}

void v10_rebuild_local(const Observations& obs,V10Track& track,const std::vector<int>& labels,int id,const std::vector<int>& window) {
    track.model.points.clear();for(int i:window)if(labels[i]==id)track.model.points.push_back(i);
    std::sort(track.model.points.begin(),track.model.points.end());track.model.points.erase(std::unique(track.model.points.begin(),track.model.points.end()),track.model.points.end());
    double square=0;for(int i:track.model.points){const double r=residual(track.model,obs.points[i]);square+=r*r;}
    track.owned_count=static_cast<std::int64_t>(track.model.points.size());track.model.diagnostic_support_points=track.model.points.size();
    track.model.score=static_cast<double>(track.model.points.size());track.model.rmse=track.model.points.empty()?0.:std::sqrt(square/track.model.points.size());
    v10_refresh(obs,track,labels,id,true);
}

bool v10_joint_merge(const Observations& obs,const Config& config,std::vector<V10Track>& tracks,std::vector<int>& labels,
                     int a,int b,std::map<std::string,std::uint64_t>& counts) {
    std::vector<int> window=tracks[a].model.points;window.insert(window.end(),tracks[b].model.points.begin(),tracks[b].model.points.end());
    std::sort(window.begin(),window.end());const auto sample=v6_spatial_sample(obs,window);
    std::vector<int> train,test,old;for(std::size_t k=0;k<sample.size();++k)(k%5?train:test).push_back(sample[k]);
    if(train.size()<24 || test.size()<6)return false;for(int i:window)old.push_back(labels[i]);
    auto regions=tracks[a].regions;regions.insert(regions.end(),tracks[b].regions.begin(),tracks[b].regions.end());
    std::sort(regions.begin(),regions.end());regions.erase(std::unique(regions.begin(),regions.end()),regions.end());
    const double before=v10_energy(obs,tracks,labels,window,old);double best=before;PrimitiveModel best_model;std::vector<int> best_labels;
    std::set<PrimitiveType> types{tracks[a].model.type,tracks[b].model.type};
    for(auto type:types) {
        ++counts["v10:merge_proposals"];PrimitiveModel trial=diagnostic_model(tracks[a].model,true);trial.type=type;trial.local_scope=false;
        trial.fit_threshold=std::max(tracks[a].model.fit_threshold,tracks[b].model.fit_threshold);
        if(!refit_model(obs,train,trial) || !finite_coefficients(trial))continue;
        if(config.geometric_refit!="algebraic" && type!=PrimitiveType::Plane){auto fitted=trial;GeometricFitInfo info;
            if(geometric_lm(obs,train,nullptr,.1*obs.v10->threshold,false,fitted,info))trial=std::move(fitted);}
        trial.curvature_identifiable=type==PrimitiveType::Plane || geometry_is_observable(trial,obs,train,obs.v10->threshold);
        if(!trial.curvature_identifiable)continue;
        double old_error=0,new_error=0,noise=0;int cores[2]={0,0},lost[2]={0,0};
        for(int i:test){const int owner=labels[i],slot=owner==a?0:1;const auto& previous=tracks[owner].model;
            const double r=residual(trial,obs.points[i]),prior=residual(previous,obs.points[i]);old_error+=prior;new_error+=r;noise+=obs.v10->noise[i];
            if(v10_cost(obs,previous,i)<.25){++cores[slot];lost[slot]+=r>prior+obs.v10->noise[i];}}
        if(new_error>old_error+noise || (lost[0]>=3 && lost[0]>.2*cores[0]) || (lost[1]>=3 && lost[1]>.2*cores[1]))continue;
        std::vector<int> next;for(int i:window)next.push_back(std::isfinite(v10_cost(obs,trial,i))?a:-1);
        auto saved=tracks[a].regions;tracks[a].regions=regions;
        double after=v10_energy(obs,tracks,labels,window,next,{{a,trial}});tracks[a].regions=std::move(saved);
        const bool shared=std::any_of(tracks.begin(),tracks.end(),[&](const V10Track& other){return other.id!=tracks[a].id && other.id!=tracks[b].id && other.owned_count>0 && other.geometry==tracks[a].geometry;});
        if(shared)after+=.25;
        if(after+1e-9<best){best=after;best_model=std::move(trial);best_labels=std::move(next);}
    }
    if(best_labels.empty())return false;
    tracks[a].model.coefficients=std::move(best_model.coefficients);tracks[a].model.type=best_model.type;
    tracks[a].model.candidate_domain.reset();
    tracks[a].model.fit_threshold=best_model.fit_threshold;tracks[a].model.local_scope=false;
    tracks[a].model.curvature_identifiable=true;tracks[a].regions=std::move(regions);
    ++tracks[a].version;tracks[a].geometry=tracks[a].id|(tracks[a].version<<32);
    tracks[a].ancestors.push_back(tracks[b].model.audit_id);tracks[a].ancestors.insert(tracks[a].ancestors.end(),tracks[b].ancestors.begin(),tracks[b].ancestors.end());
    tracks[a].domain.anchors.insert(tracks[a].domain.anchors.end(),tracks[b].domain.anchors.begin(),tracks[b].domain.anchors.end());
    for(std::size_t k=0;k<window.size();++k)labels[window[k]]=best_labels[k];
    v10_rebuild_local(obs,tracks[a],labels,a,window);v10_rebuild_local(obs,tracks[b],labels,b,window);
    ++counts["v10:merge_commits"];return true;
}

void v10_local_moves(const Observations& obs,const Config& config,std::vector<V10Track>& tracks,std::vector<int>& labels,
                    const std::vector<PrimitiveModel>& reserve,std::map<std::string,std::uint64_t>& counts) {
    for(int pass=0;pass<2;++pass) {
        for(int id=0;id<static_cast<int>(tracks.size());++id)if(!tracks[id].model.points.empty()) {
            const auto original_type=tracks[id].model.type;
            for(auto type:{original_type,PrimitiveType::Plane,PrimitiveType::Sphere,PrimitiveType::Cylinder})
                v10_geometry_move(obs,config,tracks,labels,id,type,counts);
        }
        v10_sync(obs,tracks,labels,true);
        // Merge has no support-overlap precondition: evaluate neighboring
        // instances on their common local state, keeping physical gaps apart.
        std::set<std::pair<int,int>> neighbors;
        const auto& graph=*obs.v10->graph;
        for(int i=0;i<static_cast<int>(labels.size());++i)if(labels[i]>=0)for(int e=graph.offsets[i];e<graph.offsets[i+1];++e){const int j=graph.neighbors[e];
            if(labels[j]>=0 && labels[j]!=labels[i] && v10_edge(obs,i,j)>0.)neighbors.insert(std::minmax(labels[i],labels[j]));}
        for(const auto pair:neighbors) {
            const int a=pair.first,b=pair.second;if(tracks[a].model.points.empty() || tracks[b].model.points.empty())continue;
            v10_joint_merge(obs,config,tracks,labels,a,b,counts);
        }
        if(config.v10_reservoir) {
            const std::size_t active=tracks.size();
            for(std::size_t m=0;m<active;++m) {
                if(tracks[m].model.points.size()<12)continue;
                double average=0;for(int i:tracks[m].model.points)average+=v10_cost(obs,tracks[m].model,i);average/=tracks[m].model.points.size();
                if(average<.25 && v10_components(obs,tracks[m].model.points).size()==1)continue;
                int attempts=0;
                for(const auto& saved_model:reserve) {
                    if(attempts>=4)break;
                    auto model=saved_model;
                    if(!model.curvature_identifiable) {
                        if(!config.v10_weak_candidates)continue;
                        const auto sample=v6_spatial_sample(obs,tracks[m].model.points);std::vector<int> train,test;
                        for(std::size_t k=0;k<sample.size();++k)(k%5?train:test).push_back(sample[k]);
                        if(train.size()<24 || test.size()<6 || !refit_model(obs,train,model) ||
                           !geometry_is_observable(model,obs,train,obs.v10->threshold))continue;
                        double gain=0,noise=0;for(int i:test){gain+=residual(tracks[m].model,obs.points[i])-residual(model,obs.points[i]);noise+=obs.v10->noise[i];}
                        if(gain<=noise)continue;model.curvature_identifiable=true;
                        ++counts["v10:weak_candidate_independently_validated"];
                    }
                    if(!v10_distinguishable(obs,tracks[m].model,model,tracks[m].model.points))continue;
                    ++attempts;V10Track next;next.model=diagnostic_model(model,true);next.id=tracks.size()+1;
                    next.geometry=next.id|(std::uint64_t(1)<<32);next.regions=tracks[m].regions;
                    std::vector<int> proposed,window=tracks[m].model.points,won;
                    for(int i:window){const bool better=std::isfinite(v10_cost(obs,model,i)) && v10_cost(obs,model,i)<v10_cost(obs,tracks[m].model,i);
                        proposed.push_back(better?static_cast<int>(tracks.size()):static_cast<int>(m));if(better)won.push_back(i);}
                    if(!v10_footprint(obs,won))continue;
                    tracks.push_back(std::move(next));++counts["v10:split_replace_proposals"];
                    if(v10_accept_labels(obs,tracks,labels,window,proposed)){++counts["v10:split_replace_commits"];
                        v10_rebuild_local(obs,tracks[m],labels,static_cast<int>(m),window);
                        v10_rebuild_local(obs,tracks.back(),labels,static_cast<int>(tracks.size()-1),window);break;}
                    tracks.pop_back();
                }
            }
        }
        if(config.v10_regions)v10_region_moves(obs,tracks,labels,counts);
    }
}

void v10_export(const Observations& obs,const Config& config,std::vector<V10Track>& tracks,std::vector<int>& labels,FitResult& result) {
    v10_sync(obs,tracks,labels,false);auto state=std::make_shared<SurfaceState>();
    std::vector<int> remap(tracks.size(),-1);std::map<std::uint64_t,std::size_t> geometries;
    for(std::size_t m=0;m<tracks.size();++m) {
        auto& t=tracks[m];if(t.model.points.empty())continue;
        remap[m]=static_cast<int>(result.models.size());result.models.push_back(t.model);
        SurfaceInstance instance;instance.id=t.id;instance.geometry_id=t.geometry;instance.domain=t.domain;
        for(auto& support:v10_components(obs,t.model.points)) {
            SupportFragment fragment;fragment.id=state->fragments.size()+1;fragment.instance_id=t.id;fragment.points=std::move(support);
            instance.fragments.push_back(fragment.id);state->fragments.push_back(std::move(fragment));
        }
        state->instances.push_back(std::move(instance));
        if(!geometries.count(t.geometry)){geometries[t.geometry]=state->geometries.size();GeometryHypothesis g;
            g.id=t.geometry;g.version=t.version;g.model=diagnostic_model(t.model,true);g.model.candidate_domain.reset();state->geometries.push_back(std::move(g));}
        auto& evidence=state->geometries[geometries[t.geometry]].evidence;
        evidence.insert(evidence.end(),t.domain.core.begin(),t.domain.core.end());
    }
    for(auto& g:state->geometries){std::sort(g.evidence.begin(),g.evidence.end());g.evidence.erase(std::unique(g.evidence.begin(),g.evidence.end()),g.evidence.end());}
    result.labels=labels;for(int& id:result.labels)if(id>=0)id=remap[id];
    std::set<int> active;for(const auto& m:result.models)active.insert(m.audit_id);
    std::map<int,std::uint64_t> absorbed;for(const auto& t:tracks)if(t.owned_count>0)for(int root:t.ancestors)absorbed[root]=t.id;
    state->candidates=result.surface_candidates;
    for(auto& c:state->candidates)if(active.count(c.audit_id)){c.state="output";c.reason="validated_instance";}
        else if(absorbed.count(c.audit_id)){c.state="merged";c.reason="joint_union_instance_"+std::to_string(absorbed.at(c.audit_id));}
        else if(c.state=="active"){c.state="retired";c.reason="lost_all_exclusive_support";}
    result.surface_state=std::move(state);result.proposal_counts["surface:final_models"]=result.models.size();
    result.proposal_counts["v10:geometries"]=result.surface_state->geometries.size();result.proposal_counts["v10:fragments"]=result.surface_state->fragments.size();
    result.proposal_counts["v10:input_regions"]=obs.v10->regions.size();
    result.proposal_counts["v10:graph_bytes"]=sizeof(int)*(obs.v10->graph->neighbors.capacity()+obs.v10->graph->offsets.capacity()+obs.v10->graph->component.capacity());
    (void)config;
}

void v10_pipeline(Observations& obs,const Config& config,std::vector<Candidate> candidates,FitResult& result) {
    const auto begin=Clock::now();const int n=static_cast<int>(obs.points.size());std::vector<int> all(n);std::iota(all.begin(),all.end(),0);
    // Preserve the original score/sqrt(support) ranking. Eligibility changes
    // coverage bookkeeping, not the ranking or global replacement policy.
    std::stable_sort(candidates.begin(),candidates.end(),[](const Candidate& a,const Candidate& b){
        auto quality=[](const PrimitiveModel& m){return m.score/std::sqrt(static_cast<double>(std::max<std::size_t>(1,m.points.empty()?m.diagnostic_support_points:m.points.size())));};
        const double aquality=quality(a.model),bquality=quality(b.model);if(aquality!=bquality)return aquality>bquality;
        if(a.model.rmse!=b.model.rmse)return a.model.rmse<b.model.rmse;
        if(a.model.coefficients!=b.model.coefficients)return a.model.coefficients<b.model.coefficients;return a.model.audit_id<b.model.audit_id;
    });
    std::vector<V10Track> tracks;std::vector<PrimitiveModel> reserve;std::vector<int> labels(n,-1);
    std::vector<double> best(n,1.);int selected=0;
    for(auto& candidate:candidates) {
        // Materialize only the current hypothesis, not one N-point array for
        // every accepted candidate retained throughout local optimization.
        auto model=std::move(candidate.model);const auto descriptor=diagnostic_model(model,true);
        // Geometry credibility belongs to accepted evidence, not to the wider
        // instance search range or the points it happens to win this round.
        if(!model.candidate_domain) {
            evaluate_model(model,obs,all,model.fit_threshold,std::cos(config.normal_angle_deg*kPi/180.));
            v10_bound_candidate(obs,model,false);
        }
        // Instance extent uses the broader validated geometric domain, never
        // components of the noise-gated winners. Those are support fragments.
        evaluate_model(model,obs,all,model.fit_threshold,-1.);
        auto potential=model.points;
        model.points.erase(std::remove_if(model.points.begin(),model.points.end(),[&](int i){return !std::isfinite(v10_cost(obs,model,i));}),model.points.end());
        if(!model.curvature_identifiable){
            if(reserve.size()<static_cast<std::size_t>(config.proposal_pool_size)){
                reserve.push_back(diagnostic_model(model,true));result.surface_candidates.push_back({model.audit_id,"reserve","weak_curvature"});
            }else result.surface_candidates.push_back({model.audit_id,"retired","reserve_capacity"});
            continue;
        }
        std::size_t novel=0;for(int i:model.points)novel+=labels[i]<0;
        bool duplicate=false;
        for(const auto& t:tracks)if(t.model.type==model.type) {
            std::size_t intersection=0;for(int i:model.points)intersection+=v10_contains(obs,t,i) && std::isfinite(v10_cost(obs,t.model,i));
            const std::size_t united=t.model.diagnostic_support_points+model.points.size()-intersection;
            if(united && static_cast<double>(intersection)/united>.72){duplicate=true;break;}
        }
        if(duplicate || selected>=config.max_models || novel<static_cast<std::size_t>(std::max(12,config.small_min_points/2))) {
            const std::string reason=duplicate?"same_type_duplicate":selected>=config.max_models?"active_geometry_budget":"no_new_explainable_coverage";
            if(reserve.size()<static_cast<std::size_t>(config.proposal_pool_size)){
                reserve.push_back(diagnostic_model(model,true));result.surface_candidates.push_back({model.audit_id,"reserve",reason});
            }else result.surface_candidates.push_back({model.audit_id,"retired","reserve_capacity"});continue;
        }
        ++selected;result.selected_models.push_back(descriptor);const std::uint64_t geometry=std::uint64_t(selected)<<32;
        result.surface_candidates.push_back({model.audit_id,"active","selected_by_legacy_rank"});
        const auto first_child=tracks.size();
        for(auto& extent:v10_components(obs,potential)) {
            std::vector<int> support;for(int i:extent)if(std::isfinite(v10_cost(obs,model,i)))support.push_back(i);
            if(!v10_footprint(obs,support))continue;
            std::vector<int> winning;for(int i:support)if(v10_cost(obs,model,i)<best[i])winning.push_back(i);
            if(!v10_footprint(obs,winning))continue;
            V10Track track;track.model=diagnostic_model(model,true);track.model.diagnostic_support_points=support.size();track.id=tracks.size()+1;track.geometry=geometry;
            for(int i:extent)track.regions.push_back(obs.v10->region[i]);
            std::sort(track.regions.begin(),track.regions.end());track.regions.erase(std::unique(track.regions.begin(),track.regions.end()),track.regions.end());
            const int id=static_cast<int>(tracks.size());tracks.push_back(std::move(track));
            for(int i:support){const double c=v10_cost(obs,model,i);if(c<best[i]){best[i]=c;labels[i]=id;}}
        }
        if(tracks.size()==first_child) {
            --selected;result.selected_models.pop_back();auto& record=result.surface_candidates.back();
            record.reason="no_independent_spatial_support";
            if(reserve.size()<static_cast<std::size_t>(config.proposal_pool_size)){reserve.push_back(diagnostic_model(model,true));record.state="reserve";}
            else record.state="retired";
        }
    }
    v10_sync(obs,tracks,labels,true);result.timing.selection=seconds(begin,Clock::now());
    result.proposal_counts["v10:initial_instances"]=tracks.size();result.proposal_counts["v10:reserve_candidates"]=reserve.size();
    for(const auto& t:tracks)result.premerge_models.push_back(diagnostic_model(t.model,config.compact_memory));
    result.premerge_labels=labels;v6_trace_state(obs,config,"initial",result.premerge_models,labels);
    const auto refinement=Clock::now();
    if(config.v10_regions)v10_region_moves(obs,tracks,labels,result.proposal_counts);
    if(config.v10_local_state)v10_local_moves(obs,config,tracks,labels,reserve,result.proposal_counts);
    // Fixed-support measurement uses the same validation and copy-on-write
    // update path, without invoking label moves afterwards.
    if(config.v10_measurement){auto measure=config;measure.v8_measurement=true;
        for(auto& t:tracks)if(!t.model.points.empty()) {
            std::vector<PrimitiveModel> proposal{t.model};v8_final_fit(obs,measure,obs.v10->threshold,proposal,result.proposal_counts);
            bool legal=true;for(int i:t.model.points)if(!std::isfinite(v10_cost(obs,proposal.front(),i))){legal=false;break;}
            if(legal && proposal.front().coefficients!=t.model.coefficients){t.model=std::move(proposal.front());t.model.candidate_domain.reset();++t.version;t.geometry=t.id|(t.version<<32);}
        }
    }
    result.timing.refinement=seconds(refinement,Clock::now());v10_export(obs,config,tracks,labels,result);
    v6_trace_state(obs,config,"final",result.models,result.labels);
}
