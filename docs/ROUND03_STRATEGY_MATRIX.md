# 第03轮：A～I策略问题与证据矩阵
静态审计基线：`0f64efe4803278e8bec1e8a68d5df2bb59ce2a21`。日期：2026-12-02。
本轮只建立研究问题与独立实验，不修改算法，也不恢复负实验开关。证据不足的策略仍保留。
强证据只覆盖明示反例/范围，不自动推广至当前修复版本。每项实验须先冻结输入、配置、预算、评价口径；单变量验证后才讨论交互。
唯一编辑源为 `docs/artifacts/round03/strategy_evidence.json`；CSV与本文件由离线工具matrix命令生成。

## A：候选生成与召回

**已确认问题**：scene65/GT46存在49个合格accepted候选，选择只保留1个；45个重复拒绝、3个novelty拒绝。推荐surface_refine对局部随机假设仍用全局Pilot；这项源码事实尚不等于已证实系统性漏检。 第02轮正式接入：第02轮B的86组程序配对最小样本、生成状态及sampled参数全部一致；accepted阈值/支持/score仍可在重拟合后改变。

**对应源码**：src/primitive_pipeline.cpp:879 generate_proposals；src/primitive_pipeline.cpp:756 trim_pool；src/primitive_pipeline.cpp:1091 select_models；src/primitive_pipeline.cpp:901 local_pilot

**触发条件**：小支持占全云比例低；min6 Pilot门槛；局部高纯度与全局分数不可比；宽阈值候选排名靠前；高IoU但几何质量不同；novelty已被其他类型占据。

**历史实验及负结果**：v4 GT46有效假设93→Pilot92→池48→accepted49→selected1→premerge0。先去重再裁池在验证单种子22/26且新增球面损失，不能简单重复；v5 B1有完整面交换。v8候选复核有粗筛，负结果非穷尽生成缺失证明。

**已有机制**：全局/5尺度局部/平滑区域来源；LocalPilot/LocalQuota显式实验；每类型池；可选池去重；全云两次重拟合；B1质量选择。recommended未启用LocalPilot、池去重和B1；冻结accepted会跳过本轮生成。

**尚未解决**：高密度下不同面点数/全云占比受全局Pilot系统影响的大小；局部验证到全局评分的校准与源别配额；pool裁剪与support IoU/novelty各自的边际召回损失；原始最小假设及未记录失败来源是否完整

**证据强度**：强：GT46生成/选择见证和拒绝事件。强：调用条件。中：候选截断风险。未知：当前修复版及一般化Pilot系统偏差。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：A1固定生成假设与输入法向，离线分别评价全局/局部独立Pilot并按support/N、绝对点数、类型分箱；用平面/球/柱、密度与相同物理面占比配对合成输入，区分密度与占比。A2同一accepted顺序和阈值，只替换排名/重复/novelty中的一个，记录高覆盖高纯度见证在哪次裁剪丢失。后续才允许授权的单变量生产实验，本轮不改阈值/次数/容量。

**控制与验收**：固定RNG、最小样本、accepted哈希、T/min_points；拟合样本不自验证。报各来源生成/Pilot/池/accepted/selected召回及置信区间、逐面完整交换损失；不能仅报池数量或总体成功数。

**潜在交互**：B竞争抢占改变novelty；C阈值反馈改变候选score与支持IoU；E法向影响Pilot和圆柱轴；F观测性拒绝；H点序及float邻域。

**证据文件**：docs/artifacts/surface_refine_v4/candidate_lifecycle.json；docs/artifacts/surface_refine_v5/selection_root_cause.json；docs/artifacts/surface_refine_v8/candidate_attribution.json.gz；docs/SURFACE_REFINE_V4_REVIEW.md；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：已接入完整B生成生命周期；缺逐面完整早期支持/内部法向记录，不能把filtered或无见证当从未生成。

## B：模型竞争与点归属

