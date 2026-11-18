# 第一阶段独立测试报告

日期：2026-11-18。数据：SWEbenchCodeRetrieval。测试集来自 results/fusion/splits/test_queries.json，冻结于 2026-11-05（见 results/fusion/frozen_protocol.json 与 freeze_manifest.json）。本轮没有调整任何融合参数或规则。

## 1. 测试集核验

| 项目 | 数值 |
|---|---|
| Query 数量 | 45（去重后仍为 45） |
| 与开发集（53 条）重叠 | 0 |
| 与探索集（22 + 83 条）重叠 | 0 |
| 仓库 | matplotlib 16、sympy 16、xarray 8、pytest 5（按仓库分组，组间不混） |
| 有 Gold 的 Query | 45 / 45 |
| Gold 文档 / 路径 | 72 / 72 |
| 元数据缺失 | 0 |

冻结过程：规则与参数在 2026-11-05 的 53 条开发集上选定并冻结（protected 只保留 1 个候选）；冻结清单记录了配置哈希与测试集哈希；代码默认值与冻结配置的一致性由 tests/test_fusion.py 的 test_code_defaults_match_frozen_artifact 覆盖。本轮的 45 条 Query 从未参与参数选择。

## 2. 版本验证

45 条 Query 中有 37 个 base commit 此前没有导出快照。它们通过 scripts/prepare_snapshots.py 从公开元数据建立 manifest 条目，再用 scripts/gitify_mirrors.py 按 SHA 浅拉取真实 Git tree；视图由 app/versions.py 从 git ls-tree 构建，内容按 blob 哈希匹配。

| 指标 | 结果 |
|---|---|
| 验证的 Commit | 45 / 45（matplotlib 16、sympy 16、xarray 8、pytest 5） |
| 视图文件 | 36,289 |
| 内容一致 | 36,289（100%），不一致 0 |
| 缺失 / 额外文件 | 0 / 0 |
| Gold 路径覆盖率 | 72 / 72 = 100% |
| 向量覆盖率 | 36,278 / 36,289 = 99.97%（11 个从 Git 补齐的文件无向量） |
| 视图来源 | 45 / 45 为 git，全部 verified |

累计验证范围（含此前 79 个快照）：116 个 Commit、98,850 个文件，内容一致率 1.0，完整率 1.0。

## 3. 七方法统一结果（45 条独立测试 Query）

协议：version 作用域、同一 Commit、同一候选文件集合、Top-10、结构扩展预算 10、route-v2 与 fusion-v1 参数均未改动。

