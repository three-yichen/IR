# Stage 2.1 独立任务准备与首批真实结果

日期：2026-11-20

本轮按 120 分钟预算执行，结束后未运行新实验。正式实验目录为 `results/repair/final_stage2_1_r1/`，未覆盖 Stage 2 的 `final_r2`、`final_r3` 或 `final_r3c`。

## 1. 冻结与可复现性

- 代码冻结提交：`5766ed1444c7c2bb60e36253ece0945b4ea7edda`
- 代码 diff SHA256：`2239fc18b9b42b31b0b6c07b00fa6284aa379f38d118caeb18641e5be86571e6`
- 配置 SHA256：`cc9ca8b4f0ac2c38b084aab3ebc3924aacc3df90091eeaf9160cc6895b5a21a3`
- 协议：`2.1`；模型 `gpt-6-sol`，reasoning `medium`
- 预算：Codex 600 秒、测试 900 秒、arm 2,400 秒、最多 2 轮
- 检索：`scope=version`、`source=git`、`verified=true`、RRF top 10

正式运行期间没有修改实验业务代码。每个 `run.json` 中的代码提交与 SHA256 和冻结 provenance 一致。

## 2. B/E 协议边界

历史 Stage 2 的 `B-rrf-once` 在第二轮接收失败反馈，确实与 E 重叠。该历史定义没有改写，也没有重标成 E。Stage 2.1 使用 `B-rrf-blind-retry`：第二轮保留上一轮补丁，但不接收失败反馈；E 接收反馈但不追加外部检索。C 与 E 的差异因此是一次固定追加检索与纯重试。

## 3. 候选门禁

| 门禁 | 通过数 | 证据/说明 |
|---|---:|---|
| 固定顺序并排除旧 6 Bug | 15/15 | 冻结选择规则 |
| Commit 可用性 | 15/15 | mirror 中存在 |
| 权威 tree 与物化 tree 一致 | 1/15 | Django-13033 |
| Version Scope 快照 | 1/15 | 2,099 个文件 |
| 检索索引 | 1/15 | dense path coverage 0.999 |
| 结构图 | 1/15 | 36,040 nodes、148,707 edges、path coverage 1.0 |
| Docker base 负对照 | 1/15 | F2P 0/1；P2P 12 项无回归 |
| Docker Gold 正对照 | 1/15 | F2P 1/1；P2P 12 项无回归 |
| 可用于正式实验 | 1/15 | Django-13033 |

首个任务 base commit 为 `a59de6e89e8dc1f3e71c9a5a5bbceb373ea5247e`，base tree 与物化 tree 均为 `4af5159c39ab39b8659a946f3bd6a1cab3ae5e6a`。离线检索中 Gold 文件 `django/db/models/sql/compiler.py` 排第 2，Recall@10 = 1.0，MRR@10 = 0.5；本轮没有据此调参。

## 4. 正式 A/B/C/D/E 状态

| 组 | 状态 | Codex | 首轮测试 | 最终测试 | Token |
|---|---|---|---|---|---|
| A-native | COMPLETED_PASS | normal_exit | F2P 1/1；P2P 12 项无回归 | PASS | exact |
| B-rrf-blind-retry | COMPLETED_PASS* | timeout_with_patch | F2P 1/1；P2P 12 项无回归 | PASS | NA |
| C-fixed-second | COMPLETED_PASS* | timeout_with_patch | F2P 1/1；P2P 12 项无回归 | PASS | NA |
| D-selective | COMPLETED_PASS | normal_exit | F2P 1/1；P2P 12 项无回归 | PASS | exact |
| E-feedback-retry | INTERRUPTED | NA | NA | NA | NA |

\* 补丁通过测试，但 Codex 在 600 秒处被终止，不能写成正常完成。

A/B/C/D 均完成真实 Docker 测试；E 在硬截止时刚进入首轮，没有有效结果。因此当前只有一个 Bug 的 A–D 配对，不是完整五组配对。

## 5. 检索、修复与效率

| 组 | 总墙钟秒 | Codex 秒 | 测试秒 | 检索秒 | 工具调用 | 输入 Token | 缓存输入 | 输出 Token |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 225.89 | 185.74 | 18.84 | NA | 11 | 215,097 | 200,448 | 5,871 |
| B | 642.15 | 601.02 | 19.87 | 11.06 | 42 | NA | NA | NA |
| C | 641.99 | 602.26 | 19.00 | 11.06 | 35 | NA | NA | NA |
| D | 604.36 | 540.08 | 35.27 | 11.06 | 21 | 520,170 | 501,888 | 14,514 |

