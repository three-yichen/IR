# 第二阶段正式实验记录（R2 批次）

日期：2026-11-19 19:36–21:06（Asia/Shanghai）。工作树 `.scratch/stage2_r2/`，结果 `results/repair/final_r2/`。上一版（11-18，只有无效的 commit-scope 冒烟）已归档为 `reports/stage2_experiment_20261118.md`。

## 1. 代码冻结与可复现性

- Git 基线：`95a993a6ad34a372a3b50546eaea15ece428c7c1`。本轮实验跑在未提交工作区上，实验结束后再统一提交。
- 代码指纹：8 个 stage-2 代码文件的 SHA256 见 `results/repair/final_r2/code_fingerprint.json`。
- 每个 `run.json` 新增 `provenance`：`code_git_sha`、`code_diff_sha256`（含未跟踪文件内容）、`config_sha256`、模型、预算、检索参数；批次级副本见 `results/repair/final_r2/provenance.json`。
- 已知限制：`code_diff_sha256` 把未跟踪的实验产物也算进去，所以 14311 与 16315 两个批次的值不同；判断“代码是否同一版本”应以 `code_fingerprint.json` 为准。

## 2. 实验协议（四组完全相同）

| 项目 | 值 |
|---|---|
| 模型 / 推理强度 | `gpt-6-sol` / medium |
| 单次 Codex 超时 | 600 s |
| 评测超时 / 每组墙钟预算 | 900 s / 2400 s |
| 最大修复轮数 / 最大补充检索 | 2 / 1 |
| 检索 | `method=fuse`，`scope=version`，top-k 10，expand 10，hops 1，depth 200 |
| 测试环境 | Docker `--rm --network none --cpus 2 --memory 3g --pids-limit 256`；测试补丁只打在评测副本，测试文件从 base tree 恢复 |
| A / B / C / D | 原生 Codex / 一次 RRF / 失败后固定二次检索 / 归因驱动选择性检索 |

源码树门禁：`results/eval/stage2_source_trees.csv` 6/6 任务 `tree_matches_commit=true`，参考值全部取自 mirror 里的真实 commit tree（`expected_source=mirror-commit-tree`）。

## 3. 结果矩阵

| Bug | A | B | C | D |
|---|---|---|---|---|
| django__django-14311 | COMPLETED_PASS | COMPLETED_PASS | COMPLETED_PASS | COMPLETED_PASS |
| django__django-16315 | COMPLETED_PASS（Codex 触达 600 s 超时，补丁仍通过测试） | COMPLETED_PASS（同上） | COMPLETED_PASS | 见 §3.3 |

### 3.1 django__django-14311（base `5a8e8f80`，tree `d59a000c`）

| 组 | pass@1 | F2P | P2P | 回归 | 墙钟 s | Codex s | 评测 s | 输入 Token | 输出 Token | 检索次 / s | 超时 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 是 | 1/1 | 53 | 0 | 418.82 | 321.17 | 66.60 | 561,941 | 13,373 | 0 / – | 0 |
| B | 是 | 1/1 | 53 | 0 | 407.36 | 331.23 | 52.95 | 529,701 | 9,840 | 1 / 14.75 | 0 |
| C | 是 | 1/1 | 53 | 0 | 626.72 | 477.21 | 129.64 | 798,666 | 19,738 | 1 / 14.75 | 0 |
| D | 是 | 1/1 | 53 | 0 | 348.10 | 283.32 | 37.14 | 311,255 | 7,798 | 1 / 14.75 | 0 |

检索层（四组共享同一次 version-scope RRF）：Recall@10 = 1.00，MRR@10 = 1.00（gold 1 个文件，第 1 位命中 `django/utils/autoreload.py`），耗时 14.75 s。

四组都是首轮通过，C/D 的“失败后二次检索”分支在本 Bug 上没有触发（`attempts=1`，`supplemental_added_paths=0`）。

### 3.2 django__django-16315（base `7d532985`，tree `549eeb9d`）

| 组 | pass@1 | F2P | P2P | 回归 | 墙钟 s | Codex s | 评测 s | 输入 Token | 输出 Token | 检索次 / s | 超时 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 是 | 1/1 | 40 | 0 | 659.96 | 601.43 | 22.45 | 缺失 | 缺失 | 0 / – | 1 |
| B | 是 | 1/1 | 40 | 0 | 639.57 | 600.43 | 16.83 | 缺失 | 缺失 | 1 / 14.24 | 1 |
| C | 是 | 1/1 | 40 | 0 | 597.23 | 517.15 | 51.03 | 954,373 | 18,196 | 1 / 14.24 | 0 |
| D | 是 | 1/1 | 40 | 0 | 697.94 | 601.04 | 47.86 | 缺失 | 缺失 | 1 / 14.24 | 1 |

检索层：Recall@10 = 0.50（gold 2 个文件，命中 1 个，rank 7），MRR@10 = 0.143，耗时 14.24 s。

A/B/D 三组的 Codex 进程触达 600 s 超时被终止，但终止前补丁已写出，评测在隔离副本里真实执行并通过。按协议计为“成功但超时”；Token 因缺少 `turn.completed` 事件记为缺失，不写 0。

### 3.3 16315 / D 组

于 21:05:59 完成并通过（首轮成功，F2P 1/1，P2P 40 项 0 回归，Codex 触达 600 s 超时）。16315 四组因此完整。

## 4. 汇总（截至可统计的样本）

| 组 | 样本数 | 首轮成功 | 最终成功 | 平均墙钟 s | Codex 调用 | 超时 | 输入 Token | 输出 Token | Token 状态 |
|---|---|---|---|---|---|---|---|---|---|
| A | 2 | 2 | 2 | 539.39 | 2 | 1 | – | – | 缺失 |
| B | 2 | 2 | 2 | 523.47 | 2 | 1 | – | – | 缺失 |
| C | 2 | 2 | 2 | 611.98 | 2 | 0 | 1,753,039 | 37,934 | 完整 |
| D | 2 | 2 | 2 | 523.02 | 2 | 1 | – | – | 缺失 |

## 5. 结论

1. 两个 Bug 已完成的所有组都通过，**没有观察到 IR 提高成功率**。
2. **选择性检索是否优于固定二次检索：暂无证据。** 两个 Bug 都是首轮成功，C/D 的二次检索分支一次都没有真实触发。
3. 失败归因模块的真实样本覆盖仍为 0：本轮没有产生“首轮失败 → 归因 → 决策”的轨迹，四类归因只有单测证据。
4. 可以确认的是：version scope 下四组协议完全可比，真实 Docker 测试与补丁采集都可用；成功率没有区分度是因为任务对 Codex 偏简单。

## 6. 批次结束状态

- 按 90 分钟窗口收尾，未启动第三个 Bug。有效完整 Bug 数为 2（14311、16315 各四组）。
- `django__django-16560`、`sphinx-doc__sphinx-9229`、`sympy__sympy-23262`、`sympy__sympy-24213` 仍未开始。
