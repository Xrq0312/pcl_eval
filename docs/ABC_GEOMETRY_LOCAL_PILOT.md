# ABC Geometry v1/v2：局部验证与尺度配额回归

用户指定后续仅使用 `abc_geometry_v1` 和 `abc_geometry_v2`。

## 协议

- 使用既有 manifest 定义的 test15：每个版本 15 场景，1024×1024。
- 同场景对比 `joint_opt` 与 `local_quota`；seed=1337，min_points=80。
- 距离阈值是各场景 camera-space 包围盒对角线的 0.005 倍；沿用有序 pixel_map。
- 使用同一个 Release 可执行文件，逐样本顺序运行，不修改检测算法或按测试结果调参。
- v1/v2 的场景不同，各自在相同场景上比较两个算法；不能将 v1→v2 差值解释为算法收益。
- 两版本既有测试集已被查看，本轮是固定回归，不能称全新盲测；没有重跑全部 170 个分辨率样本。
- 实例 R/P/mIoU 按 GT/预测实例数微平均；另报告 typed R 和大小分层。

输入复用 `results/abc_geometry_algorithm/v1_test_samples` 和 `v2_test_samples`，
不复制原始点云。结果在 `results/abc_geometry_local_pilot/v1`、`v2`。
保留 labels/models/primitives、evaluation、运行命令和汇总，方便后续局部故障定位；
移除可由点云和标签重建的 `out_segmented.ply` 彩色预览。

## 复现

```powershell
foreach ($version in @('v1','v2')) {
  ./tools/run_python.ps1 tools/run_native_ablation.py `
    --exe build-native/Release/native_primitive_fit.exe `
    --samples "results/abc_geometry_algorithm/${version}_test_samples" `
    --results "results/abc_geometry_local_pilot/${version}" `
    --stages 'joint_opt,local_quota' --distance 0.005 --distance-relative `
    --min-points 80 --seed 1337 --skip-failure-attribution
  ./tools/run_python.ps1 tools/summarize_local_pilot.py `
    --results "results/abc_geometry_local_pilot/${version}" `
    --samples "results/abc_geometry_algorithm/${version}_test_samples" `
    --baseline "results/abc_geometry_algorithm/${version}_test_joint_opt"
}
```

本轮复用既有代码，未更换默认阶段。关闭逐候选离线 GT 归因以控制评测开销，
正式实例评测仍完整执行；候选诊断快照保留，可按需离线归因。

## 实测结果

各行只对比同版本相同 15 个场景；R、typed R、P、mIoU 均为实例微平均。

| 数据 | 方法 | GT/预测 | R | typed R | P | mIoU |
|---|---|---:|---:|---:|---:|---:|
| v1 | joint_opt | 689/225 | 7.26% | 4.50% | 22.22% | 8.84% |
| v1 | local_quota | 689/269 | 9.72% | 7.40% | 24.91% | 11.13% |

v1 检出数 50→67、类型正确检出 31→51。其中 <=100 点仍为 0/405；
101–500 点从 2/141 到 3/141，>500 点从 48/143 到 64/143。
不同于此前 ABCParts，v1 的主要收益来自 >500 点组，不能沿用“中小面问题已经解决”的结论。

v1 圆柱参数匹配数 13→21，原有 13 个全部保留。在共同匹配上，平均半径相对误差
12.0016%→12.0185%（基本持平），轴角 0.8902°→1.0947°（变差），轴线距离
0.000822→0.000675（改善）。全体匹配的平均半径误差 12.00%→12.46%，
匹配集合不同，仅作条件统计。完整结果在各版本 `analysis.json` 和 `parameter_comparison.json`。

v1 的 30 份基线 labels/models CSV 与历史 SHA-256 一致。

## 输出清理

已移除前一轮 `local_pilot_dev20`、两个额外 seed 目录、`local_pilot_fit4cad23`、
`local_pilot_shrec30`、`local_pilot_bagsfit10` 中的四类预测明细：
out_labels.csv、out_models.csv、out_primitives.json、out_segmented.ply。
共 1064 文件、727.74 MiB；保留各目录的评测结果、运行命令和汇总。
完整路径/字节清单见 `results/local_pilot_cleanup_manifest.json`。
没有删除输入数据、历史基线、ABC Geometry 生成数据或现有报告。
