# Stage 2.1 进度报告

日期：2026-11-20
起始基线：`45cdd80c7687fa388238c92c4d8f77e724e4f631`
本轮原则：保留 Stage 2 的 24 个 A/B/C/D 结果，不覆盖历史目录；旧 6 个 Bug 只作开发与回放；不启动新的 Codex 修复实验。

## 1. 当前完成度

| 工作项 | 状态 | 证据 |
|---|---|---|
| 真实失败轨迹重建 | 完成 | `reports/stage2_failure_analysis.md` |
| 失败画像 `FailureProfile` | 实现并测试 | `scripts/repair/profile.py` |
| 四类归因 v2 | 实现并测试 | `scripts/repair/attribution.py` |
| 类别判断与动作分离 | 实现并测试 | `scripts/repair/control.py` |
| 真实轨迹回放 | 完成 | 8 个首轮失败案例，`tests/test_repair_control.py` |
| Token / 补丁超时状态采集 | 实现并测试 | `scripts/feedback/repair.py`、`scripts/repair/summarize.py` |
| E 反馈重试对照 | 首轮已启动，但截至硬截止没有有效结果 | `results/repair/final_stage2_1_r1/` |
| 独立候选集 | 15 条，1 条通过全部门禁，14 条尚未完成其余门禁 | `results/repair/stage2_1_candidates.json`、`results/eval/stage2_1_task_gates.json` |
| 新任务真实实验 | 1 个 Bug；A/B/C/D 已完成，E 中断 | `results/repair/final_stage2_1_r1/` |
| 全量单元测试 | 83/83 通过 | `/home/three/ir-work/venvs/swerank/bin/python -m unittest discover -s tests -v` |

## 2. 真实失败分析结论

### Sphinx 9229

- A/B/C 首轮的 diff 主要是 `.tmp_repro`、`_pytest_tmp`、`_scratchdoc`、`_tmp_proj` 等临时文件，却被旧规则当成源码修改。
- D 首轮为空补丁，旧规则因已有初始 IR 证据和缺少 traceback 而判 UNKNOWN，没有使用剩余检索预算。
- C 第二轮改到了 `sphinx/ext/autodoc/__init__.py` 并通过 F2P，但 Codex 仍超时；二次检索没有带来 Gold 文件，新增的是不相关的 `sphinx/cmd/build.py`。
- 因此 C 的结果是失败反馈、二检索和第二尝试的组合，不能归因于“检索命中”。

### SymPy 23262

- 初始检索已经命中 `sympy/utilities/lambdify.py`。
- 四组首轮都令 F2P 通过，但均引入 `test_integral` 和 `test_double_integral` 两个 P2P 回归，错误来自补丁引入的 `scipy` eager import。
- 该失败应判 PATCH_ERROR。再检索重复正确文件没有收益。

## 3. 新归因与决策

新增的失败画像将修改分成：

- 实质源码；
- scratch/output；
- 测试文件；
- 与已有检索证据的交集；
- traceback 内已提供/未提供的文件。

同时纳入 F2P 通过状态、P2P 回归和 Codex 超时状态。空补丁、scratch-only、测试文件修改、P2P 回归等现在各有明确证据，不再只看 `patch_bytes > 0`。

动作层独立于四类判断：空或 scratch-only 工作树会使用尚未耗尽的检索预算，即使类别置信度不高；高置信检索缺口也受检索预算约束；P2P 回归和测试文件修改进入重修；环境错误进入诊断；UNKNOWN 仍保留。

开发集回放中：

- Sphinx A/B/C/D 首轮由错误的 PATCH_ERROR/UNKNOWN 改成 RETRIEVAL_GAP，都会在预算允许时选择二检索；
- SymPy 23262 A/B/C/D 由较弱的 PATCH_ERROR 0.72 改成由 P2P 回归支持的 PATCH_ERROR 0.93，继续保持只重修。

这不是独立收益。规则正是用这些失败案例设计的，下一轮必须在新任务上验证。

## 4. Token 与效率采集

审计了 `results/repair/**/codex_events.jsonl` 中 37 份轨迹：

- 37 份均有 `turn.started`；
- 只有 14 份有 `turn.completed` 和 Usage；
- 其余轨迹在行内没有可恢复的 token-count、usage 或累计计数事件；
- 当前旧记录没有把缺失值填成 0，这部分原本是正确的。

已修复和补充：