**已确认问题**：v6 scene67正确球潜在覆盖充分，surface竞争后新增显著排他碎片；不同模型r/自身τ不在共同物理尺度。初始assign和surface竞争公式不同。v5旧支持先验会抢点；recommended已关闭该先验。 第02轮正式接入：正式428运行已形成1020逐面配对，存在完整面交换；recommended的joint_support_prior=0，不能把旧数量滞后直接归为活跃支持先验抢占。

**对应源码**：src/primitive_pipeline.cpp:1175 assign_points；src/surface_refinement.inc:253 compete_surface_models；src/surface_refinement.inc:297 retirement loop；src/primitive_pipeline.cpp:1507 recommended

**触发条件**：同一面多个带偏版本、宽阈值解释、模型顺序并列代价、低支持退休、C5歧义状态、混合类型竞争。

**历史实验及负结果**：scene67 pre_surface94.15%一片→surface_competed82.82%两片→final80.64%。v5首次分配关闭prior反事实仅恢复部分支持，非端到端结论。B3软偏好/123次重新激活真实运行但跨种子不稳；B5保留宽阈值旧模型增加污染；v6共同尺度c3_scale完整141/167(seed1337)，有交换损失。

**已有机制**：距离与有限域合法性；recommended无joint支持先验；低支持逐个退休再竞争；0f64efe每轮清歧义、assign后同步支持；共同尺度/未分配成本/软竞争仅显式开关。

**尚未解决**：共同尺度、合法τ与outlier成本的职责分离；最佳/次优竞争间隔与可信歧义拒绝；重复解释消解及退休重竞争顺序敏感性；当前修复后支持同步对后续竞争的实际影响

**证据强度**：强：特定标签转移及正确性反例。强：不同竞争公式。未知：通用歧义策略及当前版收益。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：B1固定所有模型参数、τ与支持，用离线逐点ledger比较原竞争与共同尺度，一次只改归一化，记录最佳/次优/outlier代价和合法性。B2固定代价，仅置换模型顺序、退休顺序并重建歧义；用重复球、相切柱/平面和空间分离同参面反例。

**控制与验收**：不同时拟合/扩阈/生长；分开潜在支持和排他标签；逐点同GT内解释转移、真丢失、清污染、吸污染；最终完整面、纯度、碎片及交换损失共同验收。

**潜在交互**：A选择与novelty；C RMSE扩阈；D有限域与边界；G重复/等价；F类型；E错误法向代价。

**证据文件**：docs/SURFACE_REFINE_V6_FAILURE_ATTRIBUTION.md；docs/artifacts/surface_refine_v4/candidate_competition.json；docs/SURFACE_REFINE_V5_REVIEW.md；docs/CODE_CORRECTNESS_REVIEW_2026_12.md；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：已接入全部保留排他阶段；缺逐点最佳/次优代价与逐退休ledger，竞争区间有证据但唯一竞争因果仍未知。

## C：联合优化与阈值机制

**已确认问题**：旧joint RMSE下降可伴GT归属从29953→15989→0。legacy阈值clamp(4RMSE,T,3T)反馈支持。0f64efe已修支持/score滞后及非法回退扩阈，这些是已确认正确性缺陷，效果需重测。 第02轮正式接入：A固定accepted的scene100三个种子在两配置均损失1面；同accepted/selected且joint_0开始分歧，失败回退保留旧门槛是明确关联机制。2220条回退验收均合法且未改门槛。

**对应源码**：src/primitive_pipeline.cpp:325 joint_threshold；src/primitive_pipeline.cpp:482 refit_transaction；src/primitive_pipeline.cpp:1208 compact_and_refit_unchecked；src/surface_transactions_v6.inc；src/surface_transactions_final_v6.inc:74；src/surface_state_sweep_v6.inc:3

**触发条件**：混合支持、曲面短弧、失败回退、旧阈值宽松、同步前支持先验、交替更新耦合、事务组把好坏区域绑定。

