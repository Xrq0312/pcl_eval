# 第02/03轮集成与正式归因证据

第02轮 `a34f06a` 与第03轮 `56fafb1` 的共同生产基线是 `0f64efe`。本目录为正式集成产物，历史149条归因和第02轮原归档不覆盖。见[集成审核](../../ROUND02_ROUND03_INTEGRATION.md)、[正式归因](../../ROUND03_FORMAL_FAILURE_ATTRIBUTION.md)和[A～I矩阵](../../ROUND03_STRATEGY_MATRIX.md)。

- `inventory_before.json`：初始分支、远程、工作树、提交图及共同基线。
- `formal_input_seal.json.gz`：正式第02轮归档哈希，绑定完成状态；输入不是运行中的实验。
- `normalized_attribution.json.gz`：2040条正式面记录及全阶段派生证据；参数误差保留mm/rad。
- `summary.json`、`failure_observations.json`：正式统计和107次当前不完整主大面的观察分类，非唯一因果。
- `paired_faces.csv.gz`、`stage_metrics.csv.gz`、`failure_attribution.csv.gz`：1020对及全部逐阶段/逐面结果。
- `current_primary_failures.csv.gz`：107条当前主大面不完整、终末观察区间及证据缺口。
- `corrected_round02_attribution.json/csv.gz`：16条完整面交换归因的校正副本；正式先验权重0，不能用旧数量滞后直接推断先验抢占。第02轮指标及原始归档哈希未变。
- `producer_consistency.json.gz`：428次已封存运行的生产状态检查。
- `native_compatibility.json`、`compatibility_manifest.zip`：24份实际原生NPZ输出、176面指标一致，premerge保留，无重算法向。
- `*tests.log`、`ctest.log`：诊断28项、集成8项及生产CTest9项的实际结果。
- `history_recheck.log`：历史149条证据重新读取；当前正式分母与其分开。
- `verification.json`、`sha256.json`：测试、矩阵、源码边界与归档字节核验。

第02轮A只覆盖64/300场景/种子组合，缺236组合。证据集成审核通过不等于完整100场景/167面质量验收通过。允许继续明确退化的失败归因，本目录不授权第04轮算法修改。

复核命令（本机科学Python需既有DLL包装，所有新输出写独立目录）：

```powershell
python tools/python_v7.py tools/test_round03_diagnostics.py
python tools/python_v7.py tools/test_round03_integration.py
python tools/python_v7.py tools/round03_round02_archive.py --output results/integration_round02_round03/formal
python tools/python_v7.py tools/check_round03_round02_compatibility.py
python tools/python_v7.py tools/attribute_correctness_regression.py --output results/integration_round02_round03/corrected_round02
python tools/python_v7.py tools/summarize_round03_formal.py
python tools/python_v7.py tools/write_round03_integration.py
```

归档适配器只读取已提交的第02轮证据。原生兼容检查另需仍保留的第02轮closed outputs和GT文件，并先核对其生产哈希；缺失时不能伪造。A-I原始历史JSON从56fafb1的Git对象读取，更新后生成JSON作为唯一编辑源同步Markdown/CSV。
