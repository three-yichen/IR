# 融合实验：真实结果、消融与成本

全部实验在 CPU 上完成，复用现有 BM25、SweRankEmbed-Small 和 LocAgent 代码图，没有训练新模型、调用付费 API 或使用 GPU。以下数字来自实际运行；开发集与测试集分开报告。

## 1. 评价协议

| 项目 | 设置 |
|---|---|
| 全局候选池 | 58,058 个语料文档 |
| 每检索器候选深度 | 200 |
| ranked Top-K | 10 |
| 指标 | Recall@1/5/10、Hit@10、MRR@10、nDCG@10、R@100 |
| 多 Gold | Recall 分母为全部 Gold；同一文件去重 |
| 开发集 | 53 条，django/sphinx/scikit-learn/astropy |
| 新独立测试集 | 45 条，sympy/matplotlib/xarray/pytest |
| 旧 41 条 | 只用于冻结后的失败回溯，不参与参数选择 |
| 在线 Gold 访问 | 无 |

开发集参数选择和测试步骤见 `FUSION_DESIGN.md`。新测试结果位于 `results/fusion/test_eval.*`，冻结证据位于 `results/fusion/frozen_*`。

## 2. 主结果

### 2.1 开发集：53 条

| 方法 | R@1 | R@5 | R@10 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | 0.0000 | 0.1006 | 0.1761 | 0.1887 | 0.0442 | 0.0726 |
| SWERank dense | 0.0000 | 0.1038 | 0.2013 | 0.2453 | 0.0512 | 0.0841 |
| Fixed RRF | **0.0000** | 0.1132 | **0.2704** | **0.2830** | 0.0537 | 0.1026 |
| route-v2 | 0.0000 | **0.1321** | 0.2264 | 0.2264 | 0.0494 | 0.0903 |
| Protected | 0.0000 | 0.1132 | 0.2453 | 0.2453 | 0.0499 | 0.0946 |
| Confidence | 0.0000 | **0.1321** | **0.2704** | **0.2830** | **0.0567** | **0.1049** |
| Selective | 0.0000 | 0.1132 | **0.2704** | **0.2830** | 0.0537 | 0.1026 |

置信度融合与固定 RRF 的 Recall@10 完全相同；MRR@10 增加 0.0030，配对 bootstrap 95% CI 为 `[-0.0013, 0.0102]`，仍未跨过 0 的稳定优势门槛。nDCG@10 增加 0.0023。

### 2.2 新独立测试集：45 条

| 方法 | R@1 | R@5 | R@10 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | **0.0222** | 0.0444 | 0.1111 | 0.1111 | 0.0359 | 0.0526 |
| SWERank dense | 0.0000 | 0.0222 | 0.1111 | 0.1111 | 0.0177 | 0.0386 |
| Fixed RRF | 0.0000 | **0.0889** | **0.1556** | **0.1778** | 0.0419 | 0.0680 |
| route-v2 | 0.0000 | 0.0667 | **0.1556** | **0.1778** | 0.0335 | 0.0610 |
| Protected | 0.0000 | **0.0889** | 0.1444 | 0.1556 | 0.0396 | 0.0641 |
| Confidence | 0.0000 | **0.0889** | **0.1556** | **0.1778** | **0.0422** | **0.0682** |
| Selective | 0.0000 | **0.0889** | **0.1556** | **0.1778** | 0.0419 | 0.0680 |

在未用于调参的新测试集上：

- 置信度融合与固定 RRF 的 Recall@10 相同，MRR@10 只增加 0.0004，nDCG@10 只增加 0.0002。
- 保护式融合的 Recall@10 比 RRF 低 0.0111。
- 选择性融合在 45 条中 43 次退回 RRF、2 次走 dense-only，没有触发 BM25 早停，因此成绩与 RRF 相同，也没有平均成本节省。
- route-v2 Recall@10 与 RRF 持平，MRR 低 0.0083。

**结论：本轮没有任何新融合方法真正超过固定 RRF 的 Top-10 召回；独立测试集上也没有。** 置信度融合只有很弱的头部排序改善，且置信区间接近 0。

## 3. 消融

### 3.1 自适应路由与固定融合

| 集合 | R@10: route-v2 - RRF | MRR@10: route-v2 - RRF | 判断 |
|---|---:|---:|---|
| Development 53 | -0.0440 | -0.0043 | 路由伤害召回 |
| New test 45 | 0.0000 | -0.0083 | 召回并列，排序变差 |