- Codex 超时 2 次（B、C）；测试超时 0。
- A/B/C/D 首轮和最终成功数均为 4/4；四组均未进入第二轮，因此不是困难失败案例上的效果估计。
- B/C 没有 `turn.completed`，Token 为 missing，不能记成 0。
- C/D 的补充检索调用均为 0：首轮测试通过，没有失败后二次检索。
- E 没有完成结果，不纳入成功率比较。

逐 arm 原始汇总见 `results/repair/stage2_1_r1_per_arm.csv`，完整轨迹、补丁和测试日志在 `results/repair/final_stage2_1_r1/artifacts/`。

## 6. 解释边界

本轮证明独立任务门禁、版本验证、冻结 provenance、A–D 隔离运行和超时状态区分可以实际闭环；不能据此证明 D 优于 C、E 能否解释 C 的收益，或选择性检索能带来修复收益。Gold 文件进入 Top-10 只代表检索覆盖，不等于修复因果收益。

## 7. 清理与恢复位置

截止时已停止本轮 `run_experiment`、Codex 和评测子进程，只读检查未发现遗留实验容器。没有清理其他项目或历史工作树。

下一轮先补跑本批次的 `E-feedback-retry`，再按候选固定顺序从 `django__django-14053` 完成全部门禁。所有新结果必须写入新的批次目录，不得覆盖 `final_stage2_1_r1`。

## 8. 2026-11-21 四小时轮次结果

### 8.1 批次与配对范围

| Bug | 批次目录 | 完成 arm | 完整五组配对 |
|---|---|---|---|
| `django__django-13033` | `final_stage2_1_r1/` + `final_stage2_1_r1_e1/` | A/B/C/D/E | 是 |
| `django__django-10880` | `final_stage2_1_r2/` | A/B/C/D/E | 是 |
| `django__django-12851` | `final_stage2_1_r3/` | A/B/C | 否；D 启动即中止，E 未启动 |

`13033` 的 E 沿用了 A–D 的同一任务配置和检索策略；代码 diff SHA256 与 A–D 相同，只有批次路径和 arm 列表导致 config SHA 不同。`10880` 的代码提交为 `b025755fa878101ccd8b562f311395e2e62fb8e3`，配置 SHA256 为 `3a46e17fec4236147e9844d3a4a3164e1aa3c3253014cbb8535e75acf54a121e`。`12851` 使用同一代码提交，因任务清单扩充，配置 SHA256 为 `d30df665a5ed9eb5dbb204010da596d3de05b1660bea75a9b5fcdb836c5f95fa`。各 Bug 内五组参数一致；跨 Bug 不应把配置 SHA 差异解释为算法变化。

### 8.2 修复层

两个完整配对的逐组结果：

| 组 | 首次成功 | 最终成功 | 有效配对样本 | Codex 超时 | Token 完整 |
|---|---:|---:|---:|---:|---:|
| A-native | 2/2 | 2/2 | 2 | 0 | 2/2 |
| B-rrf-blind-retry | 2/2 | 2/2 | 2 | 1 | 1/2 |
| C-fixed-second | 2/2 | 2/2 | 2 | 1 | 1/2 |
| D-selective | 2/2 | 2/2 | 2 | 0 | 2/2 |
| E-feedback-retry | 2/2 | 2/2 | 2 | 1 | 1/2 |

`13033` 的 B/C/E 都是“补丁测试通过但 Codex 在 600 秒处超时”，不能写成正常完成。两个完整配对中 C/D 的补充检索次数都是 0，因为首轮即通过；因此这些数据没有检验失败后的检索决策。

### 8.3 `django__django-12851` 的真实失败

| 组 | 首次 | 最终 | Codex 状态 | F2P | P2P | 补丁 |
|---|---|---|---|---:|---:|---:|
| A | FAIL | FAIL | 两次超时，均有补丁 | 0/2 | 0（导入错误，未运行） | 2,831 B |
| B | FAIL | FAIL | 首轮正常，第二轮超时 | 0/2 | 0（导入错误，未运行） | 2,831 B |
| C | FAIL | FAIL | 首轮正常，第二轮超时 | 0/2 | 0（导入错误，未运行） | 2,831 B |

