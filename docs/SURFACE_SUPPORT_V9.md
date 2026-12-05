# 支持域、候选生命周期与竞争实验

本轮从正确性修复后的 `a34f06a` 开始。所有新机制默认关闭，`recommended` 未改变。
正式验收采用完整候选生成，不用新生成文件代替历史缺失的 accepted 文件。
历史五条早期原因未定的失败继续待查；新运行的完整日志不能追溯证明旧运行的早期原因。

## 状态和开关

解析参数、有限支持域、当前排他归属和共享几何来源分别保存。
`SupportDomain` 保存可靠核心及允许范围；`GeometryLineage` 保存支持分片所继承的几何证据。
同参数的不同空间范围保持独立；只有同来源且通过可见域一致性检查的分片能共同提供最小支持证据。
当前标签为空的模型不能借用其他分片继续存活。紧凑复制保留这些共享不可变对象。

| 开关 | 行为 |
|---|---|
| `v9_lineage` | 按共享几何证据检查支持门槛；核验斜视采样的方向性三维邻接；重估失败核验旧解释，混杂时收缩重试 |
| `v9_domains` | 可靠局部核心拟合、有限范围、法向可靠度及受边界约束的生长事务 |
| `v9_selection` | 在共同点代价上计算新增和替换收益，保护独立核心，允许零新增覆盖的精度替换 |
| `v9_competition` | 共同位置噪声尺度和带惩罚的模型预测离散；模型阈值只控制合法范围 |
| `v9_equivalence` | 竞争前检查共同解释；每次扩组重验所有原始核心，不使用传递闭包 |
| `v9_pool` | 在原有容量内按空间、来源和尺度保留机会，去除同域近重复解释 |
| `v9_pilot` | 排除最小样本的嵌套验证；临界候选扩验，支持存在性与曲率可信度分开 |
| `v9_all` | 同时开启以上实验；不代表已通过晋级验收 |

曲面重估失败时，距离合法只证明一个几何解释仍可用。旧曲面与新类型在同一空间留出点上比较；
独立验证明显改善时选择新解释，并保留旧曲面备选及其有限范围。
成功拟合的参数只接收合法支持，不以混杂输入尾部否决整片；新类型范围外仍可信的旧支持
收缩重估后作为禁止再生长的独立范围保留。生长和范围更新在同一事务内完成。
曲率的条件性检查、残差离散及线性化协方差都不是半径准确度或类型正确性的保证。
最终参数置信度工具不读取 GT，弱方向按无界处理。

## 运行与证据

协议见 `configs/surface_support_v9_experiments.json`，针对性案例见 `configs/surface_support_v9_focus.json`。
所有命令从仓库根目录执行，`--data-root` 指向已有数据的主检出目录；新输出写入当前工作树。

```powershell
cmake --preset windows-vcpkg
cmake --build --preset release --target native_primitive_fit surface_support_v9_tests
build-native/Release/surface_support_v9_tests.exe

./tools/run_python.ps1 tools/python_v7.py tools/run_surface_support_v9.py `
  --data-root 'C:/path/to/data-checkout' --variants lineage `
  --output results/surface_support_v9/full --workers 4
```

驱动冻结源码、程序、依赖 DLL、输入哈希和完整数值命令。原生进程退出后才读取 GT。
标签压缩文件、原始元数据的无损压缩和输出哈希保留；重复全云 CSV/PLY 经核验后清理。
新版快照将范围和来源记录放入独立表，引用缺失、非法范围和范围外核心会被拒绝。
旧快照按原支持规则回放；支持域构建、候选池和 Pilot 的实验必须完整生成候选。

`--replay-from` 只用于分离下游机制，报告会明确标注其不是完整生成。
`audit_surface_support_v9.py` 独立复算残差并检查范围、标签及输入指纹；
`audit_surface_support_v9_lifecycle.py --strict` 检查当前候选去向；
`report_surface_support_v9.py` 输出逐面增损、纯度、碎片、全部正确匹配与共同完整面的参数统计。
`reassess_surface_support_v9_population.py` 对固定标签做全部可见目标面的离线诊断，
校验原有逐面记录完全不变；`--faces-file faces_all.json --min-gt-points 1` 仅用于辅助报告。
`package_surface_support_v9_results.py` 核验完成矩阵及哈希并整理审计与统计，默认输出到
`docs/artifacts/surface_support_v9`。检测冻结和后续分析源码哈希分别记录。

## 验收约束

完整面定义不变：全 GT/预测 Hungarian 一对一匹配，类型正确，覆盖和纯度均至少 95%。
100 场景主表每种子167个至少50k可见点的大面；另保留全部逐面记录。
至少一个可见点的全部目标面诊断不改变主表门槛；原生评估默认的10k辅助记录也不改变。
每条主线的三个完整回归种子均须增加完整面数量，随后提交所有损失、参数尾部和碎片变化供逐面审阅。
只有冻结组合在未用于调参的来源上完成验证，且用户接受逐面取舍后，才能更新 `recommended`。

新验证集固定12个不同 CAD 来源。首批两个视角质量失败保留记录，按同类型确定性顺序补选；
不读取检测分数选取来源。排除历史来源 ID、STEP 哈希和几何指纹，也排除中断研究已使用的数据。
后续实测数字、完整矩阵状态和晋级结论以配套结果报告为准。
参见 [验证记录](SURFACE_SUPPORT_V9_RESULTS.md)。
