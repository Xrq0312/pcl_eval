# 正确性修复后的配对回归验证

> 统一审核勘误：正式 recommended/B2-LM 的 `joint_support_prior=0`。下文原第02轮归因中“旧支持数量影响支持先验”的说法不适用于本配置，不应据此认定因果；统计、损失清单与原封存证据不变。经校正的阶段证据、单位边界和当前结论见[第03轮正式归因](ROUND03_FORMAL_FAILURE_ATTRIBUTION.md)与[集成审核](ROUND02_ROUND03_INTEGRATION.md)。

基线 `34c22bad7a70525405bd0dc95a388203f9adfc28`，修复 `0f64efe4803278e8bec1e8a68d5df2bb59ce2a21`。本轮生产源码、CMake、配置及拟合器未修改，只新增离线验证工具和报告。

**本轮不能宣称完成了旧100场景的完整冻结候选验收。** 实验运行期间，旧适配样本与历史accepted文件被外部清理。用户确认没有备份，并要求保留缺失说明。100个输入与Pixel Map已从保留的原始渲染重新适配，全部通过原SHA256；没有重新渲染。300个场景/种子accepted文件中255个已丢失，搜索保留的预测JSON后未发现相同全文件哈希副本。本轮没有用新候选或等价描述符冒充旧文件。

实验A保留清理前已经完成且有原指纹的结果，加上仍有原文件的45个场景/种子组合；最终有 **64/300 个场景/种子组合**完成双配置双提交配对，**236 个未覆盖**。各种子的面数见表，不能折算或拼接成167面总分。缺失明细见 `missing_A.json`。

实验B完整覆盖95条原始来源记录：41次B2-LM未完整检出（29圆柱、10平面、2球面）和54条重点阶段记录。按输入/种子去重为43个组合，每个均运行v4与B2-LM、修复前后程序，共 **172次完整生成检测**，均不传 `--accepted-candidates`。原重点记录包含不同旧实验方法，方法标签仅用于来源映射，本轮不运行旧types/joint等策略。

## 程序、协议和可复用基线

优先检查了旧v8基线，发现源码指纹与精确34c22ba不同；清理后独立CAD回放也不是本轮100场景输入。因此在独立目录从Git对象构建34c22ba；0f64efe使用上一轮审查已构建且源码/程序哈希匹配的二进制。两个程序使用完全相同的53个app-local DLL。旧基线分数153/154/153只作为历史背景，未当作本轮缺失数据的测量值。

每个配对严格检查点云、Pixel Map、accepted哈希（A）、数值命令和最终配置相同，仅允许程序与输出路径不同。沿用distance_ratio=0.005、min_points=1000、repair-invalid-normals、threads=4、原随机种子和全部默认迭代/候选容量。所有运行开启既有audit和stage trace，用于归因；没有修改生产程序。

GT只在原生进程结束之后读取。完整检出仍为类型正确、coverage≥0.95、purity≥0.95，使用原全GT/预测Hungarian匹配。大型面沿用冻结167面协议的至少50000可见点；同时保存至少10000点的次级逐面结果，GT、阈值和匹配标准均未修改。

## 总体结果

| 实验 | 配置 | 种子 | 场景数 | 大型面数 | 完整：前→后 | 新增 | 损失 |
|---|---|---|---|---|---|---|---|
| A | v4 | 1337 | 22 | 37 | 35 → 34 | 0 | 1 |
| A | v4 | 2027 | 21 | 36 | 33 → 32 | 0 | 1 |
| A | v4 | 7331 | 21 | 36 | 34 → 33 | 0 | 1 |
| A | lm | 1337 | 22 | 37 | 35 → 34 | 0 | 1 |
| A | lm | 2027 | 21 | 36 | 33 → 32 | 0 | 1 |
| A | lm | 7331 | 21 | 36 | 34 → 33 | 0 | 1 |
| B | v4 | 1337 | 14 | 35 | 20 → 22 | 2 | 0 |
| B | v4 | 2027 | 15 | 38 | 23 → 23 | 0 | 0 |
| B | v4 | 7331 | 14 | 35 | 21 → 20 | 0 | 1 |
| B | lm | 1337 | 14 | 35 | 21 → 21 | 1 | 1 |
| B | lm | 2027 | 15 | 38 | 25 → 22 | 0 | 3 |
| B | lm | 7331 | 14 | 35 | 21 → 21 | 1 | 1 |

