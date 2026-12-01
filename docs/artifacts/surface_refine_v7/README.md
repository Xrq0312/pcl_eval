# v7 可复核证据

本轮基于 aaa4ce4；未晋级新组合，默认开关保持关闭。完整结论见 [实验报告](../../SURFACE_REFINE_V7_EXPERIMENTS.md)。

- `paired_summary_r1.json.gz` 保留第一轮负结果；`paired_summary_r2.json.gz` 保留第二轮逐面配对、交换损失、最差覆盖/纯度变化。分母不可跨版本或数据集混用。
- `report_r2_faces.json.gz` 为主回归逐面数据；`former_holdout_summary.json.gz` 的14来源是开发回归；`independent_summary.json` 和 `independent_faces.json.gz` 才是冻结后的6来源验证。
- `boundary_attribution.json.gz` 区分版本转移、同真实面转移、真正丢失及污染清除，含误删点局部特征；`equivalence_attribution.json.gz` 和 `transaction_attribution.json.gz` 保留关系/拒绝证据。
- `synthetic_segments.json.gz` 保存324次合成分割的原始预测、模型和离线真值；`synthetic_candidate_sha256.json` 是27组冻结候选指纹；`observability.json.gz` 保存18条独立短弧拟合记录。
- `*_uncertainty.json.gz` 为预测支持上的条件参数置信度。弱方向为无界而非伪逆的零方差；空间块仅近似相关长度，不能解释为严格覆盖率保证。
- `run_fingerprints.json.gz`、`checks.json`、`ctest_final.log`、`source_snapshots.zip` 和 `sha256.json` 提供命令、源码/程序/输入/accepted哈希及复核结果。源码包保留r1/r2科学代码和最终工具/测试，不重新分发第三方参考实现。历史可执行文件仍位于本地results各轮source_snapshot.zip。
- `final_freeze.json` 在独立分数打开前冻结方案；`independent_manifest.json.gz`、`independent_generation.json` 和 `independent_replay_checks.json` 记录排除规则、生成质量和v4逐字节回放。
- C5只缓存原始GT读取器的不可变结果，未改变评价公式。`c5_runtime_driver.json`、旧缓存驱动和worker变更记录补充运行时来源；并行案例数变化不改变每个检测进程的四线程参数。

原始模型、阶段支持、标签与完整程序快照在 results/surface_refine_v7。运行和重建入口见 [算法文档](../../SURFACE_REFINE_V7_ALGORITHM.md)。千万节点内存测试只测图与事务临时数组，不能声称是千万点端到端检测内存。
