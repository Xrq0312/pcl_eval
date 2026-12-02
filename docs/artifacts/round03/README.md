# 第03轮离线诊断产物与接入命令

本目录的历史归因产物保留 `56fafb1` 前置研究范围；`strategy_evidence.json`及其CSV/Markdown已补入第02轮正式证据。当前修复版正式归因现见[独立正式归档](../round03_integration/README.md)，不覆盖本目录历史149条记录。
不读取运行中的实验，不调用检测器、前端、编译器或历史驱动，不写旧results/cache。

## 文件和口径

| 文件 | 内容 |
|---|---|
| `failure_attribution.csv` | 149条归一化逐面记录，按cohort区分41条三支持诊断与108条focus面运行；不是149次独立失败 |
| `stage_metrics.csv` | 阶段最佳同类型模型；潜在/排他覆盖分列；纯度、IoU、碎片/下界、可用RMSE/参数误差 |
| `normalized_attribution.json.gz` | 完整嵌套记录，含原始候选粗筛范围、三支持离线拟合、所有阶段解释、恢复/再失效和缺失字段 |
| `attribution_report.md` | 由同一离线数据生成的可读报告；正式接入命令也会生成对应当前输出报告 |
| `summary.json` | 41次/17个面、54次/108条面记录、非互斥原因与事件统计，当前版本待定 |
| `historical_inventory.json` | 已提交v4–v8证据文件哈希、ZIP成员/CRC、可用旧哈希比较；v7脚本CRLF差异另标LF一致 |
| `strategy_evidence.json` | A–I策略矩阵唯一编辑源，9项均保留全部要求字段 |
| `strategy_evidence_matrix.csv` | 由matrix命令导出，可按策略筛选 |
| `diagnostic_schema.json` | 归一化数据的JSON Schema及只设计、不实施的后续GT-free日志契约 |
| `round02_plan.example.json` | 显式完成清单模板；默认pending且producer_finished=false，不能直接当正式证据运行 |
| `paired_faces.csv` | 历史前置产物仅表头；正式接入后按显式comparison_group配对前后逐面收益/损失 |
| `verification.json` | 本轮离线测试、schema及工具检查记录，不是检测算法实验 |

CSV空单元表示未知/不适用，不能填0。JSON用null。原始几何参数误差的历史字段/单位保持原样，不能
直接与另一来源的mm或角度字段混合。新接入器使用 `evaluate.parameter_errors`：长度为输入单位、角度degree；
不把任意圆柱轴点之间的欧氏距离当作轴线位置误差。

最佳同类型按IoU、再按coverage选择；同时保留所有解释和任意类型最大覆盖。
诊断“存在一个覆盖/纯度都≥95%的同类型解释”与正式全场景Hungarian匹配完整检出是不同字段。
正式匹配包含所有可见面（包括小面及非目标面）与所有预测，之后才标记主指标大面。
所有target可见面都输出；主大面阈值按50000×图像面积/1024²缩放。

候选集合 `screened/refit_failed/filtered/proposals/selected` 是各阶段集合与拒绝旁支，不能假设每个候选依次经过所有集合。
candidate_audit中的winning_support为模型全云获胜支持，不是对应GT点数。
audit_id可能经split/merge继承，parent=-1未知；类型转换、错误合并、重复竞争没有充分生命周期证据时保持null。
原始事件与相关source/coefficients/threshold仍在JSON保留，方便人工强证据复核。

## 在独立worktree重建历史产物

在本worktree根目录执行；任选可用Python解释器。此机科学环境需现有DLL包装：

```powershell
$round03Python = 'C:\Users\13437\anaconda3\python.exe'
& $round03Python tools/python_v7.py tools/round03_diagnostics.py history --output docs/artifacts/round03
& $round03Python tools/python_v7.py tools/round03_diagnostics.py matrix --input docs/artifacts/round03/strategy_evidence.json --output docs/artifacts/round03/strategy_evidence_matrix.csv --markdown docs/ROUND03_STRATEGY_MATRIX.md
& $round03Python tools/python_v7.py tools/test_round03_diagnostics.py
```

history只依赖标准库；正式outputs接入另需NumPy、SciPy；schema测试另需jsonschema。没有新增生产依赖。
SciPy必须可用以复用完整Hungarian评价；不会默默回退为greedy匹配。
可用独立通用Python运行history与matrix，无需安装生产构建依赖。

## 第02轮完成后的正式归因命令

