# CodeIR 最终课程成果展示证据包

状态：**D+ 算法冻结；历史实验冻结**。本目录以已有源码、配置、索引、实验记录和真实日志为依据；已按授权用冻结源码和既有索引执行只读纯检索复算，没有调用 Codex，没有运行修复实验，也没有重跑历史修复案例。

## 展示主线

这套材料用两个真实案例回答同一个问题：CodeIR 如何把自然语言问题变成可检查的代码证据，再把证据变成补丁，并依据真实测试结果决定继续、修订或停止。

| 案例 | 真实过程 | 最终结果 | 展示重点 |
|---|---|---|---|
| OrderFlow **d76d061531** | 1 轮；函数证据 -> 补丁 -> 13 项测试 | 13/13 passed，COMPLETE | 从取消调用链定位整单释放错误 |
| matplotlib **25775** | 2 轮；首轮无源码 Patch；次轮沿用同一 Evidence Pack，修改 workspace 源码 | 官方 F2P 7/7，P2P 89 项、0 回归 | 真实失败反馈如何改变第二轮执行 |

两个案例的成功形态不同。OrderFlow 在第一轮直接完成，并记录 `should_retrieve=false`。Matplotlib 首轮把改动落在 SVG 资源上，正式评分得到空 Patch；第二轮收到“只修订源码补丁并保留现有证据”的反馈，仍使用同一份初始检索结果，在超时前形成源码修改。第二轮没有补充检索。日志证明的是这一执行链路，不能据此推断某一条检索候选单独导致了成功。

## 阅读顺序

1. [方法与真实参数](01_method_and_parameters.md)：Query 特征、BM25、Dense、结构信号、RRF、重排与 Evidence Pack 的精确口径。
2. [OrderFlow 完整案例](02_orderflow_case.md)：问题、失败测试、Top-10、逐项融合计算、调用链、Patch、测试和成本。
3. [Matplotlib 完整案例](03_matplotlib_25775_case.md)：Base 失败、两轮过程、真实源码 diff、官方评分和记录边界。
4. [全部实验对比](04_experiment_comparisons.md)：OrderFlow A/B/C/D/E/D+、原 110 Arm、D+ 六案例定向复测。
5. [PPT 数据与讲稿要点](05_ppt_data.md)：可直接取用的流程、排名、代码、指标和页面建议。
6. [证据来源与复现命令](06_sources_and_reproduction.md)：原始路径、哈希、静态复算命令和数据分类。
7. [完整技术手册](07_complete_technical_manual.md)：训练审计、Encoder/BM25/结构检索、路由与 RRF、文件函数联合排序、D+ 去重、决策、三类案例和全部实验复核。

## 数据分类

报告统一使用以下标记：

- **历史记录**：运行时已经落盘的排名、Patch、Prompt、Usage、日志与决策，属于原始实验证据。
- **冻结公式复算**：从历史信号名次和冻结权重重新计算 RRF，不执行检索，也不调用修复。
- **纯检索复现**：使用冻结源码、索引和配置只重建排名，未调用 Codex、未运行修复或测试。本次复算的四类 Query 保存在 <code>artifacts/orderflow_four_queries.json</code>；历史文件没有被改写，复算与历史持久化口径分别标注。

OrderFlow 的历史 Top-10 最终分与公式复算值存在微小差异。例如 `OrderService.cancel` 的历史持久化最终分为 0.01545906；使用六路名次按冻结权重复算得到 0.0155451215；冻结审计复现加入 coarse 实现因子后得到 0.0155739088。报告以历史排名与持久化最终分为主，并把公式复算和审计实现复现值单列，不把不同来源的分数混为同一历史值。

## 可直接用于展示的附件

- artifacts/orderflow_prompt.md、artifacts/matplotlib_attempt1_prompt.md、artifacts/matplotlib_attempt2_prompt.md：实际 Prompt。
- artifacts/orderflow_patch.diff：OrderFlow 实际 Patch。
- artifacts/matplotlib_attempt2_persisted.patch.diff：Matplotlib 第二轮持久化 Patch。
- artifacts/matplotlib_workspace_source.diff、matplotlib_workspace_text.diff：实际参与成功评测的三文件 workspace 源码 diff。
- artifacts/orderflow_functions_fusion_top10_historical.csv、artifacts/matplotlib_functions_fusion_top10_historical.csv：历史融合排名与复算口径；artifacts/orderflow_files_top10.csv：OrderFlow 历史文件排名。
- artifacts/orderflow_arms.csv、stage2_method_comparison.csv：实验对比表。
- artifacts/orderflow_four_queries.json：Q1–Q4 的特征、路由、六路 Top-10、文件/函数最终排名、逐项 RRF 加项、Graph 边、Encoder 输入/向量和 BM25 手算。
- artifacts/reproduce_four_queries.py：生成上述纯检索附件的只读计算脚本；不调用 Codex，不改算法。
- artifacts/presentation_flow.json、call_graph_*.md：流程图数据与调用关系。
- artifacts/ppt_metrics.json：PPT 关键指标与证据哈希。

所有关键路径均可在 [证据来源与复现命令](06_sources_and_reproduction.md) 中追溯。
