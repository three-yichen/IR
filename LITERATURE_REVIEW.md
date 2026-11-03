# 文献与官方实现审计

审计日期：2026-11-03。本文将“论文/官方仓库明确写出”的内容与本项目的推断、尚待实验验证的假设分开。仓库审计固定到：SWERank `d3df5088485eda13c7eebfcd6250052fd276f1a3`、LocAgent `4935b557326c154bad8e8dcf3747cc8d32d1f387`、SWE-Explore `5602f031f2d9562d0a805f83402b536e831a5a11`。

## 参考来源

- [SWERank 论文](https://arxiv.org/abs/2505.07849) 与 [官方仓库](https://github.com/SalesforceAIResearch/SweRank)。
- [LocAgent ACL 论文](https://aclanthology.org/2025.acl-long.426/) 与 [官方仓库](https://github.com/gersteinlab/LocAgent)。
- [SWE-Explore 论文](https://arxiv.org/abs/2606.07297) 与 [官方仓库](https://github.com/Qiushao-E/SWE-Explore-Bench)。
- [SWEbenchCodeRetrieval 数据卡](https://huggingface.co/datasets/mteb/SWEbenchCodeRetrieval)。
- [SWE-bench 数据集说明](https://www.swebench.com/SWE-bench/guides/datasets/)。

版本风险：SWERank 论文按当时的 SWE-Bench-Lite 300 条设置报告，过滤后为 274 条；当前 SWE-bench 官方说明列出 Lite 534 条、Verified 500 条。因此论文数字不能直接与当前数据集运行结果比较，必须记录数据集 revision/下载日期。SWERank README 的 setup 示例还写着 `gangiswag/SweRank.git`，而当前官方仓库是 `SalesforceAIResearch/SweRank`；正式运行应使用后者并固定提交。

## 一句话结论

SWERank 是最适合本项目主复现的对象：它把 issue localization 变为双阶段检索与重排，并公开预训练模型调用和评测脚本；但公开仓库没有 Retriever 训练脚本，不能把完整 SweLoc 训练复现写成已实现。LocAgent 适合作为结构/调用关系对照，完整 Agent 流程受大模型和 API 约束。SWE-Explore 不是另一个 Retriever，而是把探索输出统一成 ranked line regions 并评价“上下文是否被找到”的 benchmark，适合做失败分析和逐行验证。

## 方法比较

| 维度 | SWERank | LocAgent | SWE-Explore |
|---|---|---|---|
| 研究问题 | 如何低成本地把长而故障描述型 issue 排到相关文件、模块和函数前面 | 如何让 LLM 沿代码结构和依赖做多跳定位 | 如何独立评价 coding agent 在修复前找到/排序代码上下文的能力 |
| 核心方法 | `SweRankEmbed` bi-encoder 初检索 + `SweRankLLM` listwise reranker | 目录/文件/类/函数异构图 + BM25/实体索引 + `SearchEntity`、`TraverseGraph`、`RetrieveEntity` Agent 工具 | 从成功修复轨迹抽取 core/optional 文件和行区间；统一 explorer 输出 ranked `(path,start,end)` |
| 检索粒度 | 文件、module/class、function；训练正例主要是修改函数 | 文件、module/class、function/entity；图同时保存结构和依赖关系 | 文件、region、line budget；不是 patch-modified function 标签 |
| 训练/标签 | SweLoc：issue 与修改函数配对，按仓库挖掘 hard negatives；论文称初始 67,341 个 PR/codebase 对、3387 个仓库 | Loc-Bench 及 SWE-Bench Lite；Qwen2.5-Coder 7B/32B fine-tuning 与 agent trajectories | 848 issues、203 repos、10 languages；成功轨迹的读操作形成 line-level empirical ground truth |
| 主要评价 | 严格 `Acc@k`：同一 query 的所有相关位置都要在 top-k；另有 Recall/NDCG/Precision/MAP 实现 | 同样以严格 top-k accuracy 为主：file Acc@1/3/5，module/function Acc@5/10；实现另含 Recall/NDCG/P/MAP | Precision、Recall/F1、HitFile、HitRegion、noise、weighted core coverage、nDCG@100/300/500、Recall@line budget、First Useful Hit、Context Efficiency |
| 官方实现 | Retriever/Reranker 推理、评价、数据收集/负例/重排数据脚本、reranker 训练入口；Retriever 训练脚本缺失 | 图构建、BM25、代码解析、Agent 工具、评价、训练入口和模型链接 | benchmark 构建、数据/仓库准备、explorer runner、评价器、本地 BM25/TF-IDF 等 |
| 当前复现价值 | 主复现；先做 `SweRankEmbed-Small` CPU 小样本，再考虑 reranker | 结构对照；先读图 schema/运行小仓库索引，不立即跑 7B/32B Agent | 评价与失败分析；先用其协议解释“命中文件但没命中关键行” |

## SWERank：已经解决了什么

### 论文/官方代码证实的事实

1. 论文将 issue localization 区分于普通 NL-to-code：issue 平均更长，常描述故障症状或失败，而不是想实现的功能。
2. `SweRankEmbed` 使用共享向量空间的 issue/code bi-encoder；训练使用 InfoNCE，batch 内正例和 hard negatives 共同进入分母。论文设置一致性过滤阈值 `K=20`，并选择每个样本 `M=15` 个相似 hard negatives。
3. `SweRankLLM` 采用 listwise reranking 输入，但由于训练数据只有正例而没有负例之间的完整次序，训练目标只监督正例 id 的首个生成 token；推理时仍生成候选排序。
4. 论文报告当时的 SWE-Bench-Lite 原始 300 个样本中过滤掉没有现存函数被修改的实例，保留 274 个；LocBench 报告 560 个样本。评价分 file/module/function 三个粒度。当前 SWE-bench 官方数据说明使用不同规模的 Lite/Verified 版本，正式复现必须先做版本对齐。
5. 论文在 SWE-Bench-Lite 上报告的 SWERankEmbed-Small 为 137M、Large 为 7B；SweRankLLM-Small 为 7B、Large 为 32B。论文表格中的结果是官方报告值，不是本机实测。
6. 官方 `script/run_retriever.sh` 默认 `LEVEL=function`、`BATCH_SIZE=128`，输出 Retriever JSON 和 localization 结果；`script/run_rerank.sh` 默认候选 `TOP_K=100`、窗口 10、步长 5。
7. 官方 README 明确写出 Retriever 训练脚本未包含；因此本项目只能复现公开预训练模型的推理/评价流程，或独立实现传统基线，不能声称从 SweLoc 原始数据训练出同一 Retriever。

### 官方结果与本项目状态

论文报告 SWE-Bench-Lite 上 `SweRankEmbed-Small` 的 file Acc@5 为 90.88%、function Acc@10 为 74.45%；`SweRankEmbed-Large` 对应为 94.16%、82.12%；Large reranker 对应为 95.99%、88.69%。这些数字只用于对照论文表格。本项目当前实际测得的是合成样例 BM25：2 queries、Recall@1/5/10=1.0、MRR=1.0、NDCG@5/10=1.0，不应与论文结果比较。

## LocAgent：结构方法的边界

### 论文/官方代码证实的事实

- 图节点包括 directory、file、class、function；关系包括 contain、import、inherit、invoke。代码实现使用 Python AST 等解析逻辑构建结构。
- `SearchEntity` 在层级实体索引中搜索并返回不同细节级别；`TraverseGraph` 进行可控方向、hop 数和类型的 BFS；`RetrieveEntity` 返回路径、行号和完整代码。
- 论文在 SWE-Bench Lite 保留 274 个可映射实例，并报告 file Acc@1/3/5、module Acc@5/10、function Acc@5/10；Loc-Bench 额外覆盖 feature、performance、security 等类别。
- 官方 README 给出 50 进程批量建图和 `azure/gpt-4o` Agent 运行示例，同时公开 Qwen2.5-Coder-7B/32B-CL 模型链接。仓库还说明 CodeNib 集成使用 manifest-backed graph/BM25 索引，但不等于原始训练或原始复现流水线。

### 可研究局限

图能表达静态结构，但动态 dispatch、反射、配置驱动行为、外部服务和测试语义未必由静态图完整表示。这是基于方法结构的研究推断，需用逐 Query 日志和对照实验验证，不能直接称为论文已证实的失败。

## SWE-Explore：为何适合失败分析

SWE-Explore 明确把最终 repair 的 pass/fail 与探索失败分开：explorer 返回固定数量的 ranked regions，评价器按行覆盖、排序和上下文效率计分；随后可在隐藏其他仓库内容的受限上下文中做一次下游修复 sanity check。论文报告主指标为 Precision、nDCG@500、HitFile、Context Efficiency，并额外报告 Recall/F1/hit-noise rates。其局限也明确：数据只覆盖至少被一个 Agent 成功解决的 issue，轨迹派生的 ground truth 是“实际有用上下文”的经验近似，不是唯一正确证据集合。

因此，SWE-Explore 可以回答“文件命中是否还遗漏关键行/区域”“扩大 K 是否只带来噪声”“检索命中后修复是否仍失败”，但不能把其 trajectory core 直接当成 SWERank 的 patch gold label。

## 研究问题与可验证假设

以下是本项目的假设，不是已证实结论：

- **A：** 含错误消息/符号名的 issue 可能更适合 BM25，症状或跨模块描述可能更需要 embedding/graph；应按预先定义的证据类型分层，在验证集选择策略并在测试集冻结。
- **B：** 初始检索遗漏的调用方、测试或配置证据可能由错误栈/失败测试摘要补充；应采用同一 query 的 paired ablation，禁止反馈包含 Gold path 或 patch。
- **C：** 进入正确文件不等于足够修复上下文；需用函数/行级 coverage 和受限上下文修复区分检索不足与修复模型不足。

## 评价注意事项

SWERank/LocAgent 的严格 Acc@k 要求一个 query 的所有相关位置命中，Recall/MRR/NDCG 则可以按部分覆盖衡量；三者不能互换。file、module/class、function、line region 也不能混合汇总。SWEbenchCodeRetrieval 的 621 query-qrel rows/约 58,058 corpus docs 是 MTEB 任务的另一种文件级检索视图，不自动等价于 SWERank 官方处理数据；应先核对 issue、commit 和标签映射。