1. `codex_usage` 区分 `input_tokens`、`cached_input_tokens`、`cache_write_input_tokens`、`output_tokens`、`reasoning_output_tokens`；
2. 记录 `turn_started`、完成 turn 数、最后事件类型和 `usage_status`；
3. 全部 turn 完成时标记 `exact`；部分完成时只标记 `lower_bound`；没有任何完成 turn 时标记 `missing`；
4. `repair.json` 新增 `codex_status` 和 `patch_before_timeout`，明确“超时前已有补丁”不等于正常结束；
5. 汇总 CSV 新增 `patched_before_codex_timeout`，Token 状态区分 exact / lower_bound / missing。

无法从现有超时轨迹恢复的 Token 仍是 NA。日志中的工具调用数量不能可靠换算 Token，因此没有估算。耗时字段已经分别保留 Codex、评测、检索和 arm 总墙钟；旧记录的逐段耗时可用。

## 5. E 组对照

新增 `E-feedback-retry`：

- 收到初次 RRF 证据；
- 首轮失败后收到与 C/D 相同的真实测试反馈；
- 第二轮只重修，不执行外部二次检索；
- 最大轮数、模型、超时和预算保持一致；
- 默认 `ARMS` 仍是冻结的 A/B/C/D，E 通过 `--arms E-feedback-retry` 显式启用。

运行器已用测试确认 E 的第二轮会收到 feedback，且只记录 1 次初次检索、不调用补充检索。本轮独立批次已启动 E 的首轮，但在 120 分钟硬截止前终止，没有 `run.json` 或测试结果，因此不计为完成 arm。历史 Stage 2 的 `B-rrf-once` 仍与 E 重叠；本轮使用 `B-rrf-blind-retry`，其第二轮不接收失败反馈。

## 6. 新独立任务候选

固定规则生成了 15 条新任务：Django、Sphinx、SymPy 各 5 条，排除原 6 个开发 Bug。15/15 的 base commit 与 tree 已在本地 Git mirror 核验。

尚未完成：

- Version Scope 快照导出；
- 对应结构图；
- Docker 测试镜像与 baseline；
- F2P 在 base 上确实失败、P2P 确实通过；
- Gold Patch 环境可解性；
- Version Scope 检索覆盖检查；
- tasks 配置冻结。

这些任务目前只是候选，不允许直接进入正式 A/B/C/D/E 矩阵。

## 7. 当前限制

- 失败归因是在 2 个失败 Bug 上开发的，容易过拟合；需要新样本先行冻结后再看 D 的真实触发和成功率。
- E 只有实现证据，没有真实因果对照数据。
- 超时轨迹没有可恢复 Token；下一次运行需要在控制进程侧增加可靠的 usage 收集方式，或者继续诚实地标记 NA。
- 新候选没有快照和结构图；当前 6 个旧快照无法直接复用。
- 本轮没有新的真实实验，因此已有 Stage 2 成功率、C 与 D 的效果结论保持不变。

## 8. 本轮独立任务门禁与正式实验

本轮代码和协议在实验前冻结为 `5766ed1444c7c2bb60e36253ece0945b4ea7edda`；正式批次 provenance 记录代码 diff SHA256 `2239fc18b9b42b31b0b6c07b00fa6284aa379f38d118caeb18641e5be86571e6`、配置 SHA256 `cc9ca8b4f0ac2c38b084aab3ebc3924aacc3df90091eeaf9160cc6895b5a21a3`。

15 个候选中，`django__django-13033` 完成了真实 Git tree、Version Scope 快照、检索索引、结构图、Docker base 负对照和 Gold Patch 正对照。其 base tree 与物化 tree 均为 `4af5159c39ab39b8659a946f3bd6a1cab3ae5e6a`；索引包含 2,099 个文件，`scope=version`、`source=git`、`verified=true`，结构图覆盖率为 1.0。其余 14 条只完成候选与 commit 可用性核验，未通过完整实验门禁。

正式批次只包含一个独立 Bug，A/B/C/D 四组均为 F2P 1/1、P2P 12 项无回归。A 和 D 正常完成；B 和 C 均有超时前生成且测试通过的补丁，但标为 `timeout_with_patch`。四组首轮均成功，因此 C/D 没有真实触发补充检索；E 没有可比较的完成结果。详见 `reports/stage2_1_independent_results.md`。

## 9. 下一轮入口

1. 先补完 `django__django-13033` 的 E 组，形成首个完整五组配对；
2. 按冻结候选顺序从 `django__django-14053` 恢复门禁，完成快照、索引、结构和 Docker 正负对照；
3. 再按固定顺序准备后续候选，不按实验结果挑选或删除任务；
4. 每个 arm 独立工作树、结束即落盘，批量运行前保留足够的硬截止收尾时间；
5. 积累多个完整五组配对后，才比较 C、D、E 的成功率与效率，不以单样本作显著性结论。

