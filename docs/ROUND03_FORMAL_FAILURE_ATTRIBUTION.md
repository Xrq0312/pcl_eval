# 第03轮：修复版本正式全流程失败归因

生产研究基线仍为 `0f64efe4803278e8bec1e8a68d5df2bb59ce2a21`；对照 `34c22ba`。本次使用第02轮 `a34f06a` 正式封存结果，接入第03轮 `56fafb1` 的离线框架；没有运行检测、重算法向、重拟合参数或实施第04轮策略。

## 范围与验收状态

第02轮有428次正式运行：A修复前/后各128次（64/300场景/种子组合×v4/B2-LM）；B修复前/后各86次（43组合×两配置）。A缺236组合，绝不能折算为旧100场景/167面的完整回归。

完整导入2040条至少10000可见点的正式面记录，形成1020对；主大面仍≥50000点，匹配采用第02轮全GT/预测Hungarian。最终指标、参数误差和几何RMSE直接复用已独立校验的正式值，单位保留mm/rad。

“全流程归因”表示检查已有的生成、选择、initial、joint、拟合、生长/合并、竞争及最终结果全部阶段；不表示缺失证据已补齐。B生成计数与最小样本齐全，但删除的内部法向和早期逐面支持无法凭参数恢复。A从冻结accepted起步，更早生成阶段明确跳过。

证据集成验收通过；完整100场景检测质量验收不通过，且当前范围存在完整面损失。第02轮原归档SHA256保持不变。

## 当前不完整面与最早观察

当前修复版主大面不完整共有107次，涉及20个不同scene/GT；其中A/lm=10、A/v4=10、B/lm=44、B/v4=43。相同物理面在不同配置/种子/实验中重复出现，不能称为107个独立面。

| 终末观察类别 | 次数 | 可确认的含义 |
|---|---|---|
| no_complete_same_type_support_in_recorded_exclusive_path | 88 | 所记录排他阶段一直没有完整同类型支持；更早候选原因未知 |
| potential_complete_support_not_realized | 9 | 有完整潜在同类型支持，但未转化为完整排他结果 |
| exclusive_complete_support_lost | 10 | 曾有完整排他支持，后续记录再次不足 |

最早可见不足为initial的101次、surface_fitted的6次。**首次不足不等于失败根因**：initial尚未完成支持生长，不能因此判定101例都来自初始分配。终末区间与恢复/再失效单独记录。

缺覆盖100次、缺纯度70次、显著碎片28次，原因可共存。8次匹配到错误类型、36次未匹配；未匹配不等于场景完全没有对应几何。5条失败在某个潜在阶段出现多个同类型高覆盖解释，但最后潜在阶段没有仍达到这一条件的记录；不能只看最后快照否定更早重复，也不能将高覆盖解释数当作实际片数。

## 配对新增与损失

| 实验 | 配置 | 种子 | 场景/GT | 类型 | 变化 | 首次程序配对标签分歧 | 候选描述相同 |
|---|---|---|---|---|---|---|---|
| A | lm | 1337 | scene_000100/GT4 | sphere | 损失 | joint_0 | True |
| A | v4 | 1337 | scene_000100/GT4 | sphere | 损失 | joint_0 | True |
| A | lm | 2027 | scene_000100/GT32 | plane | 损失 | joint_0 | True |
| A | v4 | 2027 | scene_000100/GT32 | plane | 损失 | joint_0 | True |
| A | lm | 7331 | scene_000100/GT4 | sphere | 损失 | joint_0 | True |
| A | v4 | 7331 | scene_000100/GT4 | sphere | 损失 | joint_0 | True |
| B | lm | 1337 | scene_000045/GT41 | cylinder | 损失 | initial | False |
| B | lm | 1337 | scene_000067/GT1 | sphere | 新增 | joint_0 | True |
| B | v4 | 1337 | scene_000042/GT11 | cylinder | 新增 | initial | False |
| B | v4 | 1337 | scene_000045/GT41 | cylinder | 新增 | initial | False |
| B | lm | 2027 | scene_000014/GT25 | plane | 损失 | initial | False |
| B | lm | 2027 | scene_000045/GT41 | cylinder | 损失 | initial | False |
| B | lm | 2027 | scene_000069/GT8 | cylinder | 损失 | initial | False |
| B | lm | 7331 | scene_000067/GT1 | sphere | 损失 | joint_0 | True |
| B | lm | 7331 | scene_000069/GT8 | cylinder | 新增 | initial | False |
| B | v4 | 7331 | scene_000045/GT41 | cylinder | 损失 | initial | False |

A两配置各损失3次；B/v4新增2、损失1，B/lm新增2、损失5。总数持平仍可能交换完整面，不能用新增掩盖损失。覆盖、纯度、类型、碎片、污染和参数误差均保留逐面表。

## 机制边界与校正

