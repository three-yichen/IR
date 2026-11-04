# 复现说明

## 状态

截至 2026-11-03，本仓库已完成：文献与官方实现审计、真实数据下载与校验、**全语料 BM25 检索基线（58,058 文件 / 10 条真实 Bug Query）**、指标协议审计、查询清洗对照、版本感知对照与失败归因。

- 指标与协议：`EVALUATION_AUDIT.md`
- 版本感知对照：`PROTOCOL_CONTROLS.md`
- 指标与对照结果：`BASELINE_RESULTS.md`
- 失败归因（已确认 / 已否定 / 假设）：`FAILURE_ANALYSIS.md`

尚未运行 embedding、reranker 或任何官方模型；未下载模型权重，未使用 GPU，未运行自动修复。

## 1. 运行环境

| 项 | 取值 |
|---|---|
| 系统 | WSL2，Linux 6.6.87 |
| Python | 3.12.3（项目内 `.venv`） |
| 关键依赖 | `pyarrow 18.1.0`；SQLite `3.45.1`（内建 FTS5 已编译可用） |
| CPU / 内存 | 22 逻辑 CPU / 15 GiB（运行时峰值常驻约 3.88 GB） |
| GPU | 无 |
| 磁盘 | `/`（/dev/sdd）剩余约 910 GB；`/mnt/f` 剩余约 106 GB |

## 2. 数据与目录布局

| 用途 | 路径 | 说明 |
|---|---|---|
| 原始数据（保留） | `/mnt/f/IR/IR/datasets/SWEbenchCodeRetrieval` | 不移动、不删除 |
| 工作副本 | `/home/three/ir-work/datasets/SWEbenchCodeRetrieval` | 从 F 盘复制，md5 一致 |
| 索引 | `/home/three/ir-work/results/swebench_fts5.sqlite` | 1.659 GB，35 秒内可重建 |
| 临时文件 | `/home/three/ir-work/tmp/` | `SQLITE_TMPDIR` 指向此处 |
| 旧索引（保留） | `/mnt/f/IR/IR/results/swebench_fts5.sqlite` | 上一轮中断运行的产物，本轮未修改、未删除 |

数据校验（复制前后一致）：

| 文件 | 行数 | md5 |
|---|---:|---|
| corpus-00000-of-00003.parquet | 19,353 | de87f0ba3a7de87e55f54f78a1126738 |
| corpus-00001-of-00003.parquet | 19,353 | 65f40db30de394c3f1c93d9cfe2f0db5 |
| corpus-00002-of-00003.parquet | 19,352 | 1acd449a1c4d7262b52bd117d3db27c4 |
| queries-00000-of-00001.parquet | 500 | c48665857c8f2b04b5b258b4d1477b29 |
| test-00000-of-00001.parquet（qrels） | 621 | 648885c7b794af6800bb0723c4e2fc76 |

## 3. 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/run_swebench_fts5.py` | 建 FTS5 索引 → BM25 Top-k 检索 → 离线评价，三阶段带无缓冲日志 |
| `scripts/diagnose_swebench_fts5.py` | 只读诊断：Gold 全局排名、折叠 commit 的路径级排名、词项覆盖 |
| `scripts/audit_metrics.py` | 从归档排名重算全部指标并与存档值比对，补算 Hit@K |
| `scripts/run_query_variants.py` | 在不变协议下比较 raw / clean / clean_stop / clean_stop_df 四个查询变体 |
| `scripts/run_protocol_controls.py` | repo / version / version_superset 三种候选池的版本感知对照 |
| `scripts/build_failure_evidence.py` | 合并四组结果，生成逐 Query 失败证据（含确认/否定/假设） |
| `ir_tool/evaluation.py` | Recall@K / Hit@K / MRR@K / nDCG@K 的唯一实现来源 |
| `scripts/audit_swebench_parquet.py` | Parquet schema/行数/qrel 引用一致性审计 |
| `tests/test_fts5_bm25_ranking.py` | FTS5 BM25 方向、并列名次、查询表达式与指标单元测试 |
| `tests/test_evaluation.py` | 多 Gold、K 截断、分级增益、与朴素参考实现交叉验证 |

## 4. 本轮对脚本的修改

