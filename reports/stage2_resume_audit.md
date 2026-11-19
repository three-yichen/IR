# 第二阶段恢复审计报告

审计时间：2026-11-19 18:45–19:15（Asia/Shanghai）。审计方式：只读检查 Git、日志、实验产物与运行环境；本轮未修改业务代码、未运行实验、未重建索引、未提交 Git。本文件为新增，`reports/stage2_final.md`、`reports/stage2_progress.md`、`reports/stage2_experiment.md` 均未改动。

## 0. 结论摘要

1. 第二阶段仍未有完整的正式四组矩阵。6 个 Bug 中只有 `django__django-14311` 的 A 组跑完并真实通过，B 组在 Codex 会话中途被杀，C/D 未开始，其余 5 个 Bug 全部未开始。
2. 上一轮（2026-11-19）实际工作窗口 11:10–12:06，共约 56 分钟；其中正式实验只跑了 9 分 51 秒（11:56:38–12:06:29），随后被 `kill.sh` 终止。没有运行满 6 小时。
3. 本轮之前的两次“正式批次”都因 scope 或采集缺陷被主动撤销，产物分别留在 `results/repair/final_aborted_*` 与 `pilot_commit_scope_*`，全部无效，不能进正式统计。
4. 当前可用的唯一有效修复样本：`django-14311 / A-native`，首轮修复成功（pass@1=true），F2P 1/1 通过，P2P 53 项全通过、0 回归，真实 Django 测试日志完整。
5. 上一轮工作没有提交 Git：5 个已修改文件、3 个新脚本/测试、1 个 CSV 与 A 组产物全部处于未提交状态。
6. 工程上仍有两个必须先修的缺陷：`summarize.py` 的 `--runs` 路径与运行器输出目录不一致；sympy 两棵源码树的最新“验证”是自比较，tree id 与任务表记录的 `base_tree` 不一致。

## 1. 最新 Git 状态

| 项目 | 结果 |
|---|---|
| 当前分支 | `main`（跟踪 `origin/main`，ahead 5，本轮未 push） |
| HEAD | `95a993a6ad34a372a3b50546eaea15ece428c7c1`，提交时间 2026-11-18 22:41:56 +0800 |
| 第一阶段标签 | `stage1-baseline`（附注标签）→ `af22a5932583bff77934f8cfd24a4ea497dd2ba5` |
| 上一轮之后是否有新提交 | 没有。11-19 的全部改动都在工作区，未 commit |

提交历史（近 8 条）：

```
95a993a Add verified repair loop and stage 2 experiment foundation
af22a59 Run the frozen independent test split on verified Git views   <- stage1-baseline
f86318f Verify version views against real Git commits
d860217 Add version-aware base-commit views and unified retrieval evaluation
a4e37ce Add confidence-aware fusion and structure evaluation
ee142dd Add evidence-aware adaptive code search prototype and experiments
fd2c318 SWERank and LocAgent reproduction on 58k-file corpus
156fb0c IR baseline v1: real BM25 run, metric-aware controls
```

### 1.1 未提交修改（相对 `95a993a`）

| 文件 | 变化 | 内容 |
|---|---|---|
| `scripts/feedback/repair.py` | +82/−13 | 新增 `git()` / `status_paths()` / `capture_patch()`：用 Git status 全量核验 Codex 结构化 `file_change` 事件，补上“shell 写入无事件”的漏洞；robocopy 加 `/SL` 保留符号链接，消除每轮跑前就脏的问题 |
| `scripts/feedback/evaluate.py` | +5/−2 | 新增 `--base-tree`，测试文件从原始 base 树恢复后再打隐藏测试补丁；robocopy 加 `/SL` |
| `scripts/repair/run_experiment.py` | +66/−18 | 新增 `--arm-budget`（默认 2400 s）、`--max-attempts`、`scope_verification()`、`budget_exhausted`、`timeout_count`、`eval_timeout_count`，产物采集扩展到 events / git status / 检索文件；eval 传入真实 base 树 |
| `scripts/repair/summarize.py` | +30/−3 | 输出 scope / view_source / view_verified、`source_tree_matches_commit`、超时与预算字段、补充检索新增路径数 |
| `scripts/repair/tasks_all.json` | +6 | 6 个任务补 `base_tree`（GitHub 官方 tree id） |

