# 第03轮：实际算法生命周期与诊断边界

审计基线：`0f64efe4803278e8bec1e8a68d5df2bb59ce2a21`。日期：2026-12-02。
本文件是静态源码审计，不是该提交的正式分割实验。没有编译、运行检测或读取第02轮结果。

## 配置决定调用图

生产入口为 `src/main.cpp:105` → `load_cloud` → 可选 `load_pixel_map` → `fit_primitives` → `write_outputs`。
通用默认 `Config.stage=GlobalLocal`，并不默认开启 `surface_refine`。研究协议通常显式传入
`--stage surface_refine --surface-experiment recommended`；B2-LM额外传入 `b2_lm`。
正式测量额外传入 `v8_measurement`，它同时设置 `v8_final_fit=true`。

`recommended` 在 `src/primitive_pipeline.cpp:1507` 展开为：compact_memory、correctness、
no_support_prior、surface_connectivity。correctness再展开为legal_support、redistribute、knn_union、
transactional和refit_drift_guard。**它没有开启LocalPilot、dedup_pool、固定/MAD阈值、
soft_boundary、rescue、C1事务、C2版本、C3共同尺度、C4采样、C5边界、D2等价或D3类型验证。**
B2-LM只令 `geometric_refit=lm`，不会把所有后续拟合自动替换为LM。

协议 `configs/surface_refine_v8_final.json` 记载的1000点、4线程、三种子、
`T=.005*bbox_diagonal` 是历史研究协议，不能覆盖第02轮实际命令。
后续必须同时读取生产JSON的 `config`、run指纹的完整命令和源码/可执行文件指纹。
JSON尚未导出全部Config成员（例如pool大小、pilot大小、max_models、refinement_iterations），
未显式覆盖者需绑定精确源码默认；不能只靠目录名重建有效配置。

```mermaid
flowchart TD
    A[读取XYZ / 像素映射] --> N[内部法向与float KD-tree]
    N --> P[估计点间距 / 有效T]
    P --> F{提供冻结accepted?}
    F -->|否| G[全局和多尺度局部生成 / Pilot / 池裁剪]
    G --> R[平滑区域候选 / 全云验证 / 两次重拟合]
    R --> C[accepted候选]
    F -->|是| C
    C --> S[排序 / 支持IoU / novelty选择]
    S --> I[initial排他归属 / 同步支持]
    I --> J[交替重拟合与重新归属]
    J --> PRE[额外一次重拟合 / pre_surface]
    PRE --> T{配置stage}
    T -->|surface_refine/regions/split| PH[物理连通分组]
    PH --> SS{SurfaceSplit?}
    SS -->|否| FIT[三类型支持片拟合]
    FIT --> GM[两遍生长与兼容合并]
    SS -->|是| CO
    GM --> CO[竞争 / 退休 / 重新竞争直到稳定]
    CO --> CC[可选最终支持连通拆分]
    CC --> M[可选固定支持测量]
    T -->|global_local/boundary_aware| SP[split_disconnected]
    T -->|其他| O[同步最终状态 / 输出校验 / 写文件]
    SP --> O
    M --> O
```

图中surface_split跳过支持片拟合、生长和合并循环，直接把物理分组结果交给竞争；
其余C1/C2等显式实验分支见下表。图不表示这些实验分支被默认叠加。

## 23项清单逐项映射

行号均为本基线的一基行号，函数名用于后续定位。

