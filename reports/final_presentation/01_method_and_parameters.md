# 方法计算与真实参数说明

> 公式展示说明：部分 Markdown 阅读器不启用数学扩展。公式块的源码已经保留；若演示环境不渲染公式，应按同一块中的分数和权重直接读取，不影响数值复算。

## 1. 冻结对象

本报告冻结 D+ 检索与修复算法。必须区分三条实现路径：当前 VS Code 0.2.0 产品以 <code>codeir/</code> 与 <code>app/</code> 为主线；Stage 2.3 离线批量实验使用 <code>scripts/s23/stage2_3_retrieval.py</code> 与 <code>scripts/s23/render.py</code>；早期研究脚本用于 45/79 Query 实验。产品实际入口是 <code>codeir/search.py</code>、<code>codeir/indexing.py</code>、<code>codeir/repair.py</code>、<code>app/evidence.py</code> 与 <code>app/text.py</code>，并复用 <code>scripts/s23/hybrid.py</code> 的纯排序函数。方法源码对应：

- 混合排序：[scripts/s23/hybrid.py](../../scripts/s23/hybrid.py)
- Stage 2.3 Dense 与 Evidence Pack：[scripts/s23/stage2_3_retrieval.py](../../scripts/s23/stage2_3_retrieval.py)
- 应用端 BM25：[app/text.py](../../app/text.py)
- 官方评测入口：[scripts/s23/evaluate_patch_official.py](../../scripts/s23/evaluate_patch_official.py)
- 失败反馈与轮次：[scripts/feedback/repair.py](../../scripts/feedback/repair.py)

源码是方法的执行定义。历史排名来自持久化检索记录；历史分数缺失或需要拆解时，报告只按冻结权重从已记录名次复算，并明确标注“复算”。

## 2. Query 特征与路由

两个案例的实际 Query 特征如下。

| 特征 | OrderFlow | Matplotlib 25775 |
|---|---:|---:|
| 字符数 | 395 | 716 |
| 词数 | 61 | 98 |
| 反引号代码标识符 | 0 | 2 |
| 明确文件路径 | 0 | 0 |
| traceback | 否 | 否 |
| 异常关键词 | 0 | 0 |
| 精确锚点 | 0 | 2 |
| 锚点密度 | 0.0 | 2.041 |
| 路由规则 | R3 | R3 |
| 路由策略 | hedged-fusion | hedged-fusion |
| BM25 / Dense 路由权重 | 0.5 / 0.5 | 0.5 / 0.5 |

OrderFlow 的问题以业务语言描述“部分发货后取消”，没有文件名、函数名或 traceback。Matplotlib 问题同时包含“Text”“set_antialiased”“GraphicsContext”等语义线索，仍没有明确路径，因此两者都进入 R3 平衡路由。

## 3. BM25 的真实计算

BM25 使用 Okapi 公式：

\[
\mathrm{idf}(t)=\log\left(1+\frac{N-df_t+0.5}{df_t+0.5}\right)
\]

\[
S_{\mathrm{BM25}}=\sum_t \mathrm{idf}(t)
\frac{tf_t(k_1+1)}
{tf_t+k_1(1-b+b|D|/\mathrm{avgdl})}
\]

冻结参数：

\[
k_1=1.2,\qquad b=0.75
\]

函数文档由路径、限定名、签名、docstring 和源码拼接；查询与文档都经过同一 tokenizer，包含标识符拆分、驼峰拆分和下划线拆分。BM25 只返回实际命中的函数，按原始分数降序排列。融合阶段只使用其名次，不直接把 BM25 原始分与 Dense 余弦分相加。

## 4. Dense 的真实计算

### OrderFlow

函数候选使用函数向量。Dense 原始值是 Query 与函数向量的余弦相似度：

\[
S_{\mathrm{dense}}=\cos(q,d_f)
\]

Query 和文档向量均归一化，因此余弦分落在常见语义检索区间。持久化 Top-10 中，<code>InventoryService</code> 的 Dense 原始分最高，为 <code>0.392825</code>；<code>OrderService.pay</code> 的 Dense 分最低，为 <code>0.142090</code>。

### Matplotlib

冻结记录明确使用 <code>function_dense.mode=file_proxy</code>，理由为“bounded function embeddings did not improve dev localization”。即函数 Dense 分来自其文件向量，再减去函数跨度的长度惩罚：

\[
S_{\mathrm{dense,func}}(f)
=\cos(q,v_{\mathrm{file}(f)})
-0.0001\,(\mathrm{end\_line}-\mathrm{start\_line})
\]

这与直接对每个函数单独编码不同。Matplotlib 持久化记录中，<code>Text._preprocess_math</code> 的 Dense 原始分是 Top-10 最高值 <code>0.463272</code>，但 Dense 名次为 84；其最终第 6 名主要由 BM25 与结构信号支撑。

## 5. 结构信号

