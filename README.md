# pcl_eval

第02/03轮统一审核见[集成报告](docs/ROUND02_ROUND03_INTEGRATION.md)、[修复版正式失败归因](docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md)及[A～I问题矩阵](docs/ROUND03_STRATEGY_MATRIX.md)。生产研究基线为 `0f64efe`；完整100场景冻结候选验收仍因数据缺失和已测退化未通过，历史分数不代表修复版无退化。

最新代码正确性审查及单独修复见[审查报告](docs/CODE_CORRECTNESS_REVIEW_2026_12.md)，包括归属/统计同步、合法事务回退、输入法向、平面采样、Graph核查及输出一致性。历史实验分数对应各自冻结提交。

项目核心是**工业高密度点云中的平面、球面、圆柱面检测与高精度几何拟合**。
现有大可见面数据用于开发回归：ABC Geometry v3 以 1–3 个大物体为主，
保留少量 4–6 物体场景，沿用 1024×1024 / 2048×2048 / 4000×5000 分辨率。
配置、完整性指标与重建命令见 [`docs/ABC_GEOMETRY_V3_LARGE_SURFACES.md`](docs/ABC_GEOMETRY_V3_LARGE_SURFACES.md)。

**项目算法流程、效果与问题总览**见
[`docs/PROJECT_ALGORITHM_SUMMARY.md`](docs/PROJECT_ALGORITHM_SUMMARY.md)，包含流程图、
v3 与 CGAL 的同输入比较、已解决问题和剩余失败案例。
当前是无需模型训练的传统几何算法；`train` 分组用于开发集选参，不涉及学习权重。
优化同时评价完整检出、支持域质量、真实几何残差和参数测量可信度；运行时间及内存作为工程约束记录。

v8 基于 `b443a69`，新增可选的固定支持几何测量接口 `v8_measurement`，保留 v4 recommended 默认和 B2-LM 分割路径。见[算法流程](docs/SURFACE_REFINE_V8_ALGORITHM.md)、[实验报告](docs/SURFACE_REFINE_V8_EXPERIMENTS.md)、[失败归因](docs/SURFACE_REFINE_V8_FAILURE_ATTRIBUTION.md)及[证据归档](docs/artifacts/surface_refine_v8/README.md)。

v7 基于 `aaa4ce4` 的独立实验见[算法流程](docs/SURFACE_REFINE_V7_ALGORITHM.md)、[实验报告](docs/SURFACE_REFINE_V7_EXPERIMENTS.md)和[参考实现与许可](docs/SURFACE_REFINE_V7_REFERENCES.md)。新增开关默认关闭，晋级结论以逐面回归和冻结验证记录为准。

v6 的算法、参数、独立消融及逐面归因见
[实验报告](docs/SURFACE_REFINE_V6_EXPERIMENTS.md)、
[算法流程](docs/SURFACE_REFINE_V6_ALGORITHM.md)和
[失败归因](docs/SURFACE_REFINE_V6_FAILURE_ATTRIBUTION.md)。
已完成旧100场景三种子回归、新来源14个CAD及2个配对高分辨率帧、1944次合成拟合与396次合成分割。
最终C1事务完整大面为149/151/150（每次167面），LM为153/154/153；
新增CAD两者同为17/18，**没有新机制稳定替代v4**，所有新开关继续作为实验保留。
论文与许可证见[参考文档](docs/SURFACE_REFINE_V6_REFERENCES.md)，证据见[精简归档](docs/artifacts/surface_refine_v6/README.md)。

历史 `surface_refine` 修复、独立消融和逐面退化见
[`docs/SURFACE_REFINE_V4_REVIEW.md`](docs/SURFACE_REFINE_V4_REVIEW.md)。
完整性优先组合在三种种子下为 **24/26、23/26、24/26**（原基线 **22/26、19/26、22/26**），
通过 `--stage surface_refine --surface-experiment recommended` 显式启用。
GT46 仍不完整，GT48 以及另一种子下的 GT46 存在覆盖退化；文档保留更稳妥的 23/20/23 配置，
旧基线和失败实验均保留，未把总分提高解释为逐面均改善。

下一轮固定候选、多模型竞争和几何拟合研究见
[`docs/SURFACE_REFINE_V5_REVIEW.md`](docs/SURFACE_REFINE_V5_REVIEW.md)，
论文数学与许可证核查见 [`docs/SURFACE_REFINE_V5_REFERENCES.md`](docs/SURFACE_REFINE_V5_REFERENCES.md)。
本轮覆盖 **100 个 ABC 场景、167 个 >=50k 可见面实例**，另有 54 份合成拟合点云。
B2-LM 在新增开发70场景从 103/118 提高到 107/118，但在独立 test15 的部分种子发生完整面交换损失，
**尚无稳定替代 v4 的新推荐流水线**；所有 v5 机制保持显式研究开关，原 `recommended` 行为不变。

独立传统几何特征实验（ASO、法向补偿低秩、点对不变量及真实数据反例）见
[`docs/GEOMETRIC_FEATURE_LAB.md`](docs/GEOMETRIC_FEATURE_LAB.md)。该实验模块不链接
生产检测核心，现有算法仍作为基线保留。

Reproducible evaluation and staged development of CPU geometric-primitive
fitting for point clouds.  The target primitives are planes, spheres and
cylinders.  The repository keeps the original published evaluation artifacts
as a frozen baseline and develops new algorithms additively.

