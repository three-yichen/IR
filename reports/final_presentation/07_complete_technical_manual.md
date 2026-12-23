# CodeIR D+ 完整技术手册：源码实现、真实计算与证据边界

本手册面向课程报告、答辩和技术讲解。冻结对象是 <code>F:\IR\IR</code> 中已保存的 D+ 算法、产品源码、历史实验与展示材料。核查期间没有修改检索或修复算法，没有调用 Codex 生成新补丁，也没有重跑修复实验。文中的数值分成五类证据：

1. **源码确认**：直接由当前源码、配置或冻结索引确定。
2. **历史日志**：由运行时已经落盘的 JSON、Prompt、Patch、Usage、测试日志确定。
3. **纯检索复现**：使用冻结源码和已有索引重新计算检索，不调用 Codex；本次新增的机器数据在 [orderflow_four_queries.json](artifacts/orderflow_four_queries.json)。
4. **算法原理**：解释上游模型或通用检索方法的原理，不代表本项目训练了模型。
5. **不可验证信息**：历史记录没有保存或存在实现边界，只说明限制，不补造数值。

## 0. 三条实现路径与最终产品主线

工作区里存在三类不同层次，不能混写为同一执行路径。

| 路径 | 主要源码 | 用途 | 与最终产品的关系 |
|---|---|---|---|
| 早期研究实现 | <code>scripts/eval/</code>、<code>scripts/locagent/</code>、<code>scripts/analysis/</code>、<code>scripts/swerank/</code>、<code>app/index.py</code>、<code>app/search.py</code> | 复现 BM25、SweRank、LocAgent、路由和融合实验，形成 45/79 Query 评测 | 提供方法和历史参数依据；不是当前 VS Code 0.2.0 的执行入口 |
| Stage 2.3 离线实验 | <code>scripts/s23/code_index.py</code>、<code>scripts/s23/hybrid.py</code>、<code>scripts/s23/stage2_3_retrieval.py</code>、<code>scripts/s23/render.py</code>、<code>scripts/feedback/repair.py</code> | 生成冻结修复实验、Matplotlib 两轮记录和 D+ 六案例复测 | 产品复用了其中若干纯函数，但 Dense、Evidence Pack 和合并策略存在明确差异 |
| 实际 VS Code 0.2.0 产品 | <code>codeir/indexing.py</code>、<code>codeir/search.py</code>、<code>codeir/repair.py</code>、<code>codeir/codex.py</code>、<code>codeir/workspace.py</code>、<code>codeir/patches.py</code>，以及 <code>app/evidence.py</code>、<code>app/text.py</code> | 在用户 Git 项目上建版本索引、检索、生成 Evidence Pack、隔离修复、测试、归因、应用和撤销 | 本手册主线 |

产品搜索在 [codeir/search.py](../../codeir/search.py:98) 中调用 <code>app.evidence.extract()</code>、<code>app.evidence.route()</code>、自己的文件级融合 <code>_file_ranking()</code> 和共享的 <code>scripts.s23.hybrid.hybrid_rank()</code>。产品 D+ 的 Evidence Pack 由 [codeir/search.py](../../codeir/search.py:216) 的 <code>evidence_pack()</code> 生成，不使用 Stage 2.3 的 <code>scripts/s23/render.py:render_d_plus_evidence()</code>。产品失败后由 [codeir/repair.py](../../codeir/repair.py:211) 调用 <code>scripts/repair/attribution.py</code>、<code>scripts/repair/control.py:decide_d_plus()</code> 与 <code>scripts/feedback/feedback.py:build_query_b()</code>。

Stage 2.3 的 D+ 使用 <code>HybridWeights()</code> 默认函数权重、<code>render_d_plus_evidence()</code> 的字符代理账本，以及离线批处理记录。它的 Dense 函数分不是逐函数向量，而是文件向量加函数跨度惩罚：<code>file_proxy</code>。因此，历史 Matplotlib 记录中的函数 Dense 分必须按离线实现解释；不能用产品逐函数编码替换。

## 1. 项目究竟训练了什么

对当前源码、配置、脚本与冻结日志检索后，没有发现本项目自己的训练入口、优化器、<code>loss</code>、<code>backward()</code>、checkpoint、训练轮次或训练日志。核心审计结果如下。

| 模块 | 外部预训练模型 | 本项目训练或微调 | 参数来源 |
|---|---|---|---|
| Dense 编码器 | <code>Salesforce/SweRankEmbed-Small</code>，由外部发布 | 没有 | 直接加载外部权重；产品只推理 |
| BM25 | 无 | 无 | 固定人工公式参数 <code>k1=1.2</code>、<code>b=0.75</code>；文档统计量在建索引时计算 |
| Tokenizer | 规则正则加人工停用词表 | 无 | [app/text.py](../../app/text.py:9) 的 <code>STOPWORDS</code> 与 [app/text.py](../../app/text.py:15) 的 <code>TOKEN_RE</code> |
| Query 路由 route-v2 | 无 | 无 | [app/evidence.py](../../app/evidence.py:111) 的人工阈值表 |
| Symbol、Path、Graph、Test 信号 | 无 | 无 | [scripts/s23/hybrid.py](../../scripts/s23/hybrid.py:117) 起的确定性结构计算 |
| RRF、重排和 coarse prior | 无 | 无 | 人工冻结权重与公式；旧融合开发集网格搜索属于参数选择，不是神经网络训练 |
| 失败归因和 D+ 控制 | 无 | 无 | [scripts/repair/attribution.py](../../scripts/repair/attribution.py:56) 与 [scripts/repair/control.py](../../scripts/repair/control.py:116) 的硬编码规则 |
| Codex 修复 | 外部 Codex 模型 | 没有 | CLI <code>codex exec</code> 调用；本项目只组织 Prompt、隔离工作区和捕获结果 |

早期 <code>scripts/eval/tune_fusion_dev.py</code> 在开发集上比较过融合备选参数；这是基于有限候选的网格搜索，不更新模型权重。D+ 的 <code>0.75</code> 置信度阈值直接写在 [scripts/repair/control.py](../../scripts/repair/control.py:158)，未找到独立调参脚本或实验证明，因此应描述为保守设计选择。

## 2. Encoder 与 Embedding

### 2.1 模型身份和上游训练原理

实际模型名称为 <code>Salesforce/SweRankEmbed-Small</code>，本地 WSL 权重路径为 <code>/home/three/ir-work/models/SweRankEmbed-Small</code>。本机核查值来自新增附件 [orderflow_four_queries.json](artifacts/orderflow_four_queries.json) 的 <code>model</code> 与 <code>encoder_example</code>：

| 项目 | 实际值 |
|---|---|
| 参数量 | 136,731,648，约 137M |
| 主干 | Nomic-BERT 架构，12 层，隐藏维度 768 |
| 上游基础模型 | <code>nomic-ai/CodeRankEmbed</code> |
| 向量维度 | 768 |
| 原生配置上下文 | 8192 Token |
| 产品实际截断设置 | <code>model.max_seq_length = 256</code> |
| 运行设备与精度 | CPU，<code>torch.float32</code> |
| Tokenizer | <code>BertTokenizerFast</code> |
| Pooling | CLS pooling |
| 输出归一化 | <code>normalize_embeddings=True</code>，L2 范数为 1 |
| 相似度 | 单位向量的点积，即余弦相似度 |
| Query 前缀 | <code>Represent this query for searching relevant code: </code> |
| 代码文档前缀 | 没有 query 前缀 |

官方资料说明 SweRankEmbed 是 issue-code 双编码器，训练使用 InfoNCE 对比损失。论文和本地资料 [LITERATURE_REVIEW.md](../../LITERATURE_REVIEW.md:36) 记录：项目从代码相关负例中按一致性阈值 <code>K=20</code> 过滤，并为每个样本选择 <code>M=15</code> 个 hard negatives；普通批内负例和 hard negatives 一起进入 InfoNCE 分母。正样本主要来自 issue 与修复相关代码。官方 Retriever 训练脚本没有随公开仓库发布，使用说明见 [SWERANK_REPRODUCTION.md](../../SWERANK_REPRODUCTION.md:9)。因此上游模型如何训练属于外部论文事实；本项目没有自己训练、微调或蒸馏编码器。

### 2.2 产品实际编码什么

产品在 [codeir/indexing.py](../../codeir/indexing.py:113) 中用 <code>SentenceTransformer(..., trust_remote_code=True, device="cpu")</code> 加载模型，并将最大长度限制为 256。实际生成两类向量：

