# Stage 2 Final Audit: S23-R2 五方案全失败案例审计与最终数据冻结

- 批次: s23-r2-20261207-222944
- 代码版本: ef062fa42ad48deb4807ad56379b44deeb82c265
- 原始结果根目录: results/repair/final_s23_r2/s23-r2-20261207-222944
- 冻结产物目录: results/stage2_final
- 审计日期: 2026-12-12
- 案例数: 22
- Arm 数: 22 x 5 = 110
- 尝试目录数: 157

本报告只读取并交叉核对原始记录。原始 22 案例、110 Arm 的 run.json、Prompt、
Patch、官方测试日志、Codex 事件和 Token 记录全部保留，未覆盖、未删除、未重跑
完整批次。为判定五个全失败案例的基准有效性，额外执行了有限的 Base/Gold 对照。

## 0. 结论摘要

原始正式结果 70 成功、40 失败，总体成功率 63.64%。五个案例被 S23-A/B/C/D/E
五种方法全部判为失败:

| Bug ID | 原始结果 | 有效性分类 | 结论 |
|---|---|---|---|
| pydata__xarray-6992 | 五臂全失败 | VALID | Base 复现，Gold 通过 F2P/P2P，保留 |
| sphinx-doc__sphinx-8593 | 五臂全失败 | INFRA_BLOCKED | 案例有效，但 R2 评分器无法解析通过的测试；保留 |
| django__django-12851 | 五臂全失败 | VALID | Base 复现，Gold 通过 F2P/P2P，保留 |
| sphinx-doc__sphinx-9128 | 五臂全失败 | VALID | Base 复现，Gold 通过 F2P/P2P，保留 |
| sphinx-doc__sphinx-7501 | 五臂全失败 | VALID | Base 复现，Gold 通过 F2P/P2P，保留 |

分类合计:

| 分类 | 数量 | 是否剔除 |
|---|---:|---|
| VALID | 4 | 否 |
| INVALID | 0 | 无 |
| INFRA_BLOCKED | 1 | 否 |
| INDETERMINATE | 0 | 否 |

因此没有任何案例达到剔除标准。调整后有效统计仍是 22 案例、110 Arm、70 成功、
40 失败、63.64%。保留原结果不变。

但审计发现一个足以影响绝对数值的数据问题: sphinx-doc__sphinx-8593 的 10 次
Attempt 在实际测试日志中全部显示 3 passed、tox 退出码 0，评分器却全部记为
F2P 0/2 并附加一个 P2P 回归。若按日志重新判分，五个实例实际均成功，统计变为
75 成功、35 失败、68.18%。C/D/E 仍并列最优；总体成功率提高 4.55 个百分点，
绝对数值必须修正。只有把 4 个基础设施阻塞 Arm 也从分母移除时，C 才以 15/21
单独高于 D/E 的 15/22，B 始终最低。

## 1. 数据来源与冻结口径

| 证据 | 用途 |
|---|---|
| results/repair/final_s23_r2/s23-r2-20261207-222944/config.json | 22 个 qid、5 个方法、超时和批次参数 |
| 同目录 results/artifacts/<qid>/<arm>/run.json | 每个 Arm 的最终 resolved、pass_at_1、attempt 和 decision |
| 同目录 runs/<qid>/<arm>/attempts/attempt-*/ | 原始 Prompt、Patch、Codex 事件、invocation.json、usage_events.jsonl、官方结果 |
| 同目录 manifest.json | 110 Arm 的冻结清单 |
| 同目录 provenance.json | 代码与配置哈希 |
| results/stage2_final/verify/ | 本轮五个全失败案例的 Base/Gold 复核结果 |
| results/eval/stage2_2b_task_gates.json | 三个 development_history 案例的历史 Docker Base/Gold 门禁 |
| /home/three/ir-work/s23/gates/<qid>/official-harness.json | 两个 development 案例的官方 harness Base/Gold 门禁 |

