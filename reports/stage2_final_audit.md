# Stage 2 Final Audit — Targeted Remediation and Freeze

状态：**FROZEN_FINAL**。本轮只复用已有补丁并补做必要评测，没有重新运行完整
110 Arm，没有修改算法、Prompt、检索权重、模型或调用预算，也没有新增案例。

## 1. 最终结论

原始 22 案例 × 5 方法 = 110 Arm 全部保留。原始记录、评分修正和四个定向补跑
分别保存，不覆盖历史。最终有效结果为：

| 口径 | 成功 | 失败 | 成功率 | 首轮成功 |
|---|---:|---:|---:|---:|
| 原始严格结果 | 70 | 40 | 63.64% | 59/110 |
| 仅修正 Sphinx-8593 评分假阴性 | 75 | 35 | 68.18% | 64/110 |
| 再处理 4 个基础设施 Arm | **78** | **32** | **70.91%** | **67/110** |

最终逐方法结果：

| 方法 | 成功/案例 | 严格成功率 | 首轮成功 |
|---|---:|---:|---:|
| S23-A Native Codex | 15/22 | 68.18% | 14/22 |
| S23-B File Retrieval | 14/22 | 63.64% | 14/22 |
| S23-C File + Function | **17/22** | **77.27%** | 12/22 |
| S23-D Adaptive | 16/22 | 72.73% | **14/22** |
| S23-E Feedback Retry | 16/22 | 72.73% | 13/22 |

C 的严格成功数比 D/E 多 1 个；D 与 E 并列。C 的增量来自
`django-10880/S23-C` 定向补跑成功，D/E 没有对应的额外定向成功。
考虑到差异只有一个 Arm，而且 D 的首轮成功数最高（14）、与 E 并列最终严格成功，
本轮按既定产品决策冻结 **D 为后续 VS Code 插件默认候选**，C 和其他方法全部保留。
这不是新的算法排序研究，也不授权再调参。

## 2. 全失败案例与有效性

原始矩阵中五臂全失败案例为 5 个；修正评分和基础设施记录后最终剩 4 个。

| Bug ID | 原始 | 最终 | 有效性 | 是否剔除 | 依据 |
|---|---|---|---|---|---|
| `sphinx-doc__sphinx-8593` | 五臂失败 | **五臂成功** | VALID | 否 | 官方 tox 配置被错误覆盖，修复评分器后五补丁全部 F2P 2/2、P2P 1/1 |
| `pydata__xarray-6992` | 五臂失败 | 五臂失败 | VALID | 否 | Base 0/12，Gold 12/12，945 P2P 无回归 |
| `django__django-12851` | 五臂失败 | 五臂失败 | VALID | 否 | Base 0/2，Gold 2/2，43 P2P 无回归 |
| `sphinx-doc__sphinx-9128` | 五臂失败 | 五臂失败 | VALID | 否 | Base 0/2，Gold 2/2，42 P2P 无回归；S23-A 补跑后为真实 P2P 回归 |
| `sphinx-doc__sphinx-7501` | 五臂失败 | 五臂失败 | VALID | 否 | Base 0/1，Gold 1/1，12 P2P 无回归 |

最终分类：VALID 22、INVALID 0、INFRA_BLOCKED 0、INDETERMINATE 0。
没有任何案例达到剔除标准，因此“剔除无效案例后的调整统计”与最终 78/110 相同。
四臂全失败案例全部是有效的困难案例。

## 3. Sphinx-8593 评分修复

根因：SWE-bench 镜像的 setup commit 在 `/testbed/tox.ini` 中加入了让 pytest
输出 PASSED 行的配置；旧评分器同步宿主 Base 树时覆盖了该文件，SWE-bench
Sphinx 解析器看不到通过测试，于是将正确补丁判为 F2P 0/2 和 P2P 回归。

修复：`scripts/s23/evaluate_patch_official.py` 增加显式官方配置保护，同步源码时
跳过指定根配置文件，并记录同步前后的 SHA-256。本轮使用 `tox.ini`。五次复评中
同步前后哈希均为 `603120646e1be82dc5ca166e8d8c1a4039adfb09e5953a2e48c7e90d237ae6a7`。

| Arm | 旧判分 | 修正后 F2P | 修正后 P2P | 最终 |
|---|---|---|---|---|
| S23-A | 假阴性 | 2/2 | 1/1，无回归 | S |
| S23-B | 假阴性 | 2/2 | 1/1，无回归 | S |
| S23-C | 假阴性 | 2/2 | 1/1，无回归 | S |
| S23-D | 假阴性 | 2/2 | 1/1，无回归 | S |
| S23-E | 假阴性 | 2/2 | 1/1，无回归 | S |

补丁 SHA、日志 SHA、官方配置哈希和结果路径见
`results/stage2_final/stage2_final_remediation.json`。

## 4. 四个基础设施 Arm 的定向补跑

四项原始记录均为 Codex 在无补丁情况下超时，不能复用补丁。补跑固定原模型、
Prompt 预算 5000、软超时 480 秒、硬超时 600 秒及原 Arm 定义，每个 Run Root
独立保存。

| Arm | 尝试 | 最终 F2P | P2P | 结果 | 补丁字节 | 耗时 |
|---|---:|---|---|---|---:|---:|
| `django-10880/S23-C` | 1 | 1/1 | 55，无回归 | 成功 | 2009 | 353.11 s |
| `django-14053/S23-A` | 1 | 1/1 | 31，无回归 | 成功 | 2109 | 466.36 s |
| `matplotlib-25775/S23-B` | 1 | 7/7 | 89，无回归 | 成功 | 5246 | 756.58 s |
| `sphinx-9128/S23-A` | 2 | 2/2 | 42，`test_canonical_duplicated` 回归 | 算法失败 | 3501870 | 1275.35 s |