| 修改 | 原因 |
|---|---|
| 移除建索引后的 FTS5 `optimize` | 上一轮在 29 分 55 秒时被终止，日志停在建索引阶段；`optimize` 会整体重写 1.6 GB 索引，对 10 条查询的检索质量没有影响 |
| 移除逐 Gold 的全局精确排名统计 | 原实现对每个 Gold 执行一次 `count(*)` 全量扫描（12 次、每次数秒到数十秒），是上一轮耗时的主要来源；改为一次有界 Top-100 扫描 |
| 批量事务插入 | 每 2,048 行一个 `BEGIN/COMMIT`，并关闭 rollback journal 与 fsync（索引可重建），吞吐约 2,271 docs/s |
| 无缓冲日志 | `print(..., flush=True)` + `--log-file`，重定向到文件时仍能实时看到 `index` / `retrieve` / `evaluate` 三个阶段 |
| 验证 BM25 升序语义 | FTS5 的 `bm25()` 返回负值、越负越相关；单元测试覆盖方向、并列名次、未命中文档，运行时再用 `verify_bm25_ordering` 在真实索引上断言，不满足就直接失败退出 |
| 新增 `--max-docs` 与 `--tmp-dir` | 小规模冒烟与临时文件落盘，避免默认写到系统 `/tmp` |

实测效果：索引从“29 分 55 秒未完成”变为 26.1 秒完成；全流程（索引 + 10 条查询 + 评价）187.3 秒。

## 5. 复现命令

```bash
# 0) 语法检查与单元测试（必须通过再跑真实数据）
.venv/bin/python -m py_compile scripts/run_swebench_fts5.py scripts/diagnose_swebench_fts5.py
.venv/bin/python -m unittest discover -s tests -v          # 16 tests

# 1) 复制数据到本地盘（F 盘原件保留），并校验 md5
mkdir -p /home/three/ir-work/datasets/SWEbenchCodeRetrieval/{corpus,queries,data} \
         /home/three/ir-work/results /home/three/ir-work/tmp
cp datasets/SWEbenchCodeRetrieval/corpus/*.parquet  /home/three/ir-work/datasets/SWEbenchCodeRetrieval/corpus/
cp datasets/SWEbenchCodeRetrieval/queries/*.parquet /home/three/ir-work/datasets/SWEbenchCodeRetrieval/queries/
cp datasets/SWEbenchCodeRetrieval/data/*.parquet    /home/three/ir-work/datasets/SWEbenchCodeRetrieval/data/
md5sum datasets/SWEbenchCodeRetrieval/*/*.parquet /home/three/ir-work/datasets/SWEbenchCodeRetrieval/*/*.parquet

# 2) 小规模冒烟（3,000 文件 / 2 条 query，写到 tmp，不污染正式索引）
.venv/bin/python scripts/run_swebench_fts5.py \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --database /home/three/ir-work/tmp/smoke_fts5.sqlite \
  --output /home/three/ir-work/tmp/smoke_bm25_2.jsonl \
  --query-count 2 --top-k 10 --max-docs 3000 --rebuild \
  --tmp-dir /home/three/ir-work/tmp

# 3) 正式实验：全量索引 + 10 条真实 query
.venv/bin/python -u scripts/run_swebench_fts5.py \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --database /home/three/ir-work/results/swebench_fts5.sqlite \
  --output /home/three/ir-work/results/swebench_bm25_10.jsonl \
  --query-count 10 --top-k 10 --diagnostic-depth 100 --rebuild \
  --tmp-dir /home/three/ir-work/tmp \
  --log-file /home/three/ir-work/results/swebench_bm25_10_run.log

# 4) 离线诊断（只读，不影响检索结果）
.venv/bin/python -u scripts/diagnose_swebench_fts5.py \
  --database /home/three/ir-work/results/swebench_fts5.sqlite \
  --results /home/three/ir-work/results/swebench_bm25_10.jsonl \
  --qrels /home/three/ir-work/datasets/SWEbenchCodeRetrieval/data/test-00000-of-00001.parquet \
  --output /home/three/ir-work/results/swebench_bm25_10_diagnostics.json
```

### 追加实验（本轮）