A是受缺文件限制的配对子集，B是原失败/重点组合，二者不能相加成独立完整100场景。新增/损失按面、种子、配置计数，不把同一GT跨种子重复称为新的物理面。

| 实验 | 配置 | 种子 | 场景 | GT | 类型 | 变化 | coverage前→后 | purity前→后 |
|---|---|---|---|---|---|---|---|---|
| A | lm | 1337 | scene_000100 | 4 | sphere | 损失 | 0.998336→0.076946 | 0.999597→1.000000 |
| A | v4 | 1337 | scene_000100 | 4 | sphere | 损失 | 0.998445→0.073690 | 0.999597→1.000000 |
| A | lm | 2027 | scene_000100 | 32 | plane | 损失 | 1.000000→0.692454 | 0.964599→0.978233 |
| A | v4 | 2027 | scene_000100 | 32 | plane | 损失 | 1.000000→1.000000 | 0.961261→0.935819 |
| A | lm | 7331 | scene_000100 | 4 | sphere | 损失 | 1.000000→0.000000 | 0.999488→0.000000 |
| A | v4 | 7331 | scene_000100 | 4 | sphere | 损失 | 1.000000→0.000000 | 0.999488→0.000000 |
| B | lm | 1337 | scene_000045 | 41 | cylinder | 损失 | 1.000000→0.000000 | 0.997033→0.000000 |
| B | lm | 1337 | scene_000067 | 1 | sphere | 新增 | 0.806387→0.997455 | 1.000000→0.999994 |
| B | v4 | 1337 | scene_000042 | 11 | cylinder | 新增 | 0.689390→0.979093 | 0.996509→0.981081 |
| B | v4 | 1337 | scene_000045 | 41 | cylinder | 新增 | 0.218063→0.962102 | 0.982153→0.997413 |
| B | lm | 2027 | scene_000014 | 25 | plane | 损失 | 0.999981→0.000000 | 0.997752→0.000000 |
| B | lm | 2027 | scene_000045 | 41 | cylinder | 损失 | 1.000000→0.000000 | 0.995360→0.000000 |
| B | lm | 2027 | scene_000069 | 8 | cylinder | 损失 | 0.999095→0.932344 | 0.989414→0.992330 |
| B | lm | 7331 | scene_000067 | 1 | sphere | 损失 | 0.985751→0.677416 | 0.999994→0.999991 |
| B | lm | 7331 | scene_000069 | 8 | cylinder | 新增 | 0.691785→0.999095 | 0.986859→0.995536 |
| B | v4 | 7331 | scene_000045 | 41 | cylinder | 损失 | 0.991225→0.522630 | 0.995401→0.998455 |

全部逐面coverage、purity、类型、碎片、污染来源/点数、参数误差和真实几何RMSE见 `face_changes.csv`；`gains.csv`、`losses.csv`、`coverage_purity_changes.csv`分别列出新增、损失与全部非零支持质量变化。未匹配面的coverage/purity按原评价记0，不将其解释为场景中完全没有任何几何支持；阶段归因保留了重叠的其他解释。

下面聚合三个种子的实际大型面记录，coverage和purity为逐面算术均值，真实几何RMSE为有匹配模型的支持残差中位数。

| 实验 | 配置 | 版本 | coverage均值 | purity均值 | 类型正确率 | 碎片面数 | 污染点数 | 几何RMSE中位数µm |
|---|---|---|---|---|---|---|---|---|
| A | v4 | before | 96.0387% | 97.6147% | 97.2477% | 1 | 148678 | 0.6307 |
| A | v4 | after | 94.2653% | 96.6706% | 95.4128% | 1 | 147628 | 0.5212 |
| A | lm | before | 98.6649% | 98.7316% | 99.0826% | 1 | 165729 | 0.7200 |
| A | lm | after | 95.0647% | 97.5589% | 97.2477% | 3 | 160406 | 0.6053 |
| B | v4 | before | 76.9985% | 83.7687% | 81.4815% | 12 | 209320 | 1.9921 |
| B | v4 | after | 77.3661% | 83.1012% | 82.4074% | 12 | 198327 | 1.9710 |
| B | lm | before | 81.9538% | 86.8250% | 87.0370% | 13 | 230167 | 1.9528 |
| B | lm | after | 78.1117% | 81.9992% | 84.2593% | 12 | 230530 | 1.9099 |