| 编号 | 阶段和源码 | 实际顺序、循环与跳过条件 | 当前可观察证据 / 缺口 |
|---|---|---|---|
| 1 | 输入和精度：`include/pcl_eval/cloud_io.hpp:54 load_cloud`；`abc_dataset_builder/io.py:21` | PLY经PCL PointNormal、PCD经PointXYZ，位置为float后转double；TXT解析double。去非有限位置。应用无输入法向 | 当前输出CSV是检测器实际坐标；不能从double系数反推输入double精度。删除点后GT/像素索引需显式核对 |
| 2 | 法向与间距：`primitive_pipeline.cpp:505 prepare_observations`、`:712 estimate_spacing` | 法向先于间距。无输入法向且有grid：积分图AVERAGE_3D_GRADIENT，深度变化.02、平滑8、深度相关；无grid：OMP KNN max(6,normal_k)，默认24。repair仅补无效索引。KD-tree使用float坐标；随机最多4096点的最近非自身距离估计间距 | 输出法向可离线复核。未导出每点估计路径、邻域物理范围/跨面率。有效但有偏法向不会被repair纠正 |
| 3 | 全局生成：`:879 generate_proposals`、`:912 propose` | 默认1800次，按plane/sphere/cylinder轮换，局部与全局共享RNG。每个假设立即Pilot、可观测性、入池；不是生成完后统一Pilot | audit可有sampled/invalid_model、sample、source、audit_id；invalid_sample只计数，不是每次尝试都有完整事件 |
| 4 | 多尺度局部：`:970` | 非GlobalRansac执行；常规64/256/1024/4096/16384 KNN轮换，默认1800次。AdaptiveLocal是另一显式路径。普通surface_refine不启用adaptive | 法向/邻域依赖float KD-tree。扫描密度改变同K的物理尺度；不同来源不能直接比较局部纯度 |
| 5 | 平滑区域：`:630 smooth_regions`、`:998` | 非GlobalRansac执行，先区域内重拟合和可观测性，再加入待全云验证队列；不经过propose的全局Pilot。不是最终硬分割 | region_accepted只记录成功者，失败原因与中间几何不齐；不能由无事件证明没尝试 |
| 6 | Pilot：`:890–958` | 固定随机最多4096全局子集；门槛max(6,floor(.55*min_points*pilot_size/N))。**只有LocalPilot/LocalQuota**对局部假设用邻域步进验证，排除最小样本，分数换算到全局尺度 | pilot_rejected、pilot_observability_rejected；min(6)对小支持占比存在理论筛查风险，系统性召回损失尚需实验，不是已证实事实 |
| 7 | 池排序裁剪：`:756 trim_pool`、`:960`、`:1019` | 按score排序，超2倍容量即裁到容量，末尾再裁；常规按类型池，LocalQuota另分尺度池。dedup_pool仅显式开关 | pool_seen/pool_kept可作部分生命周期见证；没有逐次裁剪完整排名、tie或显式pool_evicted原因 |
| 8 | 全云支持验证：`:1030`、`:261 evaluate_model` | 只有池保留者和区域候选进入全云；按距离、有效法向、可选local_scope过滤。此处的支持可重叠 | screened_proposals是该检查之后的集合，**不是全部曾生成假设** |
| 9 | 重拟合与可观测性：`:1040`、`:482 refit_transaction`、`:428 geometry_is_observable` | 全云验证后最多两遍拟合/阈值更新/重新全云验证，再检支持、有限系数、可观测性。generation_config强制algebraic，与B2后端分离 | refit_failed/filtered/accepted；Fitted、Fallback、Invalid在修复版区分。曲面半径、法向数量/变化和有限包围盒检查仍会混合存在性与可观测性 |
| 10 | 模型选择：`:1091 select_models` | accepted按score/sqrt(support)排序；同类型IoU>.72去重，novelty不足max(8,effective_min/2)拒绝，最多48。BalancedSelection/B1另路，推荐未开启 | selection_rank、duplicate_of、novelty_rejected、model_limit。拒绝集合是旁支，不能排列成同一候选的时间序列 |
| 11 | 初始归属：`:1175 assign_points`、`:1600` | 每点对合法模型硬竞争；代价r/模型自身τ + .2*(1-alignment) − prior*log1p(support)。recommended的prior为0。之后v6_sync | initial的labels是实际排他支持；selected模型潜在支持不能当成initial标签 |
| 12 | Joint：`:1208 compact_and_refit_unchecked`、`:1620` | 默认2个带joint_0/joint_1快照的pass，**随后另调用一次**，才是pre_surface。先收当前标签支持→低支持删除→临时拟合/回退→可选B2 LM→重新归属→sync | joint_assignment记录模型全云winning_support，不是某GT覆盖；额外pass没有joint_2快照。soft_competition分支替换上述循环；fixed_parameters在initial后提前返回 |
| 13 | 自适应阈值：`:325 joint_threshold`、`:1264` | 候选两遍和joint重拟合内反复执行，并非独立后处理。legacy=clamp(4*RMSE,T,3T)；fixed/MAD需显式开启。修复版Fallback保留原τ | 拟合成功扩阈与失败回退必须区分；当前日志未完整保存每次更新前后RMSE/τ/支持变化 |
| 14 | 物理连通分组：`surface_refinement.inc:409` | surface_refine/regions/split建立SurfaceGraph，再按(旧标签,物理component)分组。法向突变不切物体，同一component可能有多个解析面 | 非“按每个物理片拟合唯一基元”。小于min_points丢弃；当前没有独立分组快照 |
| 15 | 支持片拟合：`:176 fit_surface_type`、`:436` | 非SurfaceSplit，对大于seed_minimum的片三类型拟合；步进最多4096点，3遍截尾80%；q80<=.2T，τ=clamp(8*median,.025T,.2T)。B2 LM通常不在新识别类型这里再运行 | surface_fitted记录潜在支持；RMSE字段此时可能是q80代理，工具只在有实际坐标时重算几何RMSE |
| 16 | 类型选择：`:205 fit_surface_patch` | 在15内部比较log(max(q80,.01T))+.02*dof。C2参数版本、B5保护、D3曲率升级是显式分支；SurfaceRegions额外区域拟合 | 三种候选类型的逐项失败/成本未完整导出。audit_id继承不等于类型版本唯一ID |
| 17 | 支持域生长：`:225 grow_surface_patch`、`:499` | 两遍，限相同physical component、图可达和几何残差<=τ；**生长本身不使用硬法向门槛**。seed_minimum只约束种子 | surface_grow_0/1记录可重叠队列支持；不能用generation的距离+法向谓词替代实际生长支持 |
| 18 | 兼容与合并：`:242 compatible_surface_parameters`、`:505` | 每遍生长后立即两两合并。平面仅比较法向角，柱比较轴方向/半径，球比较中心+半径；另要求同component、支持重叠、联合重拟合、分别解释原支持q95。不是仅靠参数门槛直接合并 | 平面偏移/柱轴位置没有单独前置项，但联合拟合与原支持检查有保护；这证明检查缺口，不证明已实际误合并。surface_grow_1包含上一遍合并，surface_merged才含第二遍合并 |
| 19 | 最终竞争：`:253 compete_surface_models`、`:542` | 遍历记录支持，合法距离过滤后r/各自τ+.05*(1-alignment)竞争；不是assign_points的同一代价，也不再次全云搜索。D2、C3/C5等显式可改变逻辑 | surface_competed为退休稳定后的排他状态，已包含19–20和同步，不能将其缺陷全部归到单次竞争 |
| 20 | 退休与重竞争：`:263–306` | redistribute开启时，每次退休一个低于min_points的活跃模型，清空歧义，全部点在剩余活跃模型间重争，直到稳定 | 当前只有退休计数，缺每次退休ID/每点最佳次优代价。0f64efe修复歧义跨退休轮残留，不等于已解决所有歧义归属策略 |
| 21 | 最终连通：`:351 split_surface_support`、`:544` | surface_connectivity显式开启（recommended包含），按实际排他标签的诱导图拆片，小片删除，然后sync；该步不重拟合参数。rescue是另一个默认关闭的后续分支 | 无单独post_connectivity快照；surface_competed→final也可能含rescue/测量，只在配置排除它们时缩小区间 |
| 22 | 固定支持参数拟合：`surface_final_fit_v8.inc:3` | v8_final_fit开启才执行；非平面且>=40点；空间代表点分train/test，LM，measurement额外初值；留出误差、全支持平方损失与最大误差约束通过才提交系数。支持、标签、类型不变 | final快照位于此后；原输出计数可验证尝试/接受，完整before/after逐参数日志尚缺 |
| 23 | 输出：`primitive_pipeline.cpp:1660`；`cloud_io.hpp:137 validate_output_state`、`:158 write_outputs` | 最终sync，labels/points/统计校验后写CSV/JSON和分割PLY；CSV坐标12位、JSON保留高精度系数。模型索引会重新压缩 | 修复版拒绝不一致支持及写失败；多文件发布仍非原子。run完成标记+文件封存校验优于仅看文件存在 |