```bash
# 5) 指标审计：重算 + 补算 Hit@K
.venv/bin/python scripts/audit_metrics.py \
  --results results/swebench_bm25_10.jsonl --output results/metrics_audit.json

# 6) 查询清洗对照（协议不变，只改查询文本）
.venv/bin/python -u scripts/run_query_variants.py \
  --database /home/three/ir-work/results/swebench_fts5.sqlite \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --output results/query_variants.jsonl --summary results/query_variants_summary.json \
  --query-count 10 --top-k 10

# 7) 版本感知对照：需要 SWE-bench 公开元数据里的 repo / base_commit / created_at
mkdir -p /home/three/ir-work/datasets/swebench_metadata
curl -L -o /home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet \
  https://hf-mirror.com/datasets/princeton-nlp/SWE-bench/resolve/main/data/test-00000-of-00001.parquet
.venv/bin/python -u scripts/run_protocol_controls.py \
  --database /home/three/ir-work/results/swebench_fts5.sqlite \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --instance-metadata /home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet \
  --output results/protocol_controls.jsonl --summary results/protocol_controls_summary.json \
  --query-count 10 --top-k 10

# 8) 汇总逐 Query 证据
.venv/bin/python scripts/build_failure_evidence.py \
  --baseline results/swebench_bm25_10.jsonl \
  --diagnostics results/swebench_bm25_10_diagnostics.json \
  --variants results/query_variants.jsonl \
  --controls results/protocol_controls.jsonl \
  --qrels /home/three/ir-work/datasets/SWEbenchCodeRetrieval/data/test-00000-of-00001.parquet \
  --output results/failure_evidence_10.json
```

去掉 `--rebuild` 时脚本会复用已有索引，并校验行数与语料一致（不一致直接报错，不静默复用）。

## 6. 可复现的结果

| 项 | 值 |
|---|---|
| 索引行数 | 58,058（与 Parquet 行数一致） |
| 查询数 | 10（Parquet 顺序前 10 条） |
| Recall@1 / @5 / @10 | 0.000 / 0.200 / 0.300 |
| MRR@10 | 0.0958 |
| nDCG@5 / @10 | 0.1131 / 0.1446 |
| 建索引 / 检索 / 总计 | 26.1 s / 78.3 s / 187.3 s |

追加实验的可复现值：

| 项 | 值 |
|---|---|
| 指标重算误差 | 0.0（10 条 query 全部一致） |
| Hit@1 / @5 / @10 | 0.000 / 0.200 / 0.300 |
| 查询清洗后的 R@10 | clean 0.30、clean+停用词 0.30、+高 DF 过滤 0.20（基线 0.30） |
| version 池 R@10 / MRR@10 | 0.533 / 0.350（全局基线 0.300 / 0.096） |
| repo 池 R@10 | 0.300（与全局相同） |
| version 池 Gold 覆盖率 | 11/12（13453 因 commit 顺序代理失败，superset 池为 12/12） |

## 7. SWERank 复现条件

**已具备**：可复核的数据校验流程、FTS5 BM25 全语料基线、文件级评价协议与逐 Query 原始结果、CPU 侧可运行的诊断脚本。

**仍缺**：

- 官方处理版 SWE-Bench-Lite / LocBench 数据（README 指向外部共享下载，仓库内没有）；
- `SweRankEmbed-Small/Large` 权重与 `requirements.txt` 里固定的 torch 2.6 / transformers 4.51 / faiss 等依赖；
- GPU 与 vLLM：`SweRankLLM` reranker 需要 vLLM 推理，当前无 GPU、内存 15 GiB，不具备运行条件；
- Retriever 训练脚本：官方仓库明确未包含，从 SweLoc 训练开始的完整流程无法复现。

**判断**：在获得模型与处理数据的下载许可后，可以做 **Retriever 推理接口的 CPU 小样本复现**（限制 batch 与序列长度，只跑少量 query/候选，记录 revision 与 checksum）；完整 SWERank 复现（含 LLM reranker 与论文 300 条 Lite 数字）当前不具备条件。数据版本也必须先对齐：论文的 300 条 SWE-Bench-Lite 与官方 534 条 Lite 不是同一测试集。

## 8. 固定参考

| 项目 | 官方入口 | 公开实现边界 |
|---|---|---|
| SWERank | `SalesforceAIResearch/SweRank`，main；arXiv:2505.07849 / ICLR 2026 | Retriever/Reranker 推理与评测脚本、依赖、运行 shell 公开；Retriever 训练脚本未包含；处理版数据走外部共享 |
| LocAgent | `gersteinlab/LocAgent`，master；ACL 2025 | 图构建、搜索/导航、Agent、评价入口公开；完整复现需 Loc-Bench/SWE-bench、仓库快照、图/BM25 索引，以及外部 API 或大本地模型 |
| SWE-Explore | `Qiushao-E/SWE-Explore-Bench`，main；arXiv:2606.07297 | 评价器、explorer 接口、BM25/TF-IDF 基线与数据构建脚本公开；其 benchmark 是 line-level、trajectory-grounded |

固定提交：SWERank `d3df5088485eda13c7eebfcd6250052fd276f1a3`；LocAgent `4935b557326c154bad8e8dcf3747cc8d32d1f387`；SWE-Explore `5602f031f2d9562d0a805f83402b536e831a5a11`。