**历史实验及负结果**：v4 MAD稳健joint阈值未稳定增完整面且可碎裂。v6 LM153/154/153，最终事务扫描149/151/150；C1缩组未自动增收益，scene78回退丢LM好结果。完整状态一致性不保证语义实例最佳。

**已有机制**：临时参数提案、有限性/漂移检验；显式Fitted/Fallback/Invalid；合法回退过滤并保留τ；每次assign同步支持统计。C1参数/标签/域事务及回退、fixed/MAD阈值实验默认关闭。默认2次joint快照后还有一次额外调用。

**尚未解决**：RMSE自反馈扩阈的稳定域；支持与参数同时变化下的独立接受证据；joint迭代/候选次序/事务分组的敏感性；正确性修复与算法改良收益如何分离

**证据强度**：强：缺陷反例、旧参数/标签轨迹、事务交换损失。中：反馈机制的一般化归因。未知：修复版正式统计。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：C1三条固定对照：固定参数只归属、固定支持只拟合、交替；记录每轮系数/实际RMSE/τ/支持增减与退役，保持初始化一致。C2仅改变更新顺序或阈值策略，含失败回退和高污染合成反例；事务按连通/转移依赖独立比较。

**控制与验收**：先用第02轮正确性版本重建baseline；固定预算和停止标准；不得将Fallback计作新拟合成功；报告每面最坏覆盖/纯度/真实参数误差及完整面交换，不用能量或总体完整数代替。

**潜在交互**：B竞争代价与prior；A候选重拟合也调用joint_threshold；F类型变化；D边界污染；I参数与支持耦合。

**证据文件**：docs/artifacts/surface_refine_v5/selection_root_cause.json；docs/SURFACE_REFINE_V6_EXPERIMENTS.md；docs/SURFACE_REFINE_V7_FAILURE_ATTRIBUTION.md；docs/CODE_CORRECTNESS_REVIEW_2026_12.md；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：已接入每轮参数/阈值和回退记录；修复质量退化不应撤销合法性修复，单项反事实与独立proposal成本仍未测试。

## D：几何边界与多基元分解

**已确认问题**：同一物理连通片可包含多个解析基元；物理分组只按旧标签和component。scene65纯度问题与不同/未知解析邻面污染并存；核心保留和能量降低仍可吸入边界污染。 第02轮正式接入：当前保留范围内有107次大型面不完整，污染、覆盖不足和碎片分别保存；潜在生长支持与实际排他结果严格分开。

**对应源码**：src/surface_refinement.inc:409 refine_surface_instances_unchecked；src/surface_refinement.inc:176 fit_surface_type；src/surface_refinement.inc:225 grow_surface_patch；src/surface_domains_v6.inc；src/surface_refinement.inc:351 split_surface_support

**触发条件**：相切/相邻柱平面、圆角、同物体多曲面、密度突变、有限边界、旧支持混合、紧阈值下重复生长。

**历史实验及负结果**：C2恢复scene45圆柱但全量增加碎片；C5使GT46/48为5/6完整却损其他柱，融合仅2/6。v4未归属补检覆盖上升但碎片增加。scene75/87多个小污染源合计使纯度越过95%门槛，单污染5%代理不充分。

**已有机制**：物理图防跨空隙、三轮截尾、模型τ生长、同component重叠合并、最终诱导支持连通；observed_domains、局部边界C5和rescue为显式实验。生长无硬法向门槛。

**尚未解决**：物理连通片内多解析面分解；增量生长的新污染与原核心保护分离；有限域表达及跨边界法向混合；污染代理与实际错误合并事件的区别

**证据强度**：强：特定污染和边界点转移。强：连通/生长谓词。未知：通用分解和域模型。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：D1冻结模型，仅在相切柱/面、柱/球、圆角、空间分离同参片上评价生长新增环带；逐轮标注新吸入真点/邻面点。D2冻结物理图和支持，仅比较单片单模型与多基元支持提案，不同时改变竞争/法向/阈值；有限域使用未参与拟合的空间边界留出。

