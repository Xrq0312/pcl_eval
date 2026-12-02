"""Write the final report with explicit missing-data limits and no imputed scores."""
import csv,gzip,json,statistics
from pathlib import Path
BASE=Path('results/correctness_regression');OUT=Path('docs/CORRECTNESS_PAIRED_REGRESSION.md')
def read(name):return json.load(gzip.open(BASE/'report'/f'{name}.json.gz','rt',encoding='utf-8'))
def table(headers,rows):return '\n'.join(['| '+' | '.join(headers)+' |','|'+'---|'*len(headers),*['| '+' | '.join(map(str,r))+' |' for r in rows]])
def main():
    summary=read('summary');pairs=read('paired_faces');gen=read('generation_checks');checks=read('correctness_checks');labels=read('label_changes');faces=read('all_faces');attribution=json.loads((BASE/'report/failure_attribution.json').read_text());recovery=json.loads((BASE/'input_recovery.json').read_text());selection=json.loads((BASE/'selection.json').read_text());primary=[r for r in pairs if r['primary']]
    available=json.loads((BASE/'available_A.json').read_text());done={(r['sample'],r['seed']) for r in pairs if r['experiment']=='A'};missing=[dict(sample=s['scene_id'],seed=seed) for s in json.loads(Path('datasets/abc_geometry_v3_manifest.json').read_text())['scenes'] for seed in [1337,2027,7331] if (s['scene_id'],seed) not in done]
    (BASE/'report/missing_A.json').write_text(json.dumps(missing,indent=2))
    rows=[]
    for ex in ['A','B']:
        for profile in ['v4','lm']:
            for seed in [1337,2027,7331]:
                a=next(r for r in summary if (r['experiment'],r['profile'],r['seed'],r['version'])==(ex,profile,seed,'before'));b=next(r for r in summary if (r['experiment'],r['profile'],r['seed'],r['version'])==(ex,profile,seed,'after'))
                rows.append([ex,profile,seed,a['scenes'],a['faces'],f"{a['complete']} → {b['complete']}",b['gains'],b['losses']])
    changes=[r for r in primary if r['gain'] or r['loss']];bytype=read('by_type');types=[]
    for ex in ['A','B']:
        for profile in ['v4','lm']:
            for kind in ['plane','sphere','cylinder']:
                r=[r for r in bytype if r['experiment']==ex and r['profile']==profile and r['type']==kind];b=[r for r in r if r['version']=='before'];a=[r for r in r if r['version']=='after'];types.append([ex,profile,kind,sum(x['faces'] for x in b),sum(x['complete'] for x in b),sum(x['complete'] for x in a),sum(x['correct_type'] for x in b),sum(x['correct_type'] for x in a)])
    lifecycle=list(csv.DictReader((BASE/'report/candidate_lifecycle.csv').open(encoding='utf-8-sig')));lc=[]
    for event in ['attempted','sampled','invalid_model','pilot_rejected','pilot_passed','pool_retained','screened','accepted','filtered','selected']:
        rr=[r for r in lifecycle if r['experiment']=='B' and r['event']==event];lc.append([event,sum(int(r['before']) for r in rr),sum(int(r['after']) for r in rr),sum(int(r['delta'])!=0 for r in rr)])
    performance=[]
    for ex in ['A','B']:
        for profile in ['v4','lm']:
            rr=[r for r in summary if r['experiment']==ex and r['profile']==profile];b=[r for r in rr if r['version']=='before'];a=[r for r in rr if r['version']=='after'];performance.append([ex,profile,f"{statistics.mean(x['native_compute_median'] for x in b):.3f} → {statistics.mean(x['native_compute_median'] for x in a):.3f}",f"{max(x['peak_rss'] for x in b)/1e6:.1f} → {max(x['peak_rss'] for x in a)/1e6:.1f}",f"{statistics.mean(x['unassigned_ratio'] for x in b):.4%} → {statistics.mean(x['unassigned_ratio'] for x in a):.4%}"])
    bgen=[r for r in gen if r['experiment']=='B'];astale=[]
    for ex in ['A','B']:
        violations=0;pre=0
        for p in (BASE/ex/'before').glob('seed_*/*/scene_*/correctness.json'):
            r=json.loads(p.read_text());violations+=len(r['final_model_violations']);pre+=len(r['premerge_count_mismatch'])
        astale.append([ex,violations,pre])
    support_quality=[]
    for ex in ['A','B']:
        for profile in ['v4','lm']:
            for version in ['before','after']:
                rr=[r for r in faces if r['experiment']==ex and r['profile']==profile and r['version']==version and r['gt_points']>=50000]
                rmse=[r['geometric_rmse'] for r in rr if r['geometric_rmse'] is not None]
                support_quality.append([ex,profile,version,f"{statistics.mean(r['coverage'] for r in rr):.4%}",f"{statistics.mean(r['purity'] for r in rr):.4%}",f"{sum(r['correct_type'] for r in rr)/len(rr):.4%}",sum(r['substantial_prediction_fragments']>1 for r in rr),sum(r['polluted_points'] for r in rr),f"{statistics.median(rmse)*1e6:.4f}" if rmse else 'N/A'])
    parameters=[]
    for ex in ['A','B']:
        for profile in ['v4','lm']:
            rr=[r for r in primary if r['experiment']==ex and r['profile']==profile and r['complete_before'] and r['complete_after']]
            for key in sorted({k for r in rr for k in r['parameter_error_after']}):
                v=[r['parameter_error_after'][key]-r['parameter_error_before'][key] for r in rr if key in r['parameter_error_before'] and key in r['parameter_error_after']]
                if v:parameters.append([ex,profile,key,sum(x< -1e-10 for x in v),sum(x>1e-10 for x in v),f'{max(v):.6g}'])
    attribution_text=[]
    for r in attribution:
        progression=[]
        for s in r['stages']:
            if s['stage'] in ['initial','pre_surface','surface_fitted','surface_grow_1','surface_competed','final']:
                before=s['before'][0] if s['before'] else None;after=s['after'][0] if s['after'] else None
                fmt=lambda x:f"{x['type']} cov={x['coverage']:.4f}, pur={x['purity']:.4f}" if x else '无解释'
                progression.append(f"{s['stage']}: {fmt(before)} → {fmt(after)}")
        attribution_text.append(f"- {r['experiment']} / {r['profile']} / {r['seed']} / {r['sample']} / GT{r['gt']}：{'新增' if r['gain'] else '损失'}。首次全局标签变化 `{r['earliest_global_label_change']}`；最小样本序列相同={r['minimal_sequence_equal']}，accepted相同={r['accepted_descriptors_equal']}，selected相同={r['selected_descriptors_equal']}。证据：{'；'.join(r['evidence'])}。逐阶段：{'；'.join(progression)}。")
    probe={v:json.loads((BASE/v/'probe/result.json').read_text()) for v in ['before','after']};pr=[]
    for version,rr in probe.items():
        for r in rr:pr.append([version,r['valid_normals'],r['normal_rng_equal_seeds'],r['sampled_planes'],r['three_point_sampled_planes'],r['accepted']])
    gains=sum(r['gain'] for r in primary);losses=sum(r['loss'] for r in primary)
    text=f'''# 正确性修复后的配对回归验证

基线 `34c22bad7a70525405bd0dc95a388203f9adfc28`，修复 `0f64efe4803278e8bec1e8a68d5df2bb59ce2a21`。本轮生产源码、CMake、配置及拟合器未修改，只新增离线验证工具和报告。

**本轮不能宣称完成了旧100场景的完整冻结候选验收。** 实验运行期间，旧适配样本与历史accepted文件被外部清理。用户确认没有备份，并要求保留缺失说明。100个输入与Pixel Map已从保留的原始渲染重新适配，全部通过原SHA256；没有重新渲染。300个场景/种子accepted文件中255个已丢失，搜索保留的预测JSON后未发现相同全文件哈希副本。本轮没有用新候选或等价描述符冒充旧文件。

实验A保留清理前已经完成且有原指纹的结果，加上仍有原文件的45个场景/种子组合；最终有 **{len(done)}/300 个场景/种子组合**完成双配置双提交配对，**{len(missing)} 个未覆盖**。各种子的面数见表，不能折算或拼接成167面总分。缺失明细见 `missing_A.json`。

实验B完整覆盖95条原始来源记录：41次B2-LM未完整检出（29圆柱、10平面、2球面）和54条重点阶段记录。按输入/种子去重为43个组合，每个均运行v4与B2-LM、修复前后程序，共 **172次完整生成检测**，均不传 `--accepted-candidates`。原重点记录包含不同旧实验方法，方法标签仅用于来源映射，本轮不运行旧types/joint等策略。

## 程序、协议和可复用基线

优先检查了旧v8基线，发现源码指纹与精确34c22ba不同；清理后独立CAD回放也不是本轮100场景输入。因此在独立目录从Git对象构建34c22ba；0f64efe使用上一轮审查已构建且源码/程序哈希匹配的二进制。两个程序使用完全相同的53个app-local DLL。旧基线分数153/154/153只作为历史背景，未当作本轮缺失数据的测量值。

每个配对严格检查点云、Pixel Map、accepted哈希（A）、数值命令和最终配置相同，仅允许程序与输出路径不同。沿用distance_ratio=0.005、min_points=1000、repair-invalid-normals、threads=4、原随机种子和全部默认迭代/候选容量。所有运行开启既有audit和stage trace，用于归因；没有修改生产程序。

GT只在原生进程结束之后读取。完整检出仍为类型正确、coverage≥0.95、purity≥0.95，使用原全GT/预测Hungarian匹配。大型面沿用冻结167面协议的至少50000可见点；同时保存至少10000点的次级逐面结果，GT、阈值和匹配标准均未修改。

## 总体结果

{table(['实验','配置','种子','场景数','大型面数','完整：前→后','新增','损失'],rows)}

A是受缺文件限制的配对子集，B是原失败/重点组合，二者不能相加成独立完整100场景。新增/损失按面、种子、配置计数，不把同一GT跨种子重复称为新的物理面。

{table(['实验','配置','种子','场景','GT','类型','变化','coverage前→后','purity前→后'],[[r['experiment'],r['profile'],r['seed'],r['sample'],r['gt'],r['type'],'新增' if r['gain'] else '损失',f"{r['coverage_before']:.6f}→{r['coverage_after']:.6f}",f"{r['purity_before']:.6f}→{r['purity_after']:.6f}"] for r in changes])}

全部逐面coverage、purity、类型、碎片、污染来源/点数、参数误差和真实几何RMSE见 `face_changes.csv`；`gains.csv`、`losses.csv`、`coverage_purity_changes.csv`分别列出新增、损失与全部非零支持质量变化。未匹配面的coverage/purity按原评价记0，不将其解释为场景中完全没有任何几何支持；阶段归因保留了重叠的其他解释。

下面聚合三个种子的实际大型面记录，coverage和purity为逐面算术均值，真实几何RMSE为有匹配模型的支持残差中位数。

{table(['实验','配置','版本','coverage均值','purity均值','类型正确率','碎片面数','污染点数','几何RMSE中位数µm'],support_quality)}

## 几何类型独立表现

下表聚合三个种子的面/种子记录，分母是三种子的总计，不能当作单种子结果。

{table(['实验','配置','类型','面/种子数','完整前','完整后','正确类型前','正确类型后'],types)}

污染点定义为所匹配预测模型内不属于该GT面的点，包括背景及其他面；污染面计数是有任意污染点的匹配面，纯度<95%的严重污染可由逐面表另行筛选。碎片沿用原定义：各预测解释至少覆盖GT面5%才计入。总体/分类型CSV保存这些数量，未分配点比例按全部输入点计算。

## 候选生命周期与RNG

{table(['B阶段','修复前总数','修复后总数','计数变化的配对数'],lc)}

B共有{len(bgen)}组程序配对，其中最小样本及生成状态序列相同的为{sum(r['samples_and_status_equal'] for r in bgen)}组，连同sampled参数相同的为{sum(r['sampled_parameters_equal'] for r in bgen)}组。输出中无效法向计数的前后记录见 `generation_checks.csv`。即使最小样本相同，完整支持重拟合、失败回退、accepted淘汰和后续选择也可能不同；不能把screened/filtered负例说成候选从未生成。

这86组真实配对在法向修复后均没有剩余无效法向，因而没有触发新增的无效法向三点分支。该分支的可执行性由下面的独立探针验证；不能把真实数据上的相同采样序列扩张为对所有坏法向输入的普遍保证。

pool_retained取生产 `*:pool_retained` 计数并核对 `pool_kept` audit事件。运行器初始汇总误用了不存在的 `pool_retained` 事件名，报告已从保留的原始counter纠正；原检测输出和指标未改。screened表示全支持筛选的候选描述快照，filtered是最终淘汰集合，二者不是互斥生命周期事件。

另用精确两个提交源码构建测试专用生成器探针，分别给相同平面输入有效法向和全无效法向；保持原默认RANSAC次数/池容量，正常路径比较100个种子的单点采样和后续RNG状态，无效路径检查真正sampled的三点平面候选。该反例只验证修复，不进入实际检测数据或参数选择。

{table(['程序','法向有效','100种子RNG一致数','sampled平面','三点sampled平面','accepted总数'],pr)}

## 逐阶段变化与失败归因

`initial`、`joint_0`、`joint_1`、`pre_surface`、`surface_competed`、`final`是排他标签。`surface_fitted/grow/merged`是可重叠潜在支持，不能把多个高覆盖潜在解释当作已经发生的真实归属。

{chr(10).join(attribution_text) if attribution_text else '已完成范围内没有大型完整面新增或损失；非完整面变化仍保留逐面表。'}

上述是实际阶段证据及代码差异支持的机制归因，没有运行撤销修复或新策略组合。若首次变化涉及多个同时生效的修复，只能报告关联机制，不能伪称单项因果效应。合法回退保留旧门槛时，新阈值可能比旧代码回退后自适应门槛大或小；这不是新增的阈值策略，而是修复“不允许失败后改阈值”的结果。

## 正确性复核

{table(['实验','原版最终模型统计违例数','原版premerge数量不一致数'],astale)}

修复后已完成的{len(checks)}组配对结果中：最终统计违例{sum(r['final_violations'] for r in checks)}、premerge数量不一致{sum(r['premerge_count_mismatch'] for r in checks)}、检查到的回退提交{sum(r['fallback_checked'] for r in checks)}，其中非法或改阈值回退{sum(r['fallback_illegal'] for r in checks)}。逐点索引唯一、标签范围、CSV/JSON计数/统计、PLY坐标与按标签生成的颜色均复核通过。模型points数组由修复程序写出前的精确唯一归属检查验证，stage支持二进制也独立核对实际标签。RMSE使用CSV坐标和JSON解析参数重算，数值误差容差1e-9m；CSV截断参数/坐标造成的舍入不视为几何改变。

回退验收检查当前joint阶段提交模型在原阈值上的实际全部支持，退休模型没有提交支持。完整CTest重新运行9/9通过，上一轮的非法回退和正常采样RNG反例再次通过。本轮没有为恢复分数撤销任何正确性修复。

执行期间另有离线GT缓存的并发写入冲突，三份未形成正式记录的评价使用单工作者补完；正式检测程序、输入及命令未改，最终矩阵没有遗漏或重复计入这些重试。A恢复驱动只规范化了runpy相对路径与import绝对路径的工具文件名拼写，所有哈希值与原生命令仍逐项相同。中断与恢复日志随证据归档保留。

## 参数、残差、时间与内存

参数比较对轴线用线距离与无向夹角，球心用欧氏距离，半径用绝对误差；N/A表示类型不对或没有匹配模型。单位mm/rad。下面只比较前后均完整的可靠面；全部面参数和真实支持残差保存在逐面CSV，不以此子集控制算法。

{table(['实验','配置','参数','误差改善','误差增大','最差误差增量'],parameters)}

{table(['实验','配置','种子中位原生计算秒的均值：前→后','进程峰值MB：前→后','种子未分配比例均值：前→后'],performance)}

并发运行的时间受机器负载影响，不作严格速度优劣结论。每次同时保存原生计时、进程墙钟和Windows进程峰值工作集（运行期峰值计数及退出句柄查询），离线GT评价时间不计入原生墙钟。新增trace/audit的内存与IO在两个提交中一致启用；本表不是无诊断开销的生产性能测量。

## 验收结论

1. 修复改变了检测结果。已完成配对中{sum(r['changed_final_labels']>0 for r in labels)}/{len(labels)}组最终标签不同，不能再声称与旧版本逐字节相同。
2. 完整面变化全部列在上表及gains/losses清单；当前可评价范围共新增{gains}次、损失{losses}次（A/B可能覆盖同一面，禁止合并为净独立收益）。
3. 已定位变化涉及失败回退的绝对合法性及原阈值保持、候选refit/accepted筛选后差异。正式配置joint_support_prior=0，支持数量滞后的观察不能作为活跃支持先验因果。逐面证据明确区分最小采样变化和后续淘汰，未用“粗筛失败”冒充“从未生成”。
4. {'存在新的完整面损失，因此不能以总数或修复正确性掩盖检测退化。' if losses else '已完成范围未见新的完整面损失，但缺失A范围仍不能作无退化保证。'}
5. 实际生成序列检查和缺法向探针共同评价候选逻辑；本报告不把合法支持筛除造成的召回变化自动认定为新采样bug，也不否定其工程退化。
6. **不能通过本轮完整100场景验收。** {len(missing)}个A场景/种子组合缺原accepted文件；即使B全部完成，也不能代替A。可进入针对已定位退化的下一轮全流程失败归因，但不得直接开始算法优化或宣称已无回归。完整冻结候选验收需要恢复原accepted文件；没有原文件时必须另立新协议，不能在本轮悄悄替换。

证据索引：[归档](artifacts/correctness_regression/README.md)。原始运行输出在 `results/correctness_regression`，大CSV/PLY和stage原始二进制在完成校验并保存SHA256、标签压缩及派生阶段证据后清理，避免无条件保留重复全云。源码和二进制均有独立冻结哈希，本轮生产代码未改动。
'''
    OUT.write_text(text,encoding='utf-8');print('Wrote',OUT,'A covered',len(done),'B pairs',len(bgen),'primary gains/losses',gains,losses)
if __name__=='__main__':main()
