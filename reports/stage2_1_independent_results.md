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