## 10. 2026-11-21 四小时轮次的增量结果

本轮从 2026-11-21 10:23（Asia/Shanghai）开始，在 13:58 左右停止启动新 arm，并终止本轮自己的调度进程。它补齐了 `django__django-13033` 的 E 组，新增 `django__django-10880` 的完整 A/B/C/D/E，并完成 `django__django-12851` 的 A/B/C；D 的首轮刚启动即按截止规则中止，E 未启动。最新落盘结果和门禁快照分别见 `results/repair/stage2_1_all_per_arm.csv`、`results/repair/stage2_1_all_per_bug.csv`、`results/eval/stage2_1_task_gates_round2.csv`。

### 完成度

- 目前有 2 个真正完整的独立五组配对：`django__django-13033` 和 `django__django-10880`。
- 两者共 10 个 arm 的首轮和最终测试都成功；但这是小样本，且没有出现首轮失败后由 C/D/E 修复的配对案例。
- `django__django-12851` 出现真实首轮失败。A/B/C 最终都是 F2P 0/2；C 确实执行了一次固定补充检索，但第二轮仍失败。该 Bug 没有 A–E 完整配对，不能并入五组成功率。
- 15 个候选中，正式可用数由 1 增至 4：`django__django-13033`、`django__django-10880`、`django__django-12851`、`sphinx-doc__sphinx-9698`。

### 任务准备门禁

| 门禁 | 通过数 | 说明 |
|---|---:|---|
| 真实 commit 可用 | 15/15 | 冻结候选均能在 mirror 中解析 |
| Git tree 与物化源码一致 | 10/15 | 14053、16408 失败；后 3 个 SymPy 候选未执行 |
| Version Scope 快照 | 10/15 | 与 Git tree 通过数一致 |
| Dense 路径覆盖至少 0.95 的检索索引 | 8/15 | 9128 为 0.882；SymPy 后 5 个未完成 |
| 结构图 | 9/15 | 14053 结构图存在但该任务最终不可用；3 个后续 Sphinx 任务已有图但仍缺 Docker |
| Docker base 负对照 | 5/15 | 14053 selector 为空；其余多数尚未进入 Docker 门禁 |
| Docker Gold 正对照 | 5/15 | 与 base 通过数一致 |
| 正式准入 | 4/15 | 只有上列四个任务全部通过 |

逐任务状态在 `results/eval/stage2_1_task_gates_round2.csv`。该文件以实际图、索引和实验日志补充了旧 gate 记录中尚未回写的部分；它不覆盖旧记录。

### 准备速度与限制

- Django 14053 直接在 `/mnt/f` 构建时约耗时 14 分钟。改为在 ext4 的 `/home/three/ir-work/stage2_1_src_build/<qid>` 构建并验证完整 tree 后，再复制到共享工作区；10880 的同类流程约 5 分钟。
- Stage 2.1 使用独立应用缓存 `/home/three/ir-work/stage2_1_app`，复用 58,058 条既有 dense 文档，只处理 commit 对应的新增或缺失内容，没有重建全量嵌入。
- 图构建仍明显昂贵：12851 图耗时约 124 秒，13033 约 91 秒，10880 约 35 秒；Docker 测试与 Git 物化仍需要逐任务执行。
- `/mnt/f` 的 drvfs 不能表达 POSIX executable bit。完整内容与权限在 ext4 构建树核验，表面工作树用 `core.filemode=false`；这会在补丁里留下若干纯 mode 行，但本批实验的语义补丁路径仍可从 `patch.diff` 单独核验。

### 下一轮入口

1. 先完成 `django__django-12851` 的 D 和 E，得到该 Bug 的完整五组；D 必须从新目录启动，不能把本轮启动后即中止的 D 轨迹当作有效 arm。
2. 对 `sphinx-doc__sphinx-9698` 直接启动完整 A/B/C/D/E；它已经通过当前全部门禁。
3. 继续按冻结顺序完成 8264、10323、7501 的 Docker base/Gold 门禁；这三项已有可信快照、检索和结构图。
4. 修复 `django__django-14053` 的测试 selector；不要运行其无法映射的说明性 F2P 文本。
5. 重新物化并核验 `django__django-16408`；不得使用现有失败快照。
6. 用新的轨迹检查原生 A 的失败归因。12851 A 在已有 2,831 字节源码补丁的情况下被标为 `RETRIEVAL_GAP`，证据却写成“未生成源码补丁”，该归因错误尚未在当前冻结批次中修正。