route-v2 的规则依赖 issue 表面符号，无法保证符号在目标代码中真的存在；测试集继续暴露了这个问题。

### 3.2 固定融合与新融合

| 集合 | 方法 | R@10 增量 | MRR@10 增量 | nDCG@10 增量 |
|---|---|---:|---:|---:|
| Dev | Protected - RRF | -0.0252 | -0.0038 | -0.0080 |
| Dev | Confidence - RRF | 0.0000 | +0.0030 | +0.0023 |
| Dev | Selective - RRF | 0.0000 | 0.0000 | 0.0000 |
| Test | Protected - RRF | -0.0111 | -0.0022 | -0.0039 |
| Test | Confidence - RRF | 0.0000 | +0.0004 | +0.0002 |
| Test | Selective - RRF | 0.0000 | 0.0000 | 0.0000 |

保护式融合的失败不是实现异常，而是“保护 Top-1”与“保住第 4、6、9 名的单路 Gold”不是同一个问题。扩大保护名额会改变 RRF 的共识头部，开发集已经造成更大的 Recall 损失。

### 3.3 单层混合与双层输出

结构实验使用按语料文件数选出的、开发/测试各 8 条版本快照。选择只读 Query ID、base commit 和语料文件数，不读 Qrels；每侧 4 个仓库，每个仓库 2 个不同 commit。

#### 开发结构子集

| 条件 | 平均候选 | 平均扩展 | Coverage | 新增 Gold | 扩展耗时 |
|---|---:|---:|---:|---:|---:|
| ranked only | 9.12 | 0 | 0.1875 | 0 | 0 |
| flat RRF Top-20 | 12.25 | 0 | 0.1875 | 0 | 0 |
| all graph, budget 5 | 10.00 | 0.88 | 0.1875 | 0 | 0.0027 s |
| support + relevance | 9.88 | 0.75 | 0.1875 | 0 | 0.0056 s |
| frozen ranked-conditioned | 9.75 | 0.62 | 0.1875 | 0 | 0.0043 s |

#### 新测试结构子集（冻结后）

| 条件 | 平均候选 | 平均扩展 | Coverage | 新增 Gold | 扩展耗时 |
|---|---:|---:|---:|---:|---:|
| ranked only | 9.12 | 0 | 0.5000 | 0 | 0 |
| flat RRF Top-20 | 13.62 | 0 | 0.5000 | 0 | 0 |
| all graph, budget 5 | 10.88 | 1.75 | 0.5000 | 0 | 0.0022 s |
| frozen ranked-conditioned | 10.88 | 1.75 | 0.5000 | 0 | 0.0069 s |

这两组控制子集里，扩展没有新增 Gold，因此不能证明双层输出在 8 条样本上提高召回。开发集上冻结策略相对无约束扩展减少约 30% 的扩展候选，测试集没有复现这一差异。两组快照只有 6 到 73 个语料文件，图中可用关系非常少，这是主要限制。

上一阶段在更完整的旧 41 条版本池上曾观察到：

- ranked Top-10 → ranked + expanded 的 coverage@20 从 0.524 增至 0.549，`+2.44` 个百分点。
- 只算快照内有 Gold 的 24 条，coverage 从 0.896 增至 0.938。
- 平均生成 5.83 个扩展候选，共新增 2 个 Gold，扩展候选精度约 0.84%。

这是旧协议的结果，不能与新的 8 条结构控制集合并计算；它说明结构层可能是低精度补充，但没有证明新门控策略稳定有效。

## 4. 候选并集诊断

| 集合 | BM25 Top-10 ∪ dense Top-10 平均候选数 | 无排序集合 Coverage | RRF R@10 |
|---|---:|---:|---:|
| Development 53 | 18.40 | 0.3019 | 0.2704 |
| New test 45 | 19.51 | 0.2000 | 0.1556 |

并集在测试集中比 RRF 多包含 4.44 个百分点的 Gold，但最多需要检查约 20 个候选，而且没有生产可用排序。这个数字只说明“Gold 往往在两个头部之一、被融合稀释”，不能作为算法成绩。

## 5. 成本与内存

### 5.1 平均单 Query 运行时间

| 阶段 | Development 53 | New test 45 |
|---|---:|---:|
| 全局 FTS5 BM25 | 5.4188 s | 6.3710 s |
| dense 查询编码 | 0.3993 s | 0.4527 s |
| dense 全池打分 | 0.1698 s | 0.1816 s |
| BM25 + dense | 5.9879 s | 7.0053 s |
| RRF / Protected / Confidence | 相同 | 相同 |
| Selective 实测均值 | 5.9879 s | 7.0053 s |

