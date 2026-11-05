# 证据感知融合设计（fusion-v1）

本文描述本轮新增的三种 training-free 融合方法、冻结参数和双层输出策略。在线检索只读取 Bug 文本、BM25 排名、SWErank dense 排名和代码图；Gold 文件、Qrels、patch 与测试结果只进入离线评价。

## 1. 数据与协议

### 1.1 Query 审计

审计覆盖 SWE-bench Code Retrieval 的全部 500 条 Query。逐 Query 的仓库、完整 base commit、Qrels 数、是否导出快照以及所属历史实验集记录在 `results/fusion/audit_queries.json`。

| 项目 | 数量 |
|---|---:|
| Query | 500 |
| Qrels | 621 |
| 多 Gold Query | 70 |
| 旧 22 条版本探索集 | 22 |
| 旧 83 条全局探索集 | 83 |
| 旧 41 条锁定测试集 | 41 |
| 22 与 83 的交集 | 11 |
| 加上新开发集与新测试集后的已使用 Query | 233 |
| 至此仍未使用 | 267 |

旧 41 条集合在以前的阶段已经执行过，但本轮没有用它调整新融合参数。新划分从当时尚未使用的 365 条中生成，并在旧集之外保持独立。

### 1.2 按仓库分组的新划分

仓库整体分到一侧，Query 再按仓库和固定 seed 抽样。开发和测试没有共享仓库，避免同一仓库的代码、版本和问题风格泄漏到测试侧。

| 集合 | 仓库 | Query 数 |
|---|---|---:|
| Development | django, sphinx, scikit-learn, astropy | 53 |
| New independent test | sympy, matplotlib, xarray, pytest | 45 |

seed 为 `20261105`，每仓库上限 16。名单和分组见 `results/fusion/splits/`。

### 1.3 冻结顺序

1. 在 53 条开发 Query 上扫描参数。
2. 按 Recall@10、Hit@10、MRR@10、nDCG@10、Recall@5、Recall@1、较低成本的字典序选参数。
3. 写 `results/fusion/frozen_config.json`、`frozen_protocol.json` 与带 SHA-256 的 `freeze_manifest.json`。
4. 冻结后才执行 45 条新测试集。
5. 结构策略也先在开发子集上确定，再写 `structure_frozen_config.json` 并执行测试子集。

任何在线路由和融合权重都不读取 Gold。离线评测器在检索完成后才根据 Qrels 算指标。

## 2. 输入表示

两个检索器都在 58,058 个全局语料文档上产生 Top-200 候选：

- BM25：Okapi BM25，查询包含 issue 文本、路径和代码词。
- SweRank dense：现有 SweRankEmbed-Small 向量、seq=256、余弦相似度。

融合器同时保留原始分数和名次。固定 RRF 和受保护融合只用名次；置信度融合先把各检索器头部分数转成与绝对量纲无关的信号，再用有界权重做加权 RRF。

证据分析从 issue 中抽取：反引号代码符号、文件路径、异常名、traceback、查询长度、精确锚点数。普通英文名词即使被反引号包围，也不自动算作代码符号。

## 3. 三种新融合方法

### 3.1 保护式融合

先算固定 RRF 排名。分别取 BM25 和 dense 各自前 `p` 个结果作为受保护头部；如果其中某项被 RRF 挤出 Top-K，则在 Top-K 尾部预留槽位，从最弱的 RRF 尾部替换进来。RRF 的头部顺序保持不变。

开发集扫描 `p=1..10`。较大的 `p` 会保护更多单路候选，但会删掉更多双路共识尾部，开发集 Recall@10 明显下降。冻结值为 `p=1`。

该设计回答的是“避免单路头部完全消失”，不是“把两个 Top-K 直接并集后交给 RRF”。

### 3.2 置信度融合

对每个检索器的前 20 个分数计算两个无量纲头部信号：

```text
span = |score_1 - score_20| + epsilon
gap  = clip((score_1 - score_2) / span, 0, 1)
mass = clip((mean(score_1..5) - mean(score_6..20)) / span, 0, 1)
confidence = 0.65 * gap + 0.35 * mass
```

BM25 权重为：

```text
w_bm25 = clip(0.5 + strength * (conf_bm25 - conf_dense)
                    + lexical_gain * symbol_prior, 0.2, 0.8)
w_dense = 1 - w_bm25
```

开发集选出的 `strength=0.10`、`lexical_gain=0.0`。因此本轮真正有效的信号是分数分布，而不是额外手调的词法先验。

### 3.3 选择性融合

