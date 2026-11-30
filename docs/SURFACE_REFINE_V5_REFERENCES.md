# v5 数学依据、实现适用条件与许可核查

本轮基线提交为 `3317486`。以下机制由本项目独立实现，不复制完整论文框架，
不引入深度学习或全局图割。源码阅读副本仅在忽略目录 `results/surface_refine_v5/references`，
论文 PDF 与第三方源码不随本项目提交。

## Multi-X：解释代价与标签复杂度

[论文，ECCV 2018](https://openaccess.thecvf.com/content_ECCV_2018/html/Daniel_Barath_Multi-Class_Model_Fitting_ECCV_2018_paper.html)，
[源码](https://github.com/danini/multi-x)，核查提交 `60f71708a0e02a2a9192f59b6509556137b1fa61`。

论文把数据项、空间一致项、模型类别加权的标签代价组合为能量，交替估计标签和参数，
再用参数域模式替换标签集合，并以重采样验证模型可靠性。
`include/MultiX.h::data_energy` 使用共同截断尺度及独立 outlier 标签；
标签成本在 `setLabelCost` 中单独加入，并非按模型支持量奖励。
当前 B1 只研究数据解释和模型集合增删替换，未实现模式搜索、α-expansion 或空间项，
因此不是 Multi-X 的复现，也不继承其全局能量近似保证。

许可须按文件区分：`MultiX.h` 有 MIT 风格授权；
附带 `GCoptimization.h` 明确限制研究用途及再分发，不能将整个仓库视为 MIT。
本轮没有使用其图割实现。

## MultiLink：共同尺度下比较合并前后解释

[论文，CVPR 2021](https://openaccess.thecvf.com/content/CVPR2021/papers/Magri_MultiLink_Multi-Class_Structure_Recovery_via_Agglomerative_Clustering_and_Model_Selection_CVPR_2021_paper.pdf)，
[源码](https://github.com/magrilu/multilink)，提交 `be5610e0d2aa3799ac93069f8eb918463f3f981b`。

`multiLink.m` 用连续偏好的 Tanimoto 距离驱动 single linkage；
`selection/getGricScore.m` 将截断标准化残差与数据维度、模型自由度复杂度合计，
合并时重新拟合并比较合并前后的模型解释。
本轮只借鉴“解释改善而非新增二值覆盖”及模型复杂度的原则。
固定候选的 B1 不会在合并时生成新模型；它不是完整 GRIC 或 MultiLink。
不同类型在三维空间均使用点到曲面的几何距离，统一噪声尺度，不能各自以 RMSE 放大分母。

仓库文件有免责条款和引用要求，但未发现完整、明确的仓库级再利用许可证。
本轮不拷贝 MATLAB 代码。其原实现的稠密点间距离与偏好矩阵也不适合直接扩展到千万点。

## PCL 与圆柱几何优化

[PCL 当前实现](https://github.com/PointCloudLibrary/pcl/blob/master/sample_consensus/src/sac_model_cylinder.cpp)，
[调用与参数检查](https://github.com/PointCloudLibrary/pcl/blob/master/sample_consensus/include/pcl/sample_consensus/impl/sac_model_cylinder.hpp)。
本轮另固定该仓库提交 `fd39f32af932d50e033dba17b29e6d5fa4f64255` 与逐文件 SHA256，避免以后 master 变化。

阅读时的当前实现已经使用五参数：两维轴线横向移动、两维方向变化、半径，
并把轴线上参考点移到点集中心附近以改善收敛。
因此不能把本轮贡献写成“PCL 只有七参数，本项目首次减少到五参数”。
PCL 几何 LM 本身不保证污染支持下的统计稳健性，也没有本项目所需的独立验证与退回规则。
PCL 源码为 BSD 三条款授权；项目原本已经依赖 PCL。本轮优化器独立实现，未新增源码移植。

本轮用有符号几何残差 `||q-u(u·q)||-r`，在当前轴向的正交切平面更新五自由度；
球面用 `||p-c||-r` 的四自由度更新。坐标按支持尺度归一化，LM 使用阻尼法方程。
Huber 分支通过 IRLS 限制大残差影响，竞争置信分支另加入几何竞争权重。
评价训练损失之外，还保留 1/5 样本验证，检查无量纲 Hessian 条件数及独立半样本的
几何预测和半径变化。短弧没有足够可观测信息时，低 RMSE 仍可能对应错误的大半径；
LM 不能凭空恢复欠定参数，拒绝更新也不能自动修正一个错误的初始化。
所有 B2 损失变体统一应用于 `compact_and_refit()` 联合重拟合，
accepted 生成与 surface patch 的拟合保持原代数路径；竞争权重只改变同一更新中的权重。
这里的 holdout 独立于本次拟合更新，不等于整条候选生成流程从未接触过这些点。
独立 test15 才是数据层面的泛化检验，二者不能混称。

## Nurunnabi 等：稳健统计不能等同于普通最小二乘

[2019 正式论文 DOI](https://doi.org/10.1016/j.measurement.2019.01.095)，
[作者机构摘要](https://repository.tudelft.nl/record/uuid:de4f8e9c-9c80-4d51-b869-0d4929f064d0)。
本次可访问的是摘要和出版元数据，未取得可公开获取的 2019 全文；没有宣称读完或复现其两套算法。
摘要明确采用 robust PCA 和 robust regression，关注不完整、离群污染及不等端半径数据。
它不等于给普通代数拟合后面直接接一次无权 LM。

另阅读同作者公开前作
[2017 全文](https://isprs-archives.copernicus.org/articles/XLII-1-W1/63/2017/isprs-archives-XLII-1-W1-63-2017.pdf)：
先用稳健主成分估计方向，再投影并做稳健圆拟合，适用前提包含预分割的单圆柱支持。
预分割污染与模型身份错误必须由多模型竞争另行处理；不能将两年的论文混称为同一版本。
本项目 Huber LM 是针对当前流程的实验分支，不是其 robust PCA/回归方法的完整实现。

## PEARL 与 T-Linkage：偏好与模型重新估计

[PEARL，IJCV 2012](https://www.hossamisack.com/pdfs/pearl_ijcv12.pdf) 将几何误差、空间正则和标签成本组成统一能量，
在提议模型集上估计标签，再重估参数；只能期待局部最优，空间正则依赖有效的空间相干假设。
[T-Linkage，CVPR 2014](https://openaccess.thecvf.com/content_cvpr_2014/html/Magri_T-Linkage_A_Continuous_2014_CVPR_paper.html)
以随残差指数衰减的连续偏好替代二值偏好，利用 Tanimoto 距离聚类。
连续偏好不是天然的校准概率，也不意味着任意软更新都会单调降低同一能量。

B3 只在竞争点上归一化连续偏好，并保留未分配项；温度递减，按可靠权重进行局部重拟合。
失去硬标签的 accepted 模型仍以参数描述保存，后续可以重新竞争已被占有的点。
这既不是 T-Linkage 聚类，也不是 PEARL 图割；没有借用它们的收敛保证。
最终标签仍需通过每个模型自己的合法距离阈值与支持连通性检查。
没有引用未核查许可的论文配套代码。

## GlobFit：共享轴线是待验证的约束

[论文，SIGGRAPH 2011](https://www.cs.tau.ac.il/~dcor/articles/2011/GlobFit.pdf)，
[源码](https://github.com/yangyanli/globfit)，提交 `336d1bd306a80c125c331dab0dfe3d470809ed65`。

原框架对工程物体逐步发现方向、位置和相等关系，再用约束优化协调局部拟合。
阅读 `src/PlacementAlignment.cpp::coaxialAlignment` 可见：先满足方向关系，再提议共轴关系，
通过关系图减少冗余约束；`Solver.cpp` 调用 MATLAB 引擎求解。
它依赖基本形状与工程关系确实存在的先验，不能把所有空间相邻的圆柱强行共轴。
B4 只提议局部共轴多半径模型，用独立支持验证、单/多半径复杂度、圆周和轴向证据拒绝不可靠约束，
不同半径保留独立模型，之后继续按支持连通性分实例；不移植其完整关系图及求解器。

在核查版本中未找到明确仓库级许可证，故不将公开源码视为可直接复制授权。
论文方法可以作为研究依据，第三方源码与 MATLAB 依赖均未引入本项目。

## 内存与实验控制

没有全云 `N×M` 软归属数组。B1 在最多 8192 个确定性 pilot 点上保存活动模型代价，
候选按参数描述逐个评分；B3 每个活动模型最多保留 4096 个加权拟合样本，点上偏好用临时小向量，
其他候选继续保持紧凑参数描述。最终真实支持和图仍按实际数据规模占用内存。
噪声尺度、搜索容差与最终合法阈值分开记录；扩大阈值或 GT 参数均不进入改进机制。

具体独立开关、anchor、固定常数和验收规则见
[v5 协议](../configs/surface_refine_v5_experiments.json)与
[扩展数据计划](../configs/surface_refine_v5_data_extension.json)。
