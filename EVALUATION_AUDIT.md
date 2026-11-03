# 评价协议审计

审计对象：`results/swebench_bm25_10.jsonl`（10 条真实 query，58,058 文件全局候选）与 `ir_tool/evaluation.py` 的实现。复核脚本：`scripts/audit_metrics.py`；测试：`tests/test_evaluation.py`。

## 1. 结论摘要

- 四类指标（Recall@K、Hit@K、MRR@K、nDCG@K）与标准定义一致，多 Gold 的 Recall 分母取 Gold 总数，nDCG 的 IDCG 取 `min(K, |Gold|)` 个理想位置。
- 用 `ir_tool.evaluation` 从归档的 Top-10 排名重算，和已存指标的**最大绝对误差为 0.0**，10 条 query 全部一致，聚合记录也与逐条均值一致。
- 归档文件缺少 Hit@K，已在审计中补算：**Hit@1 = 0.000、Hit@5 = 0.200、Hit@10 = 0.300**。原有 JSONL 未改动。

## 2. 定义与实现对照

| 指标 | 定义 | 实现要点 | 边界行为 |
|---|---|---|---|
| Recall@K | `|relevant ∩ top-K| / |relevant|` | 分母是 Gold 总数，分子取交集，天然去重 | Gold 为空时记 0 |
| Hit@K | 前 K 名中只要有任一 Gold 即为 1 | 多 Gold 时仍取 0/1 | 与 Recall 不同，命中 1 个即满额 |
| MRR@K | 最早命中的 Gold 的排名的倒数，只在前 K 名内查找 | 第 1 名记 1.0；K 名之外记 0 | 不是全排名 MRR |
| nDCG@K | `DCG/IDCG`，`DCG = Σ gain_i / log2(i+1)` | 二值增益（qrels 全为 1）；IDCG 用 `min(K, |Gold|)` 个理想位置 | Gold 在 K 名之外仍占用 IDCG 位置 |

## 3. 多 Gold 的处理（重点审计项）

数据集有 621 条 qrels 覆盖 500 条 query，每条 query 有 1--21 个 Gold；本轮 10 条里 `astropy__astropy-13398` 有 3 个 Gold（同一模块的三个文件）。

- **Recall**：分母固定为 3。若只命中 1 个文件，Recall@10 = 1/3 = 0.333，而不是 1.0。版本感知对照里 13398 正好命中 1 个，脚本给出的就是 0.333。
- **nDCG**：IDCG 按 3 个理想位置计算，`1 + 1/log2(3) + 1/log2(4) = 2.1309`。如果误用「命中几个就按几个算理想序列」，nDCG 会被系统性高估。
- **Hit@K**：仍是 0/1，不随 Gold 数量变化。本轮 Hit@10 与 Recall@10 数值相同（都是 0.30），只是因为三条命中的 query 各自只有 1 个 Gold；样本扩大后两者会分叉。
- **MRR**：取最早命中的那个 Gold，不受 Gold 数量影响。

回归测试覆盖了这些情况：Gold 数量大于 K、K 小于排名长度、重复 Gold id 去重、分级增益、以及与一个独立的朴素实现在全部 4! 排列 × 4 组 Gold 集合 × K∈{1,2,3,4} 上的交叉验证。

## 4. 与 MTEB 全局检索协议的关系

- MTEB Retrieval 的主指标是 nDCG@10，使用 qrels 的分级增益；本数据集的 qrels 分数全为 1，所以二值增益与分级增益给出相同结果，`gains` 参数保留给将来引入分级标签的场景。
- MTEB 的 global retrieval 语义是「每条 query 对全库检索」，本项目一致：候选池始终是全部 58,058 个文件。查询清洗和版本感知对照都**没有改变这一协议**，原始指标 `results/swebench_bm25_10.jsonl` 保持原样。
- 未实现 MAP@K，本轮也不作为指标；若后续需要与论文表格对齐，应单独实现并记录。

## 5. 复现审计的命令

```bash
.venv/bin/python scripts/audit_metrics.py \
  --results results/swebench_bm25_10.jsonl \
  --output results/metrics_audit.json
```

输出中 `max_abs_delta` 应为 0，`mismatches` 为空，`aggregate_record_matches` 为 true。

## 6. 已知局限

- 只保留 Top-10 排名，因此 MRR 只能是 @10；Gold 在 10 名之外统一记 0，这与 @10 定义一致，但不能当作全排名 MRR。
- 二值标签下的 nDCG 不区分「多个相关文件中哪个更重要」。
- 文件级指标不说明函数级或行级定位是否失败；本轮没有任何修复评测。
- 排名列表假定唯一且有序，脚本直接按 `rank` 字段排序后计算，重复 id 不会被额外去重（本项目结果里不存在重复）。