## 几何类型独立表现

下表聚合三个种子的面/种子记录，分母是三种子的总计，不能当作单种子结果。

| 实验 | 配置 | 类型 | 面/种子数 | 完整前 | 完整后 | 正确类型前 | 正确类型后 |
|---|---|---|---|---|---|---|---|
| A | v4 | plane | 67 | 67 | 66 | 67 | 67 |
| A | v4 | sphere | 15 | 14 | 12 | 14 | 12 |
| A | v4 | cylinder | 27 | 21 | 21 | 25 | 25 |
| A | lm | plane | 67 | 67 | 66 | 67 | 67 |
| A | lm | sphere | 15 | 14 | 12 | 14 | 12 |
| A | lm | cylinder | 27 | 21 | 21 | 27 | 27 |
| B | v4 | plane | 46 | 36 | 36 | 39 | 40 |
| B | v4 | sphere | 15 | 13 | 13 | 14 | 14 |
| B | v4 | cylinder | 47 | 15 | 16 | 35 | 35 |
| B | lm | plane | 46 | 36 | 35 | 40 | 39 |
| B | lm | sphere | 15 | 13 | 13 | 14 | 14 |
| B | lm | cylinder | 47 | 18 | 16 | 40 | 38 |

污染点定义为所匹配预测模型内不属于该GT面的点，包括背景及其他面；污染面计数是有任意污染点的匹配面，纯度<95%的严重污染可由逐面表另行筛选。碎片沿用原定义：各预测解释至少覆盖GT面5%才计入。总体/分类型CSV保存这些数量，未分配点比例按全部输入点计算。

## 候选生命周期与RNG

| B阶段 | 修复前总数 | 修复后总数 | 计数变化的配对数 |
|---|---|---|---|
| attempted | 309600 | 309600 | 0 |
| sampled | 258714 | 258714 | 0 |
| invalid_model | 50886 | 50886 | 0 |
| pilot_rejected | 31286 | 31286 | 0 |
| pilot_passed | 203850 | 203850 | 0 |
| pool_retained | 24768 | 24768 | 0 |
| screened | 25100 | 25100 | 0 |
| accepted | 24802 | 24802 | 0 |
| filtered | 298 | 298 | 0 |
| selected | 996 | 996 | 24 |

B共有86组程序配对，其中最小样本及生成状态序列相同的为86组，连同sampled参数相同的为86组。输出中无效法向计数的前后记录见 `generation_checks.csv`。即使最小样本相同，完整支持重拟合、失败回退、accepted淘汰和后续选择也可能不同；不能把screened/filtered负例说成候选从未生成。

这86组真实配对在法向修复后均没有剩余无效法向，因而没有触发新增的无效法向三点分支。该分支的可执行性由下面的独立探针验证；不能把真实数据上的相同采样序列扩张为对所有坏法向输入的普遍保证。

pool_retained取生产 `*:pool_retained` 计数并核对 `pool_kept` audit事件。运行器初始汇总误用了不存在的 `pool_retained` 事件名，报告已从保留的原始counter纠正；原检测输出和指标未改。screened表示全支持筛选的候选描述快照，filtered是最终淘汰集合，二者不是互斥生命周期事件。

另用精确两个提交源码构建测试专用生成器探针，分别给相同平面输入有效法向和全无效法向；保持原默认RANSAC次数/池容量，正常路径比较100个种子的单点采样和后续RNG状态，无效路径检查真正sampled的三点平面候选。该反例只验证修复，不进入实际检测数据或参数选择。

| 程序 | 法向有效 | 100种子RNG一致数 | sampled平面 | 三点sampled平面 | accepted总数 |
|---|---|---|---|---|---|
| before | True | 100 | 1200 | 0 | 97 |
| before | False | 0 | 0 | 0 | 0 |
| after | True | 100 | 1200 | 0 | 97 |
| after | False | 0 | 1181 | 1181 | 96 |

## 逐阶段变化与失败归因

`initial`、`joint_0`、`joint_1`、`pre_surface`、`surface_competed`、`final`是排他标签。`surface_fitted/grow/merged`是可重叠潜在支持，不能把多个高覆盖潜在解释当作已经发生的真实归属。

