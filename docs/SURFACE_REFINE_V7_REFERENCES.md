# v7 数学依据与实现边界

基于 `aaa4ce4`，独立实现，不移植第三方代码。检测输入仅为点、输入法向、像素映射和冻结 accepted 集合；GT 仅由检测子进程退出后的 Python 评价读取。

## D1：圆柱边界

[CGAL Cylinder](https://github.com/CGAL/cgal/blob/2f0c3f1de4d919e961170ec9fb75c361c4c616b7/Shape_detection/include/CGAL/Shape_detection/Efficient_RANSAC/Cylinder.h) 的 `cos_to_normal` 先将位置向量投影到轴线正交平面，再归一化得到预测径向法向。对单位轴 a、单位径向 r，圆周切向 t=a×r，法向误差分为 |n·a|、|n·t|、acos(|n·r|)。最后一个量同时约束前两个分量，不能把三项当作统计独立的三个观测。本轮 full-normal 取异常的最大值，而非累加三次同一异常。

圆柱展开为 (Rθ,z)，圆周索引取模。`d1_sampling` 在有界空间代表点的 24 邻域中，分别寻找轴向和切向占主导的采样间隔，各自取中位数建立网格；无可用方向证据时保留原尺度。它不是局部密度场：单个模型内部仍使用两个中位间隔，因此遇到强烈非均匀采样仍可能失效。

[PCL DoN](https://pointclouds.org/documentation/tutorials/don_segmentation.html) 比较不同邻域尺度的法向；[实现](https://github.com/PointCloudLibrary/pcl/blob/master/features/include/pcl/features/impl/don.hpp) 对输入的两组法向作差。其大小反映尺度变化，无法单独证明哪组法向正确。输入法向必须统一定向，或使用无向夹角消除符号歧义。本轮用 3×3、5×5 参数单元的点矩 PCA 比较法向，并用最小与次小特征值比估计平面性；可靠性为平面性乘无向法向一致性。它是一个单元级近似，不等价于完整 Jet 法向或 PCL 逐点半径 DoN。

`d1_fusion` 把轴向异常、邻近核心径向偏差与邻居覆盖率加权组合，再乘可靠性。它不是已校准的概率融合；同一几何变化可能同时影响多个输入项，因此必须独立消融。`d1_local` 保护径向和法向均可靠的内部点，沿用既有生长后的合法竞争支持，未新增候选。

CGAL Shape_detection 与 Jet_fitting_3 文件标注 GPL-3.0-or-later 或商业许可；PCL DoN 为 BSD 三条款。本轮只研究公式和数据结构，没有新增 CGAL 链接，也没有复制其实现。

## D2：解释等价与实例身份

[J-Linkage 书目](https://dblp.org/rec/conf/eccv/ToldoF08.html) 和 [T-Linkage 原论文](https://openaccess.thecvf.com/content_cvpr_2014/papers/Magri_T-Linkage_A_Continuous_2014_CVPR_paper.pdf) 区分参数空间聚类与偏好空间聚类。T-Linkage 第2节把二值偏好交集推广为逐维最小值，距离采用 Tanimoto：1−p·q/(||p||²+||q||²−p·q)。它不是简单对候选支持 IoU 排序删除。T-Linkage 也明确指出后续小簇拒绝会损失真实小结构。本轮取得并阅读缓存的 T-Linkage 全文相关章节，J-Linkage 独立全文获取未成功，不宣称完整复现 J-Linkage。

[MultiLink](https://github.com/magrilu/multilink) 的 `multiLink.m`、`selection/getGricScore.m` 和 `isMergeableGricPlaneCylinderSphere.m` 比较分别解释与联合解释的截断残差、流形维数和参数成本。原始实现构造稠密点间偏好距离，不能直接用于千万点。已读版本沿用 v5 清单的 `be5610e0d2aa3799ac93069f8eb918463f3f981b`；免责声明和引用要求不能替代完整再利用许可证，故未复制代码。

本轮使用稀疏支持的成对检验：共同支持只用于生成需要检验的关系；在两个来源的有限支持上分别检验带符号距离预测、预测法向和合法覆盖，再检查联合支持三维图连通。比较选择一个原参数解释与联合重拟合，并在未参与联合拟合的空间代表点上验证。每个模型每轮最多参与一个关系，禁止简单传递闭包。支持不同但参数相同的孤立实例、可分辨的不同半径，以及预测不等价的相邻模型均不应合并。

局限：这是保守的局部成对互斥，不是完整概率实例识别；量化阈值仍须回归，不具有 MultiLink 的复现含义。留出代表点来自模型已见过的支持，是参数重拟合验证，不是独立来源盲测。

## D3：曲率升级的可观测性

[CGAL Jet 手册](https://doc.cgal.org/latest/Jet_fitting_3/index.html) 和 [Monge_via_jet_fitting](https://github.com/CGAL/cgal/blob/main/Jet_fitting_3/include/CGAL/Monge_via_jet_fitting.h) 给出 PCA 坐标系、多项式列缩放、SVD 求解及条件数。拟合病态时即使返回曲率也不保证其有意义。曲率估计依赖平滑邻域，不能跨相切混合区无条件应用。

[GlobFit](https://github.com/yangyanli/globfit) 在局部拟合上耦合方向、位置和相等等全局关系，依赖工程物体先验。本轮没有引入其全局关系优化。沿用 v5 缓存论文与实现清单；仓库根目录未发现足以确认整体复用权利的完整许可，不复制代码。

本轮在共同空间支持上比较平面与曲面，按 4³ 空间块划分训练和验证；有效样本计数取占据块数，而非原始点数。采用 n_eff log(SSE_plane/SSE_curve)>Δk log(n_eff) 的 BIC 风格判据，同时要求相对平面偏差超过三倍残差噪声、独立空间子集的预测与半径稳定、协方差给出的半径标准差小于 R/3。该标准差以代表点数/块数校正，但固定块不是已估计的相关长度，故仅能称为 BIC 风格的保守机制，不能声称严格置信区间或独立观测假设已成立。AICc 在有效样本数接近参数数目时分母不稳；BIC 同样要求正确似然和有效样本量。

验证应约束有合法平面解释时的类型升级，不能把证据不足直接等同于整个曲面不存在。第一轮误拒已有球面的负结果和第二轮修正均保留。

## D4 / D5：局部依赖与置信度

事务用前后真实标签转移连接模型节点；合法竞争重叠只添加双方都能解释邻点的依赖。保留全邻接对照。一个模型的参数、标签和支持仍整体提交，不能只按空间窗口拆开同一个参数对象。零核心票不得凭默认索引建立接收关系。

[PCL 圆柱拟合](https://github.com/PointCloudLibrary/pcl/tree/master/sample_consensus) 使用去除轴向平移冗余的参数化；[Ceres 协方差说明](https://ceres-solver.readthedocs.io/latest/nnls_covariance.html) 要求白化残差，并区分满秩逆与秩亏伪逆。本轮对已有物理五自由度 Hessian 分解，仅在 λ>10⁻⁶λ_max 的子空间更新，限制无量纲步长。此阈值是数值实验常数，不是后验真值判据。弱方向被截断后，伪逆中的零不能解释为零不确定度；输出低置信度及未约束方向区间无界。

子空间优化不会凭空找回错误初始化中不可观测的半径。可见域 RMSE 小与无限解析参数准确必须分开评价。Ceres 主代码与 PCL 均有 BSD 三条款许可；本轮未引入 Ceres，也未移植其求解器。

网络工具成功读取上述在线手册和关键实现。脚本直接下载曾受网络/运行时限制，`results/surface_refine_v7/references/manifest.json` 如实记录失败；已有 CGAL/PCL/Ceres 与 MultiLink/GlobFit 的固定版本清单仍在 v5/v6 归档，不能把失败下载当作新源码指纹。