| 方法 | R@1 | R@5 | R@10 | MRR@10 | nDCG@10 | All-gold Acc@10 | Gold 覆盖 | 两段式覆盖 | 中位耗时(s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A. BM25 | 0.178 | 0.357 | 0.523 | 0.302 | 0.341 | 0.489 | 1.000 | 0.590 | 1.26 |
| B. SWERank dense | 0.067 | 0.456 | 0.611 | 0.247 | 0.336 | 0.600 | 1.000 | 0.689 | 0.38 |
| C. fixed RRF | **0.278** | **0.701** | **0.842** | 0.468 | 0.554 | **0.822** | 1.000 | 0.853 | 0.43 |
| D. adaptive route-v2 | 0.267 | 0.623 | **0.842** | 0.462 | 0.542 | **0.822** | 1.000 | 0.853 | 0.43 |
| E. protected | **0.278** | **0.701** | 0.820 | 0.466 | 0.548 | 0.800 | 1.000 | 0.853 | 0.41 |
| F. confidence | **0.278** | **0.701** | **0.842** | **0.474** | **0.559** | **0.822** | 1.000 | 0.853 | 0.42 |
| G. selective | 0.256 | **0.701** | **0.842** | 0.449 | 0.541 | **0.822** | 1.000 | 0.853 | 0.41 |

All-gold Acc@10：单一 Query 的全部 Gold 文件都进入 Top-10 的比例。多 Gold Query 的 Recall 分母为全部 Gold。

两段式覆盖：严格 Top-10 与结构扩展邻居的并集里包含 Gold 的比例；结构邻居从不占用严格排序名额。

### 结构扩展

- 45 个测试快照中 31 个有代码图（20 个本轮从验证视图新建，11 个复用已有图）；14 个较大的 sympy 快照在 90 秒时限内未完成构图，状态记录在 results/eval/test_graph_build.json。
- 有图快照的图中位路径覆盖率为 1.000（图中出现的路径与视图文件集合一致）。
- 两段式覆盖比 R@10 提高：BM25 +6.7pp、dense +7.8pp、融合类 +1.1pp。Protected 的严格 R@10 损失在扩展邻居里被补回，两段式覆盖与 RRF 相同（0.853），但结构扩展不改变严格排序指标。

## 4. Protected 与固定 RRF

逐 Query 配对（45 条）：

| 比较 | 差值均值 | 95% Bootstrap CI | 结论 |
|---|---:|---:|---|
| Protected − RRF，R@10 | −0.0222 | [−0.0667, 0.0] | 下降，CI 包含 0 |
| Protected − RRF，MRR@10 | −0.0022 | [−0.0067, 0.0] | 基本持平 |

- 44 条 Query 完全同分，只有 matplotlib__matplotlib-26342 从 R@10 1.0 变为 0.0。
- 该 Query 的唯一 Gold 是 lib/matplotlib/collections.py。RRF 把它排在第 10；Protected 用 BM25 头名 galleries/users_explain/text/fonts.py 替换了尾部槽位，使 Gold 掉出 Top-10。MRR 由 0.1 降到 0。
- 没有 Query 从失败变为命中，即 Protected 在这批独立数据上没有任何增益案例。

结论：**Protected 没有稳定优于固定 RRF；在两个不同的独立协议（本轮 version 池、此前的 58,058 全局池）上都略差。** 差异只来自一条 Query，统计上不能宣称显著变差，也不能宣称改进。第一阶段默认融合方法保持固定 RRF。

## 5. 分仓库

| 仓库 | Query | RRF R@10 | Protected R@10 | 说明 |
|---|---:|---:|---:|---|
| matplotlib | 16 | 0.833 | 0.771 | Protected 的唯一损失在此 |
| sympy | 16 | 0.878 | 0.878 | 完全一致 |
| xarray | 8 | 0.938 | 0.938 | 完全一致 |
| pytest | 5 | 0.600 | 0.600 | 完全一致 |

## 6. 与历史全局池结果的关系

此前的 test_eval（results/fusion/test_eval.summary.json）在 58,058 篇全局文档池上运行，R@10 只有 0.11–0.16；本轮在精确的 base-commit 视图上运行，R@10 为 0.52–0.84。两者候选集合与评价单位不同，不能互相比较或据此宣称算法提升。可以比较的只有同一轮、同一候选池内的方法差异。

## 7. 逐 Query 与复现

- 逐 Query 结果：results/eval/stage1_independent_per_query.csv（含 first-gold rank 与 Top-10 路径）。
- 方法汇总：results/eval/stage1_independent_methods.csv。
- 原始记录：results/eval/stage1_independent_records.jsonl。
- 版本明细：results/eval/version_integrity.csv（116 行，含本轮 45 行）。

复现：

    /home/three/ir-work/venvs/swerank/bin/python scripts/prepare_snapshots.py --qids results/fusion/splits/test_queries.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/gitify_mirrors.py --repos matplotlib/matplotlib,pydata/xarray,pytest-dev/pytest,sympy/sympy --output /home/three/ir-work/gitmirror/fetch_report_test.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/verify_version_views.py --rebuild --output results/eval/version_integrity.csv --summary results/eval/version_integrity.summary.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_app_methods.py --qids results/fusion/splits/test_queries.json --scopes version --output results/eval/stage1_independent_records.jsonl --summary results/eval/stage1_independent_records.summary.json
    /home/three/ir-work/venvs/swerank/bin/python scripts/analysis/independent_eval_report.py results/eval/stage1_independent_records.jsonl --methods-csv results/eval/stage1_independent_methods.csv --per-query-csv results/eval/stage1_independent_per_query.csv --summary results/eval/stage1_independent_summary.json
