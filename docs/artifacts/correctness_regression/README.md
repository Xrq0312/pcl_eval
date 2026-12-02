# 正确性修复配对回归证据

比较 `34c22ba` 与 `0f64efe`。本轮没有修改生产算法，见[最终报告](../../CORRECTNESS_PAIRED_REGRESSION.md)。

实验 A 因原 accepted 文件被清理而不完整；用户明确要求无备份时保留缺失说明，没有使用重新生成文件冒充原 SHA256。缺失情况必须与所有分数一起阅读。

- `overall.csv.gz`、`by_type.csv.gz`：总体、分类型及三种子汇总，含实际分母。
- `face_changes.csv.gz`：逐面coverage、purity、类型、碎片、污染、参数误差、真实RMSE。
- `gains.csv.gz`、`losses.csv.gz`、`coverage_purity_changes.csv.gz`：完整面新增/损失及支持质量变化。
- `candidate_lifecycle.csv.gz`、`generation_checks.csv.gz`：完整生成的生命周期与最小样本/参数顺序核对。
- `failure_attribution.json.gz`、`stage_changes.json.gz`：实际阶段证据，不混淆潜在支持与排他标签。
- `fingerprints.json.gz`、`programs.json.gz`、`runtime.json.gz`：每次命令、输入、Pixel Map、accepted、程序、源码及动态库哈希。
- `input_recovery.json.gz`、`available_A.json.gz`、`missing_A.json.gz`：输入恢复与不可恢复的候选文件范围。
- `sample_and_ownership_evidence.zip`：压缩标签、最小样本、逐阶段模型/覆盖和正确性检查。
- `generation_metadata_before/after.zip`：按提交分别归档完整生成的原始diagnostics，包含候选采样及重拟合事件，避免把文件压缩后的生命周期统计当成全部证据。
- `source_snapshots.zip`：精确两个提交的源码、独立生成器探针及本轮验证工具，不包含可执行文件或第三方论文。
- `ctest.log`、`checks.json`、`sha256.json`：测试、范围和跨平台归档字节校验。

CSV采用UTF-8 BOM；归档中JSON/日志文本固定LF。大型原始CSV/PLY和trace支持二进制经核对、哈希、派生阶段证据和标签压缩后删除，避免保留重复全云；原始程序和其余输出仍在本地 `results/correctness_regression`。