本轮没有猜测第02轮目录、读取其进度或改变其驱动。
第02轮生产方确认全部输出关闭写入后，将模板复制为本worktree中的
`results/round03/round02_plan.json`，逐条填入正式run_file、sample、prefix、完整source_commit，
并把每条status设complete、顶层producer_finished设true。模板的before提交示例为
`34c22bad7a70525405bd0dc95a388203f9adfc28`，必须用生产方实际基线校准，不能仅照抄。
current_fixed角色严格绑定用户指定修复提交；其它提交可用独立role/config_id，不可冒称当前修复版。

CSV格式为原生 `point_index,x,y,z,normal_x,normal_y,normal_z,...,primitive_id`。
如果生产方删除CSV并保留 `labels.npz`，为该run增加绝对路径 `labels_npz`；数组key必须为labels，
工具可完成最终逐面匹配/参数对照，但没有检测器XYZ/法向就不重建候选支持或重算RMSE。
不从输入文件再跑法向来填补，这会破坏历史前端同一性。

```powershell
# 只在第02轮已完成后执行；三个输出路径均位于本独立worktree。
$round03Python = 'C:\Users\13437\anaconda3\python.exe'
& $round03Python tools/python_v7.py tools/round03_diagnostics.py seal --plan results/round03/round02_plan.json --output results/round03/round02_sealed.json
& $round03Python tools/python_v7.py tools/round03_diagnostics.py outputs --manifest results/round03/round02_sealed.json --output results/round03/round02_attribution
```

seal不监视运行进程、不推断完成状态；它要求生产方显式声明已完成，然后封存所有消费文件的大小/SHA256。
outputs在分析前与发布前重新验证封存；输入变更、非法索引/长度、残缺二进制、重复配置记录均拒绝。
旧版本metadata/support与合法排他labels不一致则保留为state_consistency_issues，以labels评价实际归属，
不静默修正原文件，也不因已知旧状态同步错误丢掉整个修复前样本。
这不是跨文件系统的并发锁，**不能用完成声明绕过“不得读取仍在写入输出”的约束**。
结果目录必须与sample和生产输出目录分离，封存清单也不能写入它们。

标准主prefix的 `out_stage_*.json` 及little-endian int32 labels、uint64计数+int32 supports自动封存接入；
未知实验分支/影子prefix不混入主轨迹。final总从实际输出标签读取，避免旧final快照替代正式结果。
候选全支持重建按模型顺序执行，不启动线程池；每次仅保留一个候选索引数组，避免高密度池支持全部驻留。
全部阶段原始support仍按单场景读取，可能有较大离线开销，所以只在第02轮结束后执行正式接入。

结果包含failure_attribution、stage_metrics、normalized JSON、summary、paired_faces及可读attribution_report.md。
前后各run同一个comparison_group（例如lm/v4）、相同scene/seed/GT而role分别为baseline/current_fixed时才配对，
config_id必须区分before/after；缺一侧会标missing_pair，不当零收益。
summary保留全部target面统计；主大面在official_final.primary_large_face标识，不能把小面与历史167面分母混用。

接入只能还原生产方已经输出的证据：没有trace时，若原生CSV保留premerge_primitive_id且JSON有premerge_models，
仍可评价pre_surface；两者均无才只确认final。没有逐次退休/类型成本/多父合并日志时原因未知。
当前`config`哈希只覆盖导出内容，不证明未导出默认值；source_commit也是生产方声明，需另核binary/source指纹。
源码调用图、配置展开和后续日志设计见 [生命周期审计](../../ROUND03_PIPELINE_TRACE.md)。

## 工具复用和原工具适用范围

- 复用 `evaluate_large_surfaces.analyze_labels`、`evaluate.parameter_errors`、
  `evaluate.pred_surface_distances`、`evaluate.proposal_support`，不重写Hungarian或几何评价器。
- `audit_candidate_lifecycle.py`保留用于有完整候选轨迹的精确GT coverage/必要全云IoU检查；
  不使用历史粗筛负例替代完整生命周期日志。
- 旧 `attribute_surface_v8_candidates.py`会启动前端程序、`cached_gt`会写v6 reporting_cache，
  旧报告驱动路径和分组也固定；因此本轮不直接运行这些有副作用的驱动。
- 旧 `summarize_failure_attribution.py`把缺阶段IoU默认0，只适合其原协议，不用于本轮未知/缺失证据归因。
- 新原生接入器严格区分generation距离+法向+local_scope支持，与SurfaceRefine记录的图生长支持。
  生长不使用相同硬法向门槛，不能拿一个统一重建谓词覆盖全部阶段。
