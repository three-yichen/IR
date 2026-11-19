# 第二阶段进度与恢复说明

更新时间：2026-11-18 22:35（Asia/Shanghai）。状态：**按用户要求暂停**。本次可见执行窗口约 116 分钟（20:39–22:35）；正式四组端到端矩阵尚未完成。

## 1. Git 基线

- 第一阶段基线提交：`af22a59`（`Run the frozen independent test split on verified Git views`）。
- 附注标签：`stage1-baseline`，标签对象 `1d9bd9c4`。
- 本轮没有 push。第二阶段修改将在本轮收尾时形成一个本地提交。
- `scripts/feedback/` 与 `results/feedback/` 已审计：包含 6 个真实 Bug 的原型轨迹，不是无关文件；隐藏测试补丁和大型逐事件流由 `.gitignore` 排除，历史数据没有删除。

## 2. 已实现并验证

### Git 版本真实性

- 复用已有 6 个 base-commit 源码包，下载 GitHub 官方 commit/tree 元数据，仅对 Windows 提取造成的差异补取精确 blob。
- 验证 6 个 Commit：Django 3 个、Sphinx 1 个、SymPy 2 个。
- 25,258 个 Git 文件路径中，可索引范围 9,935 个；视图路径覆盖 9,935/9,935，内容一致 9,935/9,935，完整率 1.0。
- 修复 `run_retrieval.py`：Stage 2 默认并显式使用 `scope=version`，修复 `IR_WORK` 指向 feedback 目录导致 archive 缺失的问题，并允许从 feedback manifest 构造已验证 SnapshotIndex。
- 新增已验证 tree/blob 离线回退：`app/gitobjects.py` 与 `scripts/repair/import_verified_trees.py`。不属于语料索引范围的缺失/换行差异被单独记录，不用来冒充索引内容。
- 逐任务结果：`results/eval/stage2_task_git_integrity.csv`。

### 修复闭环

- `scripts/feedback/repair.py`：隔离复制、可选 IR 上下文、原生 Codex 搜索、显式固定 `gpt-6-sol`、300 秒可配置超时、进程树终止、补丁、事件轨迹、usage 记录。补丁采集改为只检查 Codex 结构化 `file_change` 事件中的路径，避免在 Windows 挂载盘扫描整棵仓库。
- `scripts/feedback/evaluate.py`：真实 Docker 测试；测试补丁只在评测副本中应用；F2P/P2P 分开解析；超时后强制删除容器。
- `scripts/repair/attribution.py`：确定性区分 `RETRIEVAL_GAP`、`PATCH_ERROR`、`ENVIRONMENT_ERROR`、`UNKNOWN`，输出证据、置信度和建议动作，不读取 Gold。
- `scripts/repair/control.py`：固定二次检索与选择性状态机；最大两次修复和一次补充检索。
- `scripts/repair/run_experiment.py`：统一 A/B/C/D 四组、同一初始树、同一模型、同一预算、结构化 `run.json` 和决策日志。
- `scripts/repair/summarize.py`：生成逐 Bug、汇总和检索表；缺失 Token 保留为空，不写 0。

### 工程冒烟

- 在 `django__django-14311` 上完成四组闭环冒烟。四组最终测试均通过；A/B 首轮失败、第二轮修复，C/D 首轮修复。
- 该冒烟使用的是修复前的 legacy `commit` scope，因此只证明执行器能够端到端工作，**不得进入正式算法比较**。数据保留在 `results/repair/pilot_commit_scope_*` 和 `.scratch/stage2_pilot_commit_scope/`。
- 正式 Version Scope 冒烟已验证：Django 视图 `source=git`、`verified=true`、2,136 个可索引文件。

## 3. 测试状态

```text
python -m unittest discover -s tests -v
Ran 63 tests in 0.583s
OK
```

新增测试覆盖：四类失败归因、环境异常不误判为检索缺口、补丁错误优先级、最大迭代预算、增量去重、原生 Codex 提示、结构化事件路径提取、已验证 tree/blob 离线读取。

## 4. 未完成

1. 正式四组矩阵未完成，因此本轮没有有效的 A/B/C/D 成功率、Token 或耗时对比。
2. 暂停前已修正 scope 与补丁采集性能缺陷，但尚未用修正后的代码跑完三个跨仓库任务。
3. 6 个修复任务的完整 Git tree 中，4 个存在 Windows 提取差异；所有 9,935 个可索引文件已精确验证，但非索引的文档、符号链接和测试夹具差异不应当作完整 checkout 的 100% 一致。
4. 归因规则只在合成单元测试和一个真实失败样例上检查，尚未完成跨 Bug 校准。
5. 选择性检索是否优于固定二次检索：**尚无有效的 Version Scope 证据**。

## 5. 下一轮恢复入口

环境：WSL，Python `/home/three/ir-work/venvs/swerank/bin/python`，项目 `/mnt/f/IR/IR`。

先确认没有遗留进程/容器：

```bash
ps -ef | grep -E 'run_experiment|feedback.repair|codex.exe|feedback.evaluate' | grep -v grep
docker ps
```

复核 6 个任务的 Git 验证表：

```bash
IR_WORK=/home/three/ir-work /home/three/ir-work/venvs/swerank/bin/python \
  -m scripts.repair.import_verified_trees \
  --tasks scripts/repair/tasks_all.json \
  --output results/eval/stage2_task_git_integrity.csv
```

正式四组实验（下轮从干净目录启动）：

```bash
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.run_experiment \
  --tasks scripts/repair/tasks_all.json \
  --qids django__django-14311 sphinx-doc__sphinx-9229 sympy__sympy-23262 \
  --workers 3 --codex-timeout 300 --test-timeout 900 \
  --runs-dir /mnt/f/IR/IR/.scratch/stage2_final \
  --results-dir /mnt/f/IR/IR/results/repair/final
```

跑完后执行 `python -m scripts.repair.summarize --runs .scratch/stage2_final --out results/repair`，再判断是否扩大样本。禁止使用本轮无效批次或 pilot 的 commit-scope 结果填充正式表。

## 6. 本轮进程清理

- 正式批次撤销后，其 Codex、修复、评测和 Docker 容器均已终止。
- 检查结果：`docker ps` 无运行容器；无 `run_experiment`、`feedback.repair`、`feedback.evaluate` 或本轮 `codex exec` 进程。
- 没有推送远端仓库。
