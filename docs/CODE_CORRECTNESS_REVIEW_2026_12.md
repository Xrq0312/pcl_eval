# 代码正确性审查与修复

审查基线：`34c22ba`。本轮限定为已有代码问题，不开展算法研究；不增加 RANSAC 次数，不改变候选池、默认阈值或几何拟合器。v9 未提交研究代码已逐文件哈希归档至本地 `results/surface_refine_v9/interrupted_research/worktree.zip`，不属于本次提交。

## 已确认的问题

同一测试源分别编译原始提交和修复源码。原始版本十项检查中九项失败，非对称 KNN 检查通过。

| 问题 | 确认反例 | 修复 |
|---|---|---|
| 最终归属后支持未同步 | 最后一轮 assign 为模型增加一个原未归属点，labels 与 points 不同；下一轮支持先验也使用旧数量 | 初次分配、每次 joint 分配及最终输出状态同步支持与统计 |
| RMSE、score、诊断数量滞后 | 人为保留旧 score/count 后执行 v6_sync 和 synchronize_surface_models | 从当前 labels 重建支持，RMSE 按真实几何距离重算，score 和 diagnostic_support_points 更新为实际数量 |
| 事务将“旧参数有限”当作成功 | 圆柱没有有效法向，拟合失败；新支持含离旧圆柱很远的点 | 显式区分 Fitted、Fallback、Invalid；失败不修改原参数；回退必须验证全部新支持的绝对距离及有限范围 |
| 回退后非法支持与阈值扩张 | 旧圆柱容差0.01，全局容差1；失败回退把离面点重新接纳 | joint 层过滤非法新支持，仅在合法支持足够时保留旧模型；回退保留原阈值，不能执行拟合成功后的自适应扩阈逻辑 |
| 平面三点回退不可达 | 原采样器只传一个点，所有法向无效时无法建立合法平面 | 首点法向有效时保持原单点采样及 RNG 消耗；仅无效时有界补足三个不同点。候选生成和 residual rescue 共用此修复 |
| PLY 部分法向无效导致整组丢弃 | 含零/NaN法向与一个非有限位置的 PLY | 保留与有限点逐一对应的法向数组，有任意有效法向即可提供给前端；既有 repair_invalid_normals 仅修复无效索引，不覆盖有效法向 |
| 退休模型歧义污染下一轮 | 边界圆柱低于 min_points 退休，遗留歧义继续删除平面可合法接收的点 | 每轮重新竞争前清空 ambiguous，只由当前活跃模型重建 |
| 输出接受不一致归属 | 模型支持含重复点、与 labels 不符 | 打开文件前校验数组长度、标签范围、支持数量、唯一归属和 compact 诊断数量，拒绝不一致状态 |
| CSV/JSON 写入失败未报告 | 将 models.csv 目标预建为目录，旧 writer 仍返回成功 | 检查各流打开及 flush 状态，失败抛出明确异常 |

`refit_transaction` 是参数提案接口：新拟合先在临时描述符中进行，调用方再提交支持/标签。布尔兼容接口仅对有效新拟合或已经验证的合法回退返回 true；joint 调用者另取得明确结果，避免把回退记作新拟合成功。回退过滤后不足最小支持时拒绝该模型，点可重新参与其他合法模型归属。

score 在候选筛选时仍使用原候选评分；进入实际归属状态后才同步为支持数量。没有修改候选的筛选评分函数或几何优化目标。修正支持先验滞后可能改变后续归属，这是修复错误状态的必然影响，不能把历史检出分数自动套用于本提交。

## SurfaceGraph 结论

未确认 compact KNN 并集缺陷，因此不修改实现。对 `b<a` 的边，compact 会查询低索引点的反向 KNN：如果存在反向边，该无向边已在低索引点遍历时发出；若不存在，则由当前高索引点补发。因此它没有遗漏仅高索引指向低索引的边。

新增测试独立枚举所有有向 KNN 边、构造无向并集，并按同一实际采样间距合法性公式过滤。稠密簇加稀疏点的非对称反例在八种点序下核对完整邻接集合及连通分量；原始和修复版本均通过。验证不只比较两个实现彼此相等，也比较独立并集 oracle。

## 回归与复核

新增 `code_correctness_tests` 覆盖多轮归属同步、统计、成功/回退/失效、非法回退支持、正常 RNG 与无效法向采样、部分 PLY 法向及位置索引、KNN 并集、退休重竞争、CSV/JSON/PLY 一致性和输出错误报告。既有事务测试原先要求非法支持可回退成功，已改为验证拒绝且原参数不变；合法回退另有独立反例。

命令：

```powershell
python tools/prepare_code_correctness_baseline.py
cmake --build build-native --config Release --target code_correctness_baseline code_correctness_tests
build-native/Release/code_correctness_baseline.exe # 预期复现原始版本的9项失败
build-native/Release/code_correctness_tests.exe
ctest --test-dir build-native -C Release --output-on-failure
# 本机科学Python运行时的DLL目录包装：
python tools/python_v7.py tools/check_code_correctness_scenes.py
```

`code_correctness_baseline` 是 EXCLUDE_FROM_ALL 的显式对照目标，正常构建不依赖生成的旧源码。prepare 工具从 Git 对象读取精确 `34c22ba` 源码并记录 SHA256，避免把旧可执行文件误当作重新编译的对照。

实际日志与场景输出校验见[证据目录](artifacts/code_correctness_review/README.md)。真实场景仅检查输入、输出归属与几何统计一致性，不读取 GT、不调参、不进行新的分割方案选择。

实际完成结果：原始对照9/10失败、修复后的10/10通过；完整 CTest 9/9通过。`native_primitive_fit`、`native_surface_refine_v8_final` 及相关测试目标实际重建。场景14、21、67、100 × 三个种子 × v4/B2-LM的24次运行全部通过输出校验，几何RMSE由CSV坐标和JSON参数独立重算。

输出失败会明确报告，但多文件输出并非跨文件系统的原子发布；若发生磁盘错误，已经成功写出的文件可能保留。结构不一致则在打开任何输出文件前拒绝。