判定规则沿用任务定义:

- 成功: 官方 FAIL_TO_PASS 全部通过，且 PASS_TO_PASS 无回归。
- VALID: Base 复现目标 Bug，Gold 可应用，Gold 通过 F2P 和 P2P。
- INVALID: 有充分证据证明案例本身无效或测试定义根本错误，才允许剔除。
- INFRA_BLOCKED: 测试环境、镜像、执行或评分基础设施阻塞，不能据此判定案例无效。
- Codex 超时本身不是剔除理由。

## 2. 22 x 5 逐案例矩阵

S = 官方严格成功，F = 官方严格失败。矩阵直接由 110 个 run.json 生成。

| Bug ID | A | B | C | D | E | 成功数 |
|---|---|---|---|---|---|---:|
| astropy__astropy-13453 | S | S | S | S | S | 5 |
| django__django-16255 | S | S | S | S | S | 5 |
| matplotlib__matplotlib-25775 | F | F | F | F | S | 1 |
| pydata__xarray-6992 | F | F | F | F | F | 0 |
| pylint-dev__pylint-6386 | S | F | S | S | S | 4 |
| pytest-dev__pytest-5787 | F | F | S | S | F | 2 |
| scikit-learn__scikit-learn-13779 | S | S | S | S | S | 5 |
| sphinx-doc__sphinx-8593 | F | F | F | F | F | 0 |
| sympy__sympy-21379 | S | S | S | S | S | 5 |
| astropy__astropy-8707 | S | F | S | S | S | 4 |
| matplotlib__matplotlib-26113 | S | S | S | S | S | 5 |
| psf__requests-1142 | S | S | S | S | S | 5 |
| pydata__xarray-6721 | S | S | S | S | S | 5 |
| django__django-13033 | S | S | S | S | S | 5 |
| django__django-14053 | F | S | S | S | S | 4 |
| django__django-10880 | S | S | F | S | S | 4 |
| django__django-16408 | F | F | S | F | F | 1 |
| django__django-12851 | F | F | F | F | F | 0 |
| sphinx-doc__sphinx-9698 | S | S | S | S | S | 5 |
| sphinx-doc__sphinx-9128 | F | F | F | F | F | 0 |
| sphinx-doc__sphinx-8264 | S | S | S | S | S | 5 |
| sphinx-doc__sphinx-7501 | F | F | F | F | F | 0 |

五种方法全部失败的案例恰好 5 个，不是 6 个，也不是 4 个:

1. pydata__xarray-6992
2. sphinx-doc__sphinx-8593
3. django__django-12851
4. sphinx-doc__sphinx-9128
5. sphinx-doc__sphinx-7501

## 3. 五个全失败案例逐案审计

### 3.1 pydata__xarray-6992

Base/Gold 复核:

| 对照 | F2P | P2P 运行数 | P2P 回归 | 结果 |
|---|---:|---:|---:|---|
| Base | 0/12 | 945 | 0 | Bug 复现 |
| Gold | 12/12 | 945 | 0 | resolved = true |

逐臂记录:

| Arm | 首轮 | 最终 | 尝试 | 最终 patch | 最终 F2P | 最终 P2P | Codex 超时 | 失败原因 |
|---|---|---|---:|---:|---|---:|---:|---|
| S23-A | F | F | 2 | 636 B | 0/12 | 945 运行，0 回归 | 0 | 两次补丁均未通过 12 个 F2P |
| S23-B | F | F | 2 | 623 B | 0/12 | 945 运行，0 回归 | 1（含首轮硬超时） | 补丁未通过 F2P |
| S23-C | F | F | 2 | 1248 B | 0/12 | 945 运行，0 回归 | 0（末轮软超时） | 补丁未通过 F2P |
| S23-D | F | F | 2 | 1705 B | 0/12 | 945 运行，0 回归 | 0（末轮软超时） | 补丁未通过 F2P |
| S23-E | F | F | 2 | 1220496 B | 0/12 | 945 运行，0 回归 | 2 | 末轮硬超时且补丁仍不通过 F2P |

