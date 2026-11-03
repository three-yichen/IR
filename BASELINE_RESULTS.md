# 基线结果

本文件只记录已执行、可追溯的结果。2026-11-03 已在真实 SWE-bench Code Retrieval 数据上跑完全语料 BM25 基线（10 条真实 Bug Query）。

## 1. 实验配置

| 项 | 取值 |
|---|---|
| 数据集 | `SWEbenchCodeRetrieval`（本地 Parquet，已校验 md5） |
| 候选语料 | 全部 58,058 个代码文件，覆盖 12 个仓库、475 个 repo+commit 快照、11,531 个不同路径 |
| Query | 10 条真实 Bug Query（Parquet 顺序前 10 行：`astropy__astropy-12907` 至 `astropy__astropy-14309`） |
| 索引 | SQLite FTS5，`tokenize='unicode61 remove_diacritics 2 tokenchars ''_'''` |
| 字段与权重 | `doc_id`（UNINDEXED）、`title`（路径）、`text`（文件内容）；BM25 权重 `0.0, 1.0, 1.0` |
| 查询表达式 | issue 文本小写正则分词后去重，用 `OR` 连接的字面量短语；每条 query 有 73--314 个唯一词项 |
| 排序 | `ORDER BY bm25(...) ASC, doc_id ASC`；FTS5 分数为负、越负越相关，方向由单元测试和运行期断言验证 |
| 检索深度 | Top 10 |
| 粒度 | 文件；标签二值（qrels `score > 0`） |
| Gold 隔离 | 检索阶段不读 qrels；Gold 只在评价阶段读取，且仅在离线诊断脚本中做排名定位 |
| 运行位置 | 数据 `/home/three/ir-work/datasets/`，索引与结果 `/home/three/ir-work/results/`，临时文件 `/home/three/ir-work/tmp/` |

## 2. 主结果（commit 精确匹配，文件级）

10 条 query 的平均值：

| Recall@1 | Recall@5 | Recall@10 | MRR@10 | nDCG@5 | nDCG@10 |
|---:|---:|---:|---:|---:|---:|
| 0.000 | 0.200 | 0.300 | 0.0958 | 0.1131 | 0.1446 |

含义：10 条查询里，没有任何一条把 Gold 文件排在第 1；2 条进入 Top-5，3 条进入 Top-10。

补充：Hit@K 由审计脚本从同一批排名补算（归档结果未存该指标，见 `EVALUATION_AUDIT.md`）：

| Hit@1 | Hit@5 | Hit@10 |
|---:|---:|---:|
| 0.000 | 0.200 | 0.300 |

## 3. 逐 Query 结果

