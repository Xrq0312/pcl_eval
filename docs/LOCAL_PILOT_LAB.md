# 局部验证与尺度配额：第二轮算法优化

日期：2026-11-22。接续 `COMPREHENSIVE_AUDIT_2026_11.md`。

范围更新：用户已将后续运行限定为 ABC Geometry v1/v2，见 `ABC_GEOMETRY_LOCAL_PILOT.md`。
本文保留历史结果。四个旧数据集本轮生成的 `out_*` 明细已清理（1064 文件，727.74 MiB）；
evaluation.json、run.json、汇总、构建指纹及参数对照仍保留。
清单：`results/local_pilot_cleanup_manifest.json`。依赖旧预测明细的重分析命令须重新生成
预测才能执行；后续不再自动重跑这四个数据集。

## 实现和控制变量

新增两个可选阶段，均沿用 joint_opt 的法向、最终最小支持、全云重拟合、
可观测性门控、模型选择和点归属，不读取 GT，不改变既有阶段默认行为。

- `local_pilot`：全局假设仍在原随机 pilot 验证；局部假设改为在自身 kNN 邻域验证，
  排除生成该假设的最小采样点。验证点按邻域顺序确定性取样，最多 pilot_size=4096，
  不消耗额外随机数。局部所需支持为
  `max(6, floor(0.55 * min(min_points, floor(k/4)) * validation_count/k))`。
  邻域仍为 64/256/1024/4096/16384，截断至场景点数。
- 局部评分乘 `k/validation_count * global_pilot_count/N`，作为在全云 pilot 中的
  支持估计，避免直接以局部纯度和全局支持竞争。它是假设邻域验证具有代表性的启发式，
  不保证无偏；超过 4096 点的邻域使用确定性步进，存在近邻顺序偏差。
- `local_quota`：在以上机制上，为每类型全局池保留 48 个候选，为五个局部尺度各保留
  9 个候选（proposal_pool_size=96 时）。池上限合计 279，对照为 288；两者均另含
  原有 smooth-region 候选。它是按尺度配额，不是空间网格配额，也不是增加总候选预算。
- `small_min_points` 不作用于这两个阶段，最终支持仍为 80。对低于支持门槛的极小实例，
  本轮没有宣称解决；这样可以隔离候选入口变化与降低支持门槛的影响。

`out_primitives.json` 新增 `diagnostics.proposal_counts`：按 global/local_k 来源统计
attempted、invalid_sample、invalid_model、pilot_rejected、observability_rejected、
pilot_passed、pool_retained。计数只覆盖最小采样路径，smooth-region 和 adaptive_local
拟合路径仍由既有生命周期快照表示。计数不含 GT，不能把 pilot_passed 直接解释为正确候选。

## 开发集消融

固定 ABCParts manifest 的 development 20 件，288 个目标实例；seed=1337，
distance=0.02，min_points=80，global/local iterations=1800/1800。
以下 R、P、mIoU 是实例微平均，R 与 typed R 在本表相同。

| 阶段 | 检出/GT | 预测数 | R | P | mIoU | 本次秒/件 |
|---|---:|---:|---:|---:|---:|---:|
| joint_opt | 47/288 | 163 | 16.32% | 28.83% | 15.36% | 0.995 |
| local_pilot | 56/288 | 165 | 19.44% | 33.94% | 18.08% | 0.978 |
| local_quota | 56/288 | 156 | 19.44% | 35.90% | 18.08% | 0.992 |

由开发集选定 local_quota，再冻结配置进入跨数据集回归；不按跨数据集结果重调参数。
原 global_ransac 在同一开发集曾达到 R=19.79%、P=38.78%，因此本轮只是改善 joint_opt，
尚不能宣称优于该集合所有现有方法。

| 实例大小 | GT 数 | joint_opt 检出 | local_quota 检出 |
|---|---:|---:|---:|
| <=100 点 | 174 | 2 | 2 |
| 101–500 点 | 69 | 13 | 22 |
| >500 点 | 45 | 32 | 32 |