官方日志路径:

- runs/pydata__xarray-6992/S23-A/attempts/attempt-1/official/tests_official.log
- 同一模式适用于 attempt-2 及其余四个 Arm。

失败原因是真实的语义失败: reset_index、drop_convert、groupby_drops_nans 等 12 个
F2P 在五臂十次尝试中均未通过，而 945 个 P2P 全部通过。案例是有效的困难案例。

### 3.2 sphinx-doc__sphinx-8593

Base/Gold 复核:

| 对照 | F2P | P2P 运行数 | P2P 回归 | 结果 |
|---|---:|---:|---:|---|
| Base | 0/2 | 1 | 0 | Bug 复现（历史官方门禁 PASS） |
| Gold | 2/2 | 1 | 0 | resolved = true（历史官方门禁 PASS） |

关键发现: 本轮 10 次 Attempt 的官方日志全部显示测试通过，评分器却全部记失败。

| Arm | 评分器首轮 | 评分器最终 | 实际日志首轮 | 实际日志最终 |
|---|---|---|---|---|
| S23-A | 0/2 + P2P 回归 | 0/2 + P2P 回归 | 3 passed | 3 passed |
| S23-B | 0/2 + P2P 回归 | 0/2 + P2P 回归 | 3 passed | 3 passed |
| S23-C | 0/2 + P2P 回归 | 0/2 + P2P 回归 | 3 passed | 3 passed |
| S23-D | 0/2 + P2P 回归 | 0/2 + P2P 回归 | 3 passed | 3 passed |
| S23-E | 0/2 + P2P 回归 | 0/2 + P2P 回归 | 3 passed | 3 passed |

十次尝试均满足: 2 个 F2P + 1 个 P2P 全部通过，tox 显示 congratulations，
官方结果记录的进程退出码为 0。评分器却把 F2P 全记为 failure，把唯一的 P2P
记为 regression。

根因可完整定位:

1. 官方镜像的 /testbed 位于 SWE-bench 环境提交 a576ca5e9，该提交把 tox.ini 的
   pytest 命令改为带 -rA。
2. R2 的 scripts.s23.evaluate_patch_official 把宿主 Base 树整体同步进 /testbed，
   于是 tox.ini 被恢复为 Base commit 版本，丢失 -rA。
3. sphinx-doc/sphinx 使用 swebench 的 parse_log_pytest_v2，它只识别 PASSED /
   FAILED / ERROR 等行。没有 -rA 时，通过的测试不出现在摘要中。
4. get_eval_tests_report 把日志中不存在的测试视为 failure，于是任何正确补丁都
   被判为 F2P 0/2，并把 P2P 判为回归。

同一 Base/Gold 记录在 -rA 可解析的 harness 下是 Base PASS、Gold PASS。因此:

- 案例本身是 VALID，不得剔除。
- R2 对该案例的 10 次评分是系统性假阴性，属于评分基础设施阻塞，分类为
  INFRA_BLOCKED。
- 按实际日志重判，五个 Arm 首轮均成功。

复核日志:

- results/stage2_final/verify/sphinx-doc__sphinx-8593/base/tests_official.log
- results/stage2_final/verify/sphinx-doc__sphinx-8593/gold/tests_official.log

### 3.3 django__django-12851

Base/Gold 复核:

| 对照 | F2P | P2P 运行数 | P2P 回归 | 结果 |
|---|---:|---:|---:|---|
| Base | 0/2 | 43 | 0 | Bug 复现 |
| Gold | 2/2 | 43 | 0 | resolved = true |

逐臂记录:

