# SWERank Retriever 复现报告

本文件只记录实际执行过的内容。运行时间、硬件、命令与原始结果文件都可追溯；未执行或降级执行的部分单独标注。

## 1. 复现对象与结论摘要

| 项 | 内容 |
|---|---|
| 官方仓库 | `https://github.com/SalesforceAIResearch/SweRank`，本地固定到 `d3df5088485eda13c7eebfcd6250052fd276f1a3`（`/home/three/ir-work/src/SweRank-main`） |
| 官方模型 | `Salesforce/SweRankEmbed-Small`（137M，Nomic-BERT 架构，CLS pooling，8192 上下文，768 维） |
| 复现范围 | Retriever（bi-encoder 推理 + 精确向量检索） |
| 未复现 | `SweRankLLM` listwise reranker（7B/32B，需 GPU 与 vLLM）、SweLoc 训练（官方未公开 Retriever 训练脚本） |
| 评价协议 | 与 BM25 基线完全相同的 58,058 文件全局候选池、同一批 Query、同一套指标代码 |

核心结论（详细数字见第 6 节）：官方 `SweRankEmbed-Small` 权重在本机 CPU 上可以真实加载并推理，权重全部匹配；在 58,058 文件全局池上，语义检索修复了 BM25 的词法失配失败，并把跨仓库、跨 commit 的重复快照问题暴露得更明显。

## 2. 官方资产审计

### 2.1 许可证

| 资产 | 许可证 | 影响 |
|---|---|---|
| `SalesforceAIResearch/SweRank` 仓库 | `LICENSE.txt` 为 Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0) | 仅限非商业研究用途；本项目的实验用途符合，但不能用于商业产品 |
| `Salesforce/SweRankEmbed-Small` 权重 | 模型卡 `license: cc-by-nc-4.0`，`base_model: nomic-ai/CodeRankEmbed` | 同上；权重不得提交到 Git |

结论：代码与权重都可用，但属非商业许可。若后续做成产品，需要替换为许可兼容的编码器或取得授权。

### 2.2 依赖审计

官方 `requirements.txt` 包含 GPU 训练栈（`vllm==0.8.5.post1`、`ray`、`jax`、`flax`、`bitsandbytes`、`torch==2.6.0` 等），直接安装会拉取 CUDA 依赖并远超本机能力。实际安装的是 Retriever 推理所需的最小集合，装在独立 venv `/home/three/ir-work/venvs/swerank`（Python 3.12.3），没有改动系统 Python 或仓库内其他环境：

| 包 | 版本 |
|---|---|
| torch | 2.6.0+cpu |
| transformers | 4.51.3 |
| sentence-transformers | 3.4.1 |
| tokenizers | 0.21.4 |
| numpy / scipy / scikit-learn | 2.5.4 / 1.18.1 / 1.9.1 |
| einops | 0.8.2（`modeling_hf_nomic_bert.py` 必需） |
| pyarrow | 26.0.1（读 Parquet） |
| matplotlib / pydot / networkx | 3.11.2 / 4.0.1 / 3.7（LocAgent 图构建与可视化） |

### 2.3 官方推理入口

官方脚本 `script/run_retriever.sh` 调用 `src/eval_beir_sbert_canonical.py`，关键设置：

- `SentenceTransformer(model, trust_remote_code=True)`，`q_model`/`doc_model` 同为该模型；
- `max_seq_length = args.sequence_length`，默认 `1024`；
- Query 前缀 `Represent this query for searching relevant code: `（Small 模型）；
- `EvaluateRetrieval(..., score_function="dot")`，而 `SentenceTransformer.encode` 默认 `normalize_embeddings=True`，所以 dot 等价于余弦；
- 官方数据是 **函数级** BEIR 语料（每个实例一个 corpus 目录），Top-100 后接 reranker。

## 3. 环境修复记录（必须披露）

本机无法访问 `huggingface.co`（WSL 与 Windows 侧均超时/不可达），而本地权重目录缺少 `configuration_hf_nomic_bert.py`。官方 `config.json` 的 `auto_map` 指向远端 `Snowflake/snowflake-arctic-embed-m-long--configuration_hf_nomic_bert`，因此直接加载会失败。