净增的 9 个检测发生在 101–500 点组；按类型汇总，平面 28→36，球 13→14，圆柱 6→6。
这支持“中小面候选入口改善”，不支持“极小面和圆柱瓶颈已经解决”。
尺度配额主要减少未匹配预测（116→100），并未增加相对 local_pilot 的检出数。

局部 k64 的 pilot_passed 从 1047 升至 1926，但更多通过不等于更多真候选。
完整计数与分层结果见 `results/local_pilot_dev20/analysis.json`。

## 验证与复现

Release 构建成功，4/4 CTest 通过。新增测试检查采样计数守恒、候选预算、局部候选保留、
最终支持门槛、固定种子标签和计数确定性，以及 CLI 阶段名往返。
重跑 joint_opt 开发 20 件，40 份 labels/models CSV 与历史基线 SHA-256 全部一致。
可执行文件及主要源码指纹见 `results/local_pilot_dev20/build_fingerprint.json`。

```powershell
cmake --build --preset release
ctest --preset release --output-on-failure
./tools/run_python.ps1 tools/run_native_ablation.py `
  --exe build-native/Release/native_primitive_fit.exe `
  --samples samples/abcparts_mini100 --results results/local_pilot_dev20 `
  --stages 'joint_opt,local_pilot,local_quota' --distance 0.02 --min-points 80 `
  --manifest datasets/abcparts_mini100_manifest.json --split development `
  --seed 1337 --skip-failure-attribution
./tools/run_python.ps1 tools/summarize_local_pilot.py `
  --results results/local_pilot_dev20 --samples samples/abcparts_mini100 `
  --baseline results/local_candidate_dev20_baseline
```

本轮批量检测关闭昂贵的离线逐候选 GT 归因；保留全部检测器生命周期快照和入口计数。
实例指标仍完整计算；需要进一步复核时可对已有 out 文件单独调用 evaluate.py 开启归因。
runner 新增 --seed、--threads 参数。复现实验需新结果目录或 --force，避免旧缓存复用。

跨数据集使用 Fit4CAD-23、SHREC-30 自动距离（--distance 0）；BAGSFit 固定前十件、
distance=0.02。均比较 joint_opt/local_quota、min_points=80，输出目录分别为
`results/local_pilot_fit4cad23`、`results/local_pilot_shrec30`、`results/local_pilot_bagsfit10`。
这些集合已有历史观察，本轮是跨域回归，不称全新盲测；未消耗 Mini80 或新审计集。

## 跨数据集结果

下表全部为实例微平均。Fit4CAD 独立顺序运行；SHREC 后段、BAGSFit 与额外种子质量
检查有并行执行，相关运行时间仅存档，不据此验收性能或宣称提速。

| 数据 | 阶段 | R | typed R | P | mIoU | 预测数 |
|---|---|---:|---:|---:|---:|---:|
| Fit4CAD-23 | joint_opt | 22.59% | 16.22% | 39.43% | 23.47% | 279 |
| Fit4CAD-23 | local_quota | 27.31% | 21.15% | 50.38% | 27.37% | 264 |
| SHREC-30 | joint_opt | 80.00% | 80.00% | 32.00% | 78.51% | 75 |
| SHREC-30 | local_quota | 80.00% | 80.00% | 31.58% | 78.73% | 76 |
| BAGSFit-10 | joint_opt | 26.17% | 21.50% | 6.35% | 31.36% | 441 |
| BAGSFit-10 | local_quota | 28.97% | 25.23% | 7.16% | 33.78% | 433 |

Fit4CAD 圆柱参数匹配数都为 44，但匹配集合不保证一致。逐匹配平均轴角为
0.7351°→0.6772°、半径相对误差为 0.0956%→0.0775%；只能作为条件误差记录。
本次独立顺序运行内部耗时为 1.209→1.226 秒/件，单次测量，未做充分预热重复。

SHREC 多出一个未匹配预测，精确率略降；圆柱 8 个匹配的条件平均轴角
0.2214°→0.2394°、半径相对误差 0.1766%→0.1857%，没有精度增益。
Fit4CAD/SHREC 的 46/60 份基线 labels/models CSV 分别与历史逐文件 SHA-256 一致。

### BAGSFit 参数退化：拒绝作为通用默认

新方案圆柱参数匹配从 11 个增至 14 个，没有丢失原有 11 个匹配。但逐匹配平均
半径相对误差从 **1.946% 升至 48.403%**，轴角从 0.541° 升至 0.877°。
特别是 `001_00018 / GT 17` 新增匹配，IoU=0.5185、RMSE=0.01273，
半径相对误差却为 **638.35%**，轴线误差 1.029（数据单位）。
低曲面残差和 IoU 达标不足以保证短弧圆柱的参数可辨识性。

为避免匹配集合变化导致误判，新增 `tools/compare_parameter_matches.py`。
仅在共同的 11 个 GT 匹配上比较，半径误差仍由 **1.946%→3.563%**，
轴角 **0.541°→0.608°**，轴线距离 **0.00378→0.00720**。
所以退化既来自新增困难实例，也存在于原本已检出的实例，不能仅用新增匹配解释。
完整逐实例记录在 `results/local_pilot_bagsfit10/parameter_comparison.json`。

```powershell
./tools/run_python.ps1 tools/compare_parameter_matches.py `
  --baseline results/local_pilot_bagsfit10/joint_opt `
  --candidate results/local_pilot_bagsfit10/local_quota `
  --output results/local_pilot_bagsfit10/parameter_comparison.json
```