**控制与验收**：固定初始支持与参数，所有GT只离线；报告新增污染总量/来源、未分配变化、覆盖/纯度/碎片/类型，不能用5%单污染源阈值免责或因CAD未知就合并。

**潜在交互**：E边界法向；F新类型选择；G合并；B重复竞争；C污染扩阈；I污染支持拟合偏差。

**证据文件**：docs/SURFACE_REFINE_V6_FAILURE_ATTRIBUTION.md；docs/artifacts/surface_refine_v7/boundary_attribution.json.gz；docs/artifacts/surface_refine_v5/alias_attribution.json；docs/SURFACE_REFINE_V4_REVIEW.md；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：已接入模型级阶段覆盖/污染；原始中间点身份已清理，post-connectivity单独快照仍缺，不能细分每个边界转移。

## E：内部法向质量与圆柱候选

**已确认问题**：应用输入无提供法向，主问题是内部估计。v7边界真点几何残差低但轴/切/径向法向异常；两尺度PCA稳定仍可偏。柱轴由法向scatter最小特征向量，错误轴会把投影圆拟合带入巨大半径。 第02轮正式接入：B的86组配对法向修复后无剩余无效法向，未触发新增三点分支；独立探针由0增至1181个三点sampled平面，正常100种子RNG保持一致。

**对应源码**：src/primitive_pipeline.cpp:505 prepare_observations；src/primitive_pipeline.cpp:203 model_from_sample；src/primitive_pipeline.cpp:379 refit_cylinder；src/primitive_pipeline.cpp:630 smooth_regions；src/surface_initialization_v8.inc:33 v8_refit_mode

**触发条件**：有grid积分图平滑窗口跨面/缺深度、无grid固定KNN物理半径变动、无效法向修补、有效但有偏的法向、圆柱短轴向跨度、扫描密度不均。

**历史实验及负结果**：v7 GT41误删4222点，低径向残差；GT44每种子约2300–2600点丢outlier且轴向法向约.99。最多128点多尺度抽查只支持局部结论。完整法向5/6、各向异性4/6、融合2/6，未晋级。Taubin无法修轴错。

**已有机制**：组织化AVERAGE_3D_GRADIENT(.02/8/depth-dependent)；非组织化OMP max(6,normal_k)默认24；repair仅无效索引；几何+法向一致性门控；可选测量位置轴搜索只在最终固定支持。PLY部分法向保留已修，但不作为本项重复主研究。

**尚未解决**：积分图/非组织化KNN在同一无输入法向数据上的误差分布；邻域物理尺度、密度和跨面混合；有效法向系统偏差及轴线估计误差传播；法向可信度和几何位置证据如何独立验收

**证据强度**：强：局部位置/估计法向冲突与轴错反例。中：多尺度代表点分布。未知：全数据各估计器系统误差及修复版召回影响。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：E1无提供法向，保持XYZ/视点不变，组织化grid与非组织化KNN分别独立估计；离线按GT边界距离、物理邻域半径、有效/repair状态和密度分箱测角误差。E2同一圆柱位置点集逐级扰动内部法向，固定采样测轴角/轴线位置/半径传播，与位置初值分开对照。

**控制与验收**：不以GT法向注入检测；仅离线oracle上限对照。分别冻结位置、候选最小样本、法向，避免换拟合器掩盖前端问题；内部估计器开销与候选召回、最终逐面指标同时报告。

**潜在交互**：A Pilot与区域来源；F可观测性使用法向特征比；D有限边界；H float邻域；I轴初值与半径耦合。

**证据文件**：docs/SURFACE_REFINE_V7_FAILURE_ATTRIBUTION.md；docs/artifacts/surface_refine_v7/boundary_attribution.json.gz；docs/SURFACE_REFINE_V8_FAILURE_ATTRIBUTION.md；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：这是有效性和执行路径证据，不是内部法向角误差/边界混合精度证据；不重算法向补写历史前端。

## F：类型选择与可观测性