处理方式（仅影响加载，不影响权重与计算图）：

1. 按 `modeling_hf_nomic_bert.py` 实际读取的配置属性，在模型目录内重建 `configuration_hf_nomic_bert.py`；`NomicBertConfig` 继承 `GPT2Config`，因为 `NomicBertPreTrainedModel.__init__` 断言 `isinstance(config, GPT2Config)`。
2. 将 `config.json` 的 `auto_map` 改为本地文件引用（原文件备份为 `config.json.orig`）：
   `AutoConfig: configuration_hf_nomic_bert.NomicBertConfig`，`AutoModel: modeling_hf_nomic_bert.NomicBertModel`。
3. 加载时输出 `<All keys matched successfully>`，说明 safetensors 权重与模型结构完全对应，**没有替换或重训练任何权重**。

该修复属于环境/加载层，不是模型替换；报告中所有结果仍标注为官方 `SweRankEmbed-Small` 权重。

## 4. 推理与索引实现

脚本：`scripts/swerank/run_swerank_retrieval.py`（`--stage encode|search|all`）。

| 环节 | 做法 |
|---|---|
| 文档表示 | `# file: <path>` + 文件原文，按 tokenizer 截断到 `--seq-len` |
| 编码 | `SentenceTransformer.encode(..., normalize_embeddings=True)`，float32，CPU，`torch.set_num_threads(--threads)` |
| 断点续跑 | 文档向量写入 `numpy` memmap（float16, `(N, 768)`），进度写 `docs_seq{L}_path{0/1}.progress.json`，重启自动续跑 |
| 磁盘占用 | 58,058 × 768 × 2B ≈ 89 MB / 配置 |
| 检索 | float16 存、float32 算，分块 16,384 行做精确余弦，堆内维护 Top-100 |
| 可选池限制 | `--pool-manifest` 可把候选限制到某条 Query 的 base-commit 快照文件（用于和结构方法同池比较） |
| Gold 隔离 | 编码、检索、排序全过程不读 qrels；qrels 只在写盘后的评价函数中使用 |

## 5. 算力现实与降级决策

实测（Intel Core Ultra 7 155H，22 逻辑核，仅 AVX2，无 AVX-512/AMX，15 GiB 内存，CPU-only）：

| 序列长度 | 吞吐 | 58,058 文档预计耗时 |
|---:|---:|---:|
| 1024（官方默认） | 1.0 docs/s | ≈16 h |
| 512 | 2.0 docs/s | ≈8 h |
| 256 | 4.7 docs/s | ≈3.5 h |

动态 int8 量化只带来 1.24× 加速，但 embedding 与 fp32 的余弦相似度降到 0.65–0.74，已明显改变排序，因此放弃。

取舍：

- **全局 58,058 文档**用 `seq_len=256` 编码（约 3.5 h），这是与 BM25 全局池公平对比所需的最小代价；
- 另用同一模型在 `seq_len=1024`（官方默认）上对被限定的快照池（873 个 astropy 文件）做对照，量化截断长度的影响。

语料本身也需要说明：58,058 文档的平均字符数 22,527、空白分词 2,193；tokenizer 中位长度 1,930。也就是说即使官方 1024 也会截断超过一半的文件，256 更是只看文件开头。这是本项目对官方设置的真实偏离，所有相关数字在表格中标注 `seq_len`。

## 6. 运行与结果

实际完成：全量 58,058 文档编码（`seq_len=256`）+ 全局检索（10 条 / 83 条）+ 版本池检索（22 条）。

### 6.1 编码资源记录

| 项 | 值 |
|---|---:|
| 文档数 | 58,058 |
| 序列长度 | 256（官方默认 1024） |
| 总耗时 | 13,683.7 s（3 h 48 min） |
| 吞吐 | 4.24 docs/s（18 线程，CPU） |
| 峰值 RSS | 5.53 GB |
| 向量文件 | `docs_seq256_path1.npy`，89 MB（float16, 58,058×768） |
| 缓存目录 | `/home/three/ir-work/cache/swerank` |