三次完整 arm 的测试错误相同：`tests/template_tests/syntax_tests/test_if_equal.py` 导入 `IfEqualNode` 失败，因为智能体从 `django/template/defaulttags.py` 删除了该类。第一次测试在收集阶段就中止，所以 P2P 没有实际运行；不能把 `p2p_ran=0` 解释为“没有回归”。

B 首轮归因为 `PATCH_ERROR`，置信度 0.85，证据包括补丁改写的文件和 `IfEqualNode` 导入错误，这与轨迹一致。A 首轮归因却为 `RETRIEVAL_GAP`，置信度 0.82，并把“未生成源码补丁”作为证据；实际 A 已生成 2,831 字节补丁。这是归因器应当修复的真实错误。

C 首轮失败后确实执行一次固定补充检索，耗时 10.75 秒。补充结果新增 7 个路径：

- `django/template/base.py`
- `django/template/engine.py`
- `django/template/loader_tags.py`
- `tests/template_tests/syntax_tests/test_include.py`
- `tests/template_tests/syntax_tests/i18n/test_translate.py`
- `tests/template_tests/tests.py`
- `tests/template_tests/test_custom.py`

新增路径中没有新的 Gold 文件；Gold 文件 `django/template/defaulttags.py` 初始已排第 2。第二轮仍然输出同一个 2,831 字节补丁并失败。没有观察到新增代码证据改变了补丁，因此这次数据支持“检索已覆盖、问题是补丁实现错误”，但不支持二次检索带来收益。

### 8.4 检索层

| Bug | Gold 排名 | Recall@1 | Recall@5 | Recall@10 | MRR@10 | 初始检索秒 |
|---|---:|---:|---:|---:|---:|---:|
| `django__django-13033` | 2 | 0.0 | 1.0 | 1.0 | 0.500 | 11.06 |
| `django__django-10880` | 3 | 0.0 | 1.0 | 1.0 | 0.333 | 12.39 |
| `django__django-12851` | 2 | 0.0 | 1.0 | 1.0 | 0.500 | 7.57 |

三次正式 Bug 的初始检索均为 `scope=version`、`source=git`、`verified=true`。完整逐 arm 数据见 `results/repair/stage2_1_all_retrieval.csv`。

### 8.5 效率层

两个完整五组配对的均值：

| 组 | 平均墙钟秒 | 平均 Codex 秒 | 平均测试秒 | 检索次数/任务 | 输入 Token | 输出 Token |
|---|---:|---:|---:|---:|---|---|
| A | 297.62 | 253.14 | 20.86 | 0 | 673,977 exact | 14,476 exact |
| B | 483.15 | 438.97 | 20.00 | 1 | NA（一组缺失） | NA（一组缺失） |
| C | 482.21 | 438.81 | 19.89 | 1 | NA（一组缺失） | NA（一组缺失） |
| D | 572.25 | 513.77 | 28.67 | 1 | 1,560,782 exact | 27,972 exact |
| E | 566.14 | 512.14 | 20.36 | 1 | NA（一组缺失） | NA（一组缺失） |

完整配对共 10 个 arm，3 个因 `turn.completed` 缺失而只能记 token missing；7 个为 exact。`10880` 正式运行时有准备任务并行，墙钟与 Token 可能受资源竞争影响，不能用于细粒度效率结论。`12851` 的 A/B/C 都至少有一轮缺失 token usage，最终 arm 级 Token 均只能记 missing。

### 8.6 可下的结论和不能下的结论

- 能确认：隔离运行、Docker F2P/P2P、Version Scope、固定补充检索、超时与补丁分离、轨迹和原始测试日志都能真实落盘。
- 能确认：在 `12851` 中初始检索已覆盖 Gold 文件，固定二次检索也执行，但补丁错误没有因此修复。
- 不能确认：IR 已提高修复成功率。两个完整配对都是首轮成功，没有 A 失败而 B–E 成功的配对。
- 不能确认：D 优于 C 或 E。`12851` 的 D/E 未完成，且已有完整配对中 D 的补充检索没有触发。
- 不能把 R@10=1.0 当成修复成功，也不能把超时前补丁通过测试写成 Codex 正常完成。

### 8.7 清理与恢复

本轮只终止自己的 `run_experiment`、`feedback.repair`、`feedback.evaluate` 和对应 Codex 子进程；没有停止或删除其他项目的容器。`12851` 的 D 轨迹保留在 `.scratch/stage2_1_r3/.../D-selective/attempt-1/`，但没有 `run.json` 和最终测试，不能计为 arm。下一轮从 `final_stage2_1_r3` 新建 D/E 批次开始。