`sphinx-9128/S23-A` 不再是基础设施阻塞：两轮均产出了补丁，最终失败原因是补丁
破坏官方 P2P，因此保留为真实算法失败。其余 106 个 Arm 未重跑。

## 5. 最终 22 × 5 矩阵

| Bug ID | A | B | C | D | E | 成功数 |
|---|---|---|---|---|---|---:|
| astropy__astropy-13453 | S | S | S | S | S | 5 |
| django__django-16255 | S | S | S | S | S | 5 |
| matplotlib__matplotlib-25775 | F | S | F | F | S | 2 |
| pydata__xarray-6992 | F | F | F | F | F | 0 |
| pylint-dev__pylint-6386 | S | F | S | S | S | 4 |
| pytest-dev__pytest-5787 | F | F | S | S | F | 2 |
| scikit-learn__scikit-learn-13779 | S | S | S | S | S | 5 |
| sphinx-doc__sphinx-8593 | S | S | S | S | S | 5 |
| sympy__sympy-21379 | S | S | S | S | S | 5 |
| astropy__astropy-8707 | S | F | S | S | S | 4 |
| matplotlib__matplotlib-26113 | S | S | S | S | S | 5 |
| psf__requests-1142 | S | S | S | S | S | 5 |
| pydata__xarray-6721 | S | S | S | S | S | 5 |
| django__django-13033 | S | S | S | S | S | 5 |
| django__django-14053 | S | S | S | S | S | 5 |
| django__django-10880 | S | S | S | S | S | 5 |
| django__django-16408 | F | F | S | F | F | 1 |
| django__django-12851 | F | F | F | F | F | 0 |
| sphinx-doc__sphinx-9698 | S | S | S | S | S | 5 |
| sphinx-doc__sphinx-9128 | F | F | F | F | F | 0 |
| sphinx-doc__sphinx-8264 | S | S | S | S | S | 5 |
| sphinx-doc__sphinx-7501 | F | F | F | F | F | 0 |

## 6. 三层结果

### 检索质量

S23-A 不进行检索；B–E 的 22 案例结果如下：

| 方法 | File R@10 | File MRR | Function R@10 | File 注入率 | Function 注入率 | 检索均值 |
|---|---:|---:|---:|---:|---:|---:|
| S23-B | 0.6402 | 0.3952 | 0 | 0.6402 | 0 | 13.29 s |
| S23-C | 0.6591 | 0.4394 | 0.4764 | 0.6591 | 0.3939 | 14.45 s |
| S23-D | 0.6591 | 0.4394 | 0.4764 | 0.6591 | 0.3939 | 12.29 s |
| S23-E | 0.6591 | 0.4394 | 0.4764 | 0.6591 | 0.3939 | 11.95 s |

D 与 C/E 的离线排序指标相同，但本轮初始检索未触发额外补充证据；三者的检索耗时
差异不足以单独证明 D 的效率优势。

### 修复成功率

最终 C 为 17/22（77.27%），D/E 为 16/22（72.73%），A 为 15/22（68.18%），
B 为 14/22（63.64%）。D 首轮成功 14 个，高于 C 的 12 和 E 的 13。

### 运行效率与 Token

最终有效 Arm 总耗时 89,372.20 秒，均值 812.47 秒，中位 691.21 秒。
原始记录总耗时 89,836.00 秒，均值 816.69 秒，中位 723.42 秒。时间受少数
Codex 超时和一次跨 Windows Modern Standby 的 5,075 秒官方评测影响，因此只作
运行观测，不作独立效率优越性的强结论。

Token 状态：最终 160 个调用记录中，89 个 exact、71 个 missing、0 个
lower_bound；最终 162 个 attempt 目录中 exact 89、attempt 级 missing 73，
差额是原始 2 个从未启动 Codex 的 attempt。缺失值没有补零、估算或插值；
cached input 作为 input 的子集展示，没有重复累加。任何方法只要存在 missing，
其精确 Token 总量保持 `null`，同时仅报告已知 exact 调用小计。

## 7. 完整性核对

- 22 个案例和 110 个 Arm 均存在，一例一臂无缺失。
- 原始 attempt 157 个，定向补跑新增 5 个，最终共 162 个。
- 原 invocation 155 个；2 个 attempt 从未启动 Codex，2 个 attempt 有额外不同 ID
  的再次调用，原始实际 Codex 启动数为 157。
- 定向补跑新增 5 次调用，最终 invocation 记录 160，实际 Codex 启动 162。
- 没有将重复 completion 或 usage 二次累计。
- 原始 70/40 结论、原始日志和补丁保留在既有 Run Root；本轮修正使用独立输出目录。

## 8. 冻结与证据

- 最终矩阵：`results/stage2_final/stage2_final_all_arms.csv`
- 最终汇总：`results/stage2_final/stage2_final_summary.json`
- 三层指标：`results/stage2_final/stage2_final_three_layer_metrics.csv`
- 检索逐案例：`results/stage2_final/stage2_final_retrieval_quality.csv`
- 修复证据：`results/stage2_final/stage2_final_remediation.json`
- 案例有效性：`results/stage2_final/stage2_final_case_validity.csv`
- 剔除日志：`results/stage2_final/stage2_final_exclusion_log.csv`
- 修正前不可变快照：`results/stage2_final/*_pre_remediation.*`
- 复算脚本：`scripts/audit/remediate_stage2_results.py`

第二阶段到此结束。后续以 D 作为 VS Code 插件默认候选，保留 A/B/C/E 及其全部
原始记录和修正依据；不继续扩案例、不重跑完整矩阵、不开展新的算法研究。