新增（未跟踪）：

| 文件 | 说明 |
|---|---|
| `scripts/repair/build_source_trees.py` | `git archive` 重建字节精确 base 树，用 tree id 证明一致性 |
| `scripts/repair/verify_source_trees.py` | 逐任务复核/修复源码树，支持 `STAGE2_EXPECTED_FROM_HEAD=1` 自比较模式（见 §9 问题 2） |
| `tests/test_stage2_harness.py` | 3 个新单测：tree 字节一致、无事件的 shell 写入进补丁、预算耗尽跳过第二轮 |
| `results/eval/stage2_source_trees.csv` | 4 行（django×3、sphinx×1），缺 2 行 sympy |
| `results/repair/final/artifacts/django__django-14311/A-native/**` | 8 个文件（`run.json` + attempt-1 的 prompt / patch / repair / result / git_status / 测试日志 / 事件流） |

被 `.gitignore` 排除因此不会入库的产物：整个 `.scratch/`（含所有工作树、事件流）、`results/repair/**/codex_events.jsonl`、`results/repair/**/test_patch.diff`。

## 2. 上一轮真实执行时间

### 2.1 两段会话

| 会话 | 时间窗口（+0800） | 时长 | 产出 |
|---|---|---|---|
| 11-18 晚 | 20:39 → 22:41（提交 `95a993a` 于 22:41:56） | ≈ 120 min | 四组冒烟（commit scope，无效）、写 3 份 stage2 报告、提交 |
| 11-19 | 11:10:27 → 12:06:29 | ≈ 56 min | 源码树对齐、runner 修补、A 组正式结果 1 条、B 组中断 |

仓库内没有任何调度器或状态文件记录“6 小时窗口”。可核验的事实是：11-19 的正式实验进程只活了 9 分 51 秒，12:06:29 之后直到本次审计（18:45）没有任何文件变更。也就是说 6 小时的时间预算基本没有被用掉。

### 2.2 2026-11-19 逐步时间线（依据文件 mtime 与日志）

| 时间 | 事件 | 证据 |
|---|---|---|
| 11:10:27 | 会话开始，环境与探测 | `.scratch/tmp/insp1.sh` |
| 11:17:52–11:18:03 | Version Scope 检索冒烟：`requested_scope=version`，2136 个文件，`source=git`、`verified=true`，耗时 8.96 s | `.scratch/tmp/retr.sh`、`retr_check.json`、`retr.log` |
| 11:19:26–11:25:13 | `build_source_trees.py` 批量重建，只完成 django-14311 一棵树后被杀（`EXIT=143`） | `.scratch/tmp/build.sh`、`build.log` |
| 11:29–11:42 | 树扫描、CRLF / 符号链接 / robocopy `/SL` 诊断 | `scan*.sh`、`t1.sh`、`t2.sh` 日志 |
| 11:46:09–11:48:12 | 修复 fb_runs 的 django-14311 树：补回 4 个图片文件（123 s） | `.scratch/tmp/repair_src.log` |
| 11:53:53–11:59:51 | `verify_source_trees.py --repair`：django×3 + sphinx 四棵树 `tree_matches_commit=true`、`byte_exact=true` | `.scratch/tmp/align.log`、`results/eval/stage2_source_trees.csv` |
| 12:01:49–12:02:22 | sympy 两棵树“验证”（自比较模式，结论不独立） | `.scratch/tmp/sym.py`、`sympy_trees.csv` |
| 11:56:38 | 正式实验启动：`run_experiment --qids django__django-14311 --workers 1 --codex-timeout 600 --test-timeout 900 --arm-budget 2400 --max-attempts 2` | `.scratch/tmp/bug1.sh`、`.../A-native/run.json:started_at` |
| 11:56:37 | 共享 RRF 检索完成（9.16 s），scope=version 校验通过 | `.../shared/retrieval_process.json`、`retrieval_verification.json` |
| 11:56:45–12:04:54 | A-native attempt-1：Codex 421.45 s → 补丁 12:03:50 → Docker 评测 55.47 s → 通过 | `A-native/run.json`、`tests_A-native-a1.log` |
| 12:05:02–12:05:43 | B-rrf-once attempt-1 启动，停在 `item_11`（正在读测试模块），无补丁、无评测 | `B-rrf-once/attempt-1/codex_events.jsonl`（20 条） |
| 12:06:18 | 运行期间仍在改 `repair.py` / `evaluate.py` | 文件 mtime |
| 12:06:29 | `kill.sh` 终止 `run_experiment` / `feedback.repair` / codex / 容器；`bug1.sh` 退出码 143 | `.scratch/tmp/bug1.log`、`bug1.done` |

