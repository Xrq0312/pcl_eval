// Binary submodular moves. Capacities are doubles; no external solver or RNG.
struct V10Cut {
    struct Edge { int to, reverse; double capacity; };
    std::vector<std::vector<Edge>> edges;
    std::vector<int> level, cursor;
    explicit V10Cut(int n):edges(n),level(n),cursor(n){}
    void add(int a,int b,double c) {
        const int ar=static_cast<int>(edges[b].size()),br=static_cast<int>(edges[a].size());
        edges[a].push_back({b,ar,std::max(0.,c)});edges[b].push_back({a,br,0.});
    }
    double send(int a,int sink,double amount) {
        if(a==sink)return amount;
        for(int& e=cursor[a];e<static_cast<int>(edges[a].size());++e) {
            auto& edge=edges[a][e];if(edge.capacity<=1e-12 || level[edge.to]!=level[a]+1)continue;
            const double flow=send(edge.to,sink,std::min(amount,edge.capacity));
            if(flow>1e-12){edge.capacity-=flow;edges[edge.to][edge.reverse].capacity+=flow;return flow;}
        }
        return 0.;
    }
    std::vector<unsigned char> solve(int source,int sink) {
        for(;;) {
            std::fill(level.begin(),level.end(),-1);std::vector<int> queue{source};level[source]=0;
            for(std::size_t h=0;h<queue.size();++h)for(const auto& e:edges[queue[h]])
                if(e.capacity>1e-12 && level[e.to]<0){level[e.to]=level[queue[h]]+1;queue.push_back(e.to);}
            if(level[sink]<0)break;std::fill(cursor.begin(),cursor.end(),0);
            while(send(source,sink,1e30)>1e-12){}
        }
        std::vector<unsigned char> reachable(edges.size(),0);std::vector<int> queue{source};reachable[source]=1;
        for(std::size_t h=0;h<queue.size();++h)for(const auto& e:edges[queue[h]])
            if(e.capacity>1e-12 && !reachable[e.to]){reachable[e.to]=1;queue.push_back(e.to);}
        return reachable;
    }
};
struct V10Pair { int a,b; double weight; };

std::vector<int> v10_alpha_move(const std::vector<std::vector<double>>& unary,
                              const std::vector<V10Pair>& pairs,const std::vector<int>& labels,int alpha) {
    const int n=static_cast<int>(labels.size());V10Cut cut(n+2);
    std::vector<double> zero(n),one(n);
    for(int i=0;i<n;++i){zero[i]=unary[i][labels[i]];one[i]=unary[i][alpha];}
    for(const auto& e:pairs) {
        const double e00=e.weight*(labels[e.a]!=labels[e.b]);
        const double e01=e.weight*(labels[e.a]!=alpha),e10=e.weight*(alpha!=labels[e.b]);
        const double w=std::max(0.,.5*(e01+e10-e00));
        one[e.a]+=e10-e00-w;one[e.b]+=e01-e00-w;
        cut.add(e.a,e.b,w);cut.add(e.b,e.a,w);
    }
    for(int i=0;i<n;++i){const double shift=std::min(zero[i],one[i]);cut.add(n,i,one[i]-shift);cut.add(i,n+1,zero[i]-shift);}
    const auto reachable=cut.solve(n,n+1);auto result=labels;
    for(int i=0;i<n;++i)if(!reachable[i])result[i]=alpha;
    return result;
}
