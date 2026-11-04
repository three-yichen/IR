# LocAgent 代码结构检索复现报告

本文件区分三件事：(a) 官方代码原样运行的部分，(b) 用官方图与官方遍历语义、但替换了 LLM 决策的部分，(c) 完全没有复现的部分。

## 1. 复现对象

| 项 | 内容 |
|---|---|
| 官方仓库 | `https://github.com/gersteinlab/LocAgent`，本地 clone 固定提交 `4935b557326c154bad8e8dcf3747cc8d32d1f387`（`/home/three/ir-work/src/LocAgent`） |
| 图格式 | `dependency_graph/build_graph.py` 的 v2.3 异构图 |
| 节点 | `directory` / `file` / `class` / `function` |
| 边 | `contains` / `imports` / `invokes` / `inherits` |
| 官方依赖 | `requirements.txt` 含 `llama-index`、`azure-identity`、`openai`、`tree-sitter` 等；实际建图只用到 `networkx` + `matplotlib` + 标准库 `ast` |

### 1.1 许可证

仓库根目录 `LICENSE` 为 Apache License 2.0。图构建与遍历代码可自由使用；`Qwen2.5-Coder-*-CL` 权重与 Loc-Bench 数据有各自条款，本项目未下载这两项。

## 2. 实际运行了什么

| 能力 | 状态 | 说明 |
|---|---|---|
| 解析 Python 项目结构 | 已运行 | 官方 `build_graph(repo_path)` 原样调用，未修改 |
| 文件/类/函数节点与 `contains` 边 | 已运行 | 同上 |
| `imports` / `invokes` / `inherits` 边 | 已运行 | 已解析并统计，见第 4 节 |
| 根据 Bug 描述检索种子实体 | 部分复现 | 官方 `build_module_retriever_from_graph` 用 llama-index BM25 索引实体 `nid`；本项目用相同设计（实体名 BM25），但 BM25 由本地实现，tokenizer/stemmer 不完全相同 |
| 结构扩展候选 | 已运行 | 官方 `RepoDependencySearcher.get_neighbors` + `traverse_graph_structure` 的 hop/方向语义 |
| 输出检索位置与结构证据 | 已运行 | 每条结果保存 seed 节点、扩展节点数、按文件聚合的 hop 距离 |
| LLM Agent 循环（SearchEntity/TraverseGraph/RetrieveEntity 由 gpt-4o 决策） | **未复现** | 需要 Azure/OpenAI API 与预算；本项目不使用付费 API |
| LocAgent 论文指标（file Acc@1/3/5 等） | **未复现** | 协议不同（Loc-Bench / SWE-bench Lite 官方处理版），且没有 Agent |

因此本文件所有结构检索数字都标注为 **structure-only baseline（LocAgent graph + lexical seeds + graph expansion）**，不能称为 LocAgent 复现。

## 3. 数据：从语料重建仓库快照

语料每条记录的 `id` 形如 `repo:commit:path`，因此可以严格重建「某仓库在某 base commit 的文件树」。脚本 `scripts/locagent/export_snapshots.py` 只读取 query 的 `repo` 与 `base_commit`（来自 SWE-bench 元数据），不读 patch、不读 gold 路径。

**重要数据事实**：这份语料里的「仓库快照」并不完整。同一仓库不同 commit 的快照文件数从 7 到 1,044 不等（例如 `astropy__astropy-13453` 只有 7 个文件），远少于真实仓库规模。因此：

- 结构检索与「版本池」BM25 的候选集都是这份不完整快照；
- 该快照内找不到的 Gold 文件，任何方法都无法在该池内命中；
- 这与真实工程场景（完整 checkout）不同，是复现的核心限制之一。

## 4. 图构建结果

22 个快照共 186,738 个节点、748,047 条边（统计见 `results/locagent_graph_stats_all.json`）。