The independent robust-candidate, multi-model competition, and point-only
cylinder-voting study is documented in
[`docs/ROBUST_CANDIDATE_LAB.md`](docs/ROBUST_CANDIDATE_LAB.md).
The reproducible ParSeNet-train-derived ABCParts-Mini100 protocol and results
are in [`docs/ABCPARTS_MINI_REPORT.md`](docs/ABCPARTS_MINI_REPORT.md).
The staged proposal-loss attribution, adaptive local candidate and selection
study is in [`docs/LOCAL_CANDIDATE_LAB.md`](docs/LOCAL_CANDIDATE_LAB.md).
The subsequent local-pilot validation and scale-quota ablation is documented in
[`docs/LOCAL_PILOT_LAB.md`](docs/LOCAL_PILOT_LAB.md). Its `local_pilot` and
`local_quota` stages are experimental and do not replace the existing defaults.
The historical v1/v2 local-pilot regression is described in
[`docs/ABC_GEOMETRY_LOCAL_PILOT.md`](docs/ABC_GEOMETRY_LOCAL_PILOT.md).

The independent ABC STEP dataset builder for ordered multi-resolution depth,
row-aligned point clouds, CAD-Face labels, and analytic plane/sphere/cylinder
ground truth is documented in
[`docs/ABC_GEOMETRY_DATASET.md`](docs/ABC_GEOMETRY_DATASET.md). It does not
modify or call the existing fitting algorithm.
The visibility-qualified, non-destructive v2 review result is summarized in
[`docs/ABC_GEOMETRY_V2_REPORT.md`](docs/ABC_GEOMETRY_V2_REPORT.md).

## Important source audit result

The upstream `main` commit (`85c50e7`) does **not** contain the C++ sources
named in `DEVELOPMENT_GUIDE.md` (`primitive_core.cpp`, `main.cpp`, tests or the
CMake project).  `worktrees/native_v28` is empty after a clean clone, and four
entries under `repos/` are gitlinks without a `.gitmodules` file.  Therefore,
the checked-in `samples/synth/synth_00/out_*` files and reports are the only
reproducible original-algorithm baseline in this clone.  See
[`docs/SOURCE_AUDIT.md`](docs/SOURCE_AUDIT.md).

New implementation work is isolated under `src/`, `include/` and `tests/`.
It must never overwrite the frozen `samples/**/out_*` artifacts.

## Local prerequisites

- Visual Studio 2022 with C++
- CMake 3.20+
- `C:\vcpkg\vcpkg\vcpkg.exe`
- vcpkg x64-windows packages: Eigen3, PCL, FLANN, nlohmann-json
- Python 3 with NumPy/SciPy for evaluation

The project always configures CMake with
`C:/vcpkg/vcpkg/scripts/buildsystems/vcpkg.cmake`.  Python entry points should
be run through `tools/run_python.ps1`; it also fixes the DLL search path for a
local Anaconda installation.

```powershell
cmake --preset windows-vcpkg
cmake --build --preset release
ctest --preset release --output-on-failure

./tools/run_python.ps1 tools/test_evaluate.py
./tools/run_python.ps1 tools/evaluate.py `
  --sample-dir samples/synth/synth_00 `
  --pred-prefix samples/synth/synth_00/out `
  --out results/frozen/synth_00.json

# Reproducible native ablation; pixel_map.txt is used automatically when present.
./tools/run_python.ps1 tools/run_native_ablation.py `
  --exe build-native/Release/native_primitive_fit.exe `
  --samples samples/bagsfit_v28 `
  --results results/native_ablation_10 `
  --stages 'global_local,joint_opt' --distance 0.02 --min-points 80 --limit 10
```

`native_primitive_fit` accepts unorganized TXT/PCD/PLY input and reuses PLY
normals when all of them are valid. For range-camera
data, `--pixel-map` optionally supplies image topology; no label or GT data is
read by the fitter. Available baseline stages are `global_ransac`,
`global_local`, and `joint_opt`. The non-default experimental stages
`adaptive_local` and `balanced_select` are documented in
[`docs/LOCAL_CANDIDATE_LAB.md`](docs/LOCAL_CANDIDATE_LAB.md); neither changes
the baseline stage paths.

For v3 large visible surfaces, `--stage surface_refine` adds physical component
separation, robust type refitting, geometry-guided support growth and guarded
fragment merging. `--repair-invalid-normals` optionally fills missing normals.
The frozen v3 protocol, development-set ablation and optional CGAL Efficient RANSAC
comparison are documented in
[`docs/V3_LARGE_SURFACE_ALGORITHM.md`](docs/V3_LARGE_SURFACE_ALGORITHM.md).
Build the comparison with `-DPCL_EVAL_WITH_CGAL=ON`, then run
`./tools/run_python.ps1 tools/run_v3_surface_comparison.py`.

## Development policy

Each algorithmic idea is introduced as a separately selectable stage and is
accepted only after a fixed-seed ablation. The current v3 priority is complete
typed recovery of large visible faces, with both coverage and purity >=95%,
plus fragmentation and contamination. Target detection at IoU 0.5, target
mIoU and cylinder parameter errors remain supporting diagnostics; runtime is
recorded and is not a method-selection objective. Dataset-specific limitations are recorded
in [`datasets/registry.json`](datasets/registry.json); missing point-level GT
must not be silently synthesized or reported as official GT.
The current measured results and their limitations are in
[`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md).
Verified dataset tiers, adapter commands and GT restrictions are in
[`docs/DATASETS.md`](docs/DATASETS.md).