| Arm | 首轮 | 最终 | 尝试 | 最终 patch | 最终 F2P | 最终 P2P | Codex 超时 | 失败原因 |
|---|---|---|---:|---:|---|---:|---:|---|
| S23-A | F | F | 2 | 18691 B | 0/2 | 43 运行，42 回归 | 2 | 首轮 ImportError 收集失败（官方评测跨 Standby）；次轮 KeyError 导致 42 个 P2P 回归 |
| S23-B | F | F | 2 | 3646 B | 0/2 | 43 运行，0 回归 | 1 | 首轮 ImportError；次轮 45 测试运行，2 个 F2P 失败，P2P 全过 |
| S23-C | F | F | 2 | 18382 B | 0/2 | 43 运行，42 回归 | 0 | 首轮 ImportError；次轮 KeyError ifequal，42 个 P2P 回归 |
| S23-D | F | F | 2 | 20372 B | 0/2 | 0 运行 | 0（末轮软超时） | 两轮均删除 IfEqualNode，ImportError，测试收集失败 |
| S23-E | F | F | 2 | 21640 B | 0/2 | 0 运行 | 2 | 两轮均删除 IfEqualNode，ImportError，测试收集失败 |

额外数据核对:

- S23-A attempt-1 的官方评测跨入 2026-12-08 的 5075 秒 Modern Standby 区间，
  记录为 5104.3 秒且测试未运行。该次结果不可用于效率分析。
- S23-A attempt-2 在 Standby 结束后正常执行，仍因 42 个 P2P 回归失败，Arm
  结论不受该次污染影响。
- 原始 invalid_arms.json 没有标记该官方评测，因为它只检查了 Codex 调用区间。

失败原因是真实的兼容性错误: 多数补丁删除或破坏了 IfEqualNode 及 ifequal /
ifnotequal 模板标签。案例是有效的困难案例。

### 3.4 sphinx-doc__sphinx-9128

Base/Gold 复核:

| 对照 | F2P | P2P 运行数 | P2P 回归 | 结果 |
|---|---:|---:|---:|---|
| Base | 0/2 | 42 | 0 | Bug 复现 |
| Gold | 2/2 | 42 | 0 | resolved = true |

逐臂记录:

| Arm | 首轮 | 最终 | 尝试 | 最终 patch | 最终 F2P | 最终 P2P | Codex 超时 | 失败原因 |
|---|---|---|---:|---:|---|---:|---:|---|
| S23-A | F | F | 1 | 无 | 0/0 | 0 | 0 | 外层 runner 在复制源码树时超时，Codex 从未启动 |
| S23-B | F | F | 2 | 1332 B | 2/2 | 42 运行，1 回归 | 0 | F2P 全过但破坏 test_canonical_duplicated |
| S23-C | F | F | 2 | 953 B | 2/2 | 42 运行，1 回归 | 0 | 第二轮 F2P 全过但同一 P2P 回归 |
| S23-D | F | F | 2 | 555 B | 1/2 | 42 运行，1 回归 | 0（首轮软超时） | F2P 仅 1/2，且同一 P2P 回归 |
| S23-E | F | F | 2 | 916 B | 0/2 | 42 运行，1 回归 | 1 | 首轮 F2P 2/2，次轮退化为 0/2，均破坏同一 P2P |

该案例展示了真实的兼容性失败: 正确修改 sphinx/domains/python.py 后 F2P 可以全过，
但会抑制重复 canonical 声明应保留的警告，导致 test_canonical_duplicated 回归。
Base 与 Gold 均通过该 P2P，说明回归来自模型补丁，不是基线缺陷。

S23-A 属于基础设施阻塞，已在 Arm 层计数为失败；不能据此把案例判为无效。

### 3.5 sphinx-doc__sphinx-7501

Base/Gold 复核:

| 对照 | F2P | P2P 运行数 | P2P 回归 | 结果 |
|---|---:|---:|---:|---|
| Base | 0/1 | 12 | 0 | Bug 复现 |
| Gold | 1/1 | 12 | 0 | resolved = true |

逐臂记录:

| Arm | 首轮 | 最终 | 尝试 | 最终 patch | 最终 F2P | 最终 P2P | Codex 超时 | 失败原因 |
|---|---|---|---:|---:|---|---:|---:|---|
| S23-A | F | F | 2 | 0 B | 0/0 | 0 | 2 | 两次均 timeout_without_patch |
| S23-B | F | F | 2 | 0 B | 0/0 | 0 | 2 | 两次均 timeout_without_patch |
| S23-C | F | F | 2 | 782 B | 0/1 | 12 运行，0 回归 | 1 | 补丁存在，但 glossary F2P 未通过 |
| S23-D | F | F | 2 | 0 B | 0/0 | 0 | 2 | 两次均 timeout_without_patch |
| S23-E | F | F | 2 | 0 B | 0/0 | 0 | 2 | 两次均 timeout_without_patch |

十次尝试中 8 次完全没有产生补丁，2 次有补丁但未通过唯一的 F2P。Base 复现、
Gold 修复，案例有效。Codex 超时不能作为剔除理由。

## 4. 有效性分类与证据

| Bug ID | 分类 | Base | Gold | 参考门禁 | 处理 |
|---|---|---|---|---|---|
| pydata__xarray-6992 | VALID | 0/12 F2P，945 P2P 通过 | 12/12，945 P2P 通过 | 官方 harness PASS/PASS | 保留 |
| sphinx-doc__sphinx-8593 | INFRA_BLOCKED | 0/2 F2P，P2P 通过 | 2/2，P2P 通过 | 官方 harness PASS/PASS | 保留 |
| django__django-12851 | VALID | 0/2 F2P，43 P2P 通过 | 2/2，43 P2P 通过 | Stage 2.2 Docker PASS/PASS | 保留 |
| sphinx-doc__sphinx-9128 | VALID | 0/2 F2P，42 P2P 通过 | 2/2，42 P2P 通过 | Stage 2.2 Docker PASS/PASS | 保留 |
| sphinx-doc__sphinx-7501 | VALID | 0/1 F2P，12 P2P 通过 | 1/1，12 P2P 通过 | Stage 2.2 Docker PASS/PASS | 保留 |

没有案例满足 INVALID 的定义。Issue 与代码一致，Base 均能复现，Gold 均能应用并
通过 F2P/P2P，测试环境可用。8593 的问题是评分管道，不是案例本身。

## 5. 剔除决定与调整统计

由于 INVALID 数量为 0，调整后统计与原统计相同:

| 方法 | 成功 | 失败 | 成功率 |
|---|---:|---:|---:|
| S23-A Native Codex | 13 | 9 | 59.09% |
| S23-B File Retrieval | 12 | 10 | 54.55% |
| S23-C File + Function | 15 | 7 | 68.18% |
| S23-D Adaptive | 15 | 7 | 68.18% |
| S23-E Feedback Retry | 15 | 7 | 68.18% |
| 合计 | 70 | 40 | 63.64% |

首轮成功 59/110。剔除日志中无 INVALID 案例，因此没有案例被移除。

## 6. 敏感性分析

| 情景 | 样本 Arm | 成功 | 成功率 | 说明 |
|---|---:|---:|---:|---|
| 原始正式结果 | 110 | 70 | 63.64% | 冻结值 |
| 剔除 INVALID 案例 | 110 | 70 | 63.64% | 没有 INVALID，结论不变 |
| 按 8593 日志修正评分 | 110 | 75 | 68.18% | 10 次假阴性改为 5 个首轮成功 |
| 剔除 4 个基础设施阻塞 Arm（原始评分） | 106 | 70 | 66.04% | 10880/C、14053/A、25775/B、9128/A |
| 剔除 Standby 重叠 Arm（原始评分） | 109 | 70 | 64.22% | 仅 12851/A 的官方评测与 Standby 重叠 |
| 使用旧 invalid_arms.json 的 17 Arm 标记 | 93 | 63 | 67.74% | 该标记已过期，仅供追溯，不可用于最终统计 |
| 修正 8593 评分并剔除 4 个基础设施 Arm | 106 | 75 | 70.75% | 组合情景 |

