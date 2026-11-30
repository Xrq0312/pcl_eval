# v6 数学依据、开源实现与许可

基线为 `da51fe0`。研究代码独立实现，保持 PCL/Eigen 依赖，不增加神经网络、训练过程或全局图割。这里的 train70 是历史开发分组；拟合中的 train/holdout 是单次参数估计的空间子集，均不是机器学习训练。

## 交替参数估计必须检验同一个解释目标

[PEARL，IJCV 2012](https://www.hossamisack.com/pdfs/pearl_ijcv12.pdf) 第2节把点到模型误差、邻接标签一致性和标签成本作为整体能量。标签更新与参数更新降低同一目标，才能讨论局部收敛。只降低固定旧支持上的残差，而随后更换归属规则，不满足这一条件。

[Multi-X，ECCV 2018](https://openaccess.thecvf.com/content_ECCV_2018/html/Daniel_Barath_Multi-Class_Model_Fitting_ECCV_2018_paper.html) 的 `include/MultiX.h::data_energy` 将 outlier 成本设为1，超容差模型解释比 outlier 更贵；`labeling` 单独设置空间项与模型标签代价。它还包含参数域模式搜索，不能把本项目的局部回退称为 Multi-X 的复现。

本项目借鉴的是：在共同的受影响区域，用更新后的竞争标签重新评价参数提议；不能把训练 RMSE 的下降当作分割质量提升。C1 保存参数描述、标签与有限支持信息，图结构共享且不可变。几何核心由残差、法向和竞争间隔确定，不使用 GT。核心保留和连通性是额外验收约束，不是 PEARL 的 Potts 图割。本实现没有 α-expansion，也不继承论文的近似最优保证；错误的旧解释仍可能通过输入证据获得较高置信度，这是必须实测的局限。

论文与实现已阅读的部分：PEARL 第2节的 propose/expand/re-estimate、outlier 和标签成本；Multi-X 数据项、标签成本及模型更新。Multi-X 源码固定于 `60f71708a0e02a2a9192f59b6509556137b1fa61`。`MultiX.h` 是 MIT 风格许可，但附带 GCoptimization 有研究用途和再分发限制，不能将整个仓库视为 MIT。本项目未移植其图割代码。

## 多参数版本与模型实例不同

对一个已观察到的物理支持片，旧参数、代数参数与几何优化参数是互斥解释，而非三个实例。C2 在共同验证点上选一个版本，再重新校准合法门槛。参数替换不应自动创建实例；实例拆分依赖观察到的支持连通性，合并仍走独立的并集拟合与合法支持检验。

v5 B5 同时向 `fitted` 加入旧模型与新模型，会让同一片内部发生重复竞争。C2 不把“保留旧模型”理解为保留其全部宽阈值支持。它也不能自动认定两个不同父模型属于同一 CAD 面，更不能凭相同半径合并空间分离实例。

## 统一距离尺度与复杂度的适用边界

[MultiLink，CVPR 2021](https://openaccess.thecvf.com/content/CVPR2021/papers/Magri_MultiLink_Multi-Class_Structure_Recovery_via_Agglomerative_Clustering_and_Model_Selection_CVPR_2021_paper.pdf) 的 `selection/getGricScore.m` 使用截断的 `r²/σ²`，并把流形维度、样本数、参数自由度的成本分开。`multiLink.m` 在连续偏好的 Tanimoto 距离上进行聚合。它的稠密偏好及点间矩阵不适合直接搬到千万点。

固定实现提交为 `be5610e0d2aa3799ac93069f8eb918463f3f981b`。仓库有免责声明和引用说明，但未发现足以确认整个仓库可直接再利用的完整许可证，因此不复制其 MATLAB 实现。

本轮分离六种量：候选搜索容差 T、输入噪声 σ、拟合损失、最终合法门槛 τ_m、未分配成本、模型复杂度。τ_m 是合法性门槛，不应同时成为模型赢取点的奖励分母。v5 的 `σ=.1T` 与 `min(1,(r/(3σ))²)` 使竞争在 `.3T` 附近已经饱和，不能仅以“统一尺度”解释为仍在 T 范围内竞争。

v6 初始 C3 数据项使用 `D=(r/T)²+.2(1-|n·n_m|)`，非法支持为无穷大；outlier=1 单独开关。局部输入噪声分支使用伪 Huber `ρ(r/σ)/ρ(T/σ)`，避免重新把截断点隐式移回 `.3T`。噪声估计来自邻点的法向距离，不以某模型的 RMSE 扩大自己的合法门槛。模型复杂度单独消融；简单的 `5 log(n_pilot)` 并不是完整 GRIC，不应宣称具有其统计选择保证。

共同尺度本身不能消除错误模型：法向权重相对距离的大小、早期模型退休和最终重复解释仍会改变结果。因此同时进行固定参数消融与完整流程消融，不能将二者的收益混为一谈。

## 五自由度拟合、可观测性与可信更新

[PCL 圆柱实现](https://github.com/PointCloudLibrary/pcl/blob/fd39f32af932d50e033dba17b29e6d5fa4f64255/sample_consensus/src/sac_model_cylinder.cpp) 已采用两维轴线横移、两维方向变化和半径的五参数，并把旋转参考点移到支持中心附近。其 BSD 三条款许可已核查。不能将“五参数”本身作为本项目的新贡献；普通 LM 也不解决错误支持和不可观测问题。

[Ceres 求解原理](https://ceres-solver.readthedocs.io/latest/nnls_solving.html) 用实际与线性预测的下降比例调整可信域，而非只看一次迭代的训练残差。[协方差说明](https://ceres-solver.readthedocs.io/latest/nnls_covariance.html) 要求正确白化残差、处理参数冗余和秩亏。短弧的 Hessian 小特征值对应半径/轴线不确定方向；伪逆中的有限数值不能解释成这些方向可观测。

Ceres 阅读源码固定于 `d1dfeb45470588b7b763b63593e1d05ead3758dc`：`nnls_solving.rst`、`trust_region_minimizer.cc` 和 LICENSE。主代码 BSD 三条款，个别第三方文件须按自身许可处理。本项目未引入 Ceres 库；C4 的有限步长回溯与半径/角度上限是独立的可信更新实验，并非 Ceres 完整可信域求解器。

C4 比较代数、LM、Huber以及受限更新。采用圆周覆盖、轴向跨度、法向散布、Hessian 条件数和不同空间子集的预测稳定性。不可观测时保留原模型，不凭 GT 半径挑选最优解。4096 点的原有点序步进/余数划分与空间均匀采样、空间分块留出分别比较；分块验证与本次拟合分开，但不能称为候选生成从未见过的独立测试数据。

[Nurunnabi 等2019论文](https://doi.org/10.1016/j.measurement.2019.01.095) 目前取得的是机构摘要与出版信息，未取得公开全文，因此不宣称读完或复现2019的全部算法。另阅读了[2017公开前作](https://isprs-archives.copernicus.org/articles/XLII-1-W1/63/2017/isprs-archives-XLII-1-W1-63-2017.pdf) 的稳健 PCA、投影圆拟合与污染处理。其单圆柱预分割支持假设与多模型身份错误不同；本项目 Huber 分支不等于其稳健估计框架。

## 有限支持与周期参数域

[CGAL Efficient RANSAC 圆柱](https://github.com/CGAL/cgal/blob/2f0c3f1de4d919e961170ec9fb75c361c4c616b7/Shape_detection/include/CGAL/Shape_detection/Efficient_RANSAC/Cylinder.h) 将圆周与轴向映射到参数域，并在 `post_wrap` 连接圆周接缝；[Shape_base](https://github.com/CGAL/cgal/blob/2f0c3f1de4d919e961170ec9fb75c361c4c616b7/Shape_detection/include/CGAL/Shape_detection/Efficient_RANSAC/Shape_base.h) 的支持聚类说明了几何模型与实例支持应分开处理。

这部分文件为 GPL-3.0-or-later 或商业许可。本项目没有复制源码或新增 CGAL 链接；独立实现稀疏 `(z,theta)` 单元及角度取模。C5 只在局部边界歧义单元使用轴向法向异常、径向残差与邻近核心证据；未观测区域不会因为缺数据而自动成为污染。参数图连通不能恢复不可观测 CAD 分面，也不能替代三维空间实例连通检查。

## 可复核范围

逐文件下载地址、固定提交与 SHA256 保存在实验的 `references/source_manifest.json`，报告归档中仅保存清单，不再分发第三方全文或源码。新增实现仍须以逐面回归为准：条件数改善、局部 RMSE 下降及单个场景恢复都不是推荐依据。

## v6 最终事务补充

最终 C1 状态扫描把同一初始模型/标签分别送往代数、LM 和互斥曲面版本分支，逐步对完整局部状态验收，不修改数值门槛。目标是检验“参数精度改善但分割变差”能否由几何证据阻止，而非把三个状态按 GT 择优。旧核心需要绝对噪声间隔，避免把极接近的两种参数解释中的偶然旧胜者保护为真值；接收者按实际支持对应，避免错误依赖父编号。分组同时包含前后状态的交叉邻接，禁止未模拟的半组混合。

这种机制没有证明核心必然真实，也没有对离散类型错误、近相切不可辨认区域或整个连通物体的多模型干扰给出完备解决。完整性、类型、污染及逐面损失实测优先于能量单调。代码、独立开关、源版本和验收记录见 [算法文档](SURFACE_REFINE_V6_ALGORITHM.md) 与 [实验报告](SURFACE_REFINE_V6_EXPERIMENTS.md)。

补充来源指纹：Multi-X、MultiLink及GlobFit沿用[v5源码清单](artifacts/surface_refine_v5/manifest.json)及对应`reference_*_manifest.json`；本轮Ceres/PCL/CGAL逐文件URL与SHA见[v6清单](artifacts/surface_refine_v6/reference_sources.json)。归档不重新分发第三方全文或受限源码。