| Query | 快照文件 | 节点 | 边 | contains | imports | invokes | inherits | 建图秒数 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| astropy__astropy-12907 | 873 | 18,075 | 80,440 | 18,330 | 6,542 | 54,009 | 1,559 | 99.9 |
| astropy__astropy-13033 | 166 | 4,906 | 14,376 | 4,975 | 1,000 | 7,980 | 421 | 15.3 |
| astropy__astropy-13236 | 226 | 8,979 | 25,787 | 9,086 | 1,597 | 14,519 | 585 | 37.1 |
| astropy__astropy-13398 | 343 | 10,530 | 28,704 | 10,699 | 1,905 | 15,216 | 884 | 34.0 |
| astropy__astropy-13453 | 7 | 255 | 408 | 254 | 13 | 131 | 10 | 0.8 |
| astropy__astropy-13579 | 25 | 1,007 | 2,085 | 1,013 | 56 | 989 | 27 | 4.2 |
| astropy__astropy-13977 | 827 | 18,001 | 79,773 | 18,258 | 6,550 | 53,418 | 1,547 | 112.3 |
| astropy__astropy-14096 | 78 | 3,664 | 9,878 | 3,694 | 251 | 5,739 | 194 | 14.8 |
| astropy__astropy-14182 | 45 | 2,547 | 5,583 | 2,573 | 69 | 2,763 | 178 | 9.5 |
| astropy__astropy-14309 | 311 | 9,650 | 26,897 | 9,898 | 1,725 | 14,375 | 899 | 34.3 |
| django__django-10554 | 984 | 24,907 | 78,316 | 24,993 | 5,353 | 44,556 | 3,414 | 148.9 |
| django__django-10914 | 94 | 5,389 | 11,988 | 5,397 | 284 | 6,059 | 248 | 17.7 |
| matplotlib__matplotlib-13989 | 852 | 10,153 | 20,890 | 10,219 | 385 | 9,745 | 541 | 33.3 |
| matplotlib__matplotlib-20488 | 799 | 10,256 | 20,789 | 10,321 | 357 | 9,609 | 502 | 34.9 |
| mwaskom__seaborn-3069 | 142 | 2,749 | 7,909 | 2,748 | 550 | 4,459 | 152 | 8.7 |
| psf__requests-1142 | 69 | 539 | 1,393 | 541 | 276 | 520 | 56 | 1.6 |
| pydata__xarray-2905 | 149 | 5,016 | 24,682 | 5,039 | 1,563 | 17,884 | 196 | 36.0 |
| pylint-dev__pylint-4551 | 781 | 6,445 | 11,949 | 6,479 | 720 | 4,374 | 376 | 8.6 |
| pytest-dev__pytest-10051 | 236 | 5,516 | 7,887 | 5,555 | 57 | 2,212 | 63 | 11.3 |
| scikit-learn__scikit-learn-10297 | 660 | 7,346 | 59,957 | 7,368 | 5,294 | 46,718 | 577 | 33.6 |
| sphinx-doc__sphinx-10323 | 514 | 7,481 | 32,094 | 7,514 | 1,950 | 22,081 | 549 | 31.5 |
| sympy__sympy-11618 | 1,044 | 23,327 | 196,262 | 23,381 | 23,147 | 148,566 | 1,168 | 715.0 |

`invokes` 边占绝大多数，主要来自函数体内按名字匹配调用目标；这类边对静态分析的精度依赖很强（同名函数、动态 dispatch、装饰器都会引入噪声），本轮没有人工标注来估计其精度，因此在结论中只把它当作「扩展候选」信号。

## 5. 结构检索基线设计

脚本：`scripts/locagent/structural_retrieval.py`。

1. **种子**：对图中所有非测试、非目录节点做 BM25。两种文档表示：
   - `nid`：只有实体 id（例如 `astropy/modeling/separable.py:separability_matrix`），对应官方 `SearchEntity` 的索引方式；
   - `code`：实体 id + 前 2,000 字符代码，用于检验「实体名太短、词法信号不足」的假设。
2. **扩展**：从 Top-10 种子出发做 BFS，`direction ∈ {downstream, upstream, both}`，`hops ∈ {0,1,2}`，可选边类型过滤（`imports`/`invokes`/`inherits`），测试文件在扩展中排除（官方行为）。
3. **聚合**：实体分数按 `decay**hop` 累加到所属文件，`decay=0.5`。
4. **输出**：完整快照文件排名（未被结构信号触及的文件补 0 分），Top-10 与 Gold 排名逐条保存。

## 6. 结果（版本池，22 条 Query）

