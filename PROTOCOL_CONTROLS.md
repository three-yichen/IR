# 版本感知检索对照

目的：把「检索失败」和「不同 commit 的快照挤占排名」分开，得到一个不受版本噪声影响的失败集合。对照只使用 Issue 已知的仓库名和 base commit，**不使用 Gold patch、Gold 路径或 Gold commit 来选择候选、调参或决定检索范围**。

## 1. 为什么需要专门处理：语料是内容哈希去重的

| 事实 | 数值 | 来源 |
|---|---|---|
| 文档总数 | 58,058 | 索引行数 |
| 不同 (repo, path) 组合 | 11,562 | 跨仓库同名文件分开计；纯路径字符串去重后是 11,531 |
| 每个路径的平均版本数 | 5.02 | 58,058 / 11,562 |
| 不同 (repo, path, 内容 md5) 三元组 | 58,058 | 与文档总数相等，说明没有任何重复内容 |
| astropy 各 commit 直接存储的文档数 | 4--873 | 按 commit 分组统计，最大的是 d16bfe05 |
| astropy 版本池规模（恢复映射后） | 945--993 | `run_protocol_controls.jsonl` 的 pool_size |
| astropy 的不同路径总数 | 1,038 | `select count(distinct title) where repo=astropy` |

结论：语料按内容哈希去重，文件内容没变化时只在某个 commit 下存一份。于是 **doc_id 里的 commit 不等于该文档在某个 base commit 上可见**。

直接证据：`astropy__astropy-14182` 的 base commit 是 `a5917978`，但它的 Gold 文档 id 是 `astropy/astropy:5250b244:astropy/io/ascii/rst.py`——同一份内容被记在更早的 commit 下。10 条里有 4 条出现这种不一致（13033、13453、13579、14182）。

如果简单地用 `commit == base_commit` 过滤，会丢掉大部分文件：以 `d16bfe05` 为例只保留 873/1,038 个路径，13398 需要的 3 个 Gold 里可能只有 1 个在池内。

## 2. 三种候选池

| 池 | 构造规则 | 只用到的信息 | 作用 |
|---|---|---|---|
| `repo` | 该仓库在语料中的全部文档（所有 commit） | Issue id 中的仓库名 | 排除跨仓库污染，保留跨 commit 竞争 |
| `version` | 每个路径只保留「不晚于 base commit 的最新存档版本」 | 仓库名 + base commit + commit 时间序 | 版本感知的主对照，同时完成去重映射 |
| `version_superset` | 每个路径保留「不晚于 base commit 的全部存档版本」 | 同上 | 当顺序代理出错时仍能覆盖 Gold 内容 |

### 顺序代理

语料没有 commit 时间戳。这里用 SWE-bench test split 的公开元数据：每个 commit 的「最早引用它的 instance 创建时间」作为时间序号，按仓库内排序。它近似 git 祖先关系，但不是精确的拓扑序。

### 去重映射规则

对 base commit `B` 和路径 `P`：在 `B` 及更早的全部存档版本里，取序号最大的那份作为「`B` 时刻的 `P`」。这正是内容哈希去重丢失的映射：未改动的文件从更早的 commit 继承过来。

每个池都重新建一个 FTS5 表再检索，因此 BM25 的 N、df、avgdl 都按池内统计量计算，而不是沿用全局统计量。

## 3. 结果

原始 BM25 查询（未清洗），Top-10，文件级 Gold：

| 条件 | 平均池大小 | Gold 在池内 | R@1 | R@5 | R@10 | MRR@10 | nDCG@5 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 全局基线（归档） | 58,058 | 12/12 | 0.000 | 0.200 | 0.300 | 0.096 | 0.113 | 0.145 |
| repo | 5,079 | 12/12 | 0.000 | 0.200 | 0.300 | 0.079 | 0.100 | 0.132 |
| **version** | 973 | 11/12 | **0.200** | **0.533** | **0.533** | **0.350** | **0.387** | **0.387** |
| version_superset | 3,479 | 12/12 | 0.100 | 0.300 | 0.333 | 0.198 | 0.213 | 0.229 |

路径级诊断（**单独报告，不与上面的 commit 精确指标混用**）：

| 条件 | Path R@1 | Path R@5 | Path R@10 | Path MRR@10 |
|---|---:|---:|---:|---:|
| 全局基线 | 0.400 | 0.633 | 0.667 | 0.505 |
| repo | 0.300 | 0.633 | 0.667 | 0.441 |
| version | 0.200 | 0.533 | 0.533 | 0.355 |
| version_superset | 0.200 | 0.533 | 0.533 | 0.347 |

逐 Query 的 Gold 排名变化：

| Query | 全局排名 | repo | version | superset |
|---|---:|---:|---:|---:|
| 12907 | 3 | 3 | **1** | 2 |
| 13033 | — | — | — | — |
| 13236 | 2 | 3 | 3 | 3 |
| 13398 | — | — | **3**（1/3 个 Gold） | 7（1/3） |
| 13453 | — | — | —（映射失败） | — |
| 13579 | — | — | — | — |
| 13977 | 8 | 8 | **1** | **1** |
| 14096 | — | — | **2** | — |
| 14182 | — | — | — | — |
| 14309 | — | — | **3** | — |

## 4. 解读

1. **跨仓库污染不决定成败**：repo 池把候选从 58,058 缩到 5,079，R@10 仍是 0.300，MRR 反而从 0.096 降到 0.079。其他仓库的样板文件确实会占据首位（13033、13453、14309），但把它们去掉并不会让 Gold 进入 Top-10。
2. **版本挤占是第一大可控原因**：换成 base commit 视图后 R@1 从 0 到 0.20、R@10 从 0.30 到 0.533、MRR 从 0.096 到 0.350。5 条 query 由失败转为命中。
3. **superset 不如 version**：把历史版本全部放回池里，重新引入了同路径竞争（14096、14309 从命中退回失败），说明关键不是"池里有正确内容"，而是"同一路径只留一份正确版本"。
4. **路径级诊断会虚高**：全局路径级 R@10 = 0.667，比 version 池的 0.533 还高。原因是全局语料里存在**修复后**的同一文件版本，它与 issue 文本更相似；一旦把候选限制到 base commit，这种"未来版本"消失，路径级命中反而下降。因此路径级数字只能用于解释，不能当作指标上界。

## 5. 局限

- commit 顺序是创建时间代理，13453 的映射失败就是这个原因（它的 base commit 19cc8047 与 Gold 内容所在的 d16bfe05 不在同一线性分支上）。superset 能把 Gold 补回池内，但该 query 仍然检索失败。
- 池子变小会改变 BM25 的统计量（N、df、avgdl），所以表中的差值应理解为"协议端到端的整体效果"，不能拆成纯粹的版本效应。
- 只有 10 条 query、单一仓库（astropy），结论需要扩样验证。
- 本轮没有构建函数级视图，也没有使用任何结构信息；跨文件假设仍是假设。

## 6. 复现命令

```bash
# 公开元数据（仅 instance_id / base_commit / created_at，不含模型）
curl -L -o /home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet \
  https://hf-mirror.com/datasets/princeton-nlp/SWE-bench/resolve/main/data/test-00000-of-00001.parquet

.venv/bin/python scripts/run_protocol_controls.py \
  --database /home/three/ir-work/results/swebench_fts5.sqlite \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --instance-metadata /home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet \
  --output results/protocol_controls.jsonl \
  --summary results/protocol_controls_summary.json \
  --query-count 10 --top-k 10
```