| Query | Gold 数 | 首个 Gold 排名（Top-10 内） | R@1 | R@5 | R@10 | MRR@10 | nDCG@5 | nDCG@10 | 检索耗时 (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| astropy__astropy-12907 | 1 | 3 | 0.000 | 1.000 | 1.000 | 0.333 | 0.500 | 0.500 | 2.78 |
| astropy__astropy-13033 | 1 | — | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 6.96 |
| astropy__astropy-13236 | 1 | 2 | 0.000 | 1.000 | 1.000 | 0.500 | 0.631 | 0.631 | 5.84 |
| astropy__astropy-13398 | 3 | — | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 11.59 |
| astropy__astropy-13453 | 1 | — | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 10.36 |
| astropy__astropy-13579 | 1 | — | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 12.58 |
| astropy__astropy-13977 | 1 | 8 | 0.000 | 0.000 | 1.000 | 0.125 | 0.000 | 0.316 | 9.98 |
| astropy__astropy-14096 | 1 | — | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 3.44 |
| astropy__astropy-14182 | 1 | — | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 3.84 |
| astropy__astropy-14309 | 1 | — | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 10.92 |

多条 Gold 的 query（13398，3 条）Recall 分母为 3，MRR 取第一个相关文档。

## 4. 补充诊断：路径级排名（不作为主指标）

语料里同一个路径会在多个 base commit 下重复出现（平均每路径 5 份，最多 121 份），而 Gold 标签绑定到唯一 commit。为区分“找错文件”和“找对文件但快照版本不对”，额外统计折叠 commit 后的路径级排名。这是诊断值，**不可与已发表数字直接比较**：

| 指标 | 值 |
|---|---:|
| Path-Level Recall@1 | 0.400 |
| Path-Level Recall@5 | 0.633 |
| Path-Level Recall@10 | 0.667 |
| Path-Level MRR@10 | 0.503 |

逐 Query 的 Gold 精确排名、路径排名、Top-10 不同路径数、词项覆盖见第 5 节与 `FAILURE_ANALYSIS.md`。

## 5. 逐 Query 结构性诊断

| Query | Gold commit 精确排名 | Gold 路径排名 | Top-10 中不同路径数 | Gold 文本覆盖 issue 词项 | Top-10 平均覆盖 | 语料被 OR 命中比例 |
|---|---:|---:|---:|---:|---:|---:|
| astropy__astropy-12907 | 3 | 1 | 2 | 0.548 | 0.622 | 99.2% |
| astropy__astropy-13033 | 4168 | 未进入前 50 | 3 | 0.220 | 0.516 | 99.7% |
| astropy__astropy-13236 | 2 | 1 | 3 | 0.707 | 0.649 | 98.6% |
| astropy__astropy-13398 | 23 | 5（另一条 10，第三条未进入前 50） | 3 | 0.132--0.323 | 0.428 | 99.7% |
| astropy__astropy-13453 | 834 | 未进入前 50 | 3 | 0.318 | 0.531 | 99.5% |
| astropy__astropy-13579 | 5111 | 未进入前 50 | 2 | 0.194 | 0.429 | 100.0% |
| astropy__astropy-13977 | 8 | 1 | 1 | 0.705 | 0.704 | 100.0% |
| astropy__astropy-14096 | 21 | 3 | 2 | 0.588 | 0.649 | 100.0% |
| astropy__astropy-14182 | 3021 | 1 | 3 | 0.203 | 0.535 | 100.0% |
| astropy__astropy-14309 | 14 | 2 | 3 | 0.399 | 0.458 | 100.0% |

## 6. 运行耗时与资源

| 阶段 | 耗时 | 说明 |
|---|---:|---|
| 建索引 | 26.1 s | 58,058 文档，60 个批量事务，约 2,271 docs/s，库文件 1.659 GB，未执行 FTS5 `optimize` |
| 检索（Top-10） | 78.3 s | 10 条 query，单条 2.78--12.58 s，平均 7.83 s |
| 评价 + 诊断扫描 | 约 83 s | 每条 query 额外一次 Top-100 有界扫描 |
| 总计 | 187.3 s | 峰值常驻内存约 3.88 GB |

硬件：22 逻辑 CPU、15 GiB 内存、无 GPU；数据与索引都在本地 ext4（`/` 盘），不在 Windows 挂载盘。

旧索引 `/mnt/f/IR/IR/results/swebench_fts5.sqlite`（上一轮中断运行的产物）保持原样未改动；本轮新索引在 `/home/three/ir-work/results/swebench_fts5.sqlite`。

## 7. 数据事实（解释指标的关键）

- 58,058 文件 = 11,531 个不同路径 × 475 个 repo+commit 快照（12 个仓库）。`setup.py` 这类路径在语料中出现 121 份。
- `OR` 查询几乎命中整个语料（98.6%--100%），因此排序由词频与长度归一化决定，长样板文件（`versioneer.py`、`release/fabfile.py`、`setup.py`、`doc/conf.py`）反复占据首位，且会跨仓库出现（astropy 的 issue 检索到 sympy / scikit-learn / xarray 的文件）。
- Top-10 列表里只有 1--3 个不同路径：同一路径的多个 commit 快照占据了多数名次。
- Top-100 中有 19 个条目是测试文件；`astropy__astropy-13579` 的 Top-10 全部是 `test_fitswcs.py`。

## 8. 与已发表数字的关系

本轮数字不可与 SWERank / LocAgent 等论文表格直接比较：

- 只用了 10 条 query（数据集共 500 条），且是 Parquet 顺序的前 10 条，不是随机抽样；
- 候选池是跨仓库、跨 commit 的全局 58,058 文件，且未做路径去重、仓库过滤或重排；
- 没有使用 embedding、reranker 或任何训练信号，只有纯词法 BM25。

## 9. 产物

| 文件 | 内容 |
|---|---|
| `results/swebench_bm25_10.jsonl` | 10 条逐 Query 原始结果 + 1 条聚合记录（含 Top-10 排名、分数、Gold id、指标、耗时） |
| `results/swebench_bm25_10_diagnostics.json` | 逐 Query 离线诊断（Global 精确排名、路径级排名、词项覆盖、命中比例） |
| `results/swebench_bm25_10_run.log` | 建索引 / 检索 / 评价三阶段的无缓冲运行日志 |
| `results/swebench_bm25_10_diagnostics.log` | 诊断脚本运行日志 |
| `results/metrics_audit.json` | 指标复核：重算全部指标、补算 Hit@K |
| `results/query_variants.jsonl` / `results/query_variants_summary.json` | 查询清洗 4 个变体的逐 Query 结果与汇总 |
| `results/protocol_controls.jsonl` / `results/protocol_controls_summary.json` | repo / version / version_superset 三种候选池的逐 Query 结果与汇总 |
| `results/failure_evidence_10.json` | 逐 Query 失败证据（已确认 / 已否定 / 假设） |
| `/home/three/ir-work/results/swebench_fts5.sqlite` | FTS5 索引（1.66 GB，可重建） |

复现命令见 `REPRODUCTION.md`。

## 10. 查询清洗对照（2026-11-03 追加）

协议不变：同一索引、同一 58,058 文件候选池、同一 BM25 权重、Top-10。只改查询文本。

| 变体 | 平均词项数 | R@1 | R@5 | R@10 | MRR@10 | nDCG@5 | nDCG@10 | 检索耗时 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| raw（归档基线） | 195.6 | 0.000 | 0.200 | 0.300 | 0.096 | 0.113 | 0.145 | 104.1 s |
| clean（去模板/URL/HTML/围栏） | 139.0 | 0.000 | 0.200 | 0.300 | 0.096 | 0.113 | 0.145 | 62.0 s |
| clean + 英文停用词 | 109.4 | 0.000 | 0.200 | 0.300 | 0.096 | 0.113 | 0.145 | 24.0 s |
| clean + 停用词 + 高 DF 词过滤（>5%） | 53.4 | 0.000 | 0.200 | 0.200 | 0.083 | 0.113 | 0.113 | 5.9 s |

结论：把查询从平均 196 个词项压到 109 个，四项主指标完全不变；继续过滤高频词后 Recall@10 反而从 0.30 降到 0.20（13977 掉出）。查询长度与模板噪声影响的是检索耗时（104 s → 5.9 s），不是召回。

同一批变体的路径级诊断（单独报告，不与上表混用）：

| 变体 | Path R@1 | Path R@5 | Path R@10 | Path MRR@10 |
|---|---:|---:|---:|---:|
| raw | 0.400 | 0.633 | 0.667 | 0.505 |
| clean | 0.400 | 0.633 | 0.667 | 0.498 |
| clean + 停用词 | 0.400 | 0.633 | 0.667 | 0.498 |
| + 高 DF 过滤 | 0.300 | 0.533 | 0.767 | 0.435 |

## 11. 版本感知对照（2026-11-03 追加）

详见 `PROTOCOL_CONTROLS.md`。候选池分别限制为同一仓库（repo）、base commit 版本视图（version）、base commit 及其历史版本（version_superset），其余条件不变。

| 条件 | 平均池大小 | Gold 在池内 | R@1 | R@5 | R@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 全局基线 | 58,058 | 12/12 | 0.000 | 0.200 | 0.300 | 0.096 | 0.145 |
| repo | 5,079 | 12/12 | 0.000 | 0.200 | 0.300 | 0.079 | 0.132 |
| version | 973 | 11/12 | 0.200 | 0.533 | 0.533 | 0.350 | 0.387 |
| version_superset | 3,479 | 12/12 | 0.100 | 0.300 | 0.333 | 0.198 | 0.229 |

解读：跨仓库污染不影响 Recall（repo 与全局相同）；把候选限制到 base commit 视图后 R@10 从 0.30 提升到 0.533，5 条 query 由失败转为命中。这是"不同 commit 同路径挤占排名"的量化结果。

## 12. 排除版本问题后的剩余失败

以 version 池为准（13453 因顺序代理映射失败，改用 version_superset 判定）：

| Query | 版本对照排名 | 判定 |
|---|---:|---|
| 12907 | 1 | 版本挤占已解决 |
| 13236 | 3 | 已命中，但正确文件排第 3（同模块 column.py、quantity.py 在前） |
| 13977 | 1 | 版本挤占已解决 |
| 14096 | 2 | 版本挤占已解决 |
| 14309 | 3 | 版本挤占已解决 |
| 13398 | 3（3 个 Gold 中命中 1 个） | 跨文件问题，仍有 2 个 Gold 缺失 |
| 13033 | 未命中（Gold 路径排 127） | 词法/语义不匹配 |
| 13453 | 未命中（Gold 路径排 31） | 词法/语义不匹配（superset 池内含 Gold 仍失败） |
| 13579 | 未命中（Gold 路径排 188） | 词法/语义不匹配，Top-10 全是测试文件 |
| 14182 | 未命中（Gold 路径排 116） | 词法/语义不匹配 |