## 9. SWERank 官方流程（未执行，供后续对照）

1. 准备官方处理版 `datasets` 目录。
2. `script/run_retriever.sh` 默认 function-level 检索，batch size 128。
3. `script/run_rerank.sh` 使用 Retriever JSON，默认 `TOP_K=100`、`WINDOW_SIZE=10`、`STEP_SIZE=5`，调用 `SweRankLLM-Small/Large`。
4. 训练数据构造包含 issue/PR 收集、hard-negative mining、reranker 数据构造；Retriever 训练脚本不在公开仓库中。

## 10. 本轮已执行的复现（2026-11-03 / 04）

上一节描述的是官方流程；本节记录本轮**实际跑完**的替代协议。

| 实验 | 脚本 | 结果文件 |
|---|---|---|
| 数据集统计 | `scripts/swerank_dataset_stats.py` | `results/swerank/dataset_stats.json` |
| SweRank 全量编码 + 全局检索（10 条 Query） | `scripts/swerank/run_swerank_retrieval.py` | `results/swerank/swerank256_global_10.jsonl` |
| SweRank 83 条跨仓库 Query | 同上 + `results/locagent/query_sample_96.json` | `results/swerank/swerank256_global_83.jsonl` |
| SweRank 版本池（22 条） | 同上 + `--pool-manifest` | `results/swerank/swerank256_pool_22.jsonl` |
| 快照重建 | `scripts/locagent/export_snapshots.py` | `/home/three/ir-work/repos/manifest.json` |
| LocAgent 官方建图 | `scripts/locagent/build_graphs.py` | `results/locagent/locagent_graph_stats_all.json` |
| 结构检索（多种子/hop） | `scripts/locagent/structural_retrieval.py` | `results/locagent/locagent_struct22_*.jsonl` |
| 同池 BM25 | `scripts/eval/run_pool_bm25.py` | `results/bm25_pool_22.jsonl` |
| BM25+结构融合 | `scripts/eval/fuse_rankings_structure.py` | `results/locagent/fuse_bm25_struct_22.jsonl` |
| SweRank+结构融合 | 同上 | `results/locagent/fuse_dense_struct_22.jsonl` |
| 全局 BM25（83 条） | `scripts/eval/run_fts5_global_qids.py` | `results/bm25_global_83.jsonl` |

运行环境：WSL2，Intel Core Ultra 7 155H（22 线程，AVX2），15 GiB 内存，无 GPU；Python 3.12.3；独立 venv `/home/three/ir-work/venvs/swerank`。

关键一次性成本：SweRank 编码 58,058 文档 13,684 s（4.24 docs/s）；LocAgent 建图 22 个快照，`sympy` 单快照 715 s，其余 0.8–149 s。

配置：`configs/swerank_seq256.json`、`configs/locagent_struct.json`；日志：`results/logs/`。

### 10.1 常用命令

```bash
PY=/home/three/ir-work/venvs/swerank/bin/python

# 快照重建（按 Query 的 repo + base_commit）
$PY scripts/locagent/export_snapshots.py --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --metadata /home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet \
  --queries /home/three/ir-work/datasets/SWEbenchCodeRetrieval/queries/queries-00000-of-00001.parquet \
  --output-dir /home/three/ir-work/repos --qids <ids...>

# 官方建图
$PY scripts/locagent/build_graphs.py --locagent-src /home/three/ir-work/src/LocAgent \
  --repos-dir /home/three/ir-work/repos --graph-dir /home/three/ir-work/graphs \
  --output /home/three/ir-work/results/locagent_graph_stats_all.json

# 结构检索（代码种子 + 1 跳）
$PY scripts/locagent/structural_retrieval.py --locagent-src /home/three/ir-work/src/LocAgent \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --repos-dir /home/three/ir-work/repos --graph-dir /home/three/ir-work/graphs \
  --output results/locagent/locagent_struct22_seedcode_hop1_both_dep.jsonl \
  --seed-mode code --hops 1 --direction both --edge-types imports invokes --query-count 0

# 排序 + 结构融合（BM25 或 dense 结果作为基排序）
$PY scripts/eval/fuse_rankings_structure.py --locagent-src /home/three/ir-work/src/LocAgent \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --repos-dir /home/three/ir-work/repos --graph-dir /home/three/ir-work/graphs \
  --base-results results/swerank/swerank256_pool_22.jsonl \
  --output results/locagent/fuse_dense_struct_22.jsonl --betas 0.0 0.05 0.1 0.25 0.5
```