- A / lm / 1337 / scene_000100 / GT4：损失。首次全局标签变化 `joint_0`；最小样本序列相同=True，accepted相同=True，selected相同=True。证据：same accepted and selected descriptors; divergence is downstream；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold；baseline support prior reads stored support counts that differ from actual exclusive labels; fixed synchronization uses current counts。逐阶段：initial: cylinder cov=0.2521, pur=0.8178 → cylinder cov=0.2521, pur=0.8178；pre_surface: cylinder cov=0.2484, pur=0.8611 → cylinder cov=0.4115, pur=0.8562；surface_fitted: sphere cov=0.2484, pur=0.9997 → plane cov=0.0499, pur=1.0000；surface_grow_1: sphere cov=1.0000, pur=0.9995 → plane cov=0.0773, pur=1.0000；surface_competed: sphere cov=0.9983, pur=0.9996 → plane cov=0.0769, pur=1.0000；final: sphere cov=0.9983, pur=0.9996 → plane cov=0.0769, pur=1.0000。
- A / v4 / 1337 / scene_000100 / GT4：损失。首次全局标签变化 `joint_0`；最小样本序列相同=True，accepted相同=True，selected相同=True。证据：same accepted and selected descriptors; divergence is downstream；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold；baseline support prior reads stored support counts that differ from actual exclusive labels; fixed synchronization uses current counts。逐阶段：initial: cylinder cov=0.2521, pur=0.8178 → cylinder cov=0.2521, pur=0.8178；pre_surface: cylinder cov=0.2482, pur=0.6747 → cylinder cov=0.4053, pur=0.8474；surface_fitted: sphere cov=0.2429, pur=0.9997 → plane cov=0.0469, pur=1.0000；surface_grow_1: sphere cov=1.0000, pur=0.9995 → plane cov=0.0741, pur=1.0000；surface_competed: sphere cov=0.9984, pur=0.9996 → plane cov=0.0737, pur=1.0000；final: sphere cov=0.9984, pur=0.9996 → plane cov=0.0737, pur=1.0000。
- A / lm / 2027 / scene_000100 / GT32：损失。首次全局标签变化 `joint_0`；最小样本序列相同=True，accepted相同=True，selected相同=True。证据：same accepted and selected descriptors; divergence is downstream；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold；baseline support prior reads stored support counts that differ from actual exclusive labels; fixed synchronization uses current counts。逐阶段：initial: cylinder cov=0.4121, pur=0.7737 → cylinder cov=0.4121, pur=0.7737；pre_surface: cylinder cov=0.4950, pur=0.8035 → cylinder cov=0.3922, pur=0.7847；surface_fitted: plane cov=0.4021, pur=0.7233 → plane cov=0.3089, pur=0.6929；surface_grow_1: plane cov=1.0000, pur=0.9646 → plane cov=1.0000, pur=0.9625；surface_competed: plane cov=1.0000, pur=0.9646 → plane cov=0.7563, pur=0.9673；final: plane cov=1.0000, pur=0.9646 → plane cov=0.6925, pur=0.9782。
- A / v4 / 2027 / scene_000100 / GT32：损失。首次全局标签变化 `joint_0`；最小样本序列相同=True，accepted相同=True，selected相同=True。证据：same accepted and selected descriptors; divergence is downstream；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold；baseline support prior reads stored support counts that differ from actual exclusive labels; fixed synchronization uses current counts。逐阶段：initial: cylinder cov=0.4121, pur=0.7737 → cylinder cov=0.4121, pur=0.7737；pre_surface: cylinder cov=0.4172, pur=0.6640 → cylinder cov=0.3572, pur=0.7400；surface_fitted: plane cov=0.4172, pur=0.7506 → plane cov=0.3094, pur=0.6970；surface_grow_1: plane cov=1.0000, pur=0.9613 → plane cov=1.0000, pur=0.9358；surface_competed: plane cov=1.0000, pur=0.9613 → plane cov=1.0000, pur=0.9358；final: plane cov=1.0000, pur=0.9613 → plane cov=1.0000, pur=0.9358。
- A / lm / 7331 / scene_000100 / GT4：损失。首次全局标签变化 `joint_0`；最小样本序列相同=True，accepted相同=True，selected相同=True。证据：same accepted and selected descriptors; divergence is downstream；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold；baseline support prior reads stored support counts that differ from actual exclusive labels; fixed synchronization uses current counts。逐阶段：initial: plane cov=0.3269, pur=0.9771 → plane cov=0.3269, pur=0.9771；pre_surface: plane cov=0.3279, pur=0.9209 → cylinder cov=0.2913, pur=0.7988；surface_fitted: sphere cov=0.0471, pur=1.0000 → 无解释；surface_grow_1: sphere cov=1.0000, pur=0.9995 → 无解释；surface_competed: sphere cov=1.0000, pur=0.9995 → 无解释；final: sphere cov=1.0000, pur=0.9995 → 无解释。
- A / v4 / 7331 / scene_000100 / GT4：损失。首次全局标签变化 `joint_0`；最小样本序列相同=True，accepted相同=True，selected相同=True。证据：same accepted and selected descriptors; divergence is downstream；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold；baseline support prior reads stored support counts that differ from actual exclusive labels; fixed synchronization uses current counts。逐阶段：initial: plane cov=0.3269, pur=0.9771 → plane cov=0.3269, pur=0.9771；pre_surface: plane cov=0.3628, pur=0.9192 → cylinder cov=0.3578, pur=0.6787；surface_fitted: sphere cov=0.0488, pur=0.9996 → 无解释；surface_grow_1: sphere cov=1.0000, pur=0.9995 → 无解释；surface_competed: sphere cov=1.0000, pur=0.9995 → 无解释；final: sphere cov=1.0000, pur=0.9995 → 无解释。
- B / lm / 1337 / scene_000045 / GT41：损失。首次全局标签变化 `initial`；最小样本序列相同=True，accepted相同=False，selected相同=False。证据：minimal samples equal but accepted pool changed after refit/absolute fallback checks；same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold。逐阶段：initial: cylinder cov=0.8827, pur=1.0000 → cylinder cov=0.8827, pur=1.0000；pre_surface: cylinder cov=0.9450, pur=1.0000 → cylinder cov=0.9450, pur=1.0000；surface_fitted: cylinder cov=0.9450, pur=1.0000 → 无解释；surface_grow_1: cylinder cov=1.0000, pur=0.9970 → 无解释；surface_competed: cylinder cov=1.0000, pur=0.9970 → 无解释；final: cylinder cov=1.0000, pur=0.9970 → 无解释。
- B / lm / 1337 / scene_000067 / GT1：新增。首次全局标签变化 `joint_0`；最小样本序列相同=True，accepted相同=True，selected相同=True。证据：same accepted and selected descriptors; divergence is downstream；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold；baseline support prior reads stored support counts that differ from actual exclusive labels; fixed synchronization uses current counts。逐阶段：initial: sphere cov=0.9422, pur=1.0000 → sphere cov=0.9422, pur=1.0000；pre_surface: sphere cov=0.9415, pur=1.0000 → sphere cov=0.9458, pur=1.0000；surface_fitted: sphere cov=0.9399, pur=1.0000 → sphere cov=0.9442, pur=1.0000；surface_grow_1: sphere cov=0.9975, pur=0.9998 → sphere cov=0.9975, pur=0.9998；surface_competed: sphere cov=0.8282, pur=1.0000 → sphere cov=0.9975, pur=1.0000；final: sphere cov=0.8064, pur=1.0000 → sphere cov=0.9975, pur=1.0000。
- B / v4 / 1337 / scene_000042 / GT11：新增。首次全局标签变化 `initial`；最小样本序列相同=True，accepted相同=False，selected相同=False。证据：minimal samples equal but accepted pool changed after refit/absolute fallback checks；same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present。逐阶段：initial: cylinder cov=0.8456, pur=0.9798 → cylinder cov=0.8523, pur=0.9800；pre_surface: cylinder cov=0.9297, pur=0.9827 → cylinder cov=0.9172, pur=0.9831；surface_fitted: cylinder cov=0.9297, pur=0.9827 → cylinder cov=0.9172, pur=0.9831；surface_grow_1: cylinder cov=0.9887, pur=0.9717 → cylinder cov=0.9999, pur=0.9746；surface_competed: cylinder cov=0.9414, pur=0.9830 → cylinder cov=0.9791, pur=0.9811；final: cylinder cov=0.6894, pur=0.9965 → cylinder cov=0.9791, pur=0.9811。
- B / v4 / 1337 / scene_000045 / GT41：新增。首次全局标签变化 `initial`；最小样本序列相同=True，accepted相同=False，selected相同=False。证据：minimal samples equal but accepted pool changed after refit/absolute fallback checks；same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold。逐阶段：initial: cylinder cov=0.8827, pur=1.0000 → cylinder cov=0.8827, pur=1.0000；pre_surface: cylinder cov=0.9221, pur=1.0000 → cylinder cov=0.9230, pur=1.0000；surface_fitted: plane cov=0.0244, pur=1.0000 → cylinder cov=0.9230, pur=1.0000；surface_grow_1: plane cov=0.2181, pur=0.9822 → cylinder cov=1.0000, pur=0.9973；surface_competed: plane cov=0.2181, pur=0.9822 → cylinder cov=0.9621, pur=0.9974；final: plane cov=0.2181, pur=0.9822 → cylinder cov=0.9621, pur=0.9974。
- B / lm / 2027 / scene_000014 / GT25：损失。首次全局标签变化 `initial`；最小样本序列相同=True，accepted相同=False，selected相同=False。证据：minimal samples equal but accepted pool changed after refit/absolute fallback checks；same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold。逐阶段：initial: cylinder cov=0.2650, pur=0.6770 → cylinder cov=0.2662, pur=0.6656；pre_surface: cylinder cov=0.3171, pur=0.9408 → cylinder cov=0.3004, pur=0.9465；surface_fitted: plane cov=0.3171, pur=0.9408 → cylinder cov=0.0846, pur=0.0838；surface_grow_1: plane cov=1.0000, pur=0.9900 → cylinder cov=0.0949, pur=0.0440；surface_competed: plane cov=1.0000, pur=0.9975 → cylinder cov=0.0948, pur=0.0676；final: plane cov=1.0000, pur=0.9978 → cylinder cov=0.0948, pur=0.0676。
- B / lm / 2027 / scene_000045 / GT41：损失。首次全局标签变化 `initial`；最小样本序列相同=True，accepted相同=False，selected相同=False。证据：minimal samples equal but accepted pool changed after refit/absolute fallback checks；same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold。逐阶段：initial: cylinder cov=0.8739, pur=1.0000 → cylinder cov=0.8900, pur=1.0000；pre_surface: cylinder cov=0.9449, pur=1.0000 → cylinder cov=0.9439, pur=1.0000；surface_fitted: cylinder cov=0.9449, pur=1.0000 → 无解释；surface_grow_1: cylinder cov=1.0000, pur=0.9954 → 无解释；surface_competed: cylinder cov=1.0000, pur=0.9954 → 无解释；final: cylinder cov=1.0000, pur=0.9954 → 无解释。
- B / lm / 2027 / scene_000069 / GT8：损失。首次全局标签变化 `initial`；最小样本序列相同=True，accepted相同=False，selected相同=False。证据：minimal samples equal but accepted pool changed after refit/absolute fallback checks；same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present。逐阶段：initial: cylinder cov=0.4212, pur=0.7751 → cylinder cov=0.4240, pur=0.7762；pre_surface: cylinder cov=0.3627, pur=0.7400 → cylinder cov=0.3765, pur=0.7512；surface_fitted: cylinder cov=0.3618, pur=0.9880 → cylinder cov=0.3756, pur=0.9886；surface_grow_1: cylinder cov=0.9991, pur=0.9894 → cylinder cov=0.9991, pur=0.9907；surface_competed: cylinder cov=0.9991, pur=0.9894 → cylinder cov=0.9323, pur=0.9922；final: cylinder cov=0.9991, pur=0.9894 → cylinder cov=0.9323, pur=0.9923。
- B / lm / 7331 / scene_000067 / GT1：损失。首次全局标签变化 `joint_0`；最小样本序列相同=True，accepted相同=True，selected相同=True。证据：same accepted and selected descriptors; divergence is downstream；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold；baseline support prior reads stored support counts that differ from actual exclusive labels; fixed synchronization uses current counts。逐阶段：initial: sphere cov=0.9404, pur=1.0000 → sphere cov=0.9404, pur=1.0000；pre_surface: sphere cov=0.9270, pur=1.0000 → sphere cov=0.9275, pur=1.0000；surface_fitted: sphere cov=0.9254, pur=1.0000 → sphere cov=0.9259, pur=1.0000；surface_grow_1: sphere cov=0.9974, pur=0.9998 → sphere cov=0.9974, pur=0.9998；surface_competed: sphere cov=0.9858, pur=1.0000 → sphere cov=0.8175, pur=1.0000；final: sphere cov=0.9858, pur=1.0000 → sphere cov=0.6774, pur=1.0000。
- B / lm / 7331 / scene_000069 / GT8：新增。首次全局标签变化 `initial`；最小样本序列相同=True，accepted相同=False，selected相同=False。证据：minimal samples equal but accepted pool changed after refit/absolute fallback checks；same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present。逐阶段：initial: cylinder cov=0.4625, pur=0.7808 → cylinder cov=0.4843, pur=0.7885；pre_surface: cylinder cov=0.4252, pur=0.7667 → cylinder cov=0.4394, pur=0.7730；surface_fitted: cylinder cov=0.4243, pur=0.9888 → cylinder cov=0.4385, pur=0.9898；surface_grow_1: cylinder cov=0.9991, pur=0.9898 → cylinder cov=0.9991, pur=0.9953；surface_competed: cylinder cov=0.6918, pur=0.9869 → cylinder cov=0.9991, pur=0.9953；final: cylinder cov=0.6918, pur=0.9869 → cylinder cov=0.9991, pur=0.9955。
- B / v4 / 7331 / scene_000045 / GT41：损失。首次全局标签变化 `initial`；最小样本序列相同=True，accepted相同=False，selected相同=False。证据：minimal samples equal but accepted pool changed after refit/absolute fallback checks；same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present；old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold。逐阶段：initial: plane cov=0.5138, pur=1.0000 → plane cov=0.5525, pur=1.0000；pre_surface: plane cov=0.5663, pur=1.0000 → plane cov=0.5330, pur=0.9999；surface_fitted: cylinder cov=0.5663, pur=1.0000 → cylinder cov=0.5330, pur=0.9999；surface_grow_1: cylinder cov=0.9912, pur=0.9954 → cylinder cov=0.8761, pur=0.9951；surface_competed: cylinder cov=0.9912, pur=0.9954 → cylinder cov=0.7614, pur=0.9953；final: cylinder cov=0.9912, pur=0.9954 → cylinder cov=0.5226, pur=0.9985。

