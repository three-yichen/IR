# 研究空白与假设

## SWERank 已解决的部分

SWERank 将软件 issue localization 明确化为两阶段 retrieve-and-rerank：先缩小代码候选，再以更细粒度排序；SweLoc 将真实 issue 描述与修改代码配对并挖掘 hard negatives；公开评测覆盖 SWE-Bench-Lite 与 LocBench 的文件/类/函数定位。公开脚本使预训练 Retriever/Reranker 推理和评价具备可操作入口。

## 仍未解决或需验证的局限

- Retriever 训练脚本未公开，完整 SweLoc→模型训练链路不可直接复现。
- 公开流程依赖处理版数据和外部下载；数据构造、版本和标签映射需要逐项核对。
- 主要结果是候选定位指标，不等价于真实修复成功；命中正确文件也可能遗漏函数、调用链或测试配置。
- 词法/向量排序对跨文件依赖、动态 dispatch、配置/测试/文档证据的覆盖仍需逐 query 检验。
- 单次 query→ranking 难以利用后续测试失败、堆栈或开发者反馈；但是否能稳定提升需要受控实验。
- SWE-bench/LocBench 上的训练和预训练记忆、issue 重复及代码版本泄漏风险需要审计，不能从论文分数直接推断泛化。

## 待检验假设

**A：Bug 类型与初始检索策略存在交互。** 将 issue 按可观察证据（错误消息、API/符号、行为描述、配置/依赖、跨模块）分层，在不看测试标签的前提下比较 BM25、embedding、hybrid 和结构检索；只在验证集选择策略，测试集一次性评估。

**B：新的调试信息能够补足首次遗漏证据。** 对同一 query 分为 initial-only、stack-trace/error-added、test-failure-added、retrieval-feedback-added 条件；只提供真实可用的非 Gold 反馈，比较新增证据是否使 gold region rank/coverage 提升，并区分反馈带来的 query 改写收益与直接泄漏。

## 研究机会优先级

优先做失败可解释的自适应检索：先建立稳定的 BM25/embedding/hybrid 基线和逐 Query 证据，再测试“按 Bug 证据类型切换策略”和“用调试反馈扩展 query”。代码图/调用链适合作为第二阶段对照；端到端 patch 生成和大模型训练暂不作为首个创新点。