## 特别分支和不能推定的顺序

- `--accepted-candidates`：前端仍估法向/间距，候选从冻结参数重建；跳过本次生成、Pilot、池筛选。
  当前下游使用历史accepted不能证明修复版前端召回。诊断必须保留accepted文件哈希和来源提交。
- `c1_transaction`在joint包围完整状态提案；`c1_surface`在SurfaceRefine包围baseline/trial完整流程；
  `c1_state_sweep`额外生成v4影子、LM与curve，再依次事务选择。实现见
  `surface_transactions_v6.inc`、`surface_transactions_final_v6.inc:74`、`surface_state_sweep_v6.inc:3`。
  这些轨迹不能按相同阶段名混入主分支；本轮接入器只接受主prefix的标准阶段，其他分支留在原始封存源。
- `PCL_EVAL_V8_LAB`中的替代初始化/已退回实验接口，不属于当前生产入口的有效开关。本轮未恢复。
- GlobalRansac只全局候选；GlobalLocal/BoundaryAware最终走split_disconnected；其他非surface阶段直接输出joint状态。
  Joint循环的函数调用不能仅因stage名称不含joint而忽略。

## 需要后续增加的GT-free日志（本轮只设计）

运行级：run_uuid、精确commit/dirty树哈希、binary与构建配置哈希、所有展开后的Config、输入/像素/accepted哈希、
filtered-index映射、单位、成功关闭所有输出后的completion manifest。法向级：估计器路径、有效/修补状态、
邻域半径分位数及本地物理间距。候选级：attempt_id、hypothesis_uuid、parameter_version_uuid、parent/merge/split边、
事件全局顺序与iteration、样本/验证集合哈希、pool裁剪排名、各检查前后参数和支持摘要、拒绝谓词及数值。

竞争级：在有界诊断子集中保存最佳/次优合法模型UUID、共同物理残差、自身τ、法向成本、prior、outlier成本、
winning margin、歧义原因、退休ID/轮次及重竞争转移；状态级：标签/支持/参数/域的共同版本、事务提交/回退及原因、
post_physical_split、post_retirement、post_connectivity、pre/post_measurement快照。

日志只含输入和预测状态。GT关联、跨面污染、真实参数误差与“首次可证实失效”由离线工具追加。
缺少这些字段时，未知父片、相同audit_id或同名阶段都不能充当可靠生命周期证据。
