# 第一阶段最终技术报告

日期：2026-11-18。基线提交：f86318f。本轮完成独立测试集版本验证、七方法统一评测、Protected 复核、结构扩展与工程收尾。

## 1. 本轮实际耗时

约 70 分钟（12:32–13:42，Asia/Shanghai）。所有拉取、构图与评测进程均已退出。

## 2. 已验证的独立测试范围

| 项目 | 数值 |
|---|---|
| 冻结测试 Query | 45（去重后 45，无 Gold 缺失） |
| 与开发集 / 探索集重叠 | 0 / 0 |
| 仓库 | matplotlib 16、sympy 16、xarray 8、pytest 5 |
| 本轮验证的 Commit | 45 / 45 |
| 本轮验证的代码文件 | 36,289，全部通过 Git blob 哈希比对（一致率 1.000，完整率 1.000） |
| 累计验证（含此前快照） | 116 个 Commit、98,850 个文件，全部一致 |
| Gold 路径覆盖率 | 72 / 72 = 1.000 |
| 向量覆盖率 | 36,278 / 36,289 = 0.9997（11 个 Git 补齐文件无向量） |

版本验证方式：按 SHA 浅拉取真实 Git tree，路径取自 git ls-tree，内容按 blob sha 与归档匹配；缺归档时从 Git 补齐并标为无向量。Gold 与 patch 未进入视图构建或排序。

## 3. 七种方法统一评测（45 条独立测试 Query）

协议：version 作用域、同一 Commit、同一候选集合、Top-10、扩展预算 10；route-v2 与 fusion-v1 参数为 2026-11-05 冻结值，本轮未调参。

| 方法 | R@1 | R@5 | R@10 | MRR@10 | nDCG@10 | All-gold Acc@10 | 两段式覆盖 | 中位耗时(s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A. BM25 | 0.178 | 0.357 | 0.523 | 0.302 | 0.341 | 0.489 | 0.590 | 1.26 |
| B. SWERank dense | 0.067 | 0.456 | 0.611 | 0.247 | 0.336 | 0.600 | 0.689 | 0.38 |
| C. fixed RRF | 0.278 | 0.701 | 0.842 | 0.468 | 0.554 | 0.822 | 0.853 | 0.43 |
| D. adaptive route-v2 | 0.267 | 0.623 | 0.842 | 0.462 | 0.542 | 0.822 | 0.853 | 0.43 |
| E. protected | 0.278 | 0.701 | 0.820 | 0.466 | 0.548 | 0.800 | 0.853 | 0.41 |
| F. confidence | 0.278 | 0.701 | 0.842 | 0.474 | 0.559 | 0.822 | 0.853 | 0.42 |
| G. selective | 0.256 | 0.701 | 0.842 | 0.449 | 0.541 | 0.822 | 0.853 | 0.41 |

分仓库 R@10：matplotlib RRF 0.833、Protected 0.771；sympy 两者 0.878；xarray 两者 0.938；pytest 两者 0.600。

## 4. Protected 是否优于固定 RRF

不优于。

- R@10：0.820 对 0.842，差值 -2.22pp，95% 配对 Bootstrap CI [-6.67pp, 0]，44 条 Query 同分、1 条下降、0 条提升。
- MRR@10：0.466 对 0.468，差值 -0.22pp，CI [-0.67pp, 0]。
- 唯一损失：matplotlib__matplotlib-26342；Protected 用 BM25 头名 galleries/users_explain/text/fonts.py 替换 RRF 的第 10 名，挤掉唯一 Gold lib/matplotlib/collections.py。

此前的 58,058 全局池测试同样显示 Protected 略低于 RRF（0.1444 对 0.1556）。两份结果方向一致，但候选池与协议不同，不能互相换算成“算法提升”。结论：第一阶段默认方法保持固定 RRF；Protected 作为负结果保留。

## 5. LocAgent 结构扩展

- 实际运行：45 个测试快照中 31 个有代码图；本轮新建 20 个（从 Git 验证视图构建），复用 11 个旧图。
- 结构扩展在检索响应中能正常返回邻居，示例：xarray 118f4d99 的一次查询返回 4 个 imports/invokes 邻居，关系字符串与 hops 完整。
- 两段式覆盖（严格 Top-10 与扩展邻居的并集）比 R@10 高：BM25 +6.7pp、dense +7.8pp、融合方法 +1.1pp。
- 尚未覆盖：14 个较大的 sympy 快照在 90 秒构图时限内未完成，状态记录在 results/eval/test_graph_build.json；这些快照的结构扩展不可用，严格排序不受影响。

## 6. 系统运行状态

| 项目 | 状态 |
|---|---|
| CLI | BM25/dense/融合均正常；version 与 commit 作用域可切换 |
| FastAPI /api/search | 200；返回 ranked、expanded、coverage、strategy、timing；新测试快照可直接查询 |
| /api/compare | 200；同一请求内返回七种方法 |
| /api/repos | 返回视图路径数、来源 git/archive 与缓存状态 |
| Web 前端 | 支持版本作用域、七策略、覆盖与来源展示 |
| commit 作用域 | 仅对已导出快照有效；元数据新增快照会明确告警“原始快照为空，请用 version 作用域” |
| 单元测试 | 53 项全部通过 |
| 子树完整性 | 116 个 Commit / 98,850 个文件内容一致，无缺失或额外路径 |

本轮新增工程修复：

- 新增 scripts/prepare_snapshots.py（按元数据补齐 manifest 条目）、scripts/build_test_graphs.py（从验证视图构图并带超时）。
- scripts/gitify_mirrors.py 的只读检查改为离线快速失败，避免缺失对象触发隐式网络拉取。
- app/index.py 对空的 commit 快照与无向量文件给出明确告警。

## 7. 已实现与未实现

已实现：BM25、SWERank dense、固定 RRF、route-v2、Protected/Confidence/Selective 融合、LocAgent 启发式结构扩展、Git 验证版本视图、统一 CLI/API/Web、统一评测脚本。

未实现（第二阶段计划）：反馈驱动检索、Codex 自动修复闭环、失败执行反馈、VS Code 插件。本阶段没有把这些写成已完成成果。

## 8. 仍存在的技术局限

1. 14 个大型 sympy 快照没有代码图，结构扩展在这些 Query 上不可用。
2. 语料是筛选后的 Python 子集；Commit 中非语料文件不进入索引，这是设计边界。
3. 11 个 Git 补齐文件没有 dense 向量，只能参与 BM25。
4. 浅克隆镜像不能做 merge-base 等祖先关系查询；版本判断依赖 tree，已验证 116 个 Commit。
5. 45 条测试 Query 集中在 4 个仓库，统计功效有限；Protected 的差异仅由 1 条 Query 产生，不能宣称显著。
6. 全局池历史结果与版本池结果不可直接比较。

## 9. 是否可以进入第二阶段

可以。检索接口、版本视图与评测基线已经可复现：固定 RRF 在独立测试集 R@10 0.842、MRR 0.468，且接口能返回稳定排序、结构邻居与覆盖信息。第二阶段应以固定 RRF 为默认检索基线，并把 14 个缺失的 sympy 代码图作为可选补强项。

## 10. 产物

- reports/stage1_independent_eval.md
- results/eval/stage1_independent_methods.csv
- results/eval/stage1_independent_per_query.csv
- results/eval/stage1_independent_records.jsonl / stage1_independent_summary.json
- results/eval/version_integrity.csv（116 行）
- results/eval/test_split_audit.json
- results/eval/test_graph_build.json
