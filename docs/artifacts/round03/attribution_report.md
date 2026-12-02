# 离线逐面归因报告

历史前置证据；当前修复版正式归因待第02轮。

首次观察到不足不等于唯一因果起点；未知保持null。潜在解释不是排他碎片，污染不是已证明的合并操作。

| cohort | config | seed | 面记录 | 完整 | 不完整 |
|---|---|---:|---:|---:|---:|
| historical_v8_diagnosis_from_v6_lm | lm | 1337 | 14 | 0 | 14 |
| historical_v8_diagnosis_from_v6_lm | lm | 2027 | 13 | 0 | 13 |
| historical_v8_diagnosis_from_v6_lm | lm | 7331 | 14 | 0 | 14 |
| historical_v8_r2_focus | joint | 1337 | 12 | 6 | 6 |
| historical_v8_r2_focus | joint | 2027 | 12 | 6 | 6 |
| historical_v8_r2_focus | joint | 7331 | 12 | 5 | 7 |
| historical_v8_r2_focus | lm | 1337 | 12 | 6 | 6 |
| historical_v8_r2_focus | lm | 2027 | 12 | 8 | 4 |
| historical_v8_r2_focus | lm | 7331 | 12 | 6 | 6 |
| historical_v8_r2_focus | types | 1337 | 12 | 5 | 7 |
| historical_v8_r2_focus | types | 2027 | 12 | 6 | 6 |
| historical_v8_r2_focus | types | 7331 | 12 | 5 | 7 |

下表列实际最终不完整的记录；未先筛大面，主大面标识和所有记录见CSV/JSON。不同cohort不得相加当独立失败数。

