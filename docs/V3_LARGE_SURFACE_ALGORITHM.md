# v3 大面完整检出与 CGAL 对比

本轮关注单帧可见 CAD 面的完整分割。主要指标为 >=50,000 点的目标面，
另列 >=100,000 点结果；所有数值对应 1024×1024 输入。
完整检出要求类型正确、GT 覆盖率 >=95%、预测纯度 >=95%，三项同时满足。
先对全部 GT / 预测做一次 Hungarian 匹配，再筛选大面，避免忽略小面造成虚高。
这不评价遮挡后的完整 CAD 表面恢复。

## 实现

新增可选阶段 `surface_refine`，保留旧阶段及默认行为。它复用 `joint_opt`
的候选与初始竞争，在最终输出前修复大面的实例支持：

1. 根据像素邻接与三维点间距建立物理连通图，先把同一预测跨空隙连接的部分拆开。
   非组织点云使用近邻图。图不读取物体 ID、CAD 参数或 GT 标签。
2. 对每个足够大的支持片分别尝试平面、球、圆柱，采用确定性抽样与三轮截尾重拟合，
   以残差和自由度选择类型，允许纠正初始错误分类。
3. 用支持片自身的稳健残差确定更紧的几何阈值，在对应连通分量内生长。
   边界生长不强制法向一致，避免积分图法向缺失留下边沿孔洞。
4. 仅当同类型支持片生长后有空间重叠、参数兼容，且联合重拟合同时解释两片时合并。
   最终以归一化几何残差和弱法向代价竞争点，重新同步标签、支持点数与 RMSE。

内部生长阈值在原检测阈值的 2.5%–20% 内，取 8 倍中位残差后截断。
三轮拟合保留残差最低的 80%；用抽样残差 80% 分位检查模型。
两片合并还要求各自的 95% 分位残差通过联合模型阈值。
大云中不从少于 1,000 点的最终竞争碎片外推模型，小云中的种子门槛按点数缩放。
这会主动放弃一部分小基元。

`surface_split` 只执行物理连通分离，用于消融；`surface_regions` 额外引入区域候选，
开发子集效果较差，未选为本轮推荐阶段。

新增 `--repair-invalid-normals`：保留原有有效法向，只对缺失项用 KNN 估计补齐。
原始模式仍可复现。CGAL 与 native 共同调用相同前端、读写相同点序。

## 冻结协议与开发集消融

协议在 `configs/v3_surface_benchmark.json`。开发使用六个 train 场景：
000004、000011、000031、000039、000063、000091。
`train` 是数据分组名称，这里只做方案比较和参数选择，没有训练模型或学习权重。
固定 seed=1337、threads=4，检测类型限平面、球、圆柱。
统一比较使用 min_points=1000、法向缺失修补。
native 检测距离为包围盒对角线 D 的 0.005 倍。

| 开发子集方法 | >=50k 完整检出 | 存在明显碎片的大面 | >=100k 完整检出 |
|---|---:|---:|---:|
| joint_opt | 4/14 | 4 | 3/4 |
| surface_split | 4/14 | 4 | 3/4 |
| surface_refine | 11/14 | 0 | 4/4 |
| surface_regions | 10/14 | 1 | 4/4 |

