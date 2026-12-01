"""Write the final narrative only after all declared matrices have completed."""
import json
from pathlib import Path
BASE=Path('results/surface_refine_v7')
def table(rows,methods):
    out=['| 方法 | 1337 | 2027 | 7331 |','|---|---:|---:|---:|']
    for method in methods:
        values=[]
        for seed in (1337,2027,7331):
            r=next(x for x in rows if x['method']==method and x['seed']==seed);values.append(f"{r['complete']}/{r['faces']}")
        out.append('| '+method+' | '+' | '.join(values)+' |')
    return '\n'.join(out)
def main():
    if len(list((BASE/'regression_r2').glob('seed_*/*/scene_*/run.json')))!=600:raise ValueError('main regression incomplete')
    if len(list((BASE/'c5_regression_r2').glob('seed_*/*/scene_*/run.json')))!=300:raise ValueError('C5 regression incomplete')
    if len(list((BASE/'independent/predictions').glob('seed_*/*/scene_*/run.json')))!=54:raise ValueError('independent verification incomplete')
    main=json.loads((BASE/'report_r2/paired_summary.json').read_text());former=json.loads((BASE/'former_holdout_report/paired_summary.json').read_text());independent=json.loads((BASE/'independent_report/paired_summary.json').read_text());synthetic=json.loads((BASE/'synthetic_summary.json').read_text())
    losses=[]
    for r in main['summary']:
        if r['method'] in ('d3_types','d3_c2','c5'):
            losses.append(f"| {r['method']} | {r['seed']} | {r['complete_gains_vs_lm']} | {r['complete_losses_vs_lm']} | {r['worst_coverage_delta_vs_lm']:.6f} | {r['worst_purity_delta_vs_lm']:.6f} |")
    text=f'''# v7 分割与拟合实验报告

基于 `aaa4ce4`。本轮未晋级新组合：v4 recommended 继续作为稳定推荐，B2-LM继续作为实验主线，v7开关默认关闭。冻结决定先于新来源评价，后续分数不用于调参或改变推荐。

## 旧100场景，三个种子

{table(main['summary'],['v4','lm','c5','final_v6','c2_control','d3_types','d3_c2'])}

每种子的分母为167个大面。v4、LM、v6最终事务的全量参照沿用已验证归档，第二轮重点场景对v4/LM各15次回放逐字节核对标签/模型CSV。C5重新完成300次检测；D3单独及D3+C2共600次检测；第一轮D3负结果另保留300次检测。没有增加RANSAC或候选容量。

相对LM的完整面收益/损失及逐面最差变化：

| 方法 | 种子 | 收益面 | 损失面 | 最差覆盖率变化 | 最差纯度变化 |
|---|---:|---:|---:|---:|---:|
{chr(10).join(losses)}

D3+C2修复scene39/GT45的seed2027及scene82/GT2的三个种子类型误判，但不能以这些目标替代全量交换损失。D3单独在B2-LM主线上的结果与C2路径必须分开评价。未因总数相近忽略逐面退化。

## D1独立消融

GT46/GT48共六次：LM 0/6，C5 5/6，完整法向5/6，采样尺度4/6，多尺度可靠性5/6，当前融合2/6，可靠内部保护5/6。后四者没有形成可晋级的整体稳定收益，未组合。只在五个目标/反例场景运行相应独立诊断，不把它们称为全100场景验证。

改标按五种支持状态统计，共1020条记录，进一步区分同真实面内转移和真正失去解释。误删点保留径向残差、轴向/切向法向分量、径向夹角、轴向边界距离及有界多尺度PCA抽查。详见[失败归因](SURFACE_REFINE_V7_FAILURE_ATTRIBUTION.md)。

## D2、D4、D5

D2的互斥/联合重拟合和D4两种缩组依赖均在五个重点场景、三个种子独立比较，未显示足以推广的完整检出收益。D2未解决3601/3602的带偏解释；其有限域预测差明显超过当前等价判据，不能凭支持包含强行合并。

D4全邻接54组、最大19模型；转移62组、最大17；合法重叠60组、最大17。记录能量、核心保留、核心/支持碎片拒绝原因。没有增加完整状态扫描。

D5的Hessian子空间实验保留18条弧长/初始化/策略记录，区分可见预测误差、参数误差和弱方向置信度。短弧冻结方向会保留错误初始半径，因此未进入推荐检测路径。

## 已使用14来源：开发回归

{table(former['summary'],['lm','d3_types','d3_c2'])}

这14个来源不再作为独立盲测。共126次检测；分母为每种子18个大面，评价定义不变。

## 合成与实现验证

27个输入/种子组合，12种策略，共324次分割。涵盖相切圆柱/平面、同轴不同半径、相邻非共轴、圆柱/球面、污染、缺测、短弧、非均匀采样及网格弦差；另有同曲面多解释、链式关系、大半径平面混淆、事务隔离单元反例。各输入复用自己的同一accepted集合。

合成完整面：''' + '，'.join(f"{r['method']} {r['complete']}/{r['faces']}" for r in synthetic['summary']) + f'''。

编译目标为native_surface_refine_v7_r2及七个CTest目标。全部测试重建后运行；Python脚本语法检查与归档哈希检查另记录。千万节点/八千万边图与事务临时数组测试峰值约963MB，排除点坐标、法向、KD树、候选生成和完整流水线。

## 冻结后的新6来源验证

{table(independent['summary'],['v4','lm','d3_types'])}

源ID、STEP哈希、几何指纹均排除旧100场景和此前已使用来源。6个来源、18个输入/种子组合、三种固定策略，共54次检测。输入候选准备只使用冻结v4程序，不读取GT；最终冻结后才打开独立评价。该数据今后已属于使用过的数据，不得再次宣称盲测。样本仅6个来源、9个大面，不能据此证明泛化优势。

## 复核

独立开关见配置`surface_refine_v7_experiments.json`；[算法流程](SURFACE_REFINE_V7_ALGORITHM.md)、[逐面归因](SURFACE_REFINE_V7_FAILURE_ATTRIBUTION.md)、[数学与许可](SURFACE_REFINE_V7_REFERENCES.md)及[证据索引](artifacts/surface_refine_v7/README.md)提供运行入口。原始结果保留在results/surface_refine_v7，各轮含源码/程序快照与输入、accepted、随机种子和命令指纹。

参数置信度是条件于当前预测支持和噪声近似的线性化量，不能与GT参数准确度混为一谈；缺乏可观测方向时记录低置信度/无界方向。未修改GT或放宽评价标准。
'''
    Path('docs/SURFACE_REFINE_V7_EXPERIMENTS.md').write_text(text,encoding='utf-8');print('Wrote final v7 report')
if __name__=='__main__':main()
