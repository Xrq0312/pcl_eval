#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifdef _WIN32
#include <windows.h>
#include <psapi.h>
#endif
void memory_probe_v6(const std::string& folder){
    const int n=10000000;SurfaceGraph graph;graph.count=1;graph.component.resize(n,0);graph.offsets.resize(static_cast<std::size_t>(n)+1);graph.neighbors.resize(static_cast<std::size_t>(n)*8);
    for(int i=0;i<n;++i){graph.offsets[i]=i*8;for(int k=0;k<8;++k){const int delta=k<4?-(k+1):k-3;graph.neighbors[static_cast<std::size_t>(i)*8+k]=std::clamp(i+delta,0,n-1);}}graph.offsets[n]=n*8;
    std::vector<int> support(n),mark(n,0),seen(n,0);std::iota(support.begin(),support.end(),0);
    std::vector<int> state_c(support),labels_a(n,0),labels_b(n,0),labels_c(n,0),core(support),target(n,0),preserved(support),retained(support);
    PrimitiveModel m;m.points=support;m.type=PrimitiveType::Cylinder;m.coefficients={0,0,0,0,0,1,1};std::vector<PrimitiveModel> diagnostics;
    for(int j=0;j<10000;++j)diagnostics.push_back(diagnostic_model(m,true));
    for(const auto& d:diagnostics)ensure_v6(d.points.capacity()==0 && d.diagnostic_support_points==static_cast<std::size_t>(n),"compact candidate snapshots must never retain cloud-capacity arrays");
    const auto result=v6_connectivity(graph,support,mark,seen,1,1000);ensure_v6(result.largest==n && result.fragments==1,"10M support graph must remain one component");
    std::size_t peak=0,working=0;
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS memory{};K32GetProcessMemoryInfo(GetCurrentProcess(),&memory,sizeof(memory));peak=memory.PeakWorkingSetSize;working=memory.WorkingSetSize;
#endif
    nlohmann::json report={{"points",n},{"edges",graph.neighbors.size()},{"graph_bytes",4ULL*(graph.component.capacity()+graph.offsets.capacity()+graph.neighbors.capacity())},{"support_marker_bytes",4ULL*(support.capacity()+mark.capacity()+seen.capacity()+m.points.capacity()+state_c.capacity()+labels_a.capacity()+labels_b.capacity()+labels_c.capacity()+core.capacity()+target.capacity()+preserved.capacity()+retained.capacity())},{"diagnostic_descriptors",diagnostics.size()},{"diagnostic_support_capacity",0},{"peak_working_set_bytes",peak},{"working_set_bytes",working},{"largest_component",result.largest},{"scope","Actual 10M-node, 80M-edge graph with three-state support/label and worst-case core scratch allocations plus compact snapshots; excludes cloud coordinates, PCL kd-tree, proposal generation and full-pipeline fitting."}};
    std::ofstream file(folder+"/memory_probe.json");file<<report.dump(2);std::cout<<report.dump()<<'\n';
}