### 2.3 实际运行时长

- 会话总时长：11:10:27 → 12:06:29 ≈ **56 分钟**。
- 正式实验：11:56:38 → 12:06:29 = **9 分 51 秒**。
- 单个 Bug 方法组实测：A-native 496.47 s（Codex 421 s + 评测 55 s + 准备 ~20 s）。
- 最后执行到的具体步骤：`django__django-14311` 的 B 组第 1 轮 Codex 会话（第 11 个工具调用，读 `tests/utils_tests/test_module`）。

## 3. 第二阶段工程完成度

状态口径：**已验证**＝在真实 Bug 上跑过并产出可核验产物；**仅单测**＝实现且有单测，但没在真实任务里跑到；**部分**＝主路径可用但缺关键环节；**未实现**。

| # | 能力 | 状态 | 证据 |
|---|---|---|---|
| 1 | Codex 隔离修复运行器 | 已验证（1 个 Bug / 1 组） | `repair.py` 复制到 `attempt-N/repo`，`codex exec --json` + workspace-write、禁网、`gpt-6-sol`、medium；14311/A 真实跑通 421 s |
| 2 | Docker 测试与容器清理 | 已验证（正常路径） | `evaluate.py`：`--rm --network none --cpus 2 --memory 3g`，超时后 `docker rm -f`；14311/A 真实容器跑 80 项测试、55.47 s；超时清理分支本批未触发 |
| 3 | 四类失败归因 | 仅单测 | `attribution.py` + `tests/test_repair_control.py`；本批没有失败样本，真实校准数为 0 |
| 4 | 固定二次检索 | 仅单测 | `control.decide_fixed`；C 组从未执行 |
| 5 | 选择性二次检索 | 仅单测 | `control.decide_selective`；D 组从未执行 |
| 6 | 最大迭代次数与预算控制 | 已验证（默认值下） | `--max-attempts 2`、`--arm-budget 2400`、`budget_exhausted`；14311/A 用 1 轮，预算未触发；跳过分支只有单测 |
| 7 | 结构化事件 × Git diff 交叉核验 | 已验证，但有噪音 | A 组核验：事件 1 个路径、Git status 5 个路径、4 个“有 diff 无事件”，全部是复制产生的 `docs/_theme/...docicons-*.png` 伪修改 |
| 8 | Version Scope 正确性 | 检索侧已验证；源码树 6 棵中 4 棵已证明，2 棵 sympy 未独立证明 | 14311 检索 `scope=version/source=git/verified=true`；django×3 + sphinx 的 `HEAD^{tree}` 等于 `base_tree`；sympy 两棵树 id 不等于任务表 `base_tree` |
| 9 | 四组实验运行器 | 部分 | 能用，但 6×4=24 组只跑了 1.2 组；汇总器无法直接吃这份半成品 |
| 10 | 实验日志与 Token 采集 | 已验证（1 条） | A 组捕获 input 683,652 / cached 659,712 / output 10,656 / 1 轮 / 25 次工具调用；缺失时留空不写 0（`summarize.token_pair`） |

## 4. 四组实验完整矩阵

| Bug ID | A | B | C | D | 是否为有效正式实验 |
|---|---|---|---|---|---|
| django__django-14311 | COMPLETED_PASS | INVALID_EXPERIMENT（12:05:43 中断，无 patch/评测） | NOT_STARTED | NOT_STARTED | 否：只有 A 组有效，行内不成对 |
| django__django-16315 | NOT_STARTED | NOT_STARTED | NOT_STARTED | NOT_STARTED | 否 |
| django__django-16560 | NOT_STARTED | NOT_STARTED | NOT_STARTED | NOT_STARTED | 否 |
| sphinx-doc__sphinx-9229 | NOT_STARTED | NOT_STARTED | NOT_STARTED | NOT_STARTED | 否 |
| sympy__sympy-23262 | NOT_STARTED | NOT_STARTED | NOT_STARTED | NOT_STARTED | 否 |
| sympy__sympy-24213 | NOT_STARTED | NOT_STARTED | NOT_STARTED | NOT_STARTED | 否 |

