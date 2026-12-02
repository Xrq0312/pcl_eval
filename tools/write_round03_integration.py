"""Publish integrated evidence admission, semantic corrections and next baseline."""
import collections,gzip,json
from pathlib import Path
from round03_diagnostics import read_json,write_text
BASE=Path('results/integration_round02_round03')
def table(headers,rows):return '\n'.join(['| '+' | '.join(headers)+' |','|'+'---|'*len(headers),*['| '+' | '.join(map(str,row))+' |' for row in rows]])
def main():
    summary=read_json(BASE/'formal_summary/summary.json');formal=read_json(BASE/'formal/normalized_attribution.json.gz');records=formal['records'];changes=read_json(BASE/'corrected_round02/failure_attribution.json');compat=read_json(BASE/'native_compatibility.json');matrix=read_json(Path('docs/artifacts/round03/strategy_evidence.json'));admission=read_json(Path('docs/artifacts/correctness_regression/checks.json'))
    current=[r for r in records if r['provenance']['role']=='current_fixed' and r['official_final']['primary_large_face'] and not r['official_final']['complete']]
    first=collections.Counter(r['first_observed_failure_stage'] for r in current)
    change_table=table(['实验','配置','种子','场景/GT','类型','变化','首次程序配对标签分歧','候选描述相同'],[[r['experiment'],r['profile'],r['seed'],r['sample']+'/GT'+str(r['gt']),r['type'],'新增' if r['gain'] else '损失',r['earliest_global_label_change'],r['accepted_descriptors_equal']] for r in changes])
    examples=[]
    for scene,gid,seed in [('scene_000100',4,1337),('scene_000100',32,2027),('scene_000014',25,2027),('scene_000045',41,1337),('scene_000067',1,7331)]:
        selected=[r for r in records if r['scene']==scene and r['gt']==gid and r['seed']==seed and r['config_id'].endswith('_lm') and r['provenance']['role']=='current_fixed']
        for r in selected:
            values=[]
            for s in r['stages']:
                if s['stage'] not in ['initial','pre_surface','surface_grow_0','surface_merged','surface_competed','final']:continue
                b=s['best_same_type'];values.append(s['stage']+': '+(f"{b['coverage']:.2%}/{b['purity']:.2%}" if b else '无同类型见证'))
            examples.append(f"- {r['config_id']} / {scene}/GT{gid} / {seed}："+' → '.join(values)+'。')
    formal_doc=f'''# 第03轮：修复版本正式全流程失败归因

生产研究基线仍为 `0f64efe4803278e8bec1e8a68d5df2bb59ce2a21`；对照 `34c22ba`。本次使用第02轮 `a34f06a` 正式封存结果，接入第03轮 `56fafb1` 的离线框架；没有运行检测、重算法向、重拟合参数或实施第04轮策略。

## 范围与验收状态

第02轮有428次正式运行：A修复前/后各128次（64/300场景/种子组合×v4/B2-LM）；B修复前/后各86次（43组合×两配置）。A缺236组合，绝不能折算为旧100场景/167面的完整回归。

完整导入2040条至少10000可见点的正式面记录，形成1020对；主大面仍≥50000点，匹配采用第02轮全GT/预测Hungarian。最终指标、参数误差和几何RMSE直接复用已独立校验的正式值，单位保留mm/rad。

“全流程归因”表示检查已有的生成、选择、initial、joint、拟合、生长/合并、竞争及最终结果全部阶段；不表示缺失证据已补齐。B生成计数与最小样本齐全，但删除的内部法向和早期逐面支持无法凭参数恢复。A从冻结accepted起步，更早生成阶段明确跳过。

证据集成验收通过；完整100场景检测质量验收不通过，且当前范围存在完整面损失。第02轮原归档SHA256保持不变。

## 当前不完整面与最早观察

当前修复版主大面不完整共有{summary['current_primary_incomplete_occurrences']}次，涉及{summary['distinct_current_scene_gt_faces']}个不同scene/GT；其中A/lm=10、A/v4=10、B/lm=44、B/v4=43。相同物理面在不同配置/种子/实验中重复出现，不能称为107个独立面。

{table(['终末观察类别','次数','可确认的含义'],[[k,v,{'no_complete_same_type_support_in_recorded_exclusive_path':'所记录排他阶段一直没有完整同类型支持；更早候选原因未知','potential_complete_support_not_realized':'有完整潜在同类型支持，但未转化为完整排他结果','exclusive_complete_support_lost':'曾有完整排他支持，后续记录再次不足'}[k]] for k,v in summary['terminal_categories'].items()])}

最早可见不足为initial的{first['initial']}次、surface_fitted的{first['surface_fitted']}次。**首次不足不等于失败根因**：initial尚未完成支持生长，不能因此判定101例都来自初始分配。终末区间与恢复/再失效单独记录。

缺覆盖100次、缺纯度70次、显著碎片28次，原因可共存。8次匹配到错误类型、36次未匹配；未匹配不等于场景完全没有对应几何。5条失败在某个潜在阶段出现多个同类型高覆盖解释，但最后潜在阶段没有仍达到这一条件的记录；不能只看最后快照否定更早重复，也不能将高覆盖解释数当作实际片数。

## 配对新增与损失

{change_table}

A两配置各损失3次；B/v4新增2、损失1，B/lm新增2、损失5。总数持平仍可能交换完整面，不能用新增掩盖损失。覆盖、纯度、类型、碎片、污染和参数误差均保留逐面表。

## 机制边界与校正

1. **支持先验勘误**：recommended/B2-LM的 `joint_support_prior=0`。旧支持统计确有滞后，但“经支持先验抢点”不适用于当前配置。第02轮原因文字在此校正，原运行、分数和归档不改。已在复核工具中读取实际配置并增加零先验测试。
2. **A/scene100**：accepted/selected相同，首次标签分歧在joint_0；相同参数的失败回退保留原门槛，而旧版把回退当成功后更新门槛。原宽门槛可能大于旧版回退后的新门槛，因此保留原门槛也可能增加竞争范围。此机制与随后支持/拟合变化有明确关联，但未做撤销单项修复的反事实，不能分配唯一因果权重。不得为恢复分数撤销合法性修复。
3. **B/scene14、scene45**：最小样本及sampled参数相同，拒绝重拟合后保留最后验证的阈值、支持和score，accepted候选ID可能仍相同而描述不同，从而改变排序、selected与initial。不是“从未生成”或已证实的新RNG缺陷。
4. **scene67**：某个生长快照有10～11个同类型高覆盖解释，后续合并快照只剩1个高覆盖解释；最终竞争和连通区间仍继续丢失支持。不能把所有碎片都归因于最后一步，也不能凭audit_id继承证明相同物理实例。
5. **污染与类型**：纯度低是支持污染观察，不等于已证实错误merge；最佳解释类型变化也不等于同一参数版本发生转换。缺唯一lineage与逐点代价ledger时，wrong_merge/type_conversion/duplicate_competition保留null。
6. **参数**：通用native适配器使用输入单位/degrees；第02轮正式值为mm/rad。本接入明确保留后者，并拒绝前后单位不同的配对。支持或类型改变时，RMSE下降不能解释为单纯LM精度改善。

下面的阶段数值是按同类型IoU选出的解释coverage/purity，不等于官方跨类型Hungarian匹配值；两者均保留，不能混读。

{chr(10).join(examples)}

全部{len(current)}次当前失败的终末区间和证据界限见 `current_primary_failures.csv.gz`；2040条完整轨迹见 `normalized_attribution.json.gz`。`first_causal_failure_stage`保持null；上面的局部强证据不应被升级为整条流水线的唯一因果。

## 兼容性和下一阶段

28项原诊断/扩展测试、8项集成边界测试和生产CTest9/9通过。24份实际原生NPZ输出、176条第02轮面记录的coverage/purity/IoU/类型/片数全部一致；premerge标签得到保留，没有重算法向。原始stage二进制缺失时使用封存的派生阶段，全模型枚举仅对原≥10000点GT范围穷尽，低于该范围不能推断缺失。

A～I全部保留并补入正式证据与未决项，详见[矩阵](ROUND03_STRATEGY_MATRIX.md)。建议下一阶段以**0f64efe的正确性行为**为生产研究基线，以**本集成分支的封存诊断**为归因基线，以34c22ba为回归对照。优先研究宽门槛回退—选择—类型/支持的链路及scene67的竞争/连通区间，先补足诊断证据；本轮不启动第04轮算法修改。

缺236个A组合的完整回归门槛仍未解除。没有原accepted备份时，需要另经授权建立新协议，不能伪造原哈希或宣称已恢复旧冻结验收。
'''
    write_text(Path('docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md'),formal_doc)
    integration=f'''# 第02/03轮统一审核与集成

## 提交与工作树

初始本地main为第02轮 `a34f06a6235c42180401578fd59cd95d486698f0`，远程origin/main刷新后为 `0f64efe`。第03轮独立工作树 `C:/Users/13437/.codex/worktrees/659d/pcl_eval` 持有 `research/round03` / `56fafb174557c72a958ea75deb28a07857f607fa`，状态干净。

共同基线精确为 `0f64efe4803278e8bec1e8a68d5df2bb59ce2a21`。两任务均仅新增docs/tools文件，无重叠路径，无生产算法差异。已从a34f06a创建 `codex/integrate-round02-round03`，以真实双亲合并提交 `58ce788` 接入56fafb1，没有cherry-pick重写、强制推送、丢弃提交或切换另一工作树。main与research/round03引用均保留原位置。

## 第02轮审核结论

41个归档文件哈希验证通过；A=128+128次，B=86+86次，全部428次正式运行成对，2040条面记录、1020对。A的64/300组合有原SHA证据，剩余236组合缺原accepted；B覆盖41失败与54重点来源记录去重后的43组合。

第02轮**实验数据/诚实范围的审核通过**，可以用于诊断集成；**完整100场景检测质量验收不通过**，不能作为已无退化版本。A两配置均每种子损失1面；B还有交换损失。所有缺失与负结果保留，未恢复或重新生成丢失accepted文件。

## 文本与语义冲突

Git自动合并无文本冲突。识别并处理四类语义边界：

- 关闭的支持先验不能作为实际原因；纠正第02轮归因工具，原正式指标/档案不变，并在原报告添加勘误指向。
- 原生适配器m/degrees与第02轮mm/rad不得静默混合；配对加入单位一致性检查。
- 第02轮CSV/trace二进制已按原协议清理；增加只读已封存派生归档适配器，不能虚构逐点转移或重算法向。保留已保存的NPZ premerge标签。
- 第03轮历史149条记录是旧实验，不能和当前2040条记录混为同版本分母；历史产物保持，正式归因另存目录。A-I矩阵由唯一JSON编辑源重新生成。

## 测试与正式接入

| 检查 | 结果 |
|---|---|
| 诊断工具单元/原生适配测试 | 28/28通过 |
| 新归档适配、零先验、P80/RMSE等边界测试 | 8/8通过 |
| 生产CTest | 9/9通过；生产源码和CMake相对0f64efe零差异 |
| 实际原生输出兼容 | {compat['runs']}次运行、{compat['compared_face_records']}条面记录，最终指标一致 |
| 完整正式归档接入 | 428次运行、2040条面记录、1020个显式配对，schema验证通过 |
| A-I矩阵 | 9/9项，各14个必需字段非空，生成产物可复算 |

正式归因当前主大面不完整107次（20个不同scene/GT）：88次排他轨迹一直未完整、9次完整潜在支持未转成排他结果、10次完整排他支持后续丢失。这是观察分类，不是已证明的唯一因果分类。详见[正式归因](ROUND03_FORMAL_FAILURE_ATTRIBUTION.md)。

## 集成与发布门槛

集成只允许在独立分支推送，等待审核后才可合并main。生产算法未修改、旧提交均可达、无强推。下一阶段研究基线推荐 `0f64efe` + 本分支诊断证据；保留34c22ba作回归参照，不为历史分数撤销正确性修复。

完整100场景门槛和唯一因果缺口仍开放。允许继续失败归因与证据补充，不应把本次集成授权解释为第04轮算法开发授权。

证据见[集成归档](artifacts/round03_integration/README.md)，其中含初始Git/远程/工作树清单、正式输入封存、兼容性结果、测试日志、纠正后的16条交换归因和逐面失败矩阵。集成最终提交及远端分支由交付时Git核验记录。
'''
    write_text(Path('docs/ROUND02_ROUND03_INTEGRATION.md'),integration)
    print('Wrote integration audit and formal failure report')
if __name__=='__main__':main()