**已确认问题**：几何存在性、类型可区分性和无限参数可观测性不同。可观测性混用radius/bbox、有效法向、normal scatter比；历史C2把近完整平面升级成柱。短弧低残差仍可能半径很错。 第02轮正式接入：正式最终类型、同类型潜在见证与Hungarian配对分开统计，低残差不替代正确类型；未匹配面不伪装为已证实类型转换。

**对应源码**：src/primitive_pipeline.cpp:428 geometry_is_observable；src/surface_refinement.inc:205 fit_surface_patch；src/surface_types_v7.inc:1；src/surface_domains_v6.inc；src/surface_geometric_v5.inc:24 geometric_lm

**触发条件**：短弧、大半径/平面极限、短轴向支持、混合类型、网格弦差、法向变化弱、有限观测域。

**历史实验及负结果**：v7第一次D3全局拒弱曲率使真实球/柱丢失；第二次仅限制有合法平面时升级，修目标但D3+C2仍141/141/142而LM153/154/153。v8放宽观测性和共同尺度BIC风格评分未晋级；Hessian弱方向冻结可保留错误初始半径。

**已有机制**：候选与支持片可观测门控；log残差+.02*dof复杂度；D3限制曲面升级显式实验；LM与置信度报告区分秩/弱方向。大半径曲率实验只在实验室，未恢复入口。

**尚未解决**：存在证据/类型升级证据/参数测量证据各自门槛；非独立空间样本下模型复杂度成本；精确平面极限的连续距离与参数表达；弱可观测方向的无界区间如何传达

**证据强度**：强：类型交换、短弧反例、负实验。中：当前门控的系统性漏检范围。未知：修复版分布与可靠通用复杂度。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：F1合成plane→大半径柱/球连续曲率序列，按弓高/输入噪声、弧长、跨度和网格弦差分层；固定支持分开测存在、类型区分和参数置信度。F2只改变升级验证/复杂度项，使用独立空间留出，含真实弱曲率正例与混合支持反例。

**控制与验收**：不因无升级证据删已有合法曲面；同时报告类型混淆、拒绝/回退、预测距离误差、真实参数误差和无界弱方向。不能以满秩或残差下降代替参数可信度。

**潜在交互**：E法向特征值；I计量置信度；D混合支持；G带偏等价；A Pilot可观测性；H空间块代表性。

**证据文件**：docs/SURFACE_REFINE_V7_FAILURE_ATTRIBUTION.md；docs/artifacts/surface_refine_v7/observability.json.gz；docs/SURFACE_REFINE_V8_FAILURE_ATTRIBUTION.md；docs/SURFACE_REFINE_V8_EXPERIMENTS.md；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：已接入最终类型和模型阶段；缺唯一参数版本lineage与逐类型cost分解，曲率信号因果仍需独立诊断。

## G：模型等价与实例合并

**已确认问题**：scene67带偏球中心/半径补偿导致重复解释；支持包含不能证明预测等价。兼容前置平面只验法向、柱只验方向和半径，偏移/轴位置由后续联合重拟合/独立原支持检查部分保护；不能凭前置缺项声称已发生误合并。 第02轮正式接入：当前不完整面中5条在某个潜在阶段存在至少两个同类型高覆盖解释；这只是重复解释见证，duplicate_competition保持null。

**对应源码**：src/surface_refinement.inc:242 compatible_surface_parameters；src/surface_refinement.inc:505 merge loop；src/surface_equivalence_v7.inc；src/surface_refinement.inc:351 split_surface_support

**触发条件**：同物理面多局部带偏参数、不同平行面、同轴不同半径、近似轴平移、空间分离同参面、非传递链式关系。

**历史实验及负结果**：v7球3601/3602支持包含但大域预测差p95约.0802mm，超过合法τ约.00910mm；保守D2未解决。第一轮parent=-1不能作共同父片。v8联合拟合通过多个两两关系仍留多个99.8%解释，竞争61.3%再拆33.5%，其他种子额外损失。

**已有机制**：同component、支持重叠、类型参数兼容、联合拟合对两原支持q95验证；显式D2共同观测域/独立核心/留出验证；最终连通防空间分离。未知父片不作相同父片。

