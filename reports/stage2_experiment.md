# 第二阶段实验状态

## 结论先行

本轮没有完成可正式引用的 A/B/C/D 对比，因此不能回答“专业 IR 是否帮助 Codex”或“选择性检索是否优于固定二次检索”。现有 pilot 只用于验证闭环，不用于算法结论。

## 有效实验资产

1. 既有原型在 6 个真实 Bug 上完成首轮修复，首轮解决 4 个；该批采用 legacy commit scope 和 adaptive 检索，只作为历史工程证据。
2. 新版四组 runner 在 `django__django-14311` 上完成一次冒烟：A、B 首轮失败，经第二次修复后通过；C、D 首轮通过。该次为 legacy commit scope，`502–564s` 的组总时间包含补丁采集和 Docker 测试。
3. 正式 Version Scope 下，只完成了初始版本验证和部分 A 组调用；用户要求暂停后全部终止，故不计入正式指标。

## 为什么撤销正式批次

- 第一次发现检索默认落到了 `commit` scope，与项目的 Git 验证 Version Scope 要求不符；批次标记为 `final_aborted_commit_scope`。
- 第二次发现 `git add -A` 在 Windows 挂载盘上产生数分钟额外 I/O；批次标记为 `final_aborted_patch_capture`。
- 第三次发现即使改用 `git diff HEAD`，无事件路径时仍触发整树扫描；批次标记为 `final_aborted_diff_scan` 和 `final_aborted_empty_diff_scan`。
- 用户随后要求暂停；正在执行的正式批次标记为 `final_aborted_paused`。所有这些目录均未删除，并由 `.gitignore` 排除。

## Pilot 数值（不可用于正式比较）

| 方法 | Pass@1 | 最终成功 | 调用 Codex | 检索 | 总耗时(s) | Token |
|---|---:|---:|---:|---:|---:|---|
| A native | 0/1 | 1/1 | 2 | 0 | 564.44 | 缺失 |
| B RRF once | 0/1 | 1/1 | 2 | 1 | 520.17 | 部分缺失 |
| C fixed second | 1/1 | 1/1 | 1 | 1 | 276.52 | 缺失 |
| D selective | 1/1 | 1/1 | 1 | 1 | 251.17 | 输入 482,410 / 输出 5,898 |

四组的 Codex 进程均在 180 秒上限触发超时，但超时前已写出补丁；Docker 测试在超时后独立执行。因此即使最终测试通过，也必须同时保留“超时”状态。

## 下一轮实验要求

- 使用修正后的结构化事件补丁采集；不运行整树 diff。
- 三个任务先跑完，验证所有四组都产生完整 `run.json`。
- 再扩大样本；任何失败、超时、环境错误均保留。
- 汇总时按 `pass_at_1` 与 `final_resolved` 分开报告，Token 不可用保留为空。