上述是实际阶段证据及代码差异支持的机制归因，没有运行撤销修复或新策略组合。若首次变化涉及多个同时生效的修复，只能报告关联机制，不能伪称单项因果效应。合法回退保留旧门槛时，新阈值可能比旧代码回退后自适应门槛大或小；这不是新增的阈值策略，而是修复“不允许失败后改阈值”的结果。

## 正确性复核

| 实验 | 原版最终模型统计违例数 | 原版premerge数量不一致数 |
|---|---|---|
| A | 0 | 1097 |
| B | 0 | 826 |

修复后已完成的214组配对结果中：最终统计违例0、premerge数量不一致0、检查到的回退提交2220，其中非法或改阈值回退0。逐点索引唯一、标签范围、CSV/JSON计数/统计、PLY坐标与按标签生成的颜色均复核通过。模型points数组由修复程序写出前的精确唯一归属检查验证，stage支持二进制也独立核对实际标签。RMSE使用CSV坐标和JSON解析参数重算，数值误差容差1e-9m；CSV截断参数/坐标造成的舍入不视为几何改变。

回退验收检查当前joint阶段提交模型在原阈值上的实际全部支持，退休模型没有提交支持。完整CTest重新运行9/9通过，上一轮的非法回退和正常采样RNG反例再次通过。本轮没有为恢复分数撤销任何正确性修复。

