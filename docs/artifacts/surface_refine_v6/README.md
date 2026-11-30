# v6 可复核归档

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
