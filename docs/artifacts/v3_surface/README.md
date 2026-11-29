# v3 大面实验精简归档

本目录保存 2026-11-29 已完成实验的结果快照，便于直接在 GitHub 审阅。
来源为本地 `results/v3_surface_lab/comparison/`，实验运行于
`results/v3_surface_lab/validation/`；本目录不替代完整逐点预测。

| 文件 | 内容 |
|---|---|
| [summary.csv](summary.csv) | 六组配置的大面完整性、碎片、污染统计 |
| [comparison.json](comparison.json) | 分尺寸/类型汇总、逐面得失、输入一致性 SHA-256 |
| [primary_face_changes.csv](primary_face_changes.csv) | 26 个大面的旧版、新版与 CGAL 逐面配对 |
| [failure_attribution.json](failure_attribution.json) | 新版与 CGAL 未完整检出面、点归属和污染来源 |
| [experiment_fingerprint.json](experiment_fingerprint.json) | 协议、场景列表、命令、manifest/源码/二进制指纹 |
| [complete_recovery.png](complete_recovery.png) | 分尺寸完整检出图 |
| [cases.png](cases.png)、[cases.json](cases.json) | 两个展示案例的标签对照与覆盖/纯度 |
| [checks](checks/) | 已完成的测试日志及旧配置逐字节回归结果 |

图和原始快照中 `train selected` / `train tuned` 指数据集 `train` 分组上的开发集选参，
没有神经网络训练或跨样本权重学习。字段保留原实验名称以便追溯。
历史耗时字段保留为记录，不作为当前算法选择目标。

原生新阶段与 CGAL 的统一前端输入在 15/15 场景中点序、XYZ、法向输出列一致。
严格完整检出要求类型正确、覆盖率和纯度均 >=95%。本轮没有运行 test15 检测。
归档指纹中的绝对路径是原实验机器路径，复现时应使用当前 checkout 的对应相对路径。

实验结论见 [项目流程与问题总结](../../PROJECT_ALGORITHM_SUMMARY.md) 和
[算法与消融报告](../../V3_LARGE_SURFACE_ALGORITHM.md)。