**尚未解决**：共同观测域预测等价与同物理实例但局部参数偏差的区分；平面偏移/柱轴位置/球心半径的规范化比较；空间分离同参面与几何不可辨CAD接缝；重复模型全局消解且避免传递闭包错误合并

**证据强度**：强：重复解释及预测差数据。强：兼容函数缺项和后续保护。未知：全量实际错误合并操作发生率。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：G1固定支持/参数，构造平行错位平面、平移轴同半径柱、同轴不同半径、球心半径补偿、断开同参片和A≈B≈C链；共同观测域双向预测与单/多解释独立验证。G2冻结竞争，仅比较等价消解前后，再单独接入竞争测相互抢点。

**控制与验收**：保留merge/split多父UUID和合并前后支持；GT污染比例只作代理，实际错误合并必须有操作及不同实例见证。正确不同基元不能被删，同参空间分离实例必须保留，逐面完整交换损失必报。

**潜在交互**：B重复竞争；D物理连通与有限域；F平面极限；I参数补偿；H共同域采样。

**证据文件**：docs/artifacts/surface_refine_v7/equivalence_attribution.json.gz；docs/SURFACE_REFINE_V8_FAILURE_ATTRIBUTION.md；docs/SURFACE_REFINE_V6_FAILURE_ATTRIBUTION.md；docs/artifacts/surface_refine_v5/alias_attribution.json；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：已接入完整模型级潜在覆盖；缺唯一父子版本及具体点抢占ledger，不按audit_id继承或传递闭包强判同实例。

## H：空间采样与数值稳定性

**已确认问题**：surface_subsample/geometric_sample和部分验证采用索引步进，具有点序/扫描线代表性风险。PLY/PCD读取及KD-tree/内部法向坐标float，之后转double不恢复精度。v8 double拟合器变换测试不覆盖完整前端。 第02轮正式接入：100个点云和Pixel Map从原始渲染恢复且SHA256一致；A仍缺236个未覆盖组合。输入一致性修复不是坐标平移/精度不变性的实验证明。

**对应源码**：src/surface_refinement.inc:155 surface_subsample；src/surface_geometric_v5.inc:98 geometric_sample；src/surface_fitting_v6.inc:1 v6_spatial_sample；include/pcl_eval/cloud_io.hpp:54 load_cloud；src/primitive_pipeline.cpp:505 prepare_observations；abc_dataset_builder/io.py:21

**触发条件**：行优先点序、周期缺测/余数偏差、非均匀密度、大坐标小曲率、混用TXT与PLY/PCD、拟合验证子集空间邻近/同源。

**历史实验及负结果**：v6 c4_uniform/block/spatial不同控制不可混称纯采样因果；空间代表点不保证曲率方向可观测。v8短球千量级坐标、半径.001，归一化初始化明显改善，但LM后旧/新均约9.9e-12。前端float平移误差未端到端验证。

**已有机制**：确定性空间代表点最多4096及空间块留出为显式拟合实验/最终测量所用；LM局部pivot/scale；double几何运算；输入点序一致性与CSV索引校验。

**尚未解决**：步进采样在真实扫描线/点序下的量化偏差；拟合与验证样本的空间独立性；float KD-tree/输入读取/法向与double拟合各自误差；大坐标平移和坐标归一化对完整前端的不变性

**证据强度**：强：dtype及采样源码、固定支持数值反例。中：代表性风险。未知：实际场景前端平移失败率；不得仅靠float存在就断言当前失败。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：H1同一几何与噪声，行优先/随机/空间排序及不同步进余数组，固定其他条件；各自比较拟合/验证空间分布。H2同一可精确表示点集平移/缩放，分别审计TXT-double、PLY/PCD-float读取、KD邻居、内部法向、候选与最终输出；回到原坐标比较。

