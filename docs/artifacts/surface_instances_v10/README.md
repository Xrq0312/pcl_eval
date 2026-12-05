# v10 验证证据

验收结论见 [结果报告](../../SURFACE_INSTANCES_V10_RESULTS.md)，实现与使用方法见 [设计说明](../../SURFACE_INSTANCES_V10.md)。这些文件保存实验结果，不会修改默认算法。

正式证据使用构建前后输入哈希一致、且程序哈希匹配的最终构建：

- `default_verified`：scene 14，三个种子、两条主线，关闭 v10 的默认行为一致性检查。
- `stages_verified`：scene 14、种子 7331、两条主线，依次独立运行实例、区域竞争、局部状态三层。只用于局部分层诊断。
- `focus_final_r7`：固定 12 场景、三个种子、两条主线的完整候选生成，启用 `v10_all`。属于重点筛查，不是完整 100 场景晋级矩阵。

`inventory.json` 给出计划数、完成数和 `build_source_verified`。`gate_r2/r3/r4` 是早期探索记录；其构建输入未受构建前后不变校验保护，不能当作最终版本消融或验收证据。`verification_sources.zip` 只对应最终构建及最终分析工具，早期探索源码只以各自的 `source_snapshot.zip` 为准。

每个正式 cohort 的 `sources.json` 绑定程序、全部编译输入和运行时 DLL 的哈希；`source_snapshot.zip` 是实验冻结的生产源码与驱动。`verification_sources.zip/json` 补充测试及构建、报告、打包工具。`sha256.json` 覆盖本目录交付文件。

仓库的 `.gitattributes` 禁止对本证据目录做换行转换，使 GitHub 中保存的文件字节与校验清单一致。

`runs.json` 保留逐运行指纹、输入哈希、计数、资源峰值及输出哈希；`paired_faces_all.json.gz` 包含所有可见目标面的前后配对记录，`face_changes.csv` 记录全部得失、覆盖率、纯度、类型和碎片数。旧 `paired_faces.json.gz` 保留原基线报告范围，其 1 万点下限不能用于小面结论。全部可见面的基线由保存的标签重新计算，并检查原范围内记录未发生变化。`evaluation_inputs.json` 记录该重算使用的 GT 文件哈希；GT 只由离线评价读取。

`lifecycle_final.json` 审核候选终态及合并接收实例，不读取 GT。`promotion_bound.json` 是未观测面全部成功时的严格上界；`not_yet_decided` 不能解释为完整矩阵通过或失败。

`parameter_confidence.json.gz` 保存固定支持上的条件参数诊断及原文件哈希；它不包含分割不确定性，也不作为竞争代价或曲面接受依据。

`checks.json`、`ctest.log`、`default_invariance.json` 是最终构建的检查记录。百万点探针覆盖图、支持域、区域与调度，不包含 PCL 索引、候选生成或完整检测器峰值内存。实测运行时间受并发任务影响，不作为公平性能比较。

完整标签和无损压缩的原生输出位于工作区 `results/surface_instances_v10/<cohort>/`；交付包保留其哈希和紧凑诊断。可运行下列命令验证证据并重新打包：

```powershell
./tools/run_python.ps1 tools/python_v7.py tools/package_surface_instances_v10.py `
  --runs results/surface_instances_v10/gate_r2 `
  --runs results/surface_instances_v10/gate_r3 `
  --runs results/surface_instances_v10/gate_r4 `
  --runs results/surface_instances_v10/default_verified `
  --runs results/surface_instances_v10/stages_verified `
  --runs results/surface_instances_v10/focus_final_r7
```
