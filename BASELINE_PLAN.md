# 基线与执行计划

## 统一数据协议

每条 query 至少包含 `query_id`、`repo`、`base_commit`、`text`、`corpus_scope`。每个文档包含 `doc_id`、`path`、`text`、`granularity` 和可选的函数/行区间。评价标签单独包含 `query_id`、`relevant_doc_ids` 或 graded relevance；Gold patch、修改文件和测试标签只供离线 evaluator 使用。

## 阶段 A：传统 IR

在同一 query/corpus/snapshot 上比较：

- BM25/词法检索：适合检查错误消息、符号名、路径和 API 名称的精确匹配。
- 通用 embedding：固定模型与 pooling，记录模型名、版本、维度和 CPU 时间；当前工具支持读取预计算 `embedding`，不替用户下载模型。
- 混合检索：默认使用 Reciprocal Rank Fusion；若改用分数融合，权重只在训练/验证集合选择，测试集合冻结。

指标按 query 聚合并保留逐 Query 结果：Recall@1/5/10/20、MRR、NDCG@5/10，以及文件、函数、片段三个粒度的独立表。多标签 query 必须明确 Recall 的分母和 NDCG gain 定义。

## 阶段 B：SWERank

先运行官方 Retriever 的小规模公开流程，再运行独立 reranker。记录官方报告值、实际测值、未完成三种状态。处理版 SWE-Bench-Lite/LocBench 与官方脚本的字段映射要存入配置；任何补写标签的步骤都不能进入检索输入。

## 阶段 C：LocAgent / SWE-Explore

LocAgent 先做代码图构建和搜索工具审计；若资源允许，只对同一小集合输出结构检索候选。SWE-Explore 先使用其本地 BM25/TF-IDF evaluator 作为 line-level 评价对照；它的 trajectory-grounded core/optional regions 与 SWERank 的 patch-modified functions 不是同一种标签，不能直接合并分数。

## 实验记录

每次运行写入配置、代码 commit、数据 checksum、模型 revision、随机种子、命令、开始/结束时间、CPU/RAM/GPU 峰值、缓存位置和异常。原始 JSONL 不覆盖；汇总 markdown 由原始结果生成。

## 允许的首个实验

使用本仓库测试 fixture，运行 BM25 与指标计算，确认 query → ranked list → per-query metrics → aggregate report 全链路。下一步才是获得批准后的 3--10 条真实公开样本 CPU smoke test。