- 文件向量：编码 <code>File: {path}\n{text[:6000]}</code>，见 [codeir/indexing.py](../../codeir/indexing.py:527)。
- 函数记录向量：编码路径、限定名、签名、docstring 和最多 12000 字符源码，见 [codeir/indexing.py](../../codeir/indexing.py:424)。AST 中函数、方法、嵌套函数和类都能成为独立记录，因此类也会作为类记录单独编码；不会逐行编码，也不会把长文件或长函数切成多个向量块。

函数记录包含路径、函数名、签名、docstring/注释和正文，不显式编码调用者列表；调用关系由结构信号计算。函数过长只保留前 12000 字符，文件向量只前 6000 字符。签名来自 AST 源码首行；检查详情时应注意 <code>_signature()</code> 以首个冒号切分，因此带类型注解的参数可能在签名中提前截断。

Query 在 [codeir/search.py](../../codeir/search.py:42) 中加入上述 query 前缀，归一化后与索引矩阵做精确矩阵乘法：<code>vectors @ query_vector</code>，见 [codeir/search.py](../../codeir/search.py:36)。没有 FAISS、HNSW 或近似最近邻。默认编码批大小为 24，见 [codeir/config.py](../../codeir/config.py:51)。

### 2.3 向量缓存、复用与降级

每个索引目录保存 <code>dense.npz</code>，字段为 <code>file_paths</code>、<code>file_vectors</code>、<code>function_ids</code>、<code>function_vectors</code>，加载位置在 [codeir/indexing.py](../../codeir/indexing.py:249)。不同源码版本建立独立索引目录，因此不会跨版本共享向量而污染。同一版本的非强制增量构建按文件路径复用未变文件向量，按 <code>function_id</code> 复用未变函数向量；文件 SHA、函数数和记录变化会触发重建，见 [codeir/indexing.py](../../codeir/indexing.py:385)。Dense 加载或编码异常时返回 <code>available=false</code>，BM25、Symbol、Path 和 Graph 仍可运行；路由同时切到 <code>lexical-fallback</code>，见 [app/evidence.py](../../app/evidence.py:166) 与 [codeir/search.py](../../codeir/search.py:113)。

### 2.4 OrderFlow 真实编码实例