### 6.2 全局池（58,058 文件，10 条 Query）

| 方法 | R@1 | R@5 | R@10 | Hit@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| BM25（归档基线） | 0.000 | 0.200 | 0.300 | 0.300 | 0.096 | 0.145 |
| SweRankEmbed-Small | 0.100 | 0.200 | **0.400** | **0.400** | **0.177** | **0.228** |

逐 Query：修复 13033（第 4168 → 2）、14096（21 → 8）、14182（3021 → 1）；退化 13236（2 → 未命中）、13977（8 → 未命中）；13398 / 13453 / 13579 / 14309 两边都未命中。完整排名见 `results/swerank256_global_10.jsonl`。

### 6.3 83 条跨仓库扩展

| 方法 | R@1 | R@5 | R@10 | MRR@10 | nDCG@10 | R@100 | s/query |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 0.012 | 0.102 | 0.211 | 0.065 | 0.097 | 0.506 | 5.33 |
| SweRank | 0.018 | 0.070 | 0.215 | 0.070 | 0.098 | **0.597** | 0.34 |

10 条 astropy 上的优势没有推广：83 条上 R@10 打平，但深层召回（R@100）明显更好。

### 6.4 版本池（22 条 Query，同池对照）

| 方法 | R@1 | R@5 | R@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| BM25（同池） | 0.227 | 0.606 | 0.652 | 0.369 | 0.436 |
| SweRank（seq=256） | 0.193 | 0.413 | 0.485 | 0.320 | 0.353 |

小池 + 256 token 截断下，语义检索反而弱于词法匹配；这支持「编码器需要更长上下文或文件分块」的判断。

### 6.5 截断长度的实测影响（官方默认 1024 vs 本轮 256）

在 3 个快照（226 + 343 + 78 = 647 个文件）上，用官方默认 `seq_len=1024` 重新编码并排序：

| 设置 | R@1 | R@5 | R@10 | MRR@10 | nDCG@10 | 编码吞吐 |
|---|---:|---:|---:|---:|---:|---:|
| 256 | 0.333 | 0.778 | 0.889 | 0.528 | 0.611 | 4.24 docs/s |
| 1024（官方默认） | **0.444** | **0.889** | 0.889 | **0.778** | **0.717** | 0.80 docs/s |

Top-10 召回不变，但首位与名次质量明显提升（13398 的两个 Gold 从第 3、6 位变成第 1、5 位）。也就是说 256 截断主要伤害**排序精度**；全量 58k 用 1024 需要约 16 h，本轮未做。

## 7. 复现命令

```bash
# 1) 环境（已创建，仅列示）
#    /home/three/ir-work/venvs/swerank/bin/python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
#    pip install sentence-transformers==3.4.1 transformers==4.51.3 einops pyarrow matplotlib pydot

# 2) 全量文档编码（可断点续跑）
cd /mnt/f/IR/IR
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
/home/three/ir-work/venvs/swerank/bin/python -u scripts/swerank/run_swerank_retrieval.py \
  --dataset-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --model-path /home/three/ir-work/models/SweRankEmbed-Small \
  --cache-dir /home/three/ir-work/cache/swerank \
  --output /home/three/ir-work/results/swebench_swerank_small_seq256_10.jsonl \
  --log-file /home/three/ir-work/results/swerank_seq256.log \
  --stage encode --seq-len 256 --batch-size 16 --threads 18

# 3) 检索（编码完成后）
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
/home/three/ir-work/venvs/swerank/bin/python -u scripts/swerank/run_swerank_retrieval.py \
  ... --stage search --seq-len 256 --query-count 10
```

## 8. 已知限制

- 没有 reranker，因此结果对应论文中的 `SweRankEmbed-Small` 行，而不是 `+ SweRankLLM` 行；
- 官方语料是函数级、每实例独立 corpus；本项目用文件级、全局 58k 池，指标不可与论文表格直接比较；
- `seq_len` 低于官方默认，长文件只看开头；
- float32 CPU 推理而非官方 bfloat16；
- 500 条 Query 中本项目主实验只用 10 条（与 BM25 基线相同），扩展 Query 单独报告。
