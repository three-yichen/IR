# 第二阶段进度（2026-11-20 17:30 更新）

上一版（R2 批次后）归档为 `reports/stage2_progress_20261119.md`。

## 1. 当前状态

原定 6 个 Bug × 4 组 = **24 个 arm-run 全部完成**，结果落在 R2 / R3 / R3c / R3d 四个批次目录，互不覆盖。

| 项目 | 状态 |
|---|---|
| 6 × 4 矩阵 | 完成（24/24） |
| 源码树门禁 | 完成，6/6 `tree_matches_commit=true`（mirror 真实 tree） |
| 检索 scope 核验 | 完成，24/24 `scope=version`、`source=git`、`verified=true` |
| 汇总 | 完成，`results/repair/stage2_{summary,per_bug,retrieval}.*` 为 6 Bug 合并结果 |
| 失败反馈真实样本 | 8 例（sphinx ×4、sympy-23262 ×4），已逐例记录 |
| Gold 环境核验 | sphinx-9229 应用 Gold Patch 后 `resolved=true` |
| 样本扩展（P2） | 未做，原因见 §5 |

## 2. 本轮修复的工程缺陷

| 缺陷 | 触发场景 | 修复 | 提交 |
|---|---|---|---|
| `git diff` 按 UTF-8 解码，遇非 UTF-8 文件崩溃，补丁丢失 | sphinx B 第 2 轮 | `repair.git()` 改为字节读取 + `errors="replace"`；新增非 UTF-8 回归测试 | `a2c2c84` |
| `Decision` dataclass 被当映射展开 | 任何 C/D 组首次失败 | 统一 `to_dict()`；新增固定二次检索路径测试 | `69a4168` |
| `decide_selective` 只接受 dataclass，实参是 dict | 任何 D 组首次失败 | 入口归一化；新增 dict 归因测试 | `e21abff` |

另外新增 `run_experiment --arms`（按 arm 续跑）与“合并写 `<qid>.json`”（重跑不覆盖已有行）。

## 3. 结果快照

| Bug | A | B | C | D |
|---|---|---|---|---|
| 14311 | PASS | PASS | PASS | PASS |
| 16315 | PASS* | PASS* | PASS | PASS* |
| 16560 | PASS | PASS | PASS | PASS |
| sphinx-9229 | FAIL | FAIL | PASS* | FAIL |
| sympy-23262 | FAIL | FAIL | FAIL | FAIL |
| sympy-24213 | PASS* | PASS* | PASS* | PASS* |

`PASS*` = 补丁通过测试但 Codex 超时。组级：A 4/6、B 4/6、C 5/6、D 4/6。

## 4. 下一轮入口（若继续做实验）

1. 想确认 C 的优势是否可复现：挑选更多“native 会失败”的 Bug，而不是依赖当前 6 个（其中 4 个对四组都很容易）。
2. 归因规则需要针对“补丁只改了无关文件 / 空补丁”改进，否则 D 组会继续把检索缺口判成 UNKNOWN/PATCH_ERROR。
3. 续跑命令（同一冻结协议）：

```bash
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.run_experiment \
  --tasks scripts/repair/tasks_all.json --qids <QID> --arms <ARM...> \
  --workers 1 --codex-timeout 600 --test-timeout 900 --arm-budget 2400 --max-attempts 2 \
  --runs-dir /mnt/f/IR/IR/.scratch/stage2_rX --results-dir /mnt/f/IR/IR/results/repair/final_rX

/home/three/ir-work/venvs/swerank/bin/python .scratch/tmp/merge_batches.py   # 合并各批次为 6×4 表
```

## 5. 为什么没有扩大样本（P2）

`/home/three/ir-work/feedback/repos/manifest.json` 只有 6 个快照，每个快照只挂 1 个 qid；新增 Bug 需要新建快照目录与其索引（dense 编码），属于本轮明确排除的“重建索引/重复编码”，且会破坏四组检索条件的一致性。因此本轮不扩展到第 7 个 Bug，留待下一阶段用新的任务集重做。

## 6. 已知风险

- 24 组里有 8 组是“补丁通过但 Codex 超时”、7 组是“超时且失败”，600 s 上限偏紧，成功率与耗时数据都受其影响。
- sphinx 的 C 成功与 D 失败均基于单个 Bug，归因与二次检索的差异不能外推。
- Token 仅覆盖 2–3 个 Bug/组，组级合计为缺失。
