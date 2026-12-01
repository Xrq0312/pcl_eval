# v8 可复核证据

基于 `b443a69`。正式接口是固定最终支持的可选几何测量，v4 recommended默认和B2-LM分割不变；零核心票修复不依赖实验开关。结论见[实验报告](../../SURFACE_REFINE_V8_EXPERIMENTS.md)。

- `checks.json`列出完整回归与部分消融的实际范围。完整矩阵包括B2-LM、原最终LM、位置轴搜索、测量方案各300次；负结果停止扩展的记录在运行驱动归档中，不能把其分数与全100场景总数混比。
- `*_summary.json`与`*_paired_faces.json.gz`保留完整面新增/损失、覆盖、纯度、真实参数误差及几何RMSE；完整面子集只是离线精度报告，不是检测接受条件。
- `fit_accuracy.json.gz`、`fits_final.json.gz`、`fit_inputs.json.gz`和`nist_reference_pairs.zip`保留414个基础测试输入与结果。NIST目标类型90组，自测不等于认证；其余为三个固定种子的合成扰动与坐标变换。
- `diagnosis_attribution.json.gz`对应41次B2-LM失败的三种支持拟合。`candidate_attribution.json.gz`是归档候选生命周期复核，粗筛后的负例不证明候选生成绝对缺失。`stage_attribution.json.gz`区分潜在重叠支持与真实排他标签。
- `measurement_consistency.json.gz`核对300次测量的标签CSV字节一致、类型/支持不变和完整支持几何RMSE不增加。
- `*_input_confidence.json.gz`来自全部输出模型的输入几何和预测标签，不读取GT或faces文件；弱方向对应无界区间，协方差仅是条件线性化近似，不能当作严格计量认证。
- `independent_manifest.json.gz`、`independent_generation.json.gz`和`independent_final_freeze.json.gz`记录新6来源的排除规则、生成质量和冻结决定。`final_replay_checks.json.gz`及`final_parameter_replay.json.gz`证明清理前后54次冻结协议的CSV和高精度JSON参数一致。
- `memory.json.gz`包含千万点真实分配、空间代表点提取、拟合、全支持流式验证的时间与峰值。范围不含KD树、法向和候选生成，不能宣称是端到端千万点检测开销。
- `source_snapshots.zip`保存各轮精确科学源码和最终工具/实验室测试；`evaluation_drivers.zip`记录缓存、CSV读取加速及停止决策。冻结可执行文件仍位于本地`results/surface_refine_v8/*/source_snapshot.zip`，不将已退役试验开关重新放回正式入口。
- `fitter_run_fingerprint.json.gz`、各报告的运行指纹、`reference_sources.json`、`ctest_final.log`和`sha256.json`提供来源与校验。论文及第三方实现未移植进算法，归档不重新分发论文全文。

完整原始输出位于`results/surface_refine_v8`。正式重建与测量使用方法见[算法流程](../../SURFACE_REFINE_V8_ALGORITHM.md)，失败机制见[逐阶段归因](../../SURFACE_REFINE_V8_FAILURE_ATTRIBUTION.md)。