| cohort/config | scene/GT | seed | 覆盖 | 纯度 | 排他碎片 | 最早观察不足 |
|---|---|---:|---:|---:|---:|---|
| historical_v8_diagnosis_from_v6_lm/lm | scene_000014/12 | 1337 | 81.4156% | 80.3755% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000014/12 | 2027 | 97.7291% | 80.5963% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000014/12 | 7331 | 86.9041% | 81.4466% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000021/7 | 1337 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000021/7 | 2027 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000021/7 | 7331 | 66.1695% | 94.7858% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000022/10 | 1337 | 62.0978% | 99.8120% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000022/10 | 2027 | 61.5657% | 99.7111% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000022/10 | 7331 | 62.1095% | 99.7722% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000041/23 | 1337 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000041/23 | 2027 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000041/23 | 7331 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000042/4 | 1337 | 4.3999% | 100.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000042/4 | 2027 | 82.8690% | 99.9978% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000042/4 | 7331 | 85.8184% | 100.0000% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000045/41 | 7331 | 86.0296% | 99.5368% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000047/3 | 1337 | 13.8566% | 99.8398% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000047/3 | 7331 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000048/29 | 1337 | 99.0380% | 84.1983% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000048/29 | 2027 | 98.9077% | 84.2177% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000048/29 | 7331 | 99.0380% | 84.1983% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000063/5 | 1337 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000063/5 | 2027 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000063/5 | 7331 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000064/11 | 1337 | 89.7782% | 98.9922% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000064/11 | 2027 | 89.7782% | 98.9922% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000064/11 | 7331 | 89.7782% | 98.9922% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000065/46 | 1337 | 100.0000% | 90.8037% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000065/48 | 1337 | 97.8088% | 84.4197% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000065/46 | 2027 | 51.1857% | 93.8678% | 3 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000065/48 | 2027 | 99.5040% | 85.1999% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000065/46 | 7331 | 100.0000% | 93.2976% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000065/48 | 7331 | 99.8708% | 84.5370% | 1 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000067/1 | 1337 | 80.6387% | 100.0000% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000069/8 | 1337 | 70.3139% | 99.5361% | 3 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000069/8 | 7331 | 69.1785% | 98.6859% | 2 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000070/4 | 1337 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000070/4 | 2027 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000070/4 | 7331 | 0.0000% | 0.0000% | 0 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000091/56 | 2027 | 29.6745% | 99.0120% | 4 | final |
| historical_v8_diagnosis_from_v6_lm/lm | scene_000100/4 | 2027 | 9.7997% | 100.0000% | 1 | final |
| historical_v8_r2_focus/joint | scene_000021/7 | 1337 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/joint | scene_000022/10 | 1337 | 62.0978% | 99.8120% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000065/46 | 1337 | 100.0000% | 90.8037% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000065/48 | 1337 | 97.8088% | 84.4197% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000067/1 | 1337 | 33.4559% | 99.9972% | 3 | initial |
| historical_v8_r2_focus/joint | scene_000069/8 | 1337 | 22.0096% | 99.9844% | 2 | initial |
| historical_v8_r2_focus/lm | scene_000021/7 | 1337 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/lm | scene_000022/10 | 1337 | 62.0978% | 99.8120% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000065/46 | 1337 | 100.0000% | 90.8037% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000065/48 | 1337 | 97.8088% | 84.4197% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000067/1 | 1337 | 80.6387% | 100.0000% | 2 | initial |
| historical_v8_r2_focus/lm | scene_000069/8 | 1337 | 70.3139% | 99.5361% | 3 | initial |
| historical_v8_r2_focus/types | scene_000021/7 | 1337 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/types | scene_000022/10 | 1337 | 60.0921% | 97.4653% | 2 | initial |
| historical_v8_r2_focus/types | scene_000065/38 | 1337 | 50.1244% | 100.0000% | 1 | surface_grow_0 |
| historical_v8_r2_focus/types | scene_000065/46 | 1337 | 100.0000% | 87.9290% | 1 | initial |
| historical_v8_r2_focus/types | scene_000065/48 | 1337 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/types | scene_000067/1 | 1337 | 88.9659% | 100.0000% | 2 | initial |
| historical_v8_r2_focus/types | scene_000069/8 | 1337 | 80.5992% | 98.8867% | 2 | initial |
| historical_v8_r2_focus/joint | scene_000021/7 | 2027 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/joint | scene_000022/10 | 2027 | 61.6563% | 99.8982% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000065/46 | 2027 | 83.6492% | 94.2332% | 2 | initial |
| historical_v8_r2_focus/joint | scene_000065/48 | 2027 | 99.5040% | 85.1999% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000067/1 | 2027 | 65.4451% | 99.9986% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000069/8 | 2027 | 18.5254% | 99.9938% | 4 | initial |
| historical_v8_r2_focus/lm | scene_000021/7 | 2027 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/lm | scene_000022/10 | 2027 | 61.5657% | 99.7111% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000065/46 | 2027 | 51.1857% | 93.8678% | 3 | initial |
| historical_v8_r2_focus/lm | scene_000065/48 | 2027 | 99.5040% | 85.1999% | 1 | initial |
| historical_v8_r2_focus/types | scene_000021/7 | 2027 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/types | scene_000022/10 | 2027 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/types | scene_000065/38 | 2027 | 50.9422% | 100.0000% | 1 | surface_grow_0 |
| historical_v8_r2_focus/types | scene_000065/46 | 2027 | 58.5669% | 88.8252% | 2 | initial |
| historical_v8_r2_focus/types | scene_000065/48 | 2027 | 99.3733% | 86.7263% | 1 | initial |
| historical_v8_r2_focus/types | scene_000069/8 | 2027 | 36.8687% | 99.0733% | 5 | initial |
| historical_v8_r2_focus/joint | scene_000021/7 | 7331 | 66.1695% | 94.7858% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000022/10 | 7331 | 62.1110% | 99.8872% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000045/41 | 7331 | 86.0296% | 99.5368% | 2 | initial |
| historical_v8_r2_focus/joint | scene_000065/46 | 7331 | 100.0000% | 93.2976% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000065/48 | 7331 | 99.8708% | 84.5370% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000067/1 | 7331 | 60.2575% | 99.9985% | 1 | initial |
| historical_v8_r2_focus/joint | scene_000069/8 | 7331 | 86.2580% | 99.9827% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000021/7 | 7331 | 66.1695% | 94.7858% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000022/10 | 7331 | 62.1095% | 99.7722% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000045/41 | 7331 | 86.0296% | 99.5368% | 2 | initial |
| historical_v8_r2_focus/lm | scene_000065/46 | 7331 | 100.0000% | 93.2976% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000065/48 | 7331 | 99.8708% | 84.5370% | 1 | initial |
| historical_v8_r2_focus/lm | scene_000069/8 | 7331 | 69.1785% | 98.6859% | 2 | initial |
| historical_v8_r2_focus/types | scene_000021/7 | 7331 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/types | scene_000022/10 | 7331 | 62.1241% | 99.2665% | 1 | initial |
| historical_v8_r2_focus/types | scene_000065/38 | 7331 | 47.3083% | 100.0000% | 1 | surface_grow_0 |
| historical_v8_r2_focus/types | scene_000065/46 | 7331 | 100.0000% | 88.0472% | 1 | initial |
| historical_v8_r2_focus/types | scene_000065/48 | 7331 | 0.0000% | 0.0000% | 0 | initial |
| historical_v8_r2_focus/types | scene_000067/1 | 7331 | 89.1723% | 100.0000% | 2 | initial |
| historical_v8_r2_focus/types | scene_000069/8 | 7331 | 82.9869% | 99.0564% | 2 | initial |

细节、恢复/再失效、候选来源/拒绝、RMSE/参数误差和缺失证据：`normalized_attribution.json.gz`、`stage_metrics.csv`、`failure_attribution.csv`。显式前后配对：`paired_faces.csv`。