**控制与验收**：分层误差预算、记录dtype/ULP/输入与读回哈希，不把输入量化损失误算拟合退化；固定支持测试与端到端测试分开，报真实参数与预测误差、邻域变更、逐面结果。

**潜在交互**：E内部法向；A局部Pilot步进；F留出有效样本量；I初值与LM；G共同域等价。

**证据文件**：docs/SURFACE_REFINE_V6_ALGORITHM.md；docs/SURFACE_REFINE_V8_FAILURE_ATTRIBUTION.md；docs/artifacts/surface_refine_v8/fit_inputs.json.gz；docs/artifacts/surface_refine_v8/fit_accuracy.json.gz；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：已核对输入/像素/程序指纹；本轮未做重新采样、坐标变换或float/double对照，数值精度风险仍未知。

## I：几何参数拟合与测量可信度

**已确认问题**：支持污染通常比单纯求解器误差突出；GT/accepted/final三支持结果不同。固定支持LM降RMSE不保证所有无限参数真值误差下降，轴/半径可补偿。 第02轮正式接入：正式逐面参数误差与真实支持RMSE已接入，保留第02轮mm/rad；通用native接入仍用输入单位/degrees，禁止静默混用。

**对应源码**：src/primitive_pipeline.cpp:342 refit_plane / :361 refit_sphere / :379 refit_cylinder；src/surface_geometric_v5.inc:24 geometric_lm；src/surface_initialization_v8.inc；src/surface_final_fit_v8.inc:3；tools/measure_surface_v8_confidence.py；tools/evaluate.py:343 parameter_errors

**触发条件**：代数平方项尺度大、短弧/短跨度、轴错、污染支持、离散网格系统偏差、弱可观测方向、有限可见域。

**历史实验及负结果**：41例三支持离线拟合。NIST旧柱半径最差约3928.7、Taubin约76007.8；位置轴搜索降至约.4974仍非全部参考解。v8固定支持726次模型残差下降；scene78 GT26半径误差.00901→.02007mm虽RMSE15.90→5.78µm。v6拒更新可能保留坏初始化；v7弱方向冻结负例。

**已有机制**：代数初始化→局部pivot/scale几何LM或Huber；固定支持测量双初值、共同留出和全支持平方/最大误差检查；输入几何条件Hessian秩、弱方向、条件协方差。GT只离线评价。

**尚未解决**：污染支持和纯优化失败的分离；真实参数误差与预测误差的多目标验收；噪声相关性/系统网格弦差下条件协方差可信范围；弱可观测方向无界区间、半径轴线耦合和置信度校准

**证据强度**：强：固定支持配对、参数反例、NIST/合成数据。中：条件协方差作为可信度代理。未知：严格计量覆盖率与当前版参数分布。 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。

**推荐独立实验**：I1同一类型/预算，分别固定GT支持、accepted支持、最终排他支持比较代数/LM/Huber；GT支持仅离线oracle。I2对独立噪声重复、空间相关噪声、网格弦差、污染、短弧和大半径分层，检验参数误差与条件区间覆盖，弱方向明确无界。

**控制与验收**：固定支持/类型/标签后才比较拟合；角度符号等价、柱轴点规范自由度用线距，长度单位显式；报告每项真实参数最坏增量、分位数、预测RMSE和置信度，NIST自测不称认证。

**潜在交互**：C支持/参数事务；D污染；E轴初值；F可观测性；H尺度精度；G球心半径补偿。

**证据文件**：docs/artifacts/surface_refine_v8/diagnosis_attribution.json.gz；docs/artifacts/surface_refine_v8/measurement_report_paired_faces.json.gz；docs/artifacts/surface_refine_v8/measurement_input_confidence.json.gz；docs/SURFACE_REFINE_V8_EXPERIMENTS.md；docs/CORRECTNESS_PAIRED_REGRESSION.md；docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md；docs/artifacts/round03_integration/summary.json

**第02轮接入及剩余缺口**：支持和类型有变化的配对不能解释为纯LM精度差；没有新固定支持拟合、协方差覆盖率或初始化实验。