规则在运行时按以下顺序执行：

1. **BM25 早停**：如果至少有 2 个代码符号（或 traceback/path 与至少 1 个符号），且 BM25 头部置信度不低于 0.35，则直接返回 BM25 Top-K，不加载、不编码 dense 查询。
2. **Dense-only**：如果代码符号不超过 1 个，dense 置信度不低于 0.40，且比 BM25 高至少 0.05，则返回 dense Top-K。
3. **固定 RRF**：其他情况不冒险选单路，退回 0.5/0.5 的 RRF。

所有阈值来自开发集；`needs_dense` 会写进响应，成本模型据此只计入实际执行阶段。

### 3.4 冻结参数

| 参数 | 值 |
|---|---:|
| RRF k | 60 |
| protected p | 1 |
| confidence strength | 0.10 |
| confidence lexical gain | 0.00 |
| confidence weight bounds | 0.20 / 0.80 |
| selective BM25 confidence | 0.35 |
| selective dense confidence | 0.40 |
| selective dense margin | 0.05 |
| candidate depth | 200 |

## 4. 双层输出与结构门控

`ranked` 是严格 Top-K，`expanded` 永远另列，不占 ranked 名额。扩展从 ranked 文件中的函数/类节点出发，沿 `imports` 与 `invokes` 做单跳双向 BFS，并过滤测试路径。

冻结的结构策略是 `ranked_conditioned`：

- 如果 issue 没有两个以上代码符号，或 BM25/dense Top-1 不一致（包括缺少一路比较），认为 ranked 头部仍不确定，允许扩展。
- 候选至少获得两个图关系支持。
- 候选路径或正文至少与查询共享一个非停用词。
- 扩展上限为 5，查询间隔 1 hop。
- 不去掉 ranked、不把扩展结果并入排序、不超过预算。

API 同时保留 `all`、`supported`、`relevant` 三种策略供实验和应用对比。默认响应继续返回原有字段，并新增 `strategy.expansion` 解释是否扩展及为何扩展。

## 5. 应用集成

统一接口 `app.search.run` 支持：

- `bm25`
- `dense`
- `fuse`
- `adaptive`
- `protected`
- `confidence`
- `selective`

网页可切换全部七种方法，展示 ranked 文件、代码片段、排序、结构邻居、策略权重、实际耗时和依据索引计算出的 coverage。兼容旧请求体；`expansion_policy` 是新增可选字段。

选择性方法在应用路径中确实可能早停。例如公开示例 `astropy__astropy-14508` 命中 `selective-bm25`，该请求总耗时约 55 ms；同一快照上的 dense 请求约 4.96 s。这是单个交互样例，不代替 45 条测试集的平均结果。

## 6. 解释边界

- `confidence` 表示当前候选列表内部的头部形状，不等于“该检索器一定正确”。
- `protected p=1` 只能拯救一路 Top-1，无法拯救一路 Top-4/6/9 的 Gold。
- 两个检索器 Top-10 的并集覆盖率是诊断上界；并集通常有 18 到 20 个候选，不能当作 Top-10 成绩。
- 扩展的收益和噪声都只适用于当前被语料截断的 Python 文件视图。

## 7. 复现入口

```bash
PY=/home/three/ir-work/venvs/swerank/bin/python
DATA=/home/three/ir-work/datasets/SWEbenchCodeRetrieval

# 从原始索引重建两个候选池（产物被 Git 忽略）
$PY scripts/eval/build_fusion_cache.py \
  --qids-file results/fusion/splits/dev_queries.json \
  --output results/fusion/base_dev.jsonl --depth 200
$PY scripts/eval/build_fusion_cache.py \
  --qids-file results/fusion/splits/test_queries.json \
  --output results/fusion/base_test.jsonl --depth 200

# 在开发集上选择参数（不得传入测试集）
$PY scripts/eval/tune_fusion_dev.py \
  --cache results/fusion/base_dev.jsonl --qrels-dir $DATA \
  --output results/fusion/dev_tuning.json

# 冻结后评估
$PY scripts/eval/run_fusion_eval.py \
  --cache results/fusion/base_test.jsonl --qrels-dir $DATA \
  --config results/fusion/frozen_config.json \
  --output results/fusion/test_eval.jsonl

# 逐 Query 丢失命中分析
$PY scripts/analysis/analyze_fusion_cases.py --dataset-dir $DATA
```

`base_dev.jsonl` 与 `base_test.jsonl` 是可重建的候选排名缓存，按 `.gitignore` 留在本地，不提交模型、向量、原始数据或大型缓存。