覆盖率：24 个格子里 1 个完成、1 个中断、22 个未开始（4.2% / 4.2% / 91.6%）。

### 4.1 有效性核对（按 A 组实测数据）

| 检查项 | 结果 | 依据 |
|---|---|---|
| 是否使用 `scope=version` | 是 | `shared/retrieval_process.json` 命令行含 `--scope version`；runner 硬编码 |
| `source=git`、`verified=true` | 是 | `shared/retrieval_verification.json`：`view_source=git`、`view_verified=true`、`snapshot_files=2136` |
| 相同初始 Git Commit | 是（内容级） | 工作树 `HEAD^{tree}=d59a000c` = 任务表 `base_tree`；检索用 `5a8e8f80`。注意工作树 HEAD 是合成提交 `7d4e77d`（同树不同 commit id），`run.json.source_identity.git_head` 因此不等于 base commit |
| 相同模型与预算 | 是 | 全部组共享 `run_experiment` 默认：`gpt-6-sol` / medium / 600 s Codex / 2400 s 每组 / 2 轮 |
| 区分首次成功与第二轮成功 | 是（A 首轮成功） | `run.json`：`pass_at_1=true`、`attempts=1`、decision `COMPLETE` |
| 真实运行 F2P/P2P | 是 | `tests_A-native-a1.log`：Django `runtests.py` 跑 80 项，OK（20 skipped）；F2P 1/1 passed；P2P 53 项 passed、0 回归；同一任务 baseline 为 F2P 0/1（说明测试有判别力） |
| 完整补丁与 Codex 轨迹 | 是 | `patch.diff`（25 行改 `django/utils/autoreload.py`）、`codex_events.jsonl`（83 条）、`git_status.txt`、`prompt.md`（1175 字符，纯原生无 IR） |
| 旧 `commit` scope 是否混入 | 否 | 见 §5，全部隔离在 `*_aborted_*` / `pilot_commit_scope_*` |

## 5. 有效与无效实验的区分

**有效（可进入统计）**

- `results/repair/final/artifacts/django__django-14311/A-native/`（2026-11-19 12:04:55 完成）。version scope，真实 Docker 测试，F2P 1/1 + P2P 53/53。

**无效（不得计入任何成功率）**

| 目录 | 时间 | 无效原因 | 内含结果 |
|---|---|---|---|
| `results/repair/pilot_commit_scope_artifacts/` + `pilot_commit_scope_runs/` | 11-18 20:45–21:12 | legacy `commit` scope | 14311 四组最终均通过（只证明执行器能跑通） |
| `results/repair/final_aborted_commit_scope/` | 11-18 21:14–21:23 | 同上，且跑在中途被发现后撤销 | 14311 A 通过；sphinx A 两轮均失败 |
| `results/repair/final_aborted_patch_capture/`、`final_aborted_diff_scan/`、`final_aborted_empty_diff_scan/`、`final_aborted_paused/` | 11-18 22:03–22:30 | 采集/扫描缺陷排查中产生的空批次 | 0 个工件文件 |
| `results/repair/final/artifacts/django__django-14311/B-rrf-once/` | 11-19 12:05 | 中断，无 patch/result | 仅 prompt + 20 条事件 |

`results/feedback/**`（11-10 的 6 Bug 单轮原型）属于第一阶段的反馈检索原型数据，不是 A/B/C/D 四组实验，也不进第二阶段统计。

## 6. 当前真实修复成功率

| 指标 | 数值 | 分母说明 |
|---|---|---|
| 有效样本 | 1 | 1 个 Bug × 1 组 |
| 首次修复成功（pass@1） | 1 / 1 = 100% | 仅 A-native |
| 最终修复成功 | 1 / 1 = 100% | 仅 A-native |
| F2P 通过 | 1 / 1 | `test_run_as_non_django_module_non_package` |
| P2P 通过 | 53 / 53 执行项，0 回归 | gold 声明 59 项，选择器只实际执行 53 项 |
| 失败归因分布 | 空 | 无失败样本 |

这 100% 只代表“A 组在 1 个 Bug 上首轮修好”，不能外推成 IR 的收益：B/C/D 的同一 Bug 结果缺失，另外 5 个 Bug 完全没有数据。