执行期间另有离线GT缓存的并发写入冲突，三份未形成正式记录的评价使用单工作者补完；正式检测程序、输入及命令未改，最终矩阵没有遗漏或重复计入这些重试。A恢复驱动只规范化了runpy相对路径与import绝对路径的工具文件名拼写，所有哈希值与原生命令仍逐项相同。中断与恢复日志随证据归档保留。

## 参数、残差、时间与内存

参数比较对轴线用线距离与无向夹角，球心用欧氏距离，半径用绝对误差；N/A表示类型不对或没有匹配模型。单位mm/rad。下面只比较前后均完整的可靠面；全部面参数和真实支持残差保存在逐面CSV，不以此子集控制算法。

| 实验 | 配置 | 参数 | 误差改善 | 误差增大 | 最差误差增量 |
|---|---|---|---|---|---|
| A | v4 | axis_offset_mm | 5 | 6 | 0.0542049 |
| A | v4 | axis_rad | 6 | 5 | 0.00389331 |
| A | v4 | center_mm | 1 | 3 | 0.000397841 |
| A | v4 | normal_rad | 14 | 14 | 1.98436e-07 |
| A | v4 | offset_mm | 12 | 18 | 2.67715e-06 |
| A | v4 | radius_mm | 4 | 11 | 0.00395589 |
| A | lm | axis_offset_mm | 6 | 4 | 0.00993829 |
| A | lm | axis_rad | 7 | 3 | 0.000682989 |
| A | lm | center_mm | 1 | 5 | 0.000699593 |
| A | lm | normal_rad | 11 | 20 | 6.28891e-07 |
| A | lm | offset_mm | 20 | 18 | 0.000110914 |
| A | lm | radius_mm | 6 | 10 | 0.00370073 |
| B | v4 | axis_offset_mm | 2 | 1 | 0.0577119 |
| B | v4 | axis_rad | 2 | 1 | 0.00151532 |
| B | v4 | center_mm | 0 | 3 | 0.000133499 |
| B | v4 | normal_rad | 6 | 15 | 0.000479883 |
| B | v4 | offset_mm | 9 | 12 | 0.0076409 |
| B | v4 | radius_mm | 3 | 3 | 0.00193597 |
| B | lm | axis_offset_mm | 3 | 4 | 0.00955132 |
| B | lm | axis_rad | 3 | 4 | 0.00070742 |
| B | lm | center_mm | 2 | 3 | 0.000699593 |
| B | lm | normal_rad | 4 | 13 | 0.00139191 |
| B | lm | offset_mm | 10 | 8 | 0.0213681 |
| B | lm | radius_mm | 5 | 7 | 0.000476697 |