## 额外随机种子

在同一开发 20 件、相同参数下，仅更换随机种子，不根据结果修改算法。
这是算法随机性检查，不增加独立数据样本量。

| seed | 方法 | R | typed R | P | mIoU |
|---|---|---:|---:|---:|---:|
| 1337 | joint_opt | 16.32% | 16.32% | 28.83% | 15.36% |
| 1337 | local_quota | 19.44% | 19.44% | 35.90% | 18.08% |
| 2027 | joint_opt | 16.67% | 16.32% | 27.59% | 15.35% |
| 2027 | local_quota | 18.40% | 18.06% | 31.74% | 17.16% |
| 3407 | joint_opt | 15.97% | 15.97% | 26.90% | 15.14% |
| 3407 | local_quota | 18.75% | 18.75% | 32.93% | 17.53% |

三个种子均改善 R、typed R、P、mIoU；R 改善为 1.74–3.12 个百分点。
三个种子的场景集合相同，不能当成 60 个独立零件做统计显著性推断。

附加种子使用 `--seed 2027` / `--seed 3407`、`--stages 'joint_opt,local_quota'`，
分别写入 `results/local_pilot_dev20_seed2027` / `results/local_pilot_dev20_seed3407`。

## 本轮决策

完成 266 次有效检测评测：开发三阶段 60 次、跨域两阶段 126 次、额外种子 80 次。
保留 `local_pilot` 和 `local_quota` 为可复现实验开关，**不改变默认算法**。
局部验证在三个开发种子和 Fit4CAD 上带来实测收益，改善 joint_opt 的中小面召回，
同时减少未匹配预测；不宣称已解决极小实例、噪声圆柱拟合或达到完整发布门槛。

对照上轮报告的门槛：<=100 点召回未提升、SHREC 精确率略降、BAGSFit 参数精度退化；
另无充分的重复运行吞吐量测量。因此不进入新的盲测集，也不将阶段设为通用推荐默认。

下一轮应把**圆柱可辨识性与事务式参数稳定性门控**放在继续放宽支持阈值之前：
比较候选初始/重拟合轴线与半径、观测弧长/半径、分半或独立验证子集的参数一致性，
失败时回滚到先前可靠模型或拒判。不得把上面的 GT 参数或样本 ID 写入门控。
以本次暴露的失败作为开发回归案例后，最终确认必须使用新的源对象留出数据。