| 方法 | R@1 | R@5 | R@10 | Hit@10 | MRR@10 | nDCG@10 | s/query |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25（同池基线） | 0.227 | 0.606 | 0.652 | 0.682 | 0.369 | 0.436 | 1.0 |
| 结构：nid 种子，无扩展 | 0.197 | 0.458 | 0.458 | 0.545 | 0.358 | 0.355 | 0.35 |
| 结构：nid 种子 + 1 跳 imports/invokes | 0.197 | 0.473 | 0.542 | 0.591 | 0.362 | 0.386 | 0.39 |
| 结构：nid 种子 + 2 跳 | 0.197 | 0.473 | 0.473 | 0.545 | 0.358 | 0.363 | 0.47 |
| 结构：代码种子，无扩展 | 0.227 | 0.538 | 0.538 | 0.591 | 0.361 | 0.394 | 1.17 |
| 结构：代码种子 + 1 跳 | 0.227 | 0.492 | 0.598 | 0.636 | 0.366 | 0.415 | 1.25 |
| BM25 + 结构（β=0.05） | 0.182 | 0.652 | **0.697** | **0.727** | 0.366 | **0.448** | 1.4 |

读法：

- 结构检索**单独使用**不如 BM25。原因很直接——没有 LLM 把 issue 改写成实体查询，种子只能靠 issue 原文与符号名的词法重叠；
- 图扩展本身有效：nid 种子从 0.458（无扩展）升到 0.542（1 跳），代码种子从 0.538 升到 0.598；2 跳反而退化（0.473）；
- 结构信号最有价值的位置是**候选扩展**：在 BM25 排序上加很小的图权重（β=0.05），R@10 0.652→0.697、Hit@10 0.682→0.727，MRR 基本不变；
- **多文件 Bug**（13398，3 个 Gold）：BM25 只覆盖 1/3，结构（nid 种子 + 1 跳）覆盖 2/3，且首个 Gold 排到第 1 名。

失败形态：`astropy-13977`（BM25 第 1 → 结构第 40）、`astropy-14309`（BM25 第 2 → 加权重排后第 7）。结构扩展会引入同模块的相邻文件，在「BM25 已经排对」的情况下反而造成干扰。

## 7. 成本

| 阶段 | 成本 |
|---|---|
| 建图 | 单快照 0.7 s（7 文件）到 117 s（873 文件、18,075 节点）；22 个快照合计约 20 分钟（与编码任务共享 22 核） |
| 检索 | 每条 Query 0.2–1.1 s（实体 BM25 + 图扩展），内存 < 1 GB |
| 存储 | 图 pickle 每个快照 1–40 MB |

对比：BM25 池检索约 1.4 s/Query；SWERank 的编码成本（3.5 h / 58k 文档）在图方法中不存在，但结构方法需要为每个仓库版本建图。

## 8. 复现命令

```bash
# 1) 重建快照（示例：10 条 astropy Query + 12 条跨仓库 Query）
python scripts/locagent/export_snapshots.py \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --metadata /home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet \
  --queries /home/three/ir-work/datasets/SWEbenchCodeRetrieval/queries/queries-00000-of-00001.parquet \
  --output-dir /home/three/ir-work/repos --qids <ids...>

# 2) 官方建图
python scripts/locagent/build_graphs.py \
  --locagent-src /home/three/ir-work/src/LocAgent \
  --repos-dir /home/three/ir-work/repos --graph-dir /home/three/ir-work/graphs \
  --output /home/three/ir-work/results/locagent_graph_stats_all.json

# 3) 结构检索
python scripts/locagent/structural_retrieval.py \
  --locagent-src /home/three/ir-work/src/LocAgent \
  --dataset-dir ... --repos-dir ... --graph-dir ... \
  --output results/locagent_struct_seednid_hop1.jsonl \
  --seed-mode nid --hops 1 --direction both --edge-types imports invokes --query-count 0
```

## 9. 已知限制

- 没有 LLM：种子来自 issue 原文的 BM25，无法像官方 Agent 那样把 issue 改写成实体查询、或按图反馈调整方向与 hop，因此种子质量明显低于论文设置；
- 快照不完整（7–1,044 文件），与真实仓库规模不符；
- BM25 实现与 llama-index 的 tokenizer/stemmer 不同（已用 `camelCase`/下划线切分，未做英文词干）；
- 只在文件级评价，没有模块/函数级 gold（数据本身是文件级）；
- 没有复现 `RetrieveEntity` 的代码片段返回与 `SearchEntity` 的多粒度搜索策略。
