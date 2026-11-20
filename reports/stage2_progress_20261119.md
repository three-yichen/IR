# 第二阶段进度（2026-11-19 21:05 更新）

上一版进度（11-18 暂停快照）已归档为 `reports/stage2_progress_20261118.md`。

## 1. 当前状态

第二阶段**工程闭环已完成**，正式实验**部分完成**：`django__django-14311` 与 `django__django-16315` 的四组实验全部有效完成（8/8 arm）。其余 4 个 Bug 未开始。

| 项目 | 状态 |
|---|---|
| 源码树门禁（6 任务） | 完成，6/6 `tree_matches_commit=true` |
| 四组运行器 | 完成，已跑 8 个 arm（2 个 Bug） |
| 汇总器 | 完成，`--runs`/`--work-dir` 路径统一 |
| 代码冻结 | 完成，`code_fingerprint.json` + 每批次 `provenance` |
| 失败归因真实验证 | 未完成（本轮无首轮失败样本） |
| 二次检索真实触发 | 未完成（C/D 均首轮成功，分支未激活） |

## 2. 本轮修复的工程问题

1. **sympy 源码树验证**：废弃 `STAGE2_EXPECTED_FROM_HEAD` 自比较，改为从 mirror 读权威 commit tree。`sympy__sympy-23262`（`20d9aa5`）与 `sympy__sympy-24213`（`b86b9b1`）现在 `head_tree == expected_tree`，`byte_exact=true`，`expected_source=mirror-commit-tree`。此前 tree id 不一致的原因是 Windows 提取丢失 `100755` 执行位，`align_git` 用 `update-index --chmod` 修正。
2. **汇总器路径**：`summarize` 现在接受 `<results>/runs/` 与直接 runs 目录两种布局，新增 `--work-dir` 指向工作树读取检索记录；同时修掉“找不到 initial 检索文件时把 `.` 当 JSON 读”的崩溃，以及 `retrieval_seconds` 恒为空的字段 bug。
3. **可复现性**：`run_experiment` 在开跑前计算 `code_git_sha`、`code_diff_sha256`、`config_sha256`，写入每批次 `provenance.json` 与每个 `run.json`；每个 arm 结束后增量写 `<results>/runs/<qid>.json`，中断批次也能拿到已完成的行。

## 3. 结果快照

详细表格见 `reports/stage2_experiment.md`，原始数据见 `results/repair/stage2_per_bug.csv`、`stage2_retrieval.csv`、`stage2_summary.csv`、`stage2_summary.json`。

- 14311：A/B/C/D 全部 COMPLETED_PASS，首轮成功，F2P 1/1，P2P 53 项 0 回归。
- 16315：A/B/C/D 全部 COMPLETED_PASS（A/B/D 触达 600 s Codex 超时后补丁仍通过测试）。
- 检索：14311 Recall@10 1.00 / MRR 1.00；16315 Recall@10 0.50 / MRR 0.143。

## 4. 下一轮从哪继续

1. 第一步按顺序跑 `django__django-16560` → `sphinx-doc__sphinx-9229` → `sympy__sympy-23262` → `sympy__sympy-24213`，每组四 arm。
2. 若目标是回答“IR 是否帮助 Codex”，优先挑更难的 Bug：已完成的两个 Bug 全部首轮成功，天花板效应掩盖了方法差异。
3. 命令模板（与本轮一致，只换 `--qids`）：

```bash
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.run_experiment \
  --tasks scripts/repair/tasks_all.json --qids <QID> \
  --workers 1 --codex-timeout 600 --test-timeout 900 \
  --arm-budget 2400 --max-attempts 2 \
  --runs-dir /mnt/f/IR/IR/.scratch/stage2_r2 \
  --results-dir /mnt/f/IR/IR/results/repair/final_r2

/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.summarize \
  --runs results/repair/final_r2 --work-dir .scratch/stage2_r2 --out results/repair
```

4. 不要删除 `results/repair/final`（11-19 12:04 的历史 A 组）与 `.scratch/stage2_r2`；不要执行 `.scratch/tmp/bug1.sh`。

## 5. 已知风险

- 任务偏简单：已完成的两个 Bug 四/三组全部首轮成功，方法差异被天花板效应掩盖；要回答“IR 是否帮助 Codex”，需要选更难的 Bug 或增加样本。
- `code_diff_sha256` 含未跟踪产物，跨批次不完全可比，以 `code_fingerprint.json` 为准。
- 16315 的 A/B 两组的 Token 缺失（Codex 超时，无 `turn.completed` 事件），汇总时按缺失处理。