| 信号 | 实际含义 | 输出单位 |
|---|---|---|
| Symbol | Query 与函数名、限定名、调用名的词项重合；名称命中计 3，调用命中计 2 | 原始结构分 |
| Path | Query 与完整路径、路径分段、basename 的重合，并使用平衡权重 | 原始结构分 |
| Graph | 从 BM25/Symbol 种子沿调用者、被调用者和同文件关系扩展 1 跳；被调用者贡献 `1/(level+1)`，调用者贡献 `0.75/(level+1)`，同文件贡献 `0.25/(level+1)` | 传播分 |
| Test | 先按 Query 与公开测试内容的词项重合排测试，再把测试调用映射到实现函数，单次贡献 `1/(test_rank+10)` | 传播分 |

结构信号先形成独立排名，再进入 RRF。历史 JSON 的函数记录里常见 <code>ranks.path=null</code>，这是日志查找口径的问题：函数级路径排名会展开为函数 ID，并实际进入 <code>path</code> RRF 列表。当前产品源码还有一个更具体的边界：<code>rank_maps["path"]</code> 以文件路径为键，而一致性循环用 <code>function_id</code> 查询，因此 Path 参与基础 RRF，却不增加一致性计数。详见第 6 节的修正公式。

## 6. 权重与融合公式

冻结函数信号权重：

| 信号 | 权重 |
|---|---:|
| BM25 | 0.30 |
| Dense | 0.25 |
| Symbol | 0.20 |
| Path | 0.10 |
| Graph | 0.10 |
| Test | 0.02 |
| RRF k | 60 |

基础融合：

\[
S_0(c)=\sum_{s\in\{\mathrm{bm25,dense,symbol,path,graph,test}\}}
\frac{w_s}{60+r_s(c)}
\]

其中 \(r_s(c)\) 是候选 \(c\) 在信号 \(s\) 的从 1 开始的名次；未进入该信号候选列表时该项为 0。

重排修正：

\[
S(c)=S_0(c)\left(1+0.05\frac{a(c)}{6}\right)
\]

\(a(c)\) 是候选实际出现在多少个信号列表中。当前产品源码因为 Path 的键类型不一致，Path 不进入一致性计数，所以 \(a(c)\) 最大为 5：五路一致时为 \(1+0.05\cdot5/6=1.0416667\)，四路时为 \(1.0333333\)。历史审计表按六路名次复算时曾使用 1.05，该值来自审计口径，不是当前源码实际执行值。

OrderFlow 的粗到细函数融合还使用 coarse file prior：

\[
S_{\mathrm{coarse}}(c)
=S(c)\left(1+\frac{0.15}{60+r_{\mathrm{file}}(c)}\right)
\]

Matplotlib 的持久化记录为 <code>coarse_file_ranking=false</code>，函数最终排序不使用这一乘子。报告会单独展示其文件排名重建，但不把文件重建顺序说成参与函数融合的顺序。

## 7. 排序稳定与去重

- 每路信号先按原始分降序排列；同分时使用稳定键。
- RRF 的同一路列表内按候选 ID 去重。
- D+ 的 Evidence Pack 以函数为交付单位；当同一文件已有函数正文时，不再重复注入文件块。
- Matplotlib 的 Context Ledger 中，29 个候选保留 12 个，预算排除 17 个，<code>repeated_evidence=0</code>，函数覆盖后的文件块数为 0。
- OrderFlow 的 Evidence Pack 含 10 个函数、0 个文件正文块，预算估计 2204 Token；4 个文件级候选因已有函数正文而被去重，另有 6 个文件块因“已有函数时不追加文件正文”条件整体跳过。

## 8. Evidence Pack 的预算口径

Matplotlib 使用确定性的保守代理：

\[
\widehat{T}=\left\lfloor\frac{|x|+2}{3}\right\rfloor+
\left\lfloor\frac{\#\mathrm{newlines}}{8}\right\rfloor
\]

上限为 5000。该值用于上下文预算，不是 API 计费 Token。实际 API Usage 只从 <code>turn.completed</code> 事件读取；事件缺失时写 <code>missing</code>。

应用端 Evidence Pack 使用字符代理 <code>len(prompt)/3.6</code>。OrderFlow 的持久化估算为 2204 Token，Prompt 为 9170 字符。Matplotlib 的 Dense 预算账本为 4943 Token，第一轮 Prompt 为 16840 字符，第二轮为 17395 字符。两套代理不应相互替代或换算成精确 Token。

## 9. 决策机制

OrderFlow 的测试结果全部通过，决策记录为：

~~~text
action = COMPLETE
should_retrieve = false
reason = configured tests passed
~~~

Matplotlib 第一轮没有源码 Patch，记录归因 <code>RETRIEVAL_GAP</code>，置信度 <code>0.62</code>，决策为 <code>REVISE_PATCH</code>。实际第二轮 Prompt 保留原 Evidence Pack，并加入上一轮反馈；没有生成补充检索。因此本轮真实决策链是“补丁修订”，而不是“补充检索后重试”。

## 10. 计费公式

有完整 Usage 时，按持久化价格计算：

\[
C=(I-C_{\rm cached})/10^6\cdot2.5
+C_{\rm cached}/10^6\cdot0.25
+O/10^6\cdot15
\]

其中 \(I\) 为输入 Token，\(C_{\rm cached}\) 为缓存输入 Token，\(O\) 为输出 Token。缓存输入是输入的子集，不再加总。Matplotlib 两轮均缺 <code>turn.completed</code>，所以 Token、缓存 Token 与费用均为 <code>missing</code>。
