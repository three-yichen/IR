# 第二阶段技术报告（暂停快照）

日期：2026-11-18。状态：**工程闭环与版本验证完成，正式四组实验暂停，阶段未完成**。

## 1. 已完成

- 建立第一阶段 Git 基线：提交 `af22a59`，标签 `stage1-baseline`。
- 审计并纳入 Stage 2 修复原型源码与历史结果；没有把隐藏测试补丁或原始逐事件流直接加入版本控制。
- 新增真实的固定 RRF → 隔离 Codex → Docker 测试闭环。
- 新增确定性失败归因：`RETRIEVAL_GAP`、`PATCH_ERROR`、`ENVIRONMENT_ERROR`、`UNKNOWN`。
- 新增固定二次检索与选择性二次检索状态机，限制最多两次修复和一次补充检索。
- 新增 A/B/C/D 四组统一运行器及结果汇总器。
- 修复 Version Scope 的两个工程缺口：Retrieval 默认 commit 作用域，以及 feedback/app 数据根目录混用。
- 为 6 个修复 Commit 建立 GitHub tree + 本地 tarball blob 的离线验证。

## 2. Git 验证结果

| 指标 | 结果 | 分母/范围 |
|---|---:|---|
| 已验证 Commit | 6 / 6 | Stage 2 修复任务 |
| 可索引路径覆盖 | 9,935 / 9,935 = 1.0 | GitHub 官方 tree ∩ 语料路径 |
| 可索引内容一致 | 9,935 / 9,935 = 1.0 | 已验证视图文件 |
| 快照完整率 | 9,935 / 9,935 = 1.0 | 目标 Commit 应索引文件 |
| 完整源码树完全一致 | 2 / 6 | 全部 Git blob；其余仅非索引差异或已用精确 blob 修补 |
| 完整源码树路径 | 25,258 | GitHub tree |

逐任务结果见 `results/eval/stage2_task_git_integrity.csv`。Django/Sphinx 的 Windows checkout 缺失静态图片或改变换行；其中唯一进入索引范围的 Sphinx 非 UTF-8 测试夹具已从 GitHub blob 精确恢复。

## 3. 修复闭环

正式运行协议固定在 `scripts/repair/tasks_all.json`：相同 base commit、`gpt-6-sol`、medium reasoning、最多两次修复、一次补充检索、相同 Docker 测试超时。A 不给外部 IR；B 只注入一次 RRF；C 首次失败后固定检索一次；D 由确定性归因决定检索或直接重修。

Gold patch、Gold 文件与测试补丁只进入离线 evaluator。Codex 只能看到 issue、base checkout、公开 RRF 结果和真实失败日志。

## 4. 实验状态

没有有效的正式 A/B/C/D 结果。四组 runner 仅在 Django 14311 的 legacy commit-scope pilot 中完整走通；四组最终均能产出通过测试的补丁。随后发现正式批次曾误用 commit scope 与低效的整树 diff，均主动撤销，并在用户要求暂停时停止最后一批。

因此：

- IR 是否帮助 Codex：**暂无有效结论**。
- 选择性迭代是否优于固定二次检索：**暂无有效结论**。
- codex token 总量：正式批次无有效值；pilot 中仅 D 组有完整 input/output usage，其余不得填 0。

## 5. 测试与运行状态

- 单元测试：63 项全部通过。
- Version Scope 冒烟：`scope=version`、`source=git`、`verified=true`。
- 固定 RRF、定位结构与检索记录接口已接入 runner。
- 当前没有运行中的 Codex、评测、实验或 Docker 容器。
- FastAPI/Web 的 Stage 1 测试仍通过；Stage 2 runner 直接复用 SnapshotIndex，不修改 API 契约。

## 6. 局限与风险

1. 正式四组实验未完成，当前成功率与效率数字不能用于论文结论。
2. 代码补丁采集依赖 Codex 结构化 `file_change` 事件；若模型通过任意 shell 命令写文件且不产生该事件，需要扩展或显式失败。
3. 完整源码 checkout 仍有 4 个非索引差异；它们不影响 9,935 个可索引文件的验证视图，但影响“整个上游 tree 100% 一致”的更强命题。
4. 当前只验证了 6 个修复任务，不代表 45 条检索 Query 都有可执行修复环境。
5. 自动化归因仍是规则系统；没有用 Gold 反向拟合，也没有宣称复杂失败分类已充分校准。

## 7. 进入第三阶段判断

暂不进入 VS Code 插件开发。应先完成正式四组矩阵并修正所有 runner 级问题；至少获得 3–5 个任务的完整、可审计结果后，再决定默认检索策略和第二阶段接口。