前六行各自独立计算，不叠加；最后一行是修正评分与基础设施剔除的组合情景。

按方法看，五个主要情景:

| 情景 | A | B | C | D | E |
|---|---:|---:|---:|---:|---:|
| 原始/剔除 INVALID | 13/22 | 12/22 | 15/22 | 15/22 | 15/22 |
| 8593 日志修正 | 14/22 | 13/22 | 16/22 | 16/22 | 16/22 |
| 剔除 4 个基础设施 Arm | 13/20 | 12/21 | 15/21 | 15/22 | 15/22 |
| 剔除最终 Standby 重叠 Arm | 13/21 | 12/22 | 15/22 | 15/22 | 15/22 |
| 修正评分并剔除 4 个基础设施 Arm | 14/20 | 13/21 | 16/21 | 16/22 | 16/22 |

原始评分、8593 修正和 Standby 剔除情景中 C、D、E 三方并列最优，A 次之，B 最低。
一旦移除 4 个基础设施阻塞 Arm，C 的不可评估 Arm 被剔除，C 变为 15/21（71.43%），
单独高于 D/E 的 15/22（68.18%）；组合情景同样为 C 单独最高。也就是说，B 始终
最低、A 从未反超 C/D/E，但 C 与 D/E 的并列关系取决于是否保留基础设施阻塞 Arm。
8593 修正本身只改变绝对成功率，不改变任何一方的相对名次。

## 7. 全量数据核对

### 7.1 完整性

| 检查 | 结果 |
|---|---|
| 22 个案例 | 完整 |
| 5 x 22 = 110 个 Arm | 完整，无缺失 run.json |
| 70 成功 / 40 失败 | 与 110 个 run.json 逐条一致 |
| 157 个 attempt 目录 | 完整保留 |
| 155 个 invocation.json | 与 Token 汇总的 calls = 155 一致 |
| 每个 Arm 至少 1 次 Attempt | 是 |
| 每个成功 Arm 的最终官方结果 resolved | 是 |
| 每个失败 Arm 的最终官方结果 resolved = false | 是 |
| F2P/P2P 矛盾 | 0 |

### 7.2 首轮与最终成功

首轮成功 59/110，最终 70/110。按方法:

| 方法 | 首轮成功 | 最终成功 | 最终成功率 |
|---|---:|---:|---:|
| S23-A | 12 | 13 | 59.09% |
| S23-B | 12 | 12 | 54.55% |
| S23-C | 10 | 15 | 68.18% |
| S23-D | 13 | 15 | 68.18% |
| S23-E | 12 | 15 | 68.18% |

8593 修正后首轮为 64/110，最终 75/110。

### 7.3 耗时

原始 110 Arm 墙钟时间:

| 指标 | 数值 |
|---|---:|
| 总耗时 | 89836.00 秒（24.95 小时） |
| 平均耗时 | 816.69 秒 |
| 中位耗时 | 723.42 秒 |

按方法:

| 方法 | 总耗时 | 平均 | 中位 |
|---|---:|---:|---:|
| S23-A | 21615.87 s | 982.54 s | 677.45 s |
| S23-B | 17494.63 s | 795.21 s | 796.88 s |
| S23-C | 16858.93 s | 766.32 s | 710.19 s |
| S23-D | 15990.48 s | 726.84 s | 667.21 s |
| S23-E | 17876.09 s | 812.55 s | 729.63 s |

剔除唯一在最终记录中与 Standby 重叠的 12851/A 后: 83457.52 秒，平均 765.67 秒，
中位 711.52 秒，样本 109 Arm。