1. **支持先验勘误**：recommended/B2-LM的 `joint_support_prior=0`。旧支持统计确有滞后，但“经支持先验抢点”不适用于当前配置。第02轮原因文字在此校正，原运行、分数和归档不改。已在复核工具中读取实际配置并增加零先验测试。
2. **A/scene100**：accepted/selected相同，首次标签分歧在joint_0；相同参数的失败回退保留原门槛，而旧版把回退当成功后更新门槛。原宽门槛可能大于旧版回退后的新门槛，因此保留原门槛也可能增加竞争范围。此机制与随后支持/拟合变化有明确关联，但未做撤销单项修复的反事实，不能分配唯一因果权重。不得为恢复分数撤销合法性修复。
3. **B/scene14、scene45**：最小样本及sampled参数相同，拒绝重拟合后保留最后验证的阈值、支持和score，accepted候选ID可能仍相同而描述不同，从而改变排序、selected与initial。不是“从未生成”或已证实的新RNG缺陷。
4. **scene67**：某个生长快照有10～11个同类型高覆盖解释，后续合并快照只剩1个高覆盖解释；最终竞争和连通区间仍继续丢失支持。不能把所有碎片都归因于最后一步，也不能凭audit_id继承证明相同物理实例。
5. **污染与类型**：纯度低是支持污染观察，不等于已证实错误merge；最佳解释类型变化也不等于同一参数版本发生转换。缺唯一lineage与逐点代价ledger时，wrong_merge/type_conversion/duplicate_competition保留null。
6. **参数**：通用native适配器使用输入单位/degrees；第02轮正式值为mm/rad。本接入明确保留后者，并拒绝前后单位不同的配对。支持或类型改变时，RMSE下降不能解释为单纯LM精度改善。

下面的阶段数值是按同类型IoU选出的解释coverage/purity，不等于官方跨类型Hungarian匹配值；两者均保留，不能混读。

- A_after_lm / scene_000100/GT4 / 1337：initial: 无同类型见证 → pre_surface: 无同类型见证 → surface_grow_0: 1.52%/20.31% → surface_merged: 1.52%/20.31% → surface_competed: 1.49%/19.96% → final: 1.38%/18.78%。
- A_after_lm / scene_000100/GT32 / 2027：initial: 无同类型见证 → pre_surface: 无同类型见证 → surface_grow_0: 100.00%/96.25% → surface_merged: 100.00%/96.25% → surface_competed: 75.63%/96.73% → final: 69.25%/97.82%。
- B_after_lm / scene_000100/GT32 / 2027：initial: 无同类型见证 → pre_surface: 无同类型见证 → surface_grow_0: 100.00%/94.93% → surface_merged: 100.00%/94.93% → surface_competed: 99.04%/95.36% → final: 99.04%/95.36%。
- B_after_lm / scene_000014/GT25 / 2027：initial: 0.01%/0.01% → pre_surface: 0.01%/0.01% → surface_grow_0: 0.08%/0.01% → surface_merged: 0.08%/0.01% → surface_competed: 0.08%/0.01% → final: 0.08%/0.01%。
- B_after_lm / scene_000045/GT41 / 1337：initial: 88.27%/100.00% → pre_surface: 94.50%/100.00% → surface_grow_0: 无同类型见证 → surface_merged: 无同类型见证 → surface_competed: 无同类型见证 → final: 无同类型见证。
- B_after_lm / scene_000067/GT1 / 7331：initial: 94.04%/100.00% → pre_surface: 92.75%/100.00% → surface_grow_0: 99.83%/99.97% → surface_merged: 99.74%/99.98% → surface_competed: 81.75%/100.00% → final: 67.74%/100.00%。

全部107次当前失败的终末区间和证据界限见 `current_primary_failures.csv.gz`；2040条完整轨迹见 `normalized_attribution.json.gz`。`first_causal_failure_stage`保持null；上面的局部强证据不应被升级为整条流水线的唯一因果。

## 兼容性和下一阶段

28项原诊断/扩展测试、8项集成边界测试和生产CTest9/9通过。24份实际原生NPZ输出、176条第02轮面记录的coverage/purity/IoU/类型/片数全部一致；premerge标签得到保留，没有重算法向。原始stage二进制缺失时使用封存的派生阶段，全模型枚举仅对原≥10000点GT范围穷尽，低于该范围不能推断缺失。

A～I全部保留并补入正式证据与未决项，详见[矩阵](ROUND03_STRATEGY_MATRIX.md)。建议下一阶段以**0f64efe的正确性行为**为生产研究基线，以**本集成分支的封存诊断**为归因基线，以34c22ba为回归对照。优先研究宽门槛回退—选择—类型/支持的链路及scene67的竞争/连通区间，先补足诊断证据；本轮不启动第04轮算法修改。

缺236个A组合的完整回归门槛仍未解除。没有原accepted备份时，需要另经授权建立新协议，不能伪造原哈希或宣称已恢复旧冻结验收。