| 实验 | 配置 | 种子中位原生计算秒的均值：前→后 | 进程峰值MB：前→后 | 种子未分配比例均值：前→后 |
|---|---|---|---|---|
| A | v4 | 3.398 → 3.484 | 297.3 → 297.3 | 13.3902% → 13.6752% |
| A | lm | 3.649 → 3.546 | 297.4 → 297.4 | 12.4595% → 13.4507% |
| B | v4 | 16.010 → 16.429 | 291.2 → 291.2 | 23.8545% → 24.1266% |
| B | lm | 16.973 → 15.459 | 291.2 → 291.3 | 21.0736% → 23.1259% |

并发运行的时间受机器负载影响，不作严格速度优劣结论。每次同时保存原生计时、进程墙钟和Windows进程峰值工作集（运行期峰值计数及退出句柄查询），离线GT评价时间不计入原生墙钟。新增trace/audit的内存与IO在两个提交中一致启用；本表不是无诊断开销的生产性能测量。

## 验收结论

1. 修复改变了检测结果。已完成配对中145/214组最终标签不同，不能再声称与旧版本逐字节相同。
2. 完整面变化全部列在上表及gains/losses清单；当前可评价范围共新增4次、损失12次（A/B可能覆盖同一面，禁止合并为净独立收益）。
3. 已定位变化涉及支持先验同步、失败回退的绝对合法性及原阈值保持、候选refit/accepted筛选后差异。逐面证据明确区分最小采样变化和后续淘汰，未用“粗筛失败”冒充“从未生成”。
4. 存在新的完整面损失，因此不能以总数或修复正确性掩盖检测退化。
5. 实际生成序列检查和缺法向探针共同评价候选逻辑；本报告不把合法支持筛除造成的召回变化自动认定为新采样bug，也不否定其工程退化。
6. **不能通过本轮完整100场景验收。** 236个A场景/种子组合缺原accepted文件；即使B全部完成，也不能代替A。可进入针对已定位退化的下一轮全流程失败归因，但不得直接开始算法优化或宣称已无回归。完整冻结候选验收需要恢复原accepted文件；没有原文件时必须另立新协议，不能在本轮悄悄替换。

证据索引：[归档](artifacts/correctness_regression/README.md)。原始运行输出在 `results/correctness_regression`，大CSV/PLY和stage原始二进制在完成校验并保存SHA256、标签压缩及派生阶段证据后清理，避免无条件保留重复全云。源码和二进制均有独立冻结哈希，本轮生产代码未改动。