耗时不是可靠性结论的依据: 600 秒硬超时、外层 runner 超时和 Standby 时间跳变都会
计入 Arm 墙钟时间。

### 7.4 Token 精确记录、lower_bound 与 missing

155 个 invocation 中:

| 项目 | 数量 |
|---|---:|
| 精确 Token 调用 | 86 |
| 缺失 Token 调用 | 69 |
| lower_bound 调用 | 0 |
| 合计 | 155 |

按方法:

| 方法 | 调用 | 精确 | 缺失 | lower_bound |
|---|---:|---:|---:|---:|
| S23-A | 28 | 15 | 13 | 0 |
| S23-B | 31 | 17 | 14 | 0 |
| S23-C | 33 | 23 | 10 | 0 |
| S23-D | 31 | 17 | 14 | 0 |
| S23-E | 32 | 14 | 18 | 0 |

每个方法都至少有一个缺失调用，所以 usage_by_method.json 中五个方法的总 Token
都是 null、token_value_kind = missing。这是正确的保守处理，未用零填充、未推测。

仅对精确调用求和（不能当作方法总成本）:

| 方法 | 精确调用 | input | cached | output | input+output |
|---|---:|---:|---:|---:|---:|
| S23-A | 15 | 7232918 | 6655136 | 150039 | 7382957 |
| S23-B | 17 | 7299255 | 6670477 | 164447 | 7463702 |
| S23-C | 23 | 12431753 | 11239631 | 235353 | 12667106 |
| S23-D | 17 | 9947330 | 9122682 | 188706 | 10136036 |
| S23-E | 14 | 9201769 | 8530708 | 147095 | 9348864 |

由于缺失 69 次调用，上表不能用于比较方法成本。C 的精确样本最多，因此其数值
看起来最高，这主要是采集覆盖率差异，不是成本结论。

### 7.5 157 次尝试与 155 次 Token 统计的 2 次差异

已逐条核对，差异不是丢失成功记录，也不是重复累计:

- 157 个 attempt 目录中，155 个包含 invocation.json。
- 2 个 attempt 从未启动 Codex: django__django-14053/S23-A/attempt-1 和
  sphinx-doc__sphinx-9128/S23-A/attempt-1。两者只有 runner_error.json，外层
  subprocess 在复制源码树时超时，退出码为 null。它们没有 Codex 调用，所以没有
  invocation.json。
- 另有 2 个 attempt 在同一 attempt 目录内各执行了两次 Codex: 
  django__django-16255/S23-D/attempt-1 和 sympy__sympy-21379/S23-A/attempt-1。
  两者 usage_events.jsonl 各有 2 条不同的 invocation_id，invocation.json 只保留
  第二次。这两个 Arm 最终均成功。
- 因此实际 Codex 启动次数为 155 + 2 = 157，而 Token 汇总的 calls = 155 是
  invocation.json 数。2 次差异来自这两个 attempt 内的重调用，不是两例从未启动的
  attempt，也不是重复 completion 被累加。

### 7.6 重复 completion 与缓存 Token

| 检查 | 结果 |
|---|---|
| 同一 invocation_id 出现多次 completion | 0 |
| 多记录 attempt | 2 |
| 多记录原因 | 同一 attempt 内两次不同 invocation_id，属于队列恢复后的重调用 |
| 多记录的 Token 处理 | 两条记录均保留，但该 attempt 整体标为 missing，未相加 |
| cached_input_tokens > input_tokens | 0 |
| total_tokens 计算 | input_tokens + output_tokens |
| cached 是否重复加入总量 | 否；cached 是 input 的子集，只单独记录 |
| 用零替换缺失 Usage | 0 |

usage_events.jsonl 共有 90 条记录，覆盖 88 个 attempt；其中 2 个 attempt 各有 2 条。
Token 汇总对这两个 attempt 采取保守策略: 不把可能累计的两条记录相加，而是标为
missing。这是正确的，也意味着这两次重调用的 Token 没有进入精确总量。

