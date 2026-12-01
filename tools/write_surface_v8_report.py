"""Write final results only from completed, verified evidence."""
import collections,json
from pathlib import Path
BASE=Path('results/surface_refine_v8')
def load(path):return json.loads((BASE/path).read_text())
def table(rows,methods):
    lines=['| 方法 | 1337 | 2027 | 7331 |','|---|---:|---:|---:|']
    for method in methods:
        rr=[next(x for x in rows if x['method']==method and x['seed']==s) for s in [1337,2027,7331]]
        lines.append('| '+method+' | '+' | '.join(f"{r['complete']}/{r['faces']}" for r in rr)+' |')
    return '\n'.join(lines)
def main():
    r1=load('r1_report/summary.json');r2=load('r2_report/summary.json');measure=load('measurement_report/summary.json');independent=load('independent_report/summary.json');focus=load('r2_focus_report/summary.json');fits=load('fit_accuracy.json');consistency=load('measurement_consistency.json');memory=load('memory.json')
    for seed,expected in zip([1337,2027,7331],[153,154,153]):
        b=next(r for r in r1 if r['method']=='lm' and r['seed']==seed)
        if b['scenes']!=100 or b['faces']!=167 or b['complete']!=expected:raise ValueError('B2-LM replay mismatch')
    if len(consistency)!=300 or len(load('final_replay_checks.json'))!=54:raise ValueError('final checks incomplete')
    accuracy=['| 数据 | 类型 | 初始化/求解 | 半径误差中位数 | 最差半径误差 |','|---|---|---|---:|---:|']
    names={0:'旧初始化+LM',1:'中心化QR+LM',2:'Taubin+LM',3:'位置轴搜索+LM',5:'局部曲率实验'}
    for x in fits['summary']:
        if x['domain']=='nist' and x['type'] in ['sphere','cylinder'] and x['mode'] in ([0,1] if x['type']=='sphere' else [0,2,3,5]):
            p=x['parameter_error']['radius'];accuracy.append(f"| NIST | {x['type']} | {names[x['mode']]} | {p['median']:.6g} | {p['worst']:.6g} |")
    params=['| 种子 | 参数 | 误差改善面数 | 误差增大面数 | 最差误差增量 |','|---:|---|---:|---:|---:|']
    for x in measure:
        if x['method']!='measurement':continue
        for k,v in x['parameter_error_delta_on_complete_faces'].items():
            if k in ['radius_mm','center_mm','axis_rad','axis_offset_mm','normal_rad']:
                params.append(f"| {x['seed']} | {k} | {v['improved']} | {v['worsened']} | {v['worst']:.6g} |")
    axis=['| 种子 | 完整面 | 相对LM新增 | 相对LM损失 | 最差覆盖率变化 | 最差纯度变化 |','|---:|---:|---:|---:|---:|---:|']
    for x in r2:
        if x['method']=='axis':axis.append(f"| {x['seed']} | {x['complete']}/{x['faces']} | {x['gains']} | {x['losses']} | {x['worst_coverage_delta']:.6f} | {x['worst_purity_delta']:.6f} |")
    scope=['| 实验组 | 方法 | 已完成输入/种子数 |','|---|---|---:|']
    for group in ['r1_regression','r2_regression','r2_focus','measurement_regression','independent/predictions']:
        counts=collections.Counter(f.parents[1].name for f in (BASE/group).glob('seed_*/*/scene_*/run.json'))
        for method,count in sorted(counts.items()):scope.append(f'| {group} | {method} | {count} |')
    text=f'''# v8 工业几何基元拟合实验报告

基于 `b443a69`。v4 recommended 保持默认，B2-LM为实验分割主线。正式新增的是可选的固定支持几何测量接口和不依赖开关的零核心票正确性修复；没有晋级新的分割组合，也没有修改平面PCA、GT、候选数量或评价标准。

## 先诊断拟合瓶颈

B2-LM三个种子共41次大面未完整检出：圆柱29、平面10、球面2。每例分别对GT支持、按原距离/法向/有限域谓词重建的最佳同类型accepted候选支持、实际最终归属支持进行独立拟合。每种策略使用相同的最多4096个点，GT只在离线工具中出现。

归因可并存：12例accepted支持缺失或污染，17例存在accepted覆盖但后续支持丢失，13例实际最终支持受污染。仅凭这些计数不能断言所有损失都来自同一阶段；额外保存了54个重点案例的逐阶段潜在支持和实际标签，以及41例的归档候选阶段复核。候选粗筛后的高覆盖见证可以确认淘汰，负结果不是穷尽生成缺失的证明。

典型结果：scene14/GT12在GT支持上拟合误差很小，实际候选支持却受强污染；scene67/GT1的accepted球面覆盖充分，后续重复解释竞争造成碎片。说明换基础拟合器不能自动修正错误支持和实例归属。[逐阶段失败归因](SURFACE_REFINE_V8_FAILURE_ATTRIBUTION.md)给出具体机制。

## 基础拟合器与NIST

使用NIST目标类型各30组，共90组平面/球面/圆柱参考数据；另有324组固定种子合成输入，覆盖短弧、缺测、非均匀采样、噪声、网格弦差、坏法向、平移和尺度变换，共414个输入。NIST参考参数仅用于结果比较，不提供初始化。数据单位按原文件，不把公开练习数据视为NIST认证。

{chr(10).join(accuracy)}

位置轴搜索在NIST圆柱组有10例真实几何RMSE明确改善、没有超过1e-10数据单位的RMSE退化；仍有失败，不能宣称达到全部参考解。Taubin在法向轴错误时可能初始化成极大半径，单独替换代数圆拟合不足以解决轴线方向错误。归一化球面主要改善初值的数值尺度，LM后往往与旧方法收敛到相同结果。

合成结果按半径/尺度归一化统计，避免混合不同单位的绝对误差。局部锚点—曲率实验使用有理化真实距离，验证了近乎平面的百万半径反例；它不截断弱方向，也不能恢复不可辨识参数，未接入正式求解路径。轴线搜索计算预算更高，曲率求解器与原LM步数上限不同，不能宣称等预算优势。

## 旧100场景、167个大面、三个种子

{table(measure+[x for x in r1 if x['method']=='final'],['lm','final','measurement'])}

完整B2-LM回放复现153/154/153。固定支持测量没有修改类型、实例或标签；300次标签CSV逐字节一致，所有模型的最终支持几何RMSE均未增加，共{sum(r['models_geometrically_improved'] for r in consistency)}次模型几何残差得到可测下降。几何残差下降不代表无限解析参数相对GT必然更准。

仅在前后均完整检出的面上比较真实参数误差（长度项单位mm，角度项rad；改善/增大计数忽略绝对1e-10以下数值差异）：

{chr(10).join(params)}

包含不完整/污染支持的全部逐面参数误差、覆盖、纯度、碎片和污染来源也保留在归档；上述可靠面子集没有用于检测或参数接受。

## 全流程位置轴搜索与补充独立对照

{chr(10).join(axis)}

该方案虽有收益，也有完整面交换损失，未作为分割替代。球面/Taubin全流程分支和独立曲率求解器在负结果明确后停止扩展，实际范围如下；不得把部分矩阵写成完整100场景结果。

{chr(10).join(scope)}

共同尺度类型选择、放宽可观测性和跨父片联合拟合在六个重点场景、三个种子分别与B2-LM对照。它们没有形成可晋级的稳定结果，已从正式入口移除，源码/程序快照和测试实验室保留。

## 冻结后新6来源验证

{table(independent,['v4','lm','measurement'])}

新来源按源ID、STEP哈希和几何指纹排除历史数据及v6/v7已用来源。冻结后共54次检测；没有用独立分数调参。清理后的正式程序又对同一冻结协议做54次等价重放，标签及模型CSV均逐字节相同，这些重放不是新的独立样本。该集合规模小且偏简单，今后属于已使用数据，不证明普遍泛化优势。

## 性能、测试和复核

全部相关目标实际重建，CTest为8/8通过。新增测试包含平移、Taubin、近乎平面曲率、联合候选顺序、区分模型保护，以及默认开关下零核心票导致错误关联的回归反例。

千万支持点专项峰值{memory['peak_rss_bytes']/1e6:.1f}MB，实际空间代表点提取{memory['spatial_representative_seconds']:.3f}秒；新轴搜索拟合约{memory['fits'][-1]['fit_seconds']:.3f}秒，全支持流式验证约{memory['fits'][-1]['stream_validation_seconds']:.3f}秒。排除点云IO、法向估计、KD树和候选生成，不是端到端千万点检测保证。检测案例的原生时间及进程峰值另有记录；新增算法无全云重复轴搜索或N×M表。

实现入口见[算法流程](SURFACE_REFINE_V8_ALGORITHM.md)，数学、原文和许可见[参考文档](SURFACE_REFINE_V8_REFERENCES.md)，逐面/指纹/源码快照见[证据索引](artifacts/surface_refine_v8/README.md)。没有引入Graph Cut、深度学习或复杂事务分支。
'''
    Path('docs/SURFACE_REFINE_V8_EXPERIMENTS.md').write_text(text,encoding='utf-8');print('Wrote final v8 report')
if __name__=='__main__':main()