## 7. 检索层 / 修复层 / 效率层数据

### 7.1 检索层（`django__django-14311`，初始固定 RRF，version scope）

| 指标 | 数值 |
|---|---|
| Recall@10 | 1.00（gold 1 个文件，命中 1 个） |
| MRR@10 | 1.00（第 1 位命中 `django/utils/autoreload.py`） |
| 首次检索覆盖 | 1 / 1 |
| 第二次检索新增证据 | 无数据（C/D 未运行） |
| 检索耗时 | 9.16 s（进程总时长 11.81 s）；其中 dense encoder 冷启动 7.45 s、BM25 索引 1.87 s、实际排序 0.37 s |

只有 1 条 Query，Recall/MRR 不能当作方法层面的估计。

### 7.2 修复层

| 指标 | A-group（14311） | B / C / D |
|---|---|---|
| 首轮成功 | 1 | 无 |
| 最终成功 | 1 | 无 |
| F2P 通过 | 1 / 1 | 无 |
| P2P 回归 | 0 | 无 |

### 7.3 效率层

| 指标 | A-native（14311） |
|---|---|
| 总墙钟 | 496.47 s（Codex 421.45 s + 评测 64.29 s 进程 / 55.47 s 测试） |
| Codex 调用次数 | 1 |
| 输入 Token | 683,652（其中缓存 659,712） |
| 输出 Token | 10,656 |
| 检索次数 | 0（A 组按设计不注入 IR） |
| 超时次数 | 0（Codex 0，评测 0） |

B/C/D 的 Token 与耗时全部缺失，标记为 missing，不能按 0 处理。

### 7.4 目前还不能得出的结论

- IR 是否帮助 Codex（A 与 B/C/D 无同 Bug 配对）。
- 选择性二次检索是否优于固定二次检索（C/D 一次都没跑）。
- 任何跨仓库差异（django / sphinx / sympy 只有 django 有数据）。
- Token 与墙钟的组间差异。
- 失败归因规则在真实失败上的准确率。

## 8. 尚未完成的任务

1. `django__django-14311` 的 B/C/D 三组。
2. `django__django-16315`、`django__django-16560`、`sphinx-doc__sphinx-9229`、`sympy__sympy-23262`、`sympy__sympy-24213` 各 4 组，共 20 组。
3. 汇总：`results/repair/stage2_per_bug.csv` / `stage2_summary.csv` / `stage2_retrieval.csv` / `stage2_summary.json` 尚未生成（汇总器本批未运行）。
4. `results/eval/stage2_source_trees.csv` 只有 4 行，sympy 两行未合并。
5. 归因规则的真实失败校准（需要至少若干个非环境类失败样本）。
6. 第二阶段的最终报告与结论（现有的 `stage2_final.md` 是 11-18 的暂停快照）。

## 9. 当前遗留问题

1. **汇总器路径不一致（阻断性）**：`summarize.py` 读的是 `<--runs>/runs/*.json`，而 `run_experiment.py` 把每个 Bug 的汇总写在 `--results-dir/runs/<qid>.json`（`results/repair/final/runs/`）。`stage2_progress.md` 里给的恢复命令 `--runs .scratch/stage2_final` 指向工作树目录，跑出来会是空表。必须改成 `--runs results/repair/final` 或修改代码。
2. **sympy 源码树未独立证明**：`verify_source_trees.py` 在 `STAGE2_EXPECTED_FROM_HEAD=1` 时把 `HEAD^{tree}` 同时当参考值，`tree_matches_commit=true` 是自比较。实测 `fb_runs/sympy__sympy-23262/repo` 的 `HEAD^{tree}=b237ead`，而任务表 `base_tree=20d9aa5`；`sympy-24213` 为 `d30ffa2` vs `b86b9b1`。两棵树里 `100755` 条目为 0，疑似 Windows 提取丢了执行位。内容层面 11-18 的完整性表显示 1968/1968、1999/1999 文件一致，但 tree id 不等于上游，需要在 WSL 里用 mirror 重新对齐模式并复验。
3. **工作树复制会产生伪修改**：A 组的 `git_status.txt` 里 4 个 `docs/_theme/djangodocs-epub/static/docicons-*.png` 被判为 modified（补丁里没有），来自 robocopy 复制。它不影响测试，但会污染 `git_changes_without_event`，需要在校验里排除，或让复制更保真。
4. **结果不可复现的代码版本**：11-19 12:04:30 和 12:06:18 仍在修改 `summarize.py`、`repair.py`、`evaluate.py`，运行中的进程与磁盘代码不同步；`run.json` 没有记录提交号或工作区 diff 指纹。
5. **P2P 覆盖不完整**：gold 声明 59 个 P2P，Django 模块选择器实际执行 53 个。baseline 与修复后都是 53，说明是选择器口径问题，但“P2P 全通过”严格说只覆盖 53 项。
6. **全部改动未提交**：5 个修改文件 + 3 个新文件 + 1 个 CSV + A 组产物都在工作区；`.scratch/` 与事件流被 gitignore，一旦清理工作区就会丢轨迹。
7. **任务表路径指向 `/mnt/f/...`**：依赖 WSL 环境，Windows 侧直接跑 `run_experiment` 会因路径与 `codex.exe` 调用方式不一致而失败。
8. **环境当前不可用于续跑**：WSL `Ubuntu` 处于 Stopped，Windows 侧没有 `docker` 命令，因此本轮无法直接列出容器状态（见 §11）。

