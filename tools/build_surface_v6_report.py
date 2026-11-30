# -*- coding: utf-8 -*-
"""Build reviewable v6 documentation/artifacts from fixed offline results; never tunes detection."""
import csv,datetime,gzip,hashlib,json,shutil,zipfile
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];B=ROOT/'results/surface_refine_v6';R=B/'report';A=ROOT/'docs/artifacts/surface_refine_v6';D=ROOT/'docs'
SEEDS=[1337,2027,7331]

def read(p):return json.loads(Path(p).read_text())
def write_csv(p,rows):
 if not rows:return
 with p.open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def pct(x):return f'{100*x:.2f}%'
def table(headers,rows):return '\n'.join(['| '+' | '.join(headers)+' |','|'+'|'.join(['---']*len(headers))+'|']+['| '+' | '.join(map(str,r))+' |' for r in rows])
def main():
 A.mkdir(parents=True,exist_ok=True);(A/'.gitattributes').write_bytes(b'* -text -whitespace\n');summary=read(R/'summary.json');comparisons=read(R/'comparisons.json');status=read(R/'status.json');holdout=read(R/'holdout.json')
 if any(status['completed_prediction_cases'].get(m)!=300 for m in ['v4','lm','c1','c2','c2_curve','c1_surface','c1_sweep']):raise ValueError('Full regression incomplete')
 with gzip.open(R/'all_faces.json.gz','rt') as f:faces=json.load(f)
 by={(r['method'],r['seed'],r['sample'],r['gt']):r for r in faces};sums={(r['method'],r['seed'],r['split']):r for r in summary};paired={(r['method'],r['anchor'],r['seed']):r for r in comparisons}
 segments=read(B/'synthetic_verified/synthetic_segments.json');fits=read(B/'synthetic_verified/synthetic_fits.json')
 if len(segments)!=396 or len(fits)!=1944 or any('experiment_flags' not in r for r in segments):raise ValueError('Use only verified synthetic drivers')
 synthetic=read(R/'synthetic_segmentation.json')
 if 'state_sweep' not in {r['method'] for r in synthetic}:raise ValueError('Refresh report after corrected synthetic run')
 inv=read(B/'invariants_final.json');data=read(B/'data_verified.json');input_audit=read(B/'input_geometry_audit.json')
 blocks=['# v6 基元分割与拟合实验报告',
  '基于 `da51fe0`，本轮已完成代码、编译、独立消融、多种子回归和新来源 CAD 留出验证。**没有新方案满足稳定替代条件，保留 v4 `recommended`；v5 B2-LM 仍是显式比较基线。** 最终事务修复了重点碎片，但总完整面及其他逐面污染/类型结果不足以推广。',
  '日期：2026-11-30。完整性要求保持为：全 GT 面参与 Hungarian 一对一匹配，类型正确、覆盖≥95%、纯度≥95%。评估可见支持，不推断隐藏 CAD 全面。碎片为覆盖该 GT 面至少5%的预测数量；污染/误合并代理为选中预测含另一 GT ≥5%，并非拓扑合并的完整真值。',
  '## 数据与控制变量',
  '旧100场景全部属于开发回归，包括已经使用的原 test15，不再称盲测。固定种子1337/2027/7331、输入、accepted 集合、T=.005×bbox、min_points=1000及4线程。三种子不是三个独立数据集。后续分支不增加 RANSAC 或候选池；GT 只在检测子进程退出后用于评价及归因。',
  table(['数据',
  '独立输入/来源',
  '大面评价范围',
  '说明'],
  [['旧 ABC',
  '100场景',
  '每种子167面，1024²≥50k点',
  '7套关键流程均完成100×3'],
  ['新增 CAD',
  '14个新CAD来源、14个基础帧',
  '每种子18面',
  '预定15个，1个在检测前未过原渲染质量门槛；未替换'],
  ['高分辨率',
  '同一留出集的2个配对2048²帧',
  '每种子2面，≥200k点',
  '不算额外独立CAD；原始未缩放50k统计不用于结论'],
  ['合成拟合',
  '216份圆柱输入×9策略',
  '1944次拟合',
  '3密度×3弧长×2噪声×4采样/污染模式×3种子'],
  ['合成分割',
  '18份输入×22策略',
  '396次分割',
  '6反例×3种子，共享input-only生成的accepted池']]),
  '所有旧输入、GT和评价器与v5指纹一致。新增来源按ID、STEP SHA及几何指纹排除历史数据；过滤依据CAD几何及渲染质量，未参考检测成绩。14个新CAD以单物体为主，18个大面不足以覆盖所有复杂竞争条件，不能由留出通过证明广泛泛化。',
   '## 完整100场景三种子结果']
 full=['v4','lm','c1','c2','c2_curve','c1_surface','c1_sweep'];names={'v4':'v4 recommended','lm':'v5 B2-LM','c1':'C1 joint原型','c2':'C2 exclusive原型','c2_curve':'C2曲面新类型参数版本','c1_surface':'C1最终surface事务','c1_sweep':'C1 v4→LM→曲面事务扫描'}
 blocks.append(table(['流程','1337 完整/167','2027 完整/167','7331 完整/167','碎片面 1337/2027/7331'],[[names[m],*[sums[m,s,'all']['complete_faces'] for s in SEEDS],'/'.join(str(sums[m,s,'all']['fragmented_faces']) for s in SEEDS)] for m in full]))
 blocks+=['C2曲面版本虽修复根因案例，跨100场景反而增加碎片。C1 surface与状态扫描能回退一部分风险，但未稳定超过LM或保护所有旧完整面。**不能用总数或平均参数误差掩盖完整面交换。**',
  '![完整面结果](artifacts/surface_refine_v6/complete_faces.png)', '最终扫描相对两基线的逐种子收益/损失：',
  table(['对照',
  '种子',
  '新增完整',
  '丢失完整',
  '最差覆盖变化（百分点）',
  '最差纯度变化（百分点）'],
  [[a,
  s,
  paired['c1_sweep',
  a,
  s]['complete_gains'],
  paired['c1_sweep',
  a,
  s]['complete_losses'],
  f"{100*paired['c1_sweep',a,s]['worst_coverage']['delta_coverage']:.3f}",
  f"{100*paired['c1_sweep',a,s]['worst_purity']['delta_purity']:.3f}"] for a in ['v4',
  'lm'] for s in SEEDS]),
  '最终方案相对LM丢失完整面的清单：']
 losses=[]
 for s in SEEDS:
  for p in paired['c1_sweep','lm',s]['complete_exchanges']:
   if p['loss']:
    before=p['before'];after=p['after'];losses.append({'seed':s,
  'sample':p['sample'],
  'gt':p['gt'],
  'type':p['type'],
  'coverage_before':before['coverage'],
  'coverage_after':after['coverage'],
  'purity_before':before['purity'],
  'purity_after':after['purity'],
  'type_before':before['correct_type'],
  'type_after':after['correct_type'],
  'fragments_before':before['substantial_prediction_fragments'],
  'fragments_after':after['substantial_prediction_fragments']})
 blocks.append(table(['种子','场景/GT','覆盖 前→后','纯度 前→后','类型正确 前→后'],[[r['seed'],r['sample']+'/'+str(r['gt']),pct(r['coverage_before'])+'→'+pct(r['coverage_after']),pct(r['purity_before'])+'→'+pct(r['purity_after']),str(r['type_before'])+'→'+str(r['type_after'])] for r in losses]))
 blocks+=['完整的逐面参数、覆盖、纯度、类型、碎片、污染来源及全部方法配对保存在 `all_faces.json.gz`、`paired_faces.json.gz` 和 `comparisons.json`。最差退化不是通过修改GT、阈值或匹配规则抵消。','## C3/C4/C5 独立消融','下表仅列seed1337已完成全部100场景的单项实验；其余两种子仅有验证/原test共30场景，详见JSON。它们不能冒充100场景三种子通过。复杂度、协方差、最终竞争/L1/软法向等较小范围实验另附完整CSV。']
 secondary=['c3_scale','c3_outlier','c3_noise','c4_spatial','c4_adaptive','c4_trust','c4_uniform','c4_block','c5','c5_geometry']
 blocks.append(table(['实验','完整/167','碎片面','相对LM新增/丢失完整'],[[m,sums[m,1337,'all']['complete_faces'],sums[m,1337,'all']['fragmented_faces'],str(paired[m,'lm',1337]['complete_gains'])+'/'+str(paired[m,'lm',1337]['complete_losses'])] for m in secondary]))
 blocks+=['固定参数消融首先隔离竞争目标，再用完整流程检验归属与拟合反馈。统一尺度并未自动改善类型选择；空间均匀采样和分块留出也未消除逐面交换。C4 uniform总数相同仍需查看交换列表。C5局部边界能显著提高GT46/48纯度，却损害其他圆柱完整性；追加径向证据的版本又可能失去所需边界信号。因此没有将这些实验加入推荐组合。','各方法精确运行数量见 `status.json`；`ablation_summary.csv` 同时列出场景数、面数及每个种子的分母，防止将不同范围比较成同一分数。','## 重点面：覆盖率、纯度与参数误差']
 focus=[]
 for name,g in [('scene_000065',46),('scene_000065',48),('scene_000045',41),('scene_000067',1)]:
  for m in ['v4','lm','c2_curve','c1_surface','c1_sweep','c5']:
   for s in SEEDS:
    r=by[m,
  s,
  name,
  g];focus.append({'sample':name,
  'gt':g,
  'method':m,
  'seed':s,
  'coverage':r['coverage'],
  'purity':r['purity'],
  'complete':r['complete'],
  'correct_type':r['correct_type'],
  'fragments':r['substantial_prediction_fragments'],
  'radius_error_mm':r['parameter_error'].get('radius_mm'),
  'axis_offset_mm':r['parameter_error'].get('axis_offset_mm'),
  'center_mm':r['parameter_error'].get('center_mm')})
 for g in [46,48]:
  blocks+=['### scene_000065 / GT'+str(g),table(['流程','1337 覆盖/纯度','2027 覆盖/纯度','7331 覆盖/纯度'],[[m,*[pct(by[m,s,'scene_000065',g]['coverage'])+'/'+pct(by[m,s,'scene_000065',g]['purity']) for s in SEEDS]] for m in ['v4','lm','c2_curve','c1_surface','c1_sweep','c5']])]
 blocks+=['![重点面覆盖与纯度](artifacts/surface_refine_v6/focus_coverage_purity.png)\n\nGT46和GT48没有获得同时、跨种子且不伤害其他完整面的稳定改善。最终C1恢复重点球面/圆柱的某些碎片，但并未解决这对圆柱的纯度问题。详细逐阶段归属、候选及事务拒绝原因见 [失败归因](SURFACE_REFINE_V6_FAILURE_ATTRIBUTION.md)。',
  '## 新来源 CAD 留出验证',
  '代码及“新方案不升级”的开发结论先冻结，再解封新CAD分数。r4和C5预测此前保持封存，r5设计未读取其分数；r5冻结后没有再改变检测或数字参数。冻结文件记录代码、协议、数据清单SHA。所有48次v4留出重放的预测与模型CSV和原input-only准备结果逐字节一致。',
  table(['流程',
  '基础14场景 1337/2027/7331（/18）',
  '配对2048² 1337/2027/7331（/2）'],
  [[m,
  '/'.join(str(next(g for g in holdout['groups'] if (g['method'],
  g['seed'],
  g['part'])==(m,
  s,
  'base'))['primary']['complete_faces']) for s in SEEDS),
  '/'.join(str(next(g for g in holdout['groups'] if (g['method'],
  g['seed'],
  g['part'])==(m,
  s,
  'high'))['primary']['complete_faces']) for s in SEEDS)] for m in ['v4',
  'lm',
  'c2_curve',
  'c1_surface',
  'c1_sweep',
  'c5']]),
  'LM和事务方案在18个新大面上同为17面，不能据此证明事务更好；C2和C5仍出现退化。高分辨率仅有2个达到面积缩放门槛的面，敏感性范围很小。完整逐面交换、类型、纯度、参数和最差变化见 `holdout.json`、`holdout_faces.json.gz`、`holdout_paired_faces.json.gz`。',
  '## 合成反例与拟合稳定性',
  '圆柱真半径统一归一化为1；以下误差是无量纲，不是mm。输入分别含均匀采样、缺条、非均匀采样+10%污染、8°网格面片，噪声.002/.01、圆弧.15/.6/2.5rad、3种点密度与3种子。拟合验收不访问真半径；另生成未参与拟合的理想曲面新点评价预测。协方差压力实验假设噪声.002，并没有按每组真实噪声挑参数。']
 fit_summary=[]
 for arc in [.15,.6,2.5]:
  for m in ['algebraic','lm','huber','spatial','uniform','block','adaptive','trust','covariance']:
   a=[r for r in fits if r['arc']==arc and r['policy']==m];fit_summary.append({'arc':arc,
  'method':m,
  'cases':len(a),
  'accepted':sum(r['accepted'] for r in a),
  'median_radius_error':float(np.median([r['radius_error'] for r in a])),
  'worst_radius_error':max(r['radius_error'] for r in a),
  'median_fresh_rmse':float(np.median([r['fresh_ideal_validation_rmse'] for r in a]))})
 blocks.append(table(['圆弧rad','拟合器','半径误差中位数','最大半径误差','独立新点RMSE中位数'],[[r['arc'],r['method'],f"{r['median_radius_error']:.5f}",f"{r['worst_radius_error']:.5f}",f"{r['median_fresh_rmse']:.5f}"] for r in fit_summary if r['method'] in ['algebraic','lm','huber','block','adaptive']]))
 blocks+=['极短弧上所有方法都可能保留错误初始化；拒绝更新不等于获得正确参数。分块留出也可能接受巨大半径漂移（表中最大值），必须结合可观测性。较宽弧上Huber改善部分污染，但没有一个拟合器适合所有弧长/污染。',
  '6类分割反例为共轴不同半径、邻近非共轴、相切平面/圆柱、球柱邻近混淆、污染环、缺条。18份输入的22种策略均重放同一input-only候选池，输出包含实际启用的实验配方。分割合成输入提供解析法向，属于较理想条件；真实ABC流程从点估计法向，不据这些反例宣称传感器级泛化。`synthetic_segmentation_summary.csv` 和逐面结果保留所有退化。',
  '数据质量修正：早期198次分割因紧凑候选序列化支持数为0而作废；后续378次中部分新增开关未接通，不能作为对应消融证据。本报告只采用修正配方、检查开关且重跑的396次。1944次拟合不受这两项分割驱动问题影响。未将作废批次当成有效样本。',
  '## 编译、测试与内存',
  '标准 `native_primitive_fit`、版本化r5入口和测试目标均编译成功。7/7 C++测试套件通过，Python数据/评价相关18项及tools目录3项通过；新增v6 Python工具通过语法检查。最终 '+str(inv['cases'])+' 次真实预测通过GT-free距离合法性、标签范围、支持点数、正半径/单位轴、有限域和RMSE一致性检查；45项根因分支控制逐字节一致。',
  '千万节点压力测试实分配400MB邻接图和480MB状态/工作数组，峰值918.4MiB；不含完整检测器坐标/法向/KD-tree/候选生成。实际最大新留出帧约246万点。详见 [内存范围](SURFACE_REFINE_V6_ALGORITHM.md#内存边界)。',
  '## 保留与未解决问题',
  '保留v4与LM两套基线、紧凑候选和正确的无向KNN并集、事务同步与诊断能力；新算法保持研究开关，不加入默认推荐组合。不增加训练，也不以速度否决方案。',
  '仍需解决：跨父支持片的重复几何解释、纯几何低残差与实例纯度的不一致、不可观测短弧的错误初始化、类型竞争、过大冲突分组造成的保守回退、局部边界信号与法向/网格误差混淆。下一步应围绕这些可复核证据设计新假设，不能继续以加候选或降RMSE代替完整分割验收。',
  '归档及复核入口：[artifacts/surface_refine_v6](artifacts/surface_refine_v6/README.md)。所有耗时只作为原始运行记录，不作为推广/舍弃依据。']
 (D/'SURFACE_REFINE_V6_EXPERIMENTS.md').write_text('\n\n'.join(blocks)+'\n',encoding='utf-8')
 write_csv(A/'focus_faces.csv',focus);write_csv(A/'final_losses_vs_lm.csv',losses);write_csv(A/'synthetic_fit_summary.csv',fit_summary)
 write_csv(A/'ablation_summary.csv',[{k:r[k] for k in ['method','seed','split','scenes_with_large_faces','large_faces','typed_detected','complete_faces','point_weighted_coverage','mean_purity','point_weighted_purity','fragmented_faces','merged']} for r in summary])
 syn=[]
 for m in sorted({r['method'] for r in synthetic}):
  a=[r for r in synthetic if r['method']==m];syn.append({'method':m,'faces':len(a),'complete':sum(r['complete'] for r in a),'typed_detected':sum(r['typed_detected_iou_0_5'] for r in a),'fragmented':sum(r['substantial_prediction_fragments']>1 for r in a),'minimum_coverage':min(r['coverage'] for r in a),'minimum_purity':min(r['purity'] for r in a)})
 write_csv(A/'synthetic_segmentation_summary.csv',syn)
 for name in ['summary.json','comparisons.json','status.json','all_faces.json.gz','paired_faces.json.gz','holdout.json','holdout_faces.json.gz','holdout_paired_faces.json.gz']:
  shutil.copy2(R/name,A/name)
 for name in ['data_verified.json','input_geometry_audit.json','holdout_input_geometry_audit.json','core_attribution.json','coaxial_reservoir.json','root_attribution.json','final_root_attribution.json','invariants_final.json']:
  with gzip.open(A/(name+'.gz'),'wb') as f:f.write((B/name).read_bytes())
 for src,name in [(B/'memory_probe.json',
  'memory_probe.json'),
  (B/'references/source_manifest.json',
  'reference_sources.json'),
  (B/'holdout/manifest.json',
  'holdout_manifest.json'),
  (B/'holdout/generation.json',
  'holdout_generation.json'),
  (B/'holdout/r5_freeze.json',
  'r5_freeze.json'),
  (B/'holdout/r4_freeze.json',
  'r4_freeze.json'),
  (B/'holdout/prototype_freeze.json',
  'c5_freeze.json')]:shutil.copy2(src,
  A/name)
 for root in ['prototype','r2','r3','r4','r5_final']:
  snap=B/'frozen'/root;manifest=read(snap/'manifest.json')
  with zipfile.ZipFile(A/f'{root}_sources.zip','w',zipfile.ZIP_DEFLATED) as z:
   for name in manifest:
    if not name.lower().endswith('.exe'):z.write(snap/name,Path(name).as_posix())
   z.writestr('source_manifest.json',json.dumps(manifest,indent=2))
 checks=A/'checks';checks.mkdir(exist_ok=True)
 for src in ['ctest_verified.log','python_dataset_tests_final.log','python_tests_final.log','python_compile_final.log','build_main_final.log','build_release_checks.log','build_tests_verified.log','final_root_attribution.log','invariants_final.log','data_verified.log','synthetic_verified.log','memory_probe_final.log','main_smoke.log']:
  shutil.copy2(B/src,checks/src)
 with gzip.open(A/'synthetic_fits.json.gz','wb') as f:f.write((B/'synthetic_verified/synthetic_fits.json').read_bytes())
 with gzip.open(A/'synthetic_segmentation_faces.json.gz','wb') as f:f.write((R/'synthetic_segmentation.json').read_bytes())
 recipes=[{'seed':r['seed'],'scenario':r['scenario'],'policy':r['policy'],'experiment_flags':r['experiment_flags'],'accepted_candidates':r['accepted_candidates']} for r in segments];(A/'synthetic_recipes.json').write_text(json.dumps(recipes,indent=2))
 (A/'README.md').write_text('''# v6 可复核归档

基线 da51fe0；新算法未推广，v4 recommended不变。报告见[实验](../../SURFACE_REFINE_V6_EXPERIMENTS.md)、[算法/参数](../../SURFACE_REFINE_V6_ALGORITHM.md)、[归因](../../SURFACE_REFINE_V6_FAILURE_ATTRIBUTION.md)、[论文/许可](../../SURFACE_REFINE_V6_REFERENCES.md)。

- summary/ablation_summary：精确分母及按种子/类型/分组汇总；不得把局部消融和100场景回归混比。
- all_faces、paired_faces、comparisons：每面覆盖、纯度、类型、碎片、污染源、参数误差及新增/损失；.gz是普通gzip JSON。
- focus_faces、final_losses_vs_lm：重点面与最终流程丢失面的便捷CSV。
- holdout：冻结后解封的14个新CAD、2个配对高分辨率帧；高分辨率大面门槛按像素面积缩放；48项v4原始重放一致。
- data_verified/input_geometry_audit：输入、GT及评价器SHA；CAD来源排除；渲染失败；同解析分面归因不改变官方分数。
- root/final_root/core：逐阶段实际标签与重叠潜在支持分开记；事务核心及拒绝原因；45项分支控制。
- synthetic：1944次有效拟合、396次修正驱动后的分割；配方显式保存。原198/378无效分割批次不用于本报告。
- run_fingerprints：各次运行的准确命令、输入/候选/模型/标签SHA与去重源码指纹；不是把重复运行当成新数据。
- source ZIP：本项目自己的固定源码/配置/runner，覆盖到对应基线目录后构建指定目标即可研究该阶段；不含依赖、可执行文件、点云、CAD或第三方论文源码。manifest中的二进制SHA用于追溯原机运行，并非要求另一平台重编译得到相同SHA。历史snapshot runner用于原机精确恢复，跨平台重新运行应生成新的输出和指纹，不覆盖原记录。
- checks/memory_probe：编译、7套C++/21项Python、1233次预测一致性、组件内存实分配；不是千万点完整流水线测试。

本归档不包含原始大型点云、CAD、PLY分割图或第三方论文全文。原机results保留运行指纹、输入SHA、命令、日志、候选与少量阶段快照。重建数据需原项目ABC目录/资源；新留出清单和生成脚本均已保存。没有宣称原test15仍独立，没有按新留出结果调参。
''',encoding='utf-8')
 shutil.copy2(B/'main_smoke.json',A/'main_smoke.json')
 # Small scientific summaries; full per-face evidence remains in CSV/JSON.
 import matplotlib;matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 fig,ax=plt.subplots(figsize=(8,3.5));x=np.arange(3);width=.23
 for i,m in enumerate(['v4','lm','c1_sweep']):ax.scatter(x+(i-1)*width,[sums[m,s,'all']['complete_faces'] for s in SEEDS],s=50,label=m)
 ax.set_xticks(x,[str(s) for s in SEEDS]);ax.set_ylim(135,167);ax.set_ylabel('Complete faces / 167');ax.set_xlabel('Fixed seed, same 100 development scenes');ax.legend(ncol=3);fig.tight_layout();fig.savefig(A/'complete_faces.png',dpi=170);plt.close(fig)
 fig,axes=plt.subplots(2,2,figsize=(10,6),sharex=True,sharey=True)
 for ax,(name,g) in zip(axes.flat,[('scene_000065',46),('scene_000065',48),('scene_000045',41),('scene_000067',1)]):
  for m,marker in [('lm','o'),('c2_curve','s'),('c1_sweep','^'),('c5','x')]:
   a=[r for r in focus if (r['sample'],r['gt'],r['method'])==(name,g,m)];ax.scatter([r['coverage'] for r in a],[r['purity'] for r in a],label=m,marker=marker,s=40)
  ax.axvline(.95,color='gray',lw=.7);ax.axhline(.95,color='gray',lw=.7);ax.set_title(name+' / GT'+str(g));ax.set_xlim(.15,1.01);ax.set_ylim(.75,1.01);ax.set_xlabel('Coverage');ax.set_ylabel('Purity')
 axes.flat[0].legend(fontsize=8);fig.tight_layout();fig.savefig(A/'focus_coverage_purity.png',dpi=170);plt.close(fig)
 # Preserve exact commands/input/candidate/source hashes without duplicating source maps per case.
 from report_surface_v6 import records
 source_sets={};runs=[];visited=set()
 run_paths=[(m,f.with_name("run.json")) for m,f in records()]
 for dirname in ["r4_predictions","r4_high_predictions","c5_predictions","c5_high_predictions","r5_predictions","r5_high_predictions"]:
  run_paths.extend((f.parent.parent.name,f) for f in (B/"holdout"/dirname).glob("seed_*/*/scene_*/run.json"))
 for method,file in run_paths:
  if file in visited or not file.exists():continue
  visited.add(file);record=read(file);fingerprint=dict(record.get("fingerprint",{}));sources=fingerprint.pop("sources",None)
  if sources is not None:
   sid=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest();source_sets[sid]=sources;fingerprint["source_set_sha256"]=sid
  runs.append(dict(record,fingerprint=fingerprint,method=method,record_path=str(file.relative_to(ROOT))))
 with gzip.open(A/"run_fingerprints.json.gz","wt") as stream:json.dump({"source_sets":source_sets,"runs":runs},stream)
 files={str(f.relative_to(A)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(A.rglob('*')) if f.is_file() and f.name!='artifact_sha256.json'};(A/'artifact_sha256.json').write_text(json.dumps(files,indent=2))
 print('Wrote final report and',len(files),'compact artifacts; full regression and corrected synthetic data verified.')
if __name__=='__main__':main()