CGAL 使用本机 CGAL 5.6.1 的 Efficient RANSAC，无额外分离、补全或合并后处理。
仅向其注册 Plane、Sphere、Cylinder。CGAL 会重排输入；包装器随点携带原始索引，
输出时还原，另有交错双平面集成测试检查索引与几何参数。
`epsilon` 是几何距离阈值、`cluster_epsilon` 控制支持的连通聚类，
`normal_threshold` 取与 native 一致的法向角余弦，`probability=0.01`。
参数含义参考 [CGAL Efficient RANSAC 官方文档](https://doc.cgal.org/5.6/Shape_detection/classCGAL_1_1Shape__detection_1_1Efficient__RANSAC.html)。

CGAL 四组全局配置都在相同六个 train 场景运行：

| epsilon / D | cluster_epsilon / D | >=50k 完整检出 | 碎片面 | >=100k 完整检出 |
|---:|---:|---:|---:|---:|
| 0.005 | 0.01 | 8/14 | 0 | 3/4 |
| 0.001 | 0.01 | 9/14 | 0 | 3/4 |
| 0.001 | 0.003 | 9/14 | 1 | 3/4 |
| 0.0002 | 0.01 | 11/14 | 3 | 3/4 |

验证阶段同时报告 CGAL 同距离阈值配置与开发集所选的 0.0002D 配置。
不对不同方法强制使用效果不佳的相同 epsilon，也不逐场景调参。
开发实验曾并行运行，仅用作精度选择。方案选择以效果为准，耗时只作为记录。

## 验证集实验

validation15 是前期已观察过的固定回归集，不称作未见过的盲测集。
本轮 test15 保持未消费。参数先在开发子集选定，再冻结并运行验证集。
旧基线为 `joint_opt / min_points=80 / 原法向`；另外运行新阶段配旧前端，
以及 `joint_opt / surface_refine / CGAL` 共享前端的比较，用以区分算法与预处理影响。

结果由 `tools/summarize_surface_comparison.py` 从逐面标签指标汇总。
“碎片面”定义为至少两个预测各覆盖该 GT 面 >=5%；
“低纯度匹配”只表示预测污染，不能单凭这一数值断言拓扑误合并。
完整结果、图及逐面得失写入 `results/v3_surface_lab/comparison/`。
可直接在 GitHub 查看已归档的 [精简证据](artifacts/v3_surface/README.md)，
项目流程与问题总览见 [项目总结](PROJECT_ALGORITHM_SUMMARY.md)。

统一前端下，`joint_opt` 的 >=50k 完整检出为 14/26，
`surface_refine` 为 22/26；明显碎片面从 7 个降到 0 个。
其中 >=100k 面从 8/9 提升为 9/9；50k–100k 面从 6/17 提升为 13/17。
10k–50k 作为参考从 3/47 提升为 21/47，但不作为参数选择目标。

新阶段仍未完整检出的四个大面：

| 场景 / GT | 类型 | 点数 | 覆盖率 | 纯度 | 主要表现 |
|---|---|---:|---:|---:|---|
| 000065 / 46 | cylinder | 75,990 | 0% | 0% | 无有效一对一匹配 |
| 000065 / 48 | cylinder | 66,538 | 100% | 71.43% | 预测污染 |
| 000071 / 54 | plane | 57,432 | 99.91% | 92.94% | 预测污染 |
| 000090 / 19 | cylinder | 68,652 | 99.92% | 85.14% | 预测污染 |

以上是固定设置后的失败分析，没有据此再调验证集参数。

沿用原有法向、min_points=80 的新阶段得到 21/26，
旧阶段同配置为 15/26。这一消融支持改进主要来自新阶段；
统一前端进一步达到 22/26。两组预处理配置同时改变法向修补与支持门槛，
不能把两者之间的一面差异单独归因于其中某一个参数。

| 方法 / 配置 | >=50k 完整检出 | >=100k 完整检出 | >=50k 碎片面 | 算法耗时中位数 |
|---|---:|---:|---:|---:|
| 旧 joint_opt / 原法向、80 点门槛（历史） | 15/26（57.69%） | 8/9 | 4 | 未作同轮计时 |
| surface_refine / 原法向、80 点门槛 | 21/26（80.77%） | 9/9 | 0 | 6.37 s |
| joint_opt / 统一前端 | 14/26（53.85%） | 8/9 | 7 | 6.56 s |
| surface_refine / 统一前端 | **22/26（84.62%）** | **9/9** | **0** | 6.57 s |
| CGAL / 统一前端、epsilon=0.005D | 14/26（53.85%） | 7/9 | 0 | 1.39 s |
| CGAL / 统一前端、开发集所选 epsilon=0.0002D | 14/26（53.85%） | 7/9 | 1 | 0.90 s |

本轮所测配置中，native 新阶段的大面完整性更好；CGAL 明显更快。
CGAL 较紧阈值将 >=50k typed 检出从 18/26 提高到 22/26，
但严格完整检出仍为 14/26，说明 typed 检出和点覆盖不能替代完整性。
native 新阶段 typed 检出为 25/26，完整检出 22/26。
CGAL 参数只在四组开发配置中选择，不代表穷尽其最优性能；这些是固定 seed 的单次回归结果。

逐面配对显示：新阶段相对统一基线新增完整检出 8 面、丢失 0 面；
相对历史旧配置新增 7 面、丢失 0 面。>=50k 低纯度匹配面从统一基线的 11 个
降至 3 个，CGAL 同阈值与开发集所选配置分别为 10 个、8 个。
输入一致性复核覆盖 15/15 场景、5,283,007 点，四种统一前端输出的
`point_index,x,y,z,normal_x,normal_y,normal_z` 列 SHA-256 完全一致。
CGAL 有效法向点数等于每份输入总点数，本轮没有因法向缺失排除输入点。

Release 构建成功，4 项 CTest、18 项 Python unittest 与评价器独立自测通过。
另外在 000006、000040 两个场景重跑旧配置，标签和模型 CSV 与旧产物逐字节相同。
本轮未更改 v3 manifest；冻结 SHA-256 为
`0c91afa0125142f28dd679d0b43164796b8fcadfa2c7aeb854606bf7edc8cb29`。

`scene_000040 / GT 27` 是旧版的大面误合并案例：331,488 点平面
对应 372,622 点预测，纯度 88.96%。新阶段对应 339,578 点预测，
覆盖率 99.9988%、纯度 97.6165%，通过严格完整性门槛。
仍有少量预测污染，不能解释为精确恢复了所有 CAD 面边界。
图例另外展示 `scene_000033`，其三个 >=50k 面从旧算法共享前端的 1/3
提升为 3/3。案例用于说明修复行为，整体结论以全部 15 场景汇总为准。

逐点归属审计 `failure_attribution.json` 确认：000065 / GT 46 的 75,990 点
全部为未分配，属于明确漏检。000090 / GT 19 的主要污染则来自 GT 20–25，
这些 CAD 面与目标圆柱的轴线、半径相同；单凭解析曲面参数不能区分其面编号。
000065 / GT 48 还混入同一解析圆柱上的 GT 44，以及其他曲面点。
这些情况继续按严格 CAD 面指标记为失败，未通过合并 GT 或放宽纯度提高分数。
后续优先补强缺失圆柱候选与邻面边界约束，并区分可观测几何边界和 CAD 内部分面。

## 复现

```powershell
cmake --preset windows-vcpkg -DPCL_EVAL_WITH_CGAL=ON
cmake --build --preset release
ctest --preset release --output-on-failure
./tools/run_python.ps1 -PythonArgs @('-m','unittest','discover','-s','tests','-p','test_*.py')
# 先按数据说明准备源 CAD，再按仓库中冻结的 manifest 生成 v3。
./tools/run_python.ps1 -PythonArgs @('-m','abc_dataset_builder',
  '--config','configs/abc_dataset_v3.yaml','generate',
  '--manifest','datasets/abc_geometry_v3_manifest.json')
# 将 validation15 转为检测器的统一输入格式。
./tools/run_python.ps1 tools/adapt_abc_geometry.py `
  --dataset-root data/abc_geometry_v3/scenes `
  --out-root results/abc_geometry_v3_algorithm/validation_samples `
  --manifest datasets/abc_geometry_v3_manifest.json --split validation --resolution 1024x1024
./tools/run_python.ps1 tools/run_v3_surface_comparison.py
./tools/run_python.ps1 tools/summarize_surface_comparison.py --verify-frontend
./tools/run_python.ps1 tools/plot_surface_cases.py
./tools/run_python.ps1 tools/audit_surface_failures.py
```

`run_surface_benchmark.py` 按方法与场景串行执行，记录算法时间和进程时间。
算法时间包含法向估计、检测与该方法后处理，不包含文件读写；单次计时不代表稳定速度结论。
运行缓存校验命令、二进制、输入、评价代码的 SHA-256，只在全部产物成功后发布指纹。
总协议另记录数据 manifest、源码、二进制与场景列表。

CGAL 为可选构建依赖，不进入 native 检测器的逻辑。
本机 MSVC 对 CGAL 5.6.1 的两个模板偏特化名称解析失败，
`third_party/cgal_compat/` 保留原许可证，仅修正两处命名空间限定，不修改检测或聚类算法。

## 范围

本轮主要验证理想仿真点云的基础分辨率，尚未验证传感器噪声、缺测、
高分辨率资源开销和多个随机种子的稳定性。
接触物体、同一连通物体上的相邻共面 CAD 面没有足够的纯几何分界证据时仍可能合并。
当前生长也依赖初始候选存在足够可靠的支持片；整面漏候选不会凭空补回。
小基元不作为优化目标，不能把本轮大面结果解释为全尺度性能提升。
