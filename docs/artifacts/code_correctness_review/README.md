# 代码正确性回归证据

审查基线为 `34c22ba`。见[问题与修复报告](../../CODE_CORRECTNESS_REVIEW_2026_12.md)。

- `before.log`：对精确 Git 基线重新编译后，十项反例有九项失败，KNN 并集检查通过。
- `after.log`：修复后的同类十项检查全部通过。
- `ctest.log`：完整测试集结果。
- `scene_checks.json`：四个已有场景（14、21、67、100）、三个种子、v4/B2-LM 共24次实际检测输出的一致性校验。记录命令、输入/accepted/程序哈希；不读取GT、不评价检出分数。
- `provenance.json`：基线源码、修复源码和可执行文件 SHA256。
- `sha256.json`：归档字节校验，文本使用 LF 保证跨平台检出后哈希稳定。

原生编译日志、完整输出和旧源码位于本地 `results/code_correctness_review`。历史分割分数属于原冻结代码，本报告没有据此声明修复后的检出率保持不变。