## 10. 下一轮最合理的执行顺序

1. 启动 WSL 并先做只读体检：`ps -ef | grep -E 'run_experiment|feedback.repair|feedback.evaluate|codex.exe'`、`docker ps -a | grep ir-repair-`，确认没有遗留进程与容器。
2. 先提交/归档 11-19 的未提交改动与 A 组产物（这是当前唯一的有效结果，不能放在 `.scratch` 或裸工作区里）。
3. 修 §9 的 1、2、3 三个工程问题：汇总器 `--runs` 路径、sympy 树的模式对齐与独立复验、复制伪修改过滤。
4. 重新生成 6 行 `results/eval/stage2_source_trees.csv`（含 sympy），作为正式实验的前置门禁；任一行 `byte_exact!=true` 就不许开跑。
5. 先补 `django__django-14311` 的 B/C/D（保留已完成的 A），再按 Bug 顺序跑其余 5 个：`django__django-16315` → `django__django-16560` → `sphinx-doc__sphinx-9229` → `sympy__sympy-23262` → `sympy__sympy-24213`。
6. 每跑完一个 Bug 立刻 `summarize --runs results/repair/final`，把 per-bug 表落盘，避免再出现“结果在、汇总没了”。
7. 至少凑满 3–5 个 Bug 的完整 A/B/C/D 后再做任何方法比较；在此之前不写“IR 有效/无效”的结论。

参考命令（下一轮执行时用，本轮未运行）：

```bash
# 前置门禁
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.verify_source_trees \
  --tasks scripts/repair/tasks_all.json --repair \
  --report results/eval/stage2_source_trees.csv

# 续跑（workers 2~3 时整批 2.5~3.5 小时）
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.run_experiment \
  --tasks scripts/repair/tasks_all.json \
  --qids django__django-14311 django__django-16315 django__django-16560 \
         sphinx-doc__sphinx-9229 sympy__sympy-23262 sympy__sympy-24213 \
  --workers 2 --codex-timeout 600 --test-timeout 900 \
  --arm-budget 2400 --max-attempts 2 \
  --runs-dir .scratch/stage2_final --results-dir results/repair/final

# 汇总（注意 --runs 指向 results 目录，不是工作树目录）
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.summarize \
  --runs results/repair/final --out results/repair
```

不要执行 `.scratch/tmp/bug1.sh`：它开头 `rm -rf .scratch/stage2_final/django__django-14311`，会删掉当前唯一的有效 A 组工作树。

## 11. 运行环境检查（只读）

| 项目 | 结果 |
|---|---|
| WSL 发行版 | `Ubuntu`，状态 **Stopped**（本轮未启动） |
| Windows 侧 `docker` | 不在 PATH，无法在本轮列出容器；实验容器由 WSL 内 docker 管理，已在 12:06:29 由 `kill.sh` 清理 |
| 遗留的 Codex 修复进程 | 无。现存 4 个 `codex.exe` 均为 18:10–18:43 启动的桌面 app-server 与本次会话宿主，不是 11-19 实验进程 |
| 遗留实验/评测/调度进程 | 无。`run_experiment`、`feedback.repair`、`feedback.evaluate` 均随 12:06:29 终止，`bug1.done` 已写入 |
| 端口 | 51 个监听中，仪器/实验常用端口（8000/8080/8888/5000/3000/8765/6333/11434）无占用 |
| 未完成任务 | 有：24 组只完成 1 组，属正常遗留，非僵尸状态 |