### 7.7 Standby 标记的时效性

原始 invalid_arms.json 标记了 17 个 Arm / 18 次调用，但该文件已不能对应最终
持久记录:

- 18 条 Standby 记录中的 invocation_id 与最终 attempt 目录全部不同。
- 用同一份 manifest.json 与同一组 Standby 区间重新计算，最终记录中受影响调用为 0。
- 最终记录里唯一的 Standby 重叠是 django__django-12851/S23-A/attempt-1 的官方
  评测，重叠 5075 秒；它不是 Codex 调用，原审计没有覆盖官方评测区间。

因此 invalid_arms.json 只能作为历史审计快照保留，不能用于剔除最终 17 个 Arm。
报告中的敏感性分析同时给出旧标记结果，便于追溯，但最终统计采用重算结果。

## 8. 是否存在足以影响研究结论的数据问题

有，但影响范围已可界定:

1. sphinx-doc__sphinx-8593 的 5 个 Arm 是评分假阴性，不是算法失败。修正后总体
   从 70/110 提高到 75/110，C/D/E 仍并列最优，A 次之，B 最低，排序不变。
2. invalid_arms.json 已过期，若按它删除 17 个 Arm，会错误地把可复核的最终结果
   移出统计，并显著改变 A/B/E 的分母。不得在最终统计中使用该剔除。
3. 4 个 Arm 的最终记录没有 repair.json，属于基础设施阻塞，却被计为算法失败。
   原始统计因此是 A 13/22、B 12/22、C 15/22；若只移除这 4 个不可评估 Arm，
   则为 A 13/20、B 12/21、C 15/21。敏感性分析据此给出 66.04%。
4. Token 精确总量无法对方法作成本比较，因为 69 次调用缺失 Usage。任何把现有
   精确子集当成完整方法成本的做法都会误导。

上述问题不推翻“方法层面的相对排序”，但足以改变绝对成功率、成本比较与单个案例
的失败归因。最终报告必须同时保留原始 70/110 和修正后的 75/110。

## 9. 最终数据文件

本轮生成:

1. reports/stage2_final_audit.md（本报告）
2. results/stage2_final/stage2_final_case_validity.csv
3. results/stage2_final/stage2_final_all_arms.csv
4. results/stage2_final/stage2_final_summary.json
5. results/stage2_final/stage2_final_exclusion_log.csv

审计代码:

- scripts/audit/stage2_final_audit.py
- scripts/audit/verify_case_validity.py
- scripts/audit/collect_reference_gates.py

有限复核证据:

- results/stage2_final/verify/case_validity_evidence.json
- results/stage2_final/verify/reference_gates.json
- results/stage2_final/verify/<qid>/base/result.json
- results/stage2_final/verify/<qid>/gold/result.json

## 10. 直接回答

- 五种方法全部失败的案例: 5 个。
- 其中真正有效的困难案例: 4 个按正常测量有效的 VALID，另有 1 个案例本身 VALID
  但本轮评分被基础设施阻塞。
- 属于无效基准案例: 0 个。
- 属于基础设施问题: 1 个案例（sphinx-doc__sphinx-8593 的评分管道），以及 4 个
  Arm 级基础设施阻塞。
- 最终有效案例: 仍为 22 个，没有任何案例达到剔除标准。
- 调整后五方法成功率: 与原始一致，A 59.09%、B 54.55%、C/D/E 68.18%。
- C/D/E 的相对表现: 原始与修正评分下均并列 68.18% / 72.73%；若同时移除 4 个
  基础设施阻塞 Arm，C 为 71.43%，单独高于 D/E 的 68.18%。B 在所有情景最低，
  A 未反超 C/D/E。
- 数据问题是否改变结论: 改变绝对数值、8593 的失败归因，以及 C 与 D/E 在基础设施
  敏感性情景下的并列关系；不改变 B 最低、A 未反超 C/D/E 的基本结论。
