# 第一阶段审计：多策略代码检索系统

审计日期：2026-11-17。范围：BM25、SWERank dense、LocAgent 结构检索、自适应与三种 training-free 融合，以及 FastAPI 接口和 Web 前端。只读代码与既有实验结果，未重新训练模型、未重新编码向量。

## 1. 组件现状

| 组件 | 实现位置 | 接口 | 现状 |
|---|---|---|---|
| BM25 | app/text.py（Okapi，k1=1.2，b=0.75） | BM25.rank(tokens, files, depth) | 每个快照建一次内存索引，耗时 0.1–0.6 s，不落盘 |
| 分词 | app/text.py:tokenize | tokenize(text) -> list[str] | 按下划线、camelCase 拆分，去停用词，不做词干化 |
| SWERank dense | app/index.py:DenseStore + app/search.py:Encoder | _cosine_rows(index, qvec) | SweRankEmbed-Small，256 token，float16 文档矩阵 mmap；查询加固定前缀 |
| 结构检索 | app/graph.py:expand_files | expand_files(graph, seeds, hops, max_results) | 在 LocAgent 代码图上做 1–2 跳 BFS，返回邻居路径、关系、跳数和 support |
| 融合 | app/fusion.py + app/search.py:_rrf | protected_fusion / confidence_fusion / selective_* | RRF k=60；protected 保护各检索器头名；confidence 用分数间隙；selective 在强锚点+B M25 自信时提前退出 |
| 路由 | app/evidence.py | extract(text) / route(ev) | route-v2 冻结规则 R1/R2/R3，只读 issue 文本 |
| 服务 | app/server.py | GET /api/repos /api/params /api/health /api/sample，POST /api/search /api/compare | 7 种策略，两段式输出（严格排序 + 独立结构扩展） |
| 前端 | app/static/index.html | 单页，无构建步骤 | 快照选择、样例 issue、策略选择、Top-K、扩展预算、跳数、扩展门控、七策略对比 |

## 2. 发现的问题

### 2.1 快照只包含 base commit 存储的文档（已修复）

语料按内容哈希去重：文件内容不变时只在某个 commit 下存一份。导出脚本按 commit 前缀过滤，因此一个 base commit 的快照只含该 commit 下存储的文件。实测：astropy d16bfe05 有 873 个文件，而该仓库共有 1,038 个路径；astropy 19cc8047 只有 7 个文件，django 14d026cc 984 个而仓库有 2,134 个路径。

后果有两层：

1. 检索范围缺文件，Gold 经常根本不在池内（22 条探索集里 Gold 路径覆盖率只有 77.3%，5 条为 0）。
2. dense 行按 doc_id 精确匹配，继承文件没有对应行，被赋 -1e9 排到最后，等于语义检索在这部分文件上失效。

### 2.2 coverage 指标在两种语义下混用（已修复）

snapshot/corpus alignment、snapshot 文件数告警都是按“该 commit 存储的文档数”定义的，在版本视图下会误报“文件缺失”。现在版本作用域改为报告视图统计（解析路径数、继承数、只在 base 之后归档的路径数），相关告警只在 commit 作用域触发。

### 2.3 快照解析在两个入口各写一份（已修复）

server._key 和 cli.resolve 各自用 repo + 前缀匹配 manifest，前缀多义时静默返回第一条。现在统一为 app.index.resolve_snapshot：先精确匹配短 commit，再前缀匹配，多义时报错（HTTP 400 / 非零退出）。

### 2.4 缺少跨策略接口契约测试（已补）

原测试只覆盖 BM25 的返回结构。现在 tests/test_adaptive_search.py 用假编码器与假向量库跑完 7 种策略，断言同一套返回字段、Top-1 路径、每条结果的 snippet 与 evidence 字段。

### 2.5 复现脚本的默认作用域（兼容处理）

SnapshotIndex.get 的默认值保持 commit（历史脚本行为不变），HTTP 接口与 CLI 默认 version。新旧结果因此可并列复现，不会静默改写既有实验。

## 3. 本轮新增的版本视图

- 文档归档：scripts/build_doc_archive.py 把 Parquet 语料（58,058 篇）展开成 SQLite 归档（3.2 s 建完，可复用）。
- 提交序：用公开 SWE-bench 元数据中“最早引用该 commit 的 instance 创建时间”作代理，与 PROTOCOL_CONTROLS.md 的 version 池一致；不读 issue 文本、Gold 或 patch。
- 解析规则：对 base commit B 和路径 P，在 B 及更早的归档版本里取序号最大的一份。解析结果带上路径 → doc_id 映射，dense 行与文件内容都按该映射取。
- 物化：解析结果写入 views/<repo>/<commit>/（附 view.json），后续请求直接复用；79 个快照全量物化耗时 12.8 s。

效果：22 条探索集上 Gold 路径覆盖率从 77.3% 提升到 100%；79 个已索引快照全部达到路径级 100% 覆盖（个别文件的 doc_id 仍是更早版本，这是内容哈希去重的正常结果，路径级评价不受影响）。

## 4. 仍未处理

- 函数级视图缺失：结构检索仍以文件为节点，跨文件假设没有升级到符号级。
- 提交序是时间代理，不是真实拓扑序；13453 这类跨分支案例只能部分恢复。
- 视图把“base 之后才归档的路径”排除在外（93 条 astropy 路径），实测这些路径与 base 时刻无关，但仍是近似。
- /api/compare 串行跑 7 种策略，单次约 1 s；未做并发或缓存。
- 图覆盖：版本视图扩大了文件集合，graph_path_coverage 会下降（astropy d16bfe05 为 92.4%），结构扩展在缺失部分不触发，属既有图构建范围所致。