容器状态本轮无法直接验证（需要启动 WSL，本轮被限制为只读）。下一轮第一步应显式复查。

## 附录 A：证据文件索引

- Git：`git log`、`git status --porcelain -uall`、`git diff`（相对 `95a993a`）
- 正式运行：`.scratch/stage2_final/django__django-14311/`（`shared/retrieval_verification.json`、`A-native/attempt-1/*`、`B-rrf-once/attempt-1/*`）
- 可审计产物：`results/repair/final/artifacts/django__django-14311/A-native/run.json` 及 attempt-1 的 7 个文件
- 源码树验证：`results/eval/stage2_source_trees.csv`（4 行）、`.scratch/tmp/align.log`、`sympy_trees.csv`、`t1.log`、`t2.log`
- 时间证据：`.scratch/tmp/{insp*.sh,retr.*,build.*,scan*.*,repair_src.*,t1.*,t2.*,align.*,sym.*,bug1.*,kill.sh}`
- 既有报告：`reports/stage2_progress.md`、`reports/stage2_final.md`、`reports/stage2_experiment.md`（11-18 快照，未改动）

## 附录 B：本轮未做与未验证

- 未运行任何修复、评测、检索、索引或训练命令；未启动 WSL 或容器。
- 未执行单元测试。上一次完整记录是 11-18 的 63 项通过；`tests/` 现有 66 个 `test_` 方法（新增 3 个），新增部分没有运行记录，但 11-19 的真实运行已覆盖 `capture_patch`、`scope_verification`、`--base-tree` 等新路径。
- 未读取 `/home/three/ir-work/feedback/gold/*.json`（WSL 停机），gold 内容与 issue 文本仅通过既有产物间接确认。

## 12. 2026-11-19 晚：R2 批次执行记录（新增，不改动上文审计）

窗口 19:36–21:06，实际用于开发与实验约 85 分钟。上一轮的审计结论仍然有效，本轮对其中三个问题做了修复并在真实实验中验证。

| 审计问题 | 本轮处理 | 结果 |
|---|---|---|
| sympy 树自比较（§9 问题 2） | 去掉 `STAGE2_EXPECTED_FROM_HEAD`，从 mirror 读权威 tree；`align_git` 修正 `100755` 执行位 | `sympy-23262`=`20d9aa5`、`sympy-24213`=`b86b9b1`，`head_tree == expected_tree`，CSV 合并为 6 行全部通过 |
| 汇总器路径不一致（§9 问题 1） | `summarize` 兼容 `<dir>/runs/*.json`，新增 `--work-dir`；修 `read_json('.')` 崩溃与 `retrieval_seconds` 空字段 | 旧 pilot 结果可汇总；R2 批次产出完整 `stage2_summary.csv` / `stage2_per_bug.csv` / `stage2_retrieval.csv` |
| 缺少代码版本指纹（§9 问题 4） | `run_experiment` 记录 `code_git_sha` / `code_diff_sha256` / `config_sha256`；新增 `code_fingerprint.json` | 每批次 `provenance.json` 与每个 `run.json` 含指纹；每个 arm 结束增量落盘 |

实验进展（详见 `reports/stage2_experiment.md`）：

- `django__django-14311`：A/B/C/D 四组全部完成且全部 `COMPLETED_PASS`，首轮成功，F2P 1/1，P2P 53 项 0 回归，四组 Token 全部记录。
- `django__django-16315`：A/B/C 完成（A/B 在 600 s Codex 超时后补丁仍通过测试，Token 缺失），D 在本窗口内未完成。
- 两个 Bug 都是首轮成功，二次检索分支（C/D）没有真实触发，归因模块仍无真实样本。

未处理的审计问题：复制工作树产生的 4 个 `docicons-*.png` 伪修改仍存在（不影响测试，已记录在 `git_status.txt` 中）；P2P 口径仍是选择器实际执行的 53/40 项。
