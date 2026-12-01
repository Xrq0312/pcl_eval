# v7 实验算法与复核入口

基线提交 `aaa4ce4`。v4 `recommended` 保持稳定参照，v5 `recommended + b2_lm` 为实验主线。所有新增机制默认关闭。没有增加 RANSAC 次数、真实数据候选池容量、全局竞争矩阵或完整状态扫描路径。

## 流程

1. 从原始点云建立相同法向和图，复用每个输入/种子的冻结 accepted 集合。
2. 沿用原选择、B2-LM 参数拟合、曲面片拟合与生长。
3. `d3_types` 在 `fit_surface_patch()` 中仅在合法平面候选存在时要求曲面具有可观测曲率；C2 中仅对原平面向曲面的版本升级执行验证。已有曲面不能因缺少升级证据而被直接删除。
4. `d2_exclusive` / `d2_joint` 在生长与重拟合后、最终竞争前构建成对关系。检验双方有限观测域预测、法向、合法覆盖与联合支持连通性；分别比较原参数互斥与联合重拟合。每个模型只参与一对关系，避免链式合并。未知父编号 `-1` 不代表同一来源，使用已保留的审计身份区别来源。
5. C5 与五个独立 D1 开关建立圆柱稀疏周期参数网格。只在有边界歧义的单元施加证据成本；内部保护和可靠性为独立消融。被排除点仍参与已生长的其他合法支持竞争，没有新增候选。
6. `d4_transfers` / `d4_overlap` 分别用实际前后归属转移、转移加合法竞争邻域定义事务依赖，保留原全邻接对照。模型参数、标签和支持整体提交，保留现有能量、核心与连通性检验。零核心票不得建立默认接收关系。
7. D5 目前为独立合成求解器实验，通过 `surface_v6_tests --v7-observability` 比较普通 LM 与可观测子空间更新。未将这一负结果接入推荐检测策略。

数学假设、阈值含义与许可见[参考文档](SURFACE_REFINE_V7_REFERENCES.md)。实验结果和晋级状态见[实验报告](SURFACE_REFINE_V7_EXPERIMENTS.md)。

## 运行

Windows Python 运行时使用当前安装的 DLL 路径，不修改系统环境：

```powershell
cmake --build build-native --config Release --target native_surface_refine_v7_r2 surface_v6_tests -j 2
ctest --test-dir build-native -C Release --output-on-failure
& C:/Users/13437/anaconda3/python.exe tools/python_v7.py tools/run_surface_v7_r2.py --variants d3_types,d3_c2 --workers 6 --output results/surface_refine_v7/new_regression
& build-native/Release/surface_v6_tests.exe --v7-stress results/surface_refine_v7/synthetic_segments.json
& build-native/Release/surface_v6_tests.exe --v7-observability results/surface_refine_v7/observability.json
```

各轮输出目录必须独立。`frozen_sources.json`、`source_snapshot.zip`、各案例 `run.json` 记录源文件、程序、输入、像素映射、accepted 文件哈希与完整命令；源版本改变时不能复用旧目录。r1 用于保留错误机制和负结果，r2 为第二轮修正；二者不能混算为同一版本。

`tools/report_surface_v7.py` 复用既有逐面定义，记录完整面交换损失、最差覆盖/纯度变化和类型/碎片/污染/参数误差。`tools/attribute_surface_v7.py` 区分从某参数版本移出、同 GT 面内转移、真正丢失到 outlier/其他面，以及清除污染，避免把参数版本转移都误称为误删。GT 仅用于离线标注这些结果。

`tools/uncertainty_surface_v7.py` 从预测支持有界抽样构建物理参数 Hessian，报告空间块校正后的可观测协方差、秩、弱方向、半径标准差和可见域 RMSE；这些置信度依赖当前支持和噪声模型，不是全局参数正确性的证明。GT 不参与协方差构造。

## 数据边界与内存

旧 100 场景与先前已评价的 14 个 CAD 来源均为开发回归。新来源只按冻结的源 ID、STEP 哈希与几何指纹排除规则选择；新的 6 个来源不与这两组重叠。独立评价前必须保存最终方案与源哈希，不根据独立分数再调参数。

没有 N×M 竞争表；D2 仅分配 O(N) 标记和当前成对支持，D1 用稀疏单元与最多 4096 个空间代表点，不复制 Observations。千万节点内存测试约 963 MB 峰值，范围仅为图、标签/支持/事务临时数组及紧凑快照，排除点坐标、法向、KD 树、候选生成与完整流水线。不能把该数值当作千万点端到端内存保证。