融合本身只遍历两个 Top-200 列表，耗时低于当前阶段计时的可见精度。Protected 和 Confidence 没有额外模型，计算成本与 RRF 基本相同。

选择性融合有真实早停路径，但冻结阈值在 98 条开发与新测试 Query 上只触发 4 次 dense-only，0 次 BM25 早停，所以**本轮正式实验没有减少平均检索成本**。网页真实样例 `astropy__astropy-14508` 触发 BM25 早停，从约 4.96 s 的 dense 请求降到约 55 ms，说明机制可工作，但属于单例，不能外推。

### 5.2 内存与一次性资产

| 项目 | 实测/审计值 |
|---|---:|
| 候选排名构建峰值 RSS | 1.401 到 1.407 GB |
| dense 文档数 | 58,058 |
| dense 向量文件 | 约 89 MB（float16） |
| 现有全局 FTS5 | 约 1.659 GB |
| 新训练参数 | 0 |

峰值 RSS 是整个评测进程同时持有映射向量、模型和 SQLite 缓存的结果，不能解释为某一融合方法单独的内存增量。三种新融合器都不增加参数矩阵；主要计算差别只有是否执行 dense 阶段。

## 6. 分仓库结果

新测试集里的主要差异集中在仓库分布：

| 仓库 | n | BM25 | Dense | RRF | Confidence | Protected |
|---|---:|---:|---:|---:|---:|---:|
| matplotlib | 16 | 0.0625 | 0.1875 | 0.1562 | 0.1562 | 0.1562 |
| xarray | 8 | 0.0000 | 0.1250 | 0.0625 | 0.0625 | 0.0000 |
| pytest | 5 | 0.2000 | 0.2000 | 0.2000 | 0.2000 | 0.2000 |
| sympy | 16 | 0.1875 | 0.0000 | 0.1875 | 0.1875 | 0.1875 |

固定 RRF 不是每个仓库都最好：matplotlib 上 dense 更高，xarray 上 dense 更高。这个异质性支持继续研究路由，但当前基于表面证据的 route-v2 尚未解决它。

## 7. 最终回答

1. **哪种融合方法最好？** 综合开发集和新测试集，固定 RRF 仍是最稳的召回基线；置信度融合在 MRR 和 nDCG 上有极小、非稳定的头部改善。
2. **是否真正超过固定 RRF？** 没有。置信度方法没有提高 Recall@10，测试集上的排序增量只有 0.0004 MRR 和 0.0002 nDCG；保护式下降。
3. **独立测试集上是否有效？** 没有形成可复现的性能优势；选择性完全退回 RRF，route-v2 召回持平但排序下降。
4. **是否减少成本？** 正式 98 条评测没有；选择性早停机制在应用样例中可减少 dense 计算，但阈值触发率过低。
5. **课程项目的核心创新是什么？** 最值得保留的是“可观测证据 + 检索器内部置信度 + 单独双层结构输出”的统一可解释系统，以及严格分组、冻结、诊断上界与失败回溯的评测框架。最成熟的算法组件是置信度融合，但它应被包装成与 RRF 并列的保守候选，而不能宣称胜过 RRF。

## 8. 原始结果文件

- Query 审计：`results/fusion/audit_queries.json`、`audit_queries_historical.json`
- 划分：`results/fusion/splits/`
- 开发调参：`results/fusion/dev_tuning.json`
- 开发冻结结果：`results/fusion/dev_frozen.jsonl` 与 `.summary.json`
- 新测试结果：`results/fusion/test_eval.jsonl` 与 `.summary.json`
- 成本：`results/fusion/cost_summary.json`
- 丢失命中：`results/fusion/failure_cases.json`
- 结构实验：`results/fusion/structure_eval_dev.json`、`structure_eval_test.json`
- 图构建状态：`results/fusion/structure_graphs_dev.json`、`structure_graphs_test.json`

结构子集复现命令：

```bash
/home/three/ir-work/venvs/swerank/bin/python scripts/analysis/select_structure_subset.py \
  --metadata /home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet \
  --dense-ids /home/three/ir-work/cache/swerank/docs_ids.json

/home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_structure_policies.py \
  --split dev --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --output results/fusion/structure_eval_dev.json

# 方案冻结后，只在新测试子集执行下列条件
/home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_structure_policies.py \
  --split test --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --output results/fusion/structure_eval_test.json \
  --conditions none@0 flat_top20 all@5 ranked_conditioned@5
```