目标函数是 <code>InventoryService.release_reservation</code>，位于 <code>src/orderflow/services/inventory_service.py:17-19</code>。送入编码器的完整字符串（保留原始换行）为：

    src/orderflow/services/inventory_service.py
    InventoryService.release_reservation
    def release_reservation(self, order

        def release_reservation(self, order: Order) -> None:
            for line in order.lines:
                self.ledger.release(line.sku, line.quantity)

字符串长度 264 字符；Tokenizer 输出含 <code>[CLS]</code>、<code>[SEP]</code> 共 69 Token，小于产品限制 256。向量为 768 维 float32，L2 范数为 1.0；前 10 个分量是：

    [0.00104765, -0.00303932, -0.00419264, 0.04247940, 0.00930124,
     -0.04848053, -0.03414548, -0.00647447, 0.00088616, 0.01646099]

索引中持久化向量与重新编码向量的最大绝对差约 <code>1.285e-7</code>。Q4 Query 向量同样为 768 维、范数 1.0；Q4 与这个函数向量的余弦相似度为 <code>0.3311059475</code>，与历史函数 Dense 分 <code>0.331106</code> 一致。Q1–Q4 与该函数的余弦依次为 <code>0.2435898036</code>、<code>0.3055263758</code>、<code>0.4371300638</code>、<code>0.3311059475</code>。

Stage 2.3 离线检索与产品不同：它常对一个 issue 直接编码，函数 Dense 使用文件向量近似并减跨度惩罚：

    S_dense(f) = cos(q, v_file(f)) - 0.0001 * max(0, end_line - start_line)

对应 [scripts/s23/stage2_3_retrieval.py](../../scripts/s23/stage2_3_retrieval.py:113)。这就是 Matplotlib 历史记录中 <code>function_dense.mode=file_proxy</code> 的来源，也是产品编码解释不能直接搬到历史 Matplotlib 函数 Dense 原始分上的原因。

## 3. BM25 与 Tokenizer

### 3.1 实际分词与公式

产品与共享混合模块都调用 [app/text.py](../../app/text.py:19) 的 <code>tokenize()</code>。正则 <code>[A-Za-z][A-Za-z0-9]*|\d+</code> 先切出英文片段和数字；snake_case 中的下划线不是单词字符，因而自然拆开；CamelCase 还会走拆分正则；全部转小写；默认丢弃长度小于 2 和人工 <code>STOPWORDS</code>。没有词干提取、同义词扩展或查询改写。结构信号会以 <code>keep_stopwords=True</code> 重新分词，以保留路径和符号里的停用词。

BM25 使用 Okapi 公式，见 [app/text.py](../../app/text.py:33) 和产品持久化实现 [codeir/indexing.py](../../codeir/indexing.py:42)：

    idf(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
    score(D,Q) = sum_{t in unique(Q)} idf(t) * tf(t,D)*(k1+1)
                 / (tf(t,D) + k1*(1 - b + b*|D|/avgdl))

固定参数为 <code>k1=1.2</code>、<code>b=0.75</code>。查询词转成集合，因此同一词在 Query 中重复出现只计一次。产品使用内存倒排表 <code>PersistentBM25</code>，不是 SQLite FTS5；FTS5 属于早期研究基线。

函数文档字段按 <code>path + qualified_name + signature + docstring + code</code> 拼接后统计词频，见 [codeir/indexing.py](../../codeir/indexing.py:516)。文件文档统计 <code>path + text[:200000]</code>，见 [codeir/indexing.py](../../codeir/indexing.py:527)。代码对文件、函数、路径、注释和正文没有额外字段权重；名称只在索引文本里出现。

### 3.2 真实 OrderFlow BM25 手算

产品 D+ 进入 <code>hybrid_rank()</code> 后，先过滤测试记录，再在实现函数上重建 BM25。因此本次 OrderFlow Q4 的统计范围是 <b>71 个非测试函数</b>，不是加载索引时的 89 个函数，也不是全仓库。文件 BM25 则统计冻结版本的 21 个索引文件。Q4 命中 <code>InventoryService.release_reservation</code> 时，文档长度 <code>|D|=32</code>，<code>avgdl=54.6478873239</code>：

| 词项 | tf | df | IDF | 长度归一化分母 | 贡献 |
|---|---:|---:|---:|---:|---:|
| inventory | 2 | 13 | 1.6739764336 | 2.8270103093 | 2.6054012904 |
| order | 4 | 44 | 0.4811769298 | 4.8270103093 | 0.8772214500 |
| quantity | 1 | 27 | 0.9624801143 | 1.8270103093 | 1.1589733461 |
| release | 4 | 6 | 2.4048639421 | 4.8270103093 | 4.3842464247 |
| **合计** |  |  |  |  | **9.0258425112** |

程序输出同为 <code>9.0258425112</code>，见附件 <code>bm25_example</code>。其余 Query 词未在该文档命中，贡献为零。

## 4. 结构化检索与调用图

### 4.1 AST 提取与两个图入口

[scripts/s23/code_index.py](../../scripts/s23/code_index.py:71) 用 Python <code>ast.parse()</code> 遍历 <code>FunctionDef</code>、<code>AsyncFunctionDef</code> 和 <code>ClassDef</code>。每条记录保存路径、限定名、种类、签名、docstring、起止行、父类、模块、imports、calls、源码和内容哈希。调用名只从 <code>ast.Call</code> 提取：目标为 <code>ast.Name</code> 时取 <code>id</code>，为 <code>ast.Attribute</code> 时取 <code>attr</code>；复杂表达式被跳过。

<code>build_graph()</code> 在 [scripts/s23/code_index.py](../../scripts/s23/code_index.py:143) 构建 NetworkX 有向图。节点包括文件、函数、类、import；边包括：

- <code>contains</code>：文件到函数、类到方法；
- <code>imports</code>：文件到 import 节点；
- <code>invokes</code>：调用记录到所有同名函数。

边按函数名全局匹配，不解析类型、别名、绑定、继承分派或覆盖关系。一个 <code>get</code> 调用可能同时连到 <code>OrderRepository.get</code>、<code>StockLedger.get</code> 等多个同名目标。因此它是有用的静态共现/调用提示，不是动态执行轨迹，也可能产生假边。

索引会把 NetworkX 图保存到 <code>graph.pkl</code>，见 [codeir/indexing.py](../../codeir/indexing.py:324)。但产品 D+ 的 Graph 信号实际调用 [scripts/s23/hybrid.py](../../scripts/s23/hybrid.py:150) 的 <code>graph_ranking()</code>，从函数记录重新建立调用者和同文件映射并传播。不存在图 Embedding、图神经网络、PageRank、PPR 或随机游走训练；全部是固定公式的名称匹配与一跳传播。

### 4.2 Graph 原始分规则

产品函数融合的种子是 BM25 Top-10 与 Symbol Top-10 的并集，不是最终 Evidence Pack。默认 <code>graph_hops=1</code>。从种子层 <code>level=0</code> 向外：

    调用者 caller: +0.75 / (level + 1)
    被调用者 callee: +1.00 / (level + 1)
    同文件邻接 same-file: +0.25 / (level + 1)

多个路径命中会累加。同文件连接是结构邻近提示，不代表真实调用。动态绑定、继承与外部包调用无法解析时不产生边；同名函数会产生多目标边。

### 4.3 OrderFlow Q4 的真实边与假边

Q4 的种子共 17 个。下表来自新增纯检索附件的 <code>graph_analysis_q4</code>；“入边/出边”均指静态 <code>invokes</code>。

| 函数 | 种子 | Graph 名次/分 | AST 调用名 | 静态出边目标 | 静态入边来源 |
|---|---|---|---|---|---|
| OrderService.cancel | 是 | 1 / 26.5 | get, release_reservation, save, append, is_cancellable, InvalidTransition, refund, OrderEvent | Order.is_cancellable, InventoryService.release_reservation, OrderEvent, InvalidTransition, OrderRepository.get, OrderRepository.save, StockLedger.get, PaymentGateway.refund, PaymentService.refund | OrderHandler.cancel 与 4 个取消测试函数 |
| InventoryService.release_reservation | 是 | 17 / 3.25 | release | StockLedger.release | OrderService.cancel |
| StockLedger.release | 是 | 22 / 2.0 | max | 无 | InventoryService.release_reservation |
| ShippingService.outstanding_quantities | 否 | 6 / 6.75 | shipped_quantities, isinstance, get | ShippingService.shipped_quantities, OrderRepository.get, StockLedger.get | ShippingService.ship |

可确认的真实业务调用链是 <code>OrderService.cancel -> InventoryService.release_reservation -> StockLedger.release</code>。同时，<code>OrderService.cancel</code> 调用名为 <code>get</code> 的 <code>OrderRepository.get</code> 与 <code>StockLedger.get</code> 都被静态名称匹配连上；<code>ShippingService.outstanding_quantities</code> 的 <code>get</code> 也会连到两个同名目标。这些是名称匹配假边，不能解释成取消函数调用了库存台账或仓储。<code>ShippingService.ship -> ShippingService.outstanding_quantities</code> 是真实调用，<code>outstanding_quantities -> shipped_quantities</code> 也是真实调用；它们帮助解释“未发数量”从何而来。

## 5. 自适应路由、RRF 与重排

### 5.1 Query 特征和路由表

路由完全由 [app/evidence.py](../../app/evidence.py:67) 从 issue 文本抽取，不读 Gold、历史结果或源码。主要特征为：

- <code>code_identifiers</code>：反引号 span 中匹配标识符语法，并且包含下划线、点、括号、CamelCase 或全大写常量的数量；普通行文中的 <code>OrderService.cancel</code> 如果没有反引号，不计入。
- <code>error_keywords</code>：正则命中异常类名、Error、Exception、Warning 或 Traceback 的次数；
- <code>has_traceback</code>：是否出现 Python traceback 格式；
- <code>mentioned_paths</code>：显式文件路径；
- <code>words</code>：<code>text.split()</code> 的词数。

冻结路由 <code>route-v2</code> 如下：

| 规则 | 触发条件 | 策略 | 路由权重 BM25/Dense |
|---|---|---|---:|
| R1 | 反向代码标识符 >= 3；或 traceback 且至少 1 个代码标识符；或路径且至少 2 个代码标识符 | lexical-first | 0.7 / 0.3 |
| R2 | 代码标识符 <= 1、无路径、无错误词、无 traceback、词数 >= 300 | semantic-first | 0.3 / 0.7 |
| R3 | 以上之外 | hedged-fusion | 0.5 / 0.5 |
| 降级 | Dense 不可用 | lexical-fallback | 1.0 / 0.0 |

<code>route-v2</code> 的阈值来自人工规则，不是学习到的分类器。

### 5.2 四类真实 Query 都进入 R3

新增附件只使用冻结源码与既有索引重新执行纯检索。结果如下，不能预先假设四个 Query 一定走向四条不同路由：

| Query | 文本 | chars | words | code_identifiers | 路由 | 路由权重 BM25/Dense |
|---|---|---:|---:|---:|---|---:|
| Q1 | OrderService.cancel raises InvalidTransition. | 45 | 3 | 0 | R3 hedged-fusion | 0.5 / 0.5 |
| Q2 | Inventory is incorrectly restored after cancellation. | 53 | 6 | 0 | R3 hedged-fusion | 0.5 / 0.5 |
| Q3 | Which functions call release_reservation? | 41 | 4 | 0 | R3 hedged-fusion | 0.5 / 0.5 |
| Q4 | When an order is partially shipped and then cancelled, the system incorrectly restores the entire ordered quantity to inventory. For example, a customer orders 10 units and 4 units have already been shipped. Cancelling the order should release only the remaining 6 unshipped units, but the system restores all 10 units. Locate the relevant code responsible for this incorrect inventory behavior. | 395 | 61 | 0 | R3 hedged-fusion | 0.5 / 0.5 |

Q1 的中文是“OrderService.cancel 抛出 InvalidTransition。”Q2 是“取消订单后，库存被错误恢复。”Q3 是“哪些函数调用了 release_reservation？”Q4 是“订单部分发货后取消时，系统错误地把全部已订数量恢复到库存。例如顾客订 10 件、已发 4 件；取消时应只释放剩余 6 件未发数量，但系统恢复了全部 10 件。请定位造成此错误库存行为的源码。”Q1–Q3 没有反引号，因此普通标识符不形成代码锚点，全部走 R3；Q4 是长业务描述但仅 61 词，也走 R3。

### 5.3 实际融合权重

产品 [codeir/search.py](../../codeir/search.py:144) 对 D/D+ 的函数权重为：

| 信号 | 权重公式 | R3 实际权重 |
|---|---|---|---:|
| BM25 | <code>0.60 * route.w_bm25</code> | 0.30 |
| Dense | <code>0.50 * route.w_dense</code> | 0.25 |
| Symbol | 固定 | 0.20 |
| Path | 固定 | 0.10 |
| Graph | 固定 | 0.10 |
| Test/API usage | 固定 | 0.02 |
| 一致性重排系数 | 固定 0.05 | 0.05 |
| RRF k | 固定 60 | 60 |

文件级 <code>_file_ranking()</code> 在 [codeir/search.py](../../codeir/search.py:89) 使用 BM25 <code>0.65*route.w_bm25</code>、Dense <code>0.50*route.w_dense</code>、Path 0.10；R3 下分别为 0.325、0.25、0.10。候选深度 300，文件/函数 Top-K 默认 10。Stage 2.3 离线 D+ 使用 <code>HybridWeights()</code> 默认值，即固定 0.30/0.25/0.20/0.10/0.10/0.02，没有产品这层 route-v2 动态覆盖。

### 5.4 融合与重排公式

RRF 基础分为：

    S0(c) = sum_s w_s / (60 + r_s(c))

其中 <code>r_s(c)</code> 是该路从 1 开始的名次；缺失为 0。当前源码的重排为：

    S(c) = S0(c) * (1 + 0.05 * a(c) / 6)

存在 coarse 文件候选时再加：

    Sfinal(c) = S(c) * (1 + 0.15 / (60 + r_coarse(path(c))))

**当前产品源码边界**：<code>rank_maps["path"]</code> 的键是文件名，而一致性循环用 <code>function_id</code> 查询，因此 Path 参与基础 RRF，却不进入 <code>a(c)</code>。当前产品里 <code>a(c)</code> 最大为 5/6，函数重排因子最大 1.0416667，不是旧审计口径的 1.05。Path 的函数级名次在当前实现按 eligible 记录顺序展开，并不是按文件 Path 原始分重新排序。新增附件中的 <code>ranks.path</code> 是为了展示 Path 已参与 RRF 而重建的名次；<code>agreement_count_current_source</code> 已按源码排除 Path。

排序稳定性：各路先按 <code>(-raw_score, item_id)</code>，RRF 同分时用候选 ID 的 SHA-256 稳定键，输出后又按 <code>(-final_score, path, qualified_name)</code> 排序；同路重复候选只取第一次。旧报告若把一致性命中数写成 6 并乘 1.05，属于历史审计复算口径，不能写成当前源码执行。

### 5.5 四类 Query 的最终 Top-10

括号顺序是 (BM25, Dense, Symbol, Path, Graph, Test) 名次，<code>—</code> 表示未进入该信号候选列表。完整六路 Top-10、原始分、每个 RRF 加项、coarse 因子与复算误差全部在 [orderflow_four_queries.json](artifacts/orderflow_four_queries.json)。

Q1 最终 Top-10：

| 排名 | 函数 | 六路名次 | 最终分 |
|---:|---|---|---:|
| 1 | OrderService.cancel | (1,1,1,17,1,8) | 0.01621399 |
| 2 | OrderService.pay | (6,2,3,16,3,5) | 0.01562489 |
| 3 | OrderService.dispatch | (5,6,2,18,5,4) | 0.01541498 |
| 4 | ShippingService.ship | (4,5,6,30,2,—) | 0.01479996 |
| 5 | OrderService | (3,13,8,13,22,—) | 0.01420921 |
| 6 | InvalidTransition | (2,3,7,—,9,—) | 0.01371160 |
| 7 | OrderService.create_order | (18,25,5,15,4,3) | 0.01365594 |
| 8 | OrderService.__init__ | (10,19,9,14,23,—) | 0.01336795 |
| 9 | OrderHandler.cancel | (7,10,4,—,18,7) | 0.01331492 |
| 10 | PaymentService.pay | (12,9,38,26,35,6) | 0.01289382 |

Q2 最终 Top-10：

| 排名 | 函数 | 六路名次 | 最终分 |
|---:|---|---|---:|
| 1 | InventoryService.available | (5,4,4,6,6,—) | 0.01520286 |
| 2 | InventoryService | (9,1,2,1,18,—) | 0.01511632 |
| 3 | InventoryService.release_reservation | (7,2,6,4,8,—) | 0.01509547 |
| 4 | InventoryService.reserve_for | (6,3,7,3,10,—) | 0.01503476 |
| 5 | InventoryService.__init__ | (4,10,3,2,19,—) | 0.01482511 |
| 6 | InventoryService.commit_selection | (8,11,5,5,7,—) | 0.01454394 |
| 7 | OrderService.cancel | (14,5,8,—,1,4) | 0.01335751 |
| 8 | StockLedger.return_committed | (1,8,—,—,16,—) | 0.01018224 |
| 9 | OrderService.create_order | (13,25,—,—,5,5) | 0.00921503 |
| 10 | ShippingService.ship | (15,17,—,—,2,—) | 0.00910118 |

Q3 最终 Top-10：

| 排名 | 函数 | 六路名次 | 最终分 |
|---:|---|---|---:|
| 1 | OrderService.cancel | (3,4,2,—,1,3) | 0.01446067 |
| 2 | InventoryService.release_reservation | (1,1,1,—,6,—) | 0.01430567 |
| 3 | StockLedger.release | (4,2,3,—,7,—) | 0.01386505 |
| 4 | InventoryService | (2,3,—,—,31,—) | 0.01017848 |
| 5 | StockLedger | (6,5,—,—,33,—) | 0.00972594 |
| 6 | OrderService | (5,14,—,—,32,—) | 0.00932889 |
| 7 | OrderService.create_order | (—,10,—,—,4,4) | 0.00559528 |
| 8 | InvalidTransition | (—,9,—,—,11,—) | 0.00512560 |
| 9 | StockLedger.ship | (—,6,—,—,29,—) | 0.00500486 |
| 10 | InventoryService.available | (—,13,—,—,8,—) | 0.00498907 |

Q4 最终 Top-10：

| 排名 | 函数 | 六路名次 | 最终分 |
|---:|---|---|---:|
| 1 | OrderService.cancel | (6,6,2,17,1,5) | 0.01545906 |
| 2 | InventoryService.release_reservation | (5,7,3,10,17,—) | 0.01475976 |
| 3 | OrderService.create_order | (8,31,5,15,4,2) | 0.01404886 |
| 4 | InventoryService | (9,1,30,7,50,—) | 0.01353892 |
| 5 | InventoryService.reserve_for | (24,17,7,9,20,—) | 0.01295105 |
| 6 | OrderService | (4,19,34,13,40,—) | 0.01279211 |
| 7 | ShippingService.shipped_quantity | (13,20,4,—,8,11) | 0.01264564 |
| 8 | OrderService.pay | (22,46,10,16,3,9) | 0.01260032 |
| 9 | Order | (10,5,17,—,30,—) | 0.01226166 |
| 10 | OrderService.dispatch | (54,21,9,18,5,8) | 0.01224954 |

每路的前三名可以帮助解释为什么不同 Query 排名不同；每路完整 Top-10 保留在附件：

| Query | BM25 Top-3 | Dense Top-3 | Symbol Top-3 | Graph Top-3 |
|---|---|---|---|---|
| Q1 | OrderService.cancel, InvalidTransition, OrderService | cancel, pay, InvalidTransition | cancel, dispatch, pay | cancel, ship, pay |
| Q2 | StockLedger.return_committed, ShippingService.__init__, OrderService.__init__ | InventoryService, release_reservation, reserve_for | Order.is_cancellable, InventoryService, InventoryService.__init__ | OrderService.cancel, ShippingService.ship, OrderService.pay |
| Q3 | release_reservation, InventoryService, OrderService.cancel | release_reservation, StockLedger.release, InventoryService | release_reservation, OrderService.cancel, StockLedger.release | OrderService.cancel, OrderService.pay, ShippingService.ship |
| Q4 | ShippingService.ship, ShippingService, OrderStatus | InventoryService, ShippingService.ship, ShippingService | Order.quantity_for, OrderService.cancel, release_reservation | OrderService.cancel, ShippingService.ship, OrderService.pay |

Test 路在四类 Query 中都是低权重辅助信号，最高权重 0.02；Path 路同样为 0.10，且当前源码有一致性计数实现差异。它们能改变近邻排序，但不能压过 BM25、Dense、Symbol 的主体贡献。

### 5.6 代表性候选逐项代入：Q4 OrderService.cancel

使用 R3 权重与名次 (6,6,2,17,1,5)：

    BM25  = 0.30 / (60+6)  = 0.004545454545
    Dense = 0.25 / (60+6)  = 0.003787878788
    Symbol= 0.20 / (60+2)  = 0.003225806452
    Path  = 0.10 / (60+17) = 0.001298701299
    Graph = 0.10 / (60+1)  = 0.001639344262
    Test  = 0.02 / (60+5)  = 0.000307692308
    S0    = 0.014804877654

当前源码一致性计数为 5/6，因为 Path 不计入：

    S = 0.014804877654 * (1 + 0.05 * 5 / 6)
      = 0.015421747556

该文件在 coarse 文件排名第 2：

    Sfinal = 0.015421747556 * (1 + 0.15 / (60 + 2))
           = 0.0154590582

程序持久化/复现值 <code>0.01545906</code>，差 <code>1.8e-9</code>。第二候选 <code>InventoryService.release_reservation</code> 的 S0 为 0.014248603801，一致性 4、coarse 排名 1，代入后为 0.0147597627；两者差距来自候选在六路中的位置与一致性，而 Path 的轻微正向修改并没有帮助它进入一致性计数。仿真对四个 Query 全部 Top-10 的最大手工误差为 <code>4.7e-9</code>。

## 6. 文件级与函数级检索

产品分别编码文件与函数记录，也分别建立 BM25 统计量，但执行顺序是粗到细的两阶段。

1. <code>_file_ranking()</code> 在文件层计算 BM25、文件 Dense 和路径信号，RRF 得到 <code>coarse_files</code>。
2. 函数阶段通过 <code>hybrid_rank(..., coarse_file_ranking=coarse_files)</code> 把 coarse 文件列表作为候选文件边界与 coarse prior；函数自身计算 BM25、Dense、Symbol、Path、Graph、Test 六路 RRF。
3. 函数先完成融合和重排；随后文件最终分再更新为 <code>max(coarse_file_score, highest_function_final_score)</code>。产品 JS/JSON 不会为文件再用单独 Dense 权重覆盖。

因此 OrderFlow 的文件排名第 1 是 <code>order_service.py</code>，其分数 <code>0.01545906</code> 正好等于该文件最高函数 <code>OrderService.cancel</code> 的最终分；文件第 2 <code>inventory_service.py</code> 的 <code>0.01475976</code> 等于 <code>release_reservation</code>。这不是“文件 Dense 与函数 Dense 恰好相同”，而是产品最后采用了最高函数分。

Stage 2.3 的 Matplotlib 记录标明 <code>coarse_file_ranking=false</code>，函数排序没有使用 coarse prior；其文件重建表只解释历史粗排，不应写成函数实际排序依据。离线 <code>file_proxy</code> Dense 与产品独立函数向量也不同。

## 7. D+ 去重、Evidence Pack 与 Prompt

### 7.1 谁判断重复，依据是什么

去重规则全部是确定性代码，没有训练模型，也不使用语义向量二次聚类。产品证据单位是函数：<code>function_id = project@commit:path:qualified_name</code>。同一路径下有多个不同函数时，各自保留；同一函数重复出现才按键去重。不同版本因 <code>function_id</code> 含 commit 且索引分开而不会混合。

产品 <code>evidence_pack()</code> 在 [codeir/search.py](../../codeir/search.py:216) 对 D+ 先按 <code>(-relations 数量, -final_score, path)</code> 排序。每函数最多写入 12000 字符源码。若 Prompt 预算已达上限且已有函数选中，停止加入后续条目。存在函数证据时，当前代码跳过整个文件正文循环，因此原检索结果中的 10 个文件不会作为文件块再次交付。

Stage 2.3 的 <code>render_d_plus_evidence()</code> 在 [scripts/s23/render.py](../../scripts/s23/render.py:93) 采用不同实现：函数记录优先，只有没有可调用记录的 <code>file_reference</code> 才输出文件引用；每个函数 snippet 默认截到 600 字符；同一 Evidence Key 和已被函数覆盖的路径分别记录为重复/覆盖。它不会删仓库文件，只决定送进 Prompt 的文本。

### 7.2 两套 Token 预算代理

产品 [codeir/search.py](../../codeir/search.py:233)：

    max_chars = max(1200, int(token_budget * 3.6))
    estimated_tokens = max(1, int(len(evidence_prompt) / 3.6))

默认 <code>token_budget=5000</code>，所以上限 18000 字符。它是字符代理，不是 API Tokenizer。

Stage 2.3 [scripts/s23/render.py](../../scripts/s23/render.py:15)：

    estimate_tokens(x) = max(1, (len(x)+2)//3 + newline_count//8)

Context Ledger 逐项记录 <code>evidence_key</code>、路径、函数 ID、行号、估算 Token、是否保留、原因；同时保存 <code>omitted</code>、<code>delivered_keys</code> 与 <code>duplicate_keys</code>。P2P/Merge 证据包只追加新函数 ID，受原预算约束，不重复累加已有 Prompt。

### 7.3 OrderFlow 实际 Evidence Pack

OrderFlow 实际 Evidence Pack 只有 10 个函数、0 个文件正文块：

| 指标 | 持久化值 |
|---|---:|
| 函数证据条目 | 10 |
| 文件正文块 | 0 |
| Evidence Prompt 字符数 | 7936 |
| 估算 Token | 2204 |
| 预算 | 5000 |
| 标记为函数覆盖的文件路径数（deduplicated_file_blocks） | 4 |
| 完整 Codex Prompt | 9170 字符，文件 9171 字节 |

10 个函数按交付顺序是：OrderService.cancel、OrderService.create_order、OrderService.pay、OrderService.dispatch、ShippingService.shipped_quantity、InventoryService.release_reservation、InventoryService.reserve_for、InventoryService、OrderService、Order。它们来自融合 Top-10；Evidence Pack 顺序按关系数与最终分重排，不是严格等于融合排名。

按同一字符代理做派生产物核算：10 个函数块合计 7716 字符、约 2143 代理 Token；若按相同块格式再附加检索结果的 10 个文件块，总计约 17084 字符、代理 Token 约 4745，相对当前 2204 约节省 2541 个代理 Token（53.55%）。这是由保存文本复算的解释量，不是 API 用量；其中 4 个文件路径与函数重叠，另外 6 个文件块被“已有函数即不走文件正文”条件整体跳过，不能都算作重复内容。

完整机器证据见 [orderflow_evidence_pack.json](artifacts/orderflow_evidence_pack.json)、[evidence_pack_orderflow.csv](artifacts/evidence_pack_orderflow.csv)，完整 Prompt 见 [orderflow_prompt.md](artifacts/orderflow_prompt.md)。

### 7.4 Matplotlib 实际 Evidence Pack

Matplotlib 的 Stage 2.3 D+ 检索共有 29 个函数候选，保留 12 个，17 个因 5000 Token 代理预算被排除；<code>repeated_evidence=0</code>，函数覆盖后的文件正文块为 0；保留项估算 <code>4943</code> Token，排除项估算 <code>4890</code>，候选总量代理 9833，保留比例 50.27%。持久化账本为 4943，而原始<code>retrieval_process.json</code> stdout 记录 4968；历史记录不足以唯一解释这 25 Token 差异，两个口径都保留，均不是 API Usage。完整账本见 [evidence_pack_matplotlib.csv](artifacts/evidence_pack_matplotlib.csv)。

第一轮 Prompt 16840 字符，第二轮 17395 字符，差 555 字符，主要增加“上一轮修改的 8 个 SVG，第二轮只修订源码补丁并保留原证据”的反馈。完整 Prompt：第一轮 [matplotlib_attempt1_prompt.md](artifacts/matplotlib_attempt1_prompt.md)，第二轮 [matplotlib_attempt2_prompt.md](artifacts/matplotlib_attempt2_prompt.md)。

## 8. Git 版本感知与工作区隔离

### 8.1 Revision 与索引身份

[codeir/gitrepo.py](../../codeir/gitrepo.py:106) 把 revision 解析为完整 commit：<code>HEAD</code> 和任意 commit 用 <code>git rev-parse --verify &lt;rev&gt;^{commit}</code>；<code>WORKTREE</code> 额外扫描 tracked/untracked 源码文件并计算内容哈希，形成 <code>status_fingerprint</code>。提交索引 ID 为 <code>{project_id}-commit-{commit[:16]}</code>，工作区为 <code>{project_id}-worktree-{commit[:16]}</code>，见 [codeir/indexing.py](../../codeir/indexing.py:146)。每个索引目录独立保存 <code>records.json.gz</code>、<code>graph.pkl</code>、<code>dense.npz</code> 和 manifest，不跨 commit 共享向量。

索引通过 <code>git ls-tree</code> 枚举 blob，历史文件从 <code>git show commit:path</code> 读取；WORKTREE 读取当前文件并记录 dirty 文件哈希。若同一 WORKTREE 索引的当前指纹变化，[codeir/indexing.py](../../codeir/indexing.py:492) 判定 <code>stale</code>，自动修复流程会强制重建索引，避免用旧证据。若 commit 索引已经存在，则直接复用。

### 8.2 隔离工作区和补丁安全

每次修复由 [codeir/workspace.py](../../codeir/workspace.py:18) 对项目做 <code>git clone --shared --no-checkout</code> 到任务专用目录，再 detach checkout 指定 commit。WORKTREE 任务把原工作区的 dirty/untracked 文件覆盖进隔离副本，复制时跳过 .git、.codeir、缓存和 node_modules，并做一个本地 baseline commit。Codex 只看到这个副本。OrderFlow 真实任务的工作目录是 <code>/mnt/c/Users/30500/AppData/Local/CodeIR/jobs/d76d061531bb402fbca2f16c574b849e/workspace</code>，baseline commit 与证据 revision 都是 <code>33317b4846f1ac854bf8298dc7083311945a0b7d</code>，不是原仓库工作区。

补丁捕获用 <code>git add -N -A</code> 加 <code>git diff --binary</code>，排除 pycache、.pytest_cache、.codeir、日志和覆盖率文件，见 [codeir/workspace.py](../../codeir/workspace.py:95)。产品应用补丁前在 [codeir/patches.py](../../codeir/patches.py:59) 检查任务已完成、尚未应用/拒绝、当前 HEAD 等于 patch baseline、WORKTREE 指纹未变化、受影响文件没有用户脏改动、<code>git apply --check</code> 通过。应用前备份原字节；失败就恢复。Undo 会核查当前受影响文件的 SHA-256 是否仍等于应用后的值，若用户改过则拒绝覆盖；拒绝 Patch 只更新任务状态，不改工作区。

### 8.3 OrderFlow 三个历史版本的真实差异

| 版本 | 完整 commit | 主要代码变化 | 已保存索引/身份 |
|---|---|---|---|
| v1.0 | a35e1efc1e69c4abf62b79495e8df31753c915c4 | 17 个索引文件；ShippingService 只有 <code>ship(order_id)</code> 与 shipped_quantities | <code>abbcdfeba7af842f-commit-a35e1efc1e69c4ab</code>；71 个 dense 函数记录 |
| v1.1 | 1d34a3300b5087e86d4da0fb5a9973ae4cef6eab | 增加部分发货、<code>mark_delivered</code>、<code>outstanding_quantities</code>、<code>shipped_quantity</code> 和 <code>OrderService.dispatch</code>；部分发货取消 Bug 在此版本代码路径中形成 | 若构建，ID 会是 <code>abbcdfeba7af842f-commit-1d34a3300b5087e8</code>；当前只看到确定性 ID，没有找到该版本持久化 manifest，可标为“可计算身份” |
| v1.1.1 / HEAD | 33317b4846f1ac854bf8298dc7083311945a0b7d | 增加 API handlers 与取消/部分发货测试；ShippingService 的 6 个方法仍在 | <code>abbcdfeba7af842f-commit-33317b4846f1ac85</code>；21 个文件、约 89 条 dense 函数记录 |

这解释了为什么检索必须在目标 commit 上做：旧版本没有 <code>outstanding_quantities</code>，错误只能从 v1.1 开始存在；当前 HEAD 测试把它暴露出来。产品不会自动用 Git 历史二分判断 Bug 在哪个版本首次出现，用户需要在 UI/API 选择 HEAD、WORKTREE 或历史 commit。

## 9. 测试、失败归因与 D+ 决策

### 9.1 产品 pytest 与 SWE-bench 官方评测

[codeir/testing.py](../../codeir/testing.py:1) 运行用户配置的测试命令并解析 pytest 的 passed/failed/error/skipped、失败测试名、断言消息、异常类型与 traceback。它服务于本地修复工作台，不会凭空知道隐藏测试 patch。只有命令、目标测试和回归测试明确配置且实际运行覆盖满足条件时，才标记 <code>strict_subset_verified</code>；产品默认仍保持 <code>strict_swebench_success=false</code>。

SWE-bench 官方评测在历史实验中使用 base testbed、官方 test patch、固定镜像、F2P 与 P2P 集合，成功条件是全部 F2P 通过且没有 P2P 回归。OrderFlow 的 13 项是自建仓库的配置测试，<code>strict_subset_verified=false</code>，因此只能说“配置测试 13/13 通过”。Matplotlib 与 Django 历史记录有真正的官方 F2P/P2P 结果。

### 9.2 失败归因是规则，不是 LLM

[scripts/repair/profile.py](../../scripts/repair/profile.py:115) 先把可观察事实分为 substantive source 改动、测试改动、noise 改动、证据文件、证据重叠、unseen traceback、changed traceback、失败测试与 P2P 回归。Noise 包括 .tmp/.scratch 开头目录、build/dist、日志、jsonl、diff 等。随后 [scripts/repair/attribution.py](../../scripts/repair/attribution.py:56) 按固定优先级分类。没有分类模型或 LLM。

| 优先级 | 条件 | 类别 | 置信度 |
|---:|---|---|---:|
| 1 | 有 P2P 回归且有 substantive source patch | PATCH_ERROR | 0.93 |
| 2 | 日志匹配 Docker/OOM/依赖缺失等环境正则 | ENVIRONMENT_ERROR | 0.96 |
| 3 | 失败且无 substantive patch，empty patch | RETRIEVAL_GAP | 0.85 |
| 4 | 失败且无 substantive patch，scratch-only | RETRIEVAL_GAP | 0.78 |
| 5 | 失败且无 substantive patch，但改了测试 | PATCH_ERROR | 0.70 |
| 6 | 有 substantive patch 且 traceback 到达改动文件 | PATCH_ERROR | 0.90 |
| 7 | 失败、patch_bytes<=0，且无证据或有 unseen trace | RETRIEVAL_GAP | 无证据 0.82；有证据 0.76 |
| 8 | unseen trace | RETRIEVAL_GAP | 无 substantive 0.83；有 substantive 0.76 |
| 9 | 有 substantive patch、有证据、但改动与证据文件无重叠 | RETRIEVAL_GAP | 0.62 |
| 10 | 其余有 substantive patch | PATCH_ERROR | 有证据重叠 0.85；否则 0.70 |
| 11 | 以上都不成立 | UNKNOWN | 0.35 |

置信度是硬编码的规则置信度，不是统计校准概率。它表示当前可观察条件有多明确，不等于“补丁最终会失败的概率”。

### 9.3 D+ 的实际决策表

[codeir/repair.py](../../codeir/repair.py:260) 先处理成功和不可运行状态，再调用 <code>decide_d_plus()</code>。实际标签是 <code>COMPLETE</code>、<code>STOP</code>、<code>DIAGNOSE_ENVIRONMENT</code>、<code>REVISE_PATCH</code>、<code>RETRIEVE_SUPPLEMENTAL_EVIDENCE</code>；源码中没有名为 RETRY 的标签。

| 顺序 | 条件 | 动作 | should_retrieve |
|---:|---|---|---|
| 1 | 配置测试通过 | COMPLETE | false |
| 2 | 测试 not_executed、environment_error 或 timeout | STOP | false |
| 3 | 已达最大轮次 | STOP | false |
| 4 | 归因 ENVIRONMENT_ERROR | DIAGNOSE_ENVIRONMENT | false |
| 5 | 已用掉一次补充检索 | REVISE_PATCH | false |
| 6 | 只改了测试或纯测试补丁 | REVISE_PATCH | false |
| 7 | 没有 substantive source patch | REVISE_PATCH | false |
| 8 | RETRIEVAL_GAP 且 confidence >= 0.75 | RETRIEVE_SUPPLEMENTAL_EVIDENCE | true |
| 9 | RETRIEVAL_GAP 但 confidence < 0.75 | REVISE_PATCH | false |
| 10 | PATCH_ERROR | REVISE_PATCH | false |
| 11 | UNKNOWN 或其他 | REVISE_PATCH | false |

<code>0.75</code> 是源码常量。原 D 的 [scripts/repair/control.py](../../scripts/repair/control.py:59) 不同：没有 substantive patch 会直接要求检索；RETRIEVAL_GAP 阈值是 0.50。D+ 改为无源码补丁优先用精简反馈修订，并把补充检索收紧到 >= 0.75。Matplotlib 的归因 0.62 在 D 阈值下会检索，在 D+ 下不会；这正是历史 6 案例 D+ 中 <code>should_retrieve=false</code> 的原因。

### 9.4 补充 Query、合并与一次预算

当决策要求补充检索时，[codeir/repair.py](../../codeir/repair.py:317) 构造补充 Query，再用当前 revision 的同一索引搜索。构造器是 [scripts/feedback/feedback.py](../../scripts/feedback/feedback.py:145) 的 <code>build_query_b()</code>：

1. 原 issue 全文；
2. 异常类型与最多 4 个失败测试；
3. 最多 3 条失败消息；
4. traceback 文件路径；
5. 从 traceback 函数名、消息长标识符和 traceback 文件名提取的最多 24 个标识符；
6. 上一轮已修改文件列表。

产品 D+ 用 <code>merge_evidence_packs()</code> 把第二次 Evidence Pack 中尚未出现的 function_id 追加进原 Prompt，总字符上限仍为原 5000 Token 代理对应的 18000 字符；它不会替换已交付函数，也不会重新加入已覆盖文件正文。Stage 2.3 的离线 D 则在第二轮运行时沿用原 evidence，再按 prior/预算账本选择合并结果。补充检索次数硬限制为 1。

### 9.5 480 秒软限制、600 秒硬限制与 Usage

[codeir/config.py](../../codeir/config.py:63) 默认软 480 秒、硬 600 秒。Prompt 由 [codeir/codex.py](../../codeir/codex.py:66) 写入这两个时限，并给 D+ 计算一个更早的保存补丁目标 <code>max(30, min(480, 600-60)) = 480</code> 秒。运行器在 [codeir/codex.py](../../codeir/codex.py:170) 每 0.5 秒检查：

- 到 480 秒只发出 <code>repair.codex.soft_timeout</code> 事件，进程继续；
- 到 600 秒向进程组发 SIGTERM，等待 5 秒再 SIGKILL；
- 无论正常结束还是硬超时，退出后都会调用 <code>capture_patch(workspace)</code>，所以硬超时仍可能保存有效补丁，状态为 <code>timeout_with_patch</code>；无补丁而为 <code>timeout_without_patch</code>。

Usage 只从真实 <code>turn.completed</code> 事件读取，见 [codeir/codex.py](../../codeir/codex.py:268)。多个 completion 可能代表累积快照，系统不累加有歧义的重复记录；没有 completion 就记录 <code>missing</code>，不会补 0。价格公式在 [scripts/s23/token_usage.py](../../scripts/s23/token_usage.py:12)：

    cost = ((input - cached) * 2.5 + cached * 0.25 + output * 15) / 1_000_000

其中 cached 已包含在 input 中，不再作为额外输入累加。这是 API 等价费用，不是供应商账单。

### 9.6 案例 A：OrderFlow D+ 一轮成功

OrderFlow 任务 d76d061531bb402fbca2f16c574b849e 使用 commit 33317b4846f1ac854bf8298dc7083311945a0b7d 和 D+。Q4 将整单释放问题定位到 OrderService.cancel 与 InventoryService.release_reservation；实际补丁为 1697 B、37 行，修改 <code>order_service.py</code> 与 <code>inventory_service.py</code>。修改前取消路径总是循环订单原始行释放数量，修改后部分发货状态通过 ShippingService.outstanding_quantities 取得未发数量，再让 release_reservation 只释放这些数量。

测试通过，控制直接记录 <code>COMPLETE, should_retrieve=false, reason=configured tests passed</code>，没有归因、没有第二轮。13 项配置测试在 0.42 秒 pytest 日志内通过，任务外层测试耗时 1.51 秒；这不是严格 SWE-bench F2P/P2P。完整记录：检索 0.187 s，Codex 396.59 s，总 408.29 s；Usage exact：input 483121、cached 434735、output 15898、total 499019，USD 0.46811875。

### 9.7 案例 B：Matplotlib-25775 第一轮失败、第二轮成功

原始 Bug 保留英文标题及核心描述如下：

> [ENH]: Add get/set_antialiased to Text objects
>
> Currently, Text objects always retrieve their antialiasing state via the global rcParams["text.antialias"], unlike other artists for which this can be configured on a per-artist basis via set_antialiased (and read via set_antialiased). Add similar getters/setters on Text objects (also adjusting Annotations accordingly, if needed) and use that info in the drawing stage.

中文意思是：为 Text 对象增加 get/set_antialiased，不再让所有 Text 只读全局 rcParams；Annotation 也要同步，绘制阶段通过实例状态传给后端。Base 结果 9 failed、92 passed、8 skipped，官方 F2P 7 项，失败代表是 <code>AttributeError: 'Text' object has no attribute '_antialiased'</code> 与 <code>'Text' object has no property 'antialiased'</code>。

第一轮 601.42 秒，硬超时无源码 Patch，工作树只改了 8 个 SVG；官方结果为 <code>empty-patch</code>。归因为 RETRIEVAL_GAP、置信度 0.62；决策是 <code>REVISE_PATCH, should_retrieve=false, reason=patch-only retry; current evidence is retained</code>。第二轮复用同一 <code>initial/retrieval_d_plus.json</code>，Prompt 从 16840 增到 17395 字符，新增上一轮 8 个 SVG 文件与“只修订源码、保留现有证据”的反馈。第二轮 601.05 秒，在硬超时前保存了 <code>backend_agg.py</code>、<code>backend_cairo.py</code> 的 1759 B 持久化 Patch，实际三文件 workspace 还修改了 <code>text.py</code>。

官方结果为 F2P 7/7、P2P 运行 89 项且 0 回归、<code>resolved=true</code>，测试日志尾部为 99 passed、10 skipped。两轮都缺 <code>turn.completed</code>，Usage 与费用均为 missing。可确认的不是“补充检索导致成功”，而是“第一轮失败反馈改变第二轮为源码补丁修订，第二轮复用原证据并产生成功 workspace”。

### 9.8 案例 C：真实触发补充检索并成功的 Django-14053 / S23-D

这是历史 Stage 2.3 的 S23-D，不是 D+。原始英文标题是 <code>HashedFilesMixin's post_process() yields multiple times for the same file</code>；中文是“HashedFilesMixin.post_process() 对同一文件多次 yield”。原文关键描述为：

> As part of fixing #24452 ... post_process() returns (via yield) the same original filename multiple times back to collectstatic's collect() ... collectstatic's collect() assumes that the number of yields is the number of files that were post-processed ... anyone subclassing ManifestStaticFilesStorage who handles the yielded files as they come in does duplicate work.

中文意思是：多次后处理迭代把同一原始文件重复 yield 给 collectstatic，导致统计错误，并使子类重复压缩/上传等处理。历史记录位于 <code>results/stage2_3/experiments_main_frozen_v4/runs/django__django-14053/S23-D/</code>。

第一轮 614.9 秒，<code>timeout_without_patch</code>，patch_bytes=0；被记录的 changed files 是 4 个 docs PNG。Profile 将其视为 substantive，它们与初始证据文件无重叠，且没有 P2P 回归，因此规则命中 <code>RETRIEVAL_GAP, confidence=0.62</code>。S23-D 阈值是 0.50，所以真实决策为 <code>RETRIEVE_SUPPLEMENTAL_EVIDENCE, should_retrieve=true</code>；同一条件下 D+ 的 0.75 阈值不会检索。

补充 Query 由原 issue、失败反馈和上一轮 PNG 文件组成，反馈英文原句为 <code>Files your previous attempt changed: docs/_theme/djangodocs-epub/static/docicons-*.png</code>，中文是“你上一轮修改的文件是这 4 个 PNG”。补充检索耗时 17.32 s，生成 <code>supplemental/supplemental_query.md</code>、<code>supplemental/retrieval.json</code> 和 <code>retrieval_merged.json</code>。

| 候选 | 初始融合分/名次 | 补充检索融合分/名次 | 归并后是否交付 |
|---|---:|---:|---|
| HashedFilesMixin._post_process | 0.00958676 / 1 | 0.00975986 / 1 | 是 |
| HashedFilesMixin.post_process | 0.00861092 / 2 | 0.00860799 / 2 | 否，incremental 合并账本只保留 5 个新交付条目 |
| ManifestFilesMixin.post_process | 0.00848778 / 3 | 0.00838074 / 3 | 否 |
| FileField.generate_filename | 0.00730822 / 4 | 0.00679712 / 5 | 是 |
| ModelAdmin.changelist_view | 0.00719877 / 5 | 0.00660076 / 10 | 是 |
| Command.collect | 0.00719737 / 6 | 0.00729364 / 4 | 是 |

归并记录 <code>delivered=5, estimated_tokens=4993</code>。第二轮 620.94 秒，<code>timeout_with_patch</code>，保存 1969 B 补丁，修改 <code>django/contrib/staticfiles/storage.py</code>：先缓存每个文件的最新处理结果，完成后只 yield 一次，异常仍立即 yield。官方结果 F2P 1/1、P2P 运行 31 项、0 回归、<code>resolved=true</code>。

关键因果边界：目标函数 <code>HashedFilesMixin._post_process</code> 在补充检索前已是初始 Top-1，补充 Query 没有首次发现它。该案例真实证明了 0.62 在 D 阈值下会触发一次补充检索且后续成功，但不能证明“新增候选导致成功”；两轮 Usage 同样缺失。

## 10. 历史实验与可外推边界

### 10.1 第一阶段 45 条独立测试 Query

来源 [stage1_final.md](../../reports/stage1_final.md:24) 与 [stage1_independent_eval.md](../../reports/stage1_independent_eval.md:35)。45 条 Query 与 53 条开发集、22/83 条探索集均无重叠；72 个 Gold 文件路径全部被版本视图覆盖，36,289 个文件经 Git blob 哈希核对一致。以下为路径级检索，不是修复成功率：

| 方法 | R@1 | R@5 | R@10 | MRR@10 | nDCG@10 | All-gold Acc@10 |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | 0.178 | 0.357 | 0.523 | 0.302 | 0.341 | 0.489 |
| SWERank Dense | 0.067 | 0.456 | 0.611 | 0.247 | 0.336 | 0.600 |
| Fixed RRF | 0.278 | 0.701 | 0.842 | 0.468 | 0.554 | 0.822 |
| route-v2 | 0.267 | 0.623 | 0.842 | 0.462 | 0.542 | 0.822 |
| Protected | 0.278 | 0.701 | 0.820 | 0.466 | 0.548 | 0.800 |
| Confidence | 0.278 | 0.701 | 0.842 | 0.474 | 0.559 | 0.822 |
| Selective | 0.256 | 0.701 | 0.842 | 0.449 | 0.541 | 0.822 |

Protected 相对 Fixed RRF 的 R@10 差为 -0.0222，95% paired bootstrap CI [-0.0667, 0]，0 条提升、1 条下降、44 条同分。因此第一阶段默认保持 Fixed RRF；Confidence 的 MRR 小幅增加不能当作稳定优势。

### 10.2 79 个已索引快照

来源 [stage1_evaluation.md](../../reports/stage1_evaluation.md:55)。这是同仓库版本视图上的 79 条 Query，和 45 条独立测试不是同一集合：

| 方法 | R@1 | R@5 | R@10 | MRR@10 | nDCG@10 | Gold 路径覆盖 |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | 0.279 | 0.517 | 0.606 | 0.384 | 0.436 | 1.000 |
| Dense | 0.237 | 0.526 | 0.587 | 0.387 | 0.425 | 1.000 |
| Fixed RRF | 0.333 | 0.694 | 0.754 | 0.487 | 0.542 | 1.000 |
| route-v2 | 0.317 | 0.669 | 0.748 | 0.476 | 0.533 | 1.000 |
| Protected | 0.333 | 0.694 | 0.814 | 0.493 | 0.558 | 1.000 |
| Confidence | 0.321 | 0.707 | 0.754 | 0.482 | 0.538 | 1.000 |
| Selective | 0.346 | 0.669 | 0.729 | 0.483 | 0.533 | 1.000 |

Protected 在包含开发/探索来源的 79 快照上较高，但独立 45 条上下降；因此 79 快照的 0.814 不能当成独立泛化证据。两表差距也说明不能把不同候选池、不同 Query 集合的指标直接换算为算法增益。

### 10.3 原 110 Arm（22 案例 × A/B/C/D/E）

来源 [04_experiment_comparisons.md](04_experiment_comparisons.md:21) 与 <code>results/stage2_final/</code>。最终有效案例 22，全部 VALID：

| 方法 | 原始严格成功 | 评分修正后 | 最终成功 | 首轮成功 | File R@1/R@5/R@10/MRR | Function R@1/R@5/R@10/MRR | File/Function 注入率 |
|---|---:|---:|---:|---:|---|---|---|
| A | 13/22 | 14/22 | 15/22 | 14/22 | 无检索 | 无检索 | 0 / 0 |
| B | 12/22 | 13/22 | 14/22 | 14/22 | .220/.458/.640/.395 | 0/0/0/0 | .640 / 0 |
| C | 15/22 | 16/22 | **17/22** | 12/22 | .197/.644/.659/.439 | .156/.395/.476/.372 | .659/.394 |
| D | 15/22 | 16/22 | 16/22 | **14/22** | .197/.644/.659/.439 | .156/.395/.476/.372 | .659/.394 |
| E | 15/22 | 16/22 | 16/22 | 13/22 | .197/.644/.659/.439 | .156/.395/.476/.372 | .659/.394 |

原始 110 成功 70，评分修正增加到 75，定向复跑 4 个基础设施 Arm 后最终 78/110；C 最终 17/22 最高，D 首轮 14/22 最高且总耗时 15990.48 s 最低。Token 完整性是 89 exact、71 missing / 160 调用，不能报精确总 Token 或费用。这里的 file/function injection rate 是精确 Gold 实体交付覆盖，不等于修复成功；Stage 2.3 三层指标 CSV 没有 nDCG，不补造。

### 10.4 D+ 六案例定向复测

来源 [d_plus_report.md](../../reports/d_plus_report.md:1) 与 <code>results/repair/d_plus/dplus-20261217/</code>。6 个案例是原 D 最终失败的 6 个，不是随机 6 个：

| 案例 | D 最终 | D+ 首轮 | D+ 最终 | 说明 |
|---|---|---|---|---|
| matplotlib-25775 | F | F | S | 第二轮成功 |
| xarray-6992 | F | F | F | 首轮容器名 + 恢复日志含 SyntaxError |
| django-16408 | F | F | F | 未修复 |
| django-12851 | F | F | F | 官方 P2P 43、42 回归 |
| sphinx-9128 | F | F | F | 官方 F2P 0/2、1 回归 |
| sphinx-7501 | F | F | F | 未修复 |

D+ 独立结果是最终 1/6、首轮 0/6。D 原 16 个成功若全部保留并加 1 个新增，情景值是 17/22，但这不是 D+ 完整 22 案例的独立实验。时间上 D 6718.20 s、D+ 7218.83 s，增加 500.63 s（+7.45%）；Usage 为 D 6 exact/6 missing、D+ 4 exact/8 missing，不能报完整 6 案例 Token、费用总额或成本收益。两边都完整的唯一配对案例 django-12851，D+ 比 D 少 1019913 Token（-54.93%）和约 53.84% 费用，只说明该案例。

### 10.5 OrderFlow A/B/C/D/E/D+ 六方案

同一个自建案例、同一 commit、同一 Q4、同配置 13 项测试；六个方案全部一轮通过，所以它只比较机制与运行观测，不比较总体成功率：

| 方案 | 检索 s | Codex s | 测试 s | 总 s | Patch B | Evidence 估算 Token | Prompt chars | Input | Cached | Output | Total | USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 0.000 | 557.26 | 2.01 | 569.71 | 1936 | 0 | 944 | 549550 | 513525 | 19011 | 568561 | 0.50360875 |
| B | 0.316 | 534.49 | 5.78 | 638.34 | 1857 | 2372 | 9511 | 356201 | 324208 | 17102 | 373303 | 0.41756450 |
| C | 0.293 | 450.12 | 1.76 | 460.32 | 1823 | 2206 | 8911 | 669829 | 586867 | 17051 | 686880 | 0.60988675 |
| D | 0.249 | 470.15 | 1.51 | 481.05 | 1843 | 2204 | 8904 | 518918 | 475407 | 11673 | 530591 | **0.40272425** |
| E | 0.555 | 418.58 | 1.76 | 429.80 | 2039 | 2203 | 8900 | 451245 | 414092 | 16997 | 468242 | 0.45136050 |
| D+ | **0.187** | **396.59** | **1.51** | **408.29** | **1697** | 2204 | 9170 | 483121 | 434735 | 15898 | 499019 | 0.46811875 |

在这个案例上 D+ 总耗时最低、Patch 最小，D 的费用最低；D+ 不是成本最低。六次 Usage 都是 exact，不存在缺失，但单案例结果不能外推总体。

### 10.6 证据强弱总结

- **强证据**：产品源码公式、冻结索引与实际检索复算；OrderFlow 一轮 13/13 与 exact Usage；Matplotlib 两轮原始日志及官方 7/7；Django-14053 S23-D 的补充检索日志与官方 1/1；G1 110 Arm 和 G2 六案例的成功/失败计数。
- **只代表特定集合**：45 条独立测试上的第一阶段方法比较；79 快照探索结果的 Protected 0.814；D+ 六案例 1/6；OrderFlow 的六方案时间/费用。
- **只能作案例观察**：OrderFlow 为什么 D+ 最快、哪个候选对最终补丁贡献最大；Matplotlib 第二轮具体哪条证据触发了作者式修改；Django 补充检索是否因果改善补丁。
- **不可给出**：Matplotlib 两轮 API Token/费用；G1 与 G2 的完整总 Token/费用；D+ 在完整 22 案例上的独立成功率；任何未持久化候选的精确历史融合分。

## 11. 来源与复现入口

本手册与现有材料的分工：

- 方法与参数：[01_method_and_parameters.md](01_method_and_parameters.md)
- OrderFlow 完整案例：[02_orderflow_case.md](02_orderflow_case.md)
- Matplotlib 完整案例：[03_matplotlib_25775_case.md](03_matplotlib_25775_case.md)
- 实验对比：[04_experiment_comparisons.md](04_experiment_comparisons.md)
- PPT 数据：[05_ppt_data.md](05_ppt_data.md)
- 证据来源与禁用命令：[06_sources_and_reproduction.md](06_sources_and_reproduction.md)

本次新增的机器可读计算附件是 [orderflow_four_queries.json](artifacts/orderflow_four_queries.json)，它包含四类 Query 的 features、routing、weights、六路 Top-10、文件 Top-10、最终 Top-10、每个 RRF 加项、coarse 因子、手工误差、Q4 Graph 边、Encoder 输入/Token/向量与 BM25 手算。该附件是由冻结源码和既有索引执行的纯检索复算，只有检索，没有 Codex。

在 WSL 中只读复算该附件可运行：

    /home/three/ir-work/venvs/swerank/bin/python \
      /mnt/f/IR/IR/reports/final_presentation/artifacts/reproduce_four_queries.py

该脚本不调用 Codex、不运行测试、不修改检索源码；它读取 <code>/home/three/.codeir/indexes/abbcdfeba7af842f/abbcdfeba7af842f-commit-33317b4846f1ac85</code> 并重写同名附件。只查看历史 JSON 可用 PowerShell：

    $j = Get-Content reports/final_presentation/artifacts/orderflow_four_queries.json -Raw | ConvertFrom-Json
    $j.queries.Q4.final_top10 | Select-Object rank, function, computed_final, reported_final
    $j.encoder_example | Select-Object raw_token_count_with_special_tokens, vector_dimension, vector_l2_norm
    $j.bm25_example | Select-Object n_documents, sum_contributions, program_bm25_raw

历史 Matplotlib、Django-14053、G1/G2/G3 的原始目录与哈希在 [06_sources_and_reproduction.md](06_sources_and_reproduction.md) 和 [evidence_manifest.csv](artifacts/evidence_manifest.csv) 中。冻结期间禁止执行 <code>scripts.feedback.repair</code>、<code>scripts.s23.evaluate_patch_official</code>、任何新 Codex 任务或重跑 110 组实验；这些动作会产生新的 Patch、测试或 Usage，破坏历史与当前复现的边界。
