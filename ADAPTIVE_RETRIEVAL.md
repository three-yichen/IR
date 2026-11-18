# 证据感知自适应代码检索原型

本阶段交付一个可以直接运行的本地检索系统：输入某个已索引仓库快照上的自然语言 Bug 描述，返回严格的文件排序、独立的代码结构邻居、索引覆盖情况和可解释的策略与耗时。系统复用上一阶段的 BM25、SweRankEmbed-Small 嵌入和 LocAgent 代码图，不训练新模型、不调用付费 API。

> 2026-11-05 更新：应用现支持七种策略，新增 `protected`、`confidence` 和 `selective` 三种 training-free 融合。算法定义、冻结参数和边界见 `FUSION_DESIGN.md`，真实对照见 `FUSION_EXPERIMENTS.md`，失败案例见 `FUSION_FAILURE_ANALYSIS.md`。

## 1. 系统组成

| 组件 | 实现 | 作用 |
|---|---|---|
| 快照索引 | `app/index.py` | 读取 manifest、文件、BM25 与 dense 行、代码图，计算真实覆盖率 |
| 证据分析 | `app/evidence.py` | 从 issue 文本抽取代码锚点、路径、异常、traceback、长度等信号 |
| 路由与融合 | `app/search.py`、`app/fusion.py` | 七种策略、保护式/置信度/选择性融合、实际执行路径计时 |
| 结构扩展 | `app/graph.py`、`app/search.py` | 从 ranked 种子沿 imports/invokes 扩展，支持全量、支持度、相关性和 ranked 条件门控 |
| HTTP 服务 | `app/server.py` | 搜索、七方法比较、示例 issue、策略参数与覆盖查询 |
| 网页 | `app/static/index.html` | 选择快照、输入 issue、查看 ranked/expanded/策略/覆盖/耗时 |
| 评测 | `scripts/eval/run_adaptive_eval.py` | 真实 Query 上的 Recall/MRR/nDCG、消融、配对 bootstrap |

## 2. 可观测证据与冻结规则

证据只来自 issue 文本，不读取 Gold 文件、patch 或测试结果。这里的 backtick 只有在带符号语法时才计为代码锚点：下划线、点号、调用括号、camelCase 或全大写常量；普通被反引号包住的英文名词不计入。

| 规则 | 触发条件 | 权重 BM25 / dense | 解释 |
|---|---|---:|---|
| R1 lexical-first | 至少 3 个代码符号；或 traceback 加至少 1 个符号；或路径加至少 2 个符号 | 0.70 / 0.30 | 强精确锚点存在，但仍保留语义信号 |
| R2 semantic-first | 至少 300 词，且没有路径、异常、traceback、代码符号 | 0.30 / 0.70 | 长行为描述，字面词对应弱 |
| R3 hedged-fusion | 其他情况 | 0.50 / 0.50 | 证据混合或不足时使用稳健的默认融合 |
| fallback | dense 索引不可用 | 1.00 / 0.00 | 自动退回 BM25，并在 strategy 中声明 |

规则版本为 `route-v2`，写死在 `app/evidence.py` 中。探索阶段使用的 22 条版本池与 83 条全局池 Query 不参与最终独立测试；独立测试集在参数冻结后执行。

## 3. 七种对照

- **A. fixed BM25**：文件内容 + 路径的 Okapi BM25。
- **B. fixed SWERank dense**：官方 SweRankEmbed-Small，seq_len=256，余弦相似度。
- **C. fixed fusion**：BM25 与 dense 的加权 RRF，固定 0.5/0.5，k=60。
- **D. adaptive**：按 R1/R2/R3 规则选择权重，再执行同一套 RRF。
- **E. protected**：保留固定 RRF 头部，同时把被挤出 Top-K 的单路 Top-1 放回尾部保留槽。
- **F. confidence**：把两路分数的头部 gap 与 mass 转成无尺度的检索器置信度，再在 0.2 到 0.8 范围内动态调整加权 RRF。
- **G. selective**：强代码锚点与 BM25 头部置信度同时成立时在 dense 之前早停；dense 明显占优时可走单路；否则退回固定 RRF。

所有方法共享同一快照、同一候选池、同一 Top-K 和同一指标代码。全局池实验使用 58,058 个语料文档与同一 FTS5 索引；版本池使用 issue 的 base-commit 快照。两组数字不混算。

## 4. 双层输出

搜索响应包含：

- `ranked`：严格 Top-K 文件；每项含路径、分数、BM25/dense 名次、匹配来源、命中窗口代码片段与行号。
- `expanded`：从 ranked 种子沿代码图找到的相邻文件；单独列出，含关系字符串、方向、hop、种子与支持数，不挤占 ranked 名额。
- `coverage`：快照文件数、该 commit 的语料文档数、快照/语料对齐率、仓库路径覆盖、dense 覆盖、图节点/边与图覆盖率、实际告警。
- `strategy`：请求的方法、实际权重、规则 id、选择理由、证据信号。
- `strategy.expansion`：本次扩展策略、预算、hop 数以及扩展/跳过原因。
- `timing`：证据分析、BM25 建索引/查询、编码器加载、dense 编码/打分、融合、图加载、扩展、渲染、覆盖计算的耗时。
- `cost`：本次涉及文档数、候选数与图节点数。

coverage 只根据索引、manifest、文件系统与图计算，不读取 Gold。

冻结的默认扩展策略是 `ranked_conditioned`：ranked 头部有精确锚点且两路 Top-1 一致时可跳过扩展；否则只保留至少两个图关系支持、且与查询有一个非停用词重叠的相邻文件，最多 5 个。扩展永远不占用 ranked Top-K。网页仍可切换 `all`、`supported`、`relevant` 进行观察。

## 5. 启动

本项目使用 WSL 中已有的 CPU 环境、模型和索引。从 PowerShell 启动：

```powershell
wsl.exe -- bash -lc 'cd /mnt/f/IR/IR && /home/three/ir-work/venvs/swerank/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port 8010'
```

浏览器打开 `http://127.0.0.1:8010`。如果 Windows 的 localhost 转发不可用，可以在 WSL 内用 `curl` 检查，或把地址改为 `0.0.0.0` 后使用 WSL 的 IP。

数据目录默认是 `/home/three/ir-work`，可以用 `IR_WORK` 覆盖：

```bash
IR_WORK=/path/to/ir-work python -m uvicorn app.server:app --port 8010
```

命令行检索：

```bash
python -m app.cli --repo astropy/astropy --commit 6ed769d5 \
  --query "The table column transform fails" --method adaptive --top-k 10
```

HTTP 请求保持向后兼容，新增可选字段：

```json
{
  "repo": "astropy/astropy",
  "commit": "a3f4ae6c",
  "query": "Paste a bug description",
  "method": "confidence",
  "top_k": 10,
  "expand": true,
  "expand_budget": 5,
  "hops": 1,
  "layout": "two_tier",
  "expansion_policy": "ranked_conditioned"
}
```

`/api/search` 返回旧的 `ranked`、`expanded`、`coverage`、`strategy`、`timing` 字段；`/api/compare` 一次比较全部七种策略。

不启动网页时，可对一个真实快照运行七方法冒烟测试：

```bash
python scripts/smoke_app.py astropy__astropy-14508
```

## 6. 评测命令

```bash
# 版本池，22 条探索 Query
python -u scripts/eval/run_adaptive_eval.py --scope version \
  --qids-file results/adaptive/qids_version_22.json \
  --output results/adaptive/version_explore_22.jsonl

# 全局池，83 条探索 Query
python -u scripts/eval/run_adaptive_eval.py --scope global \
  --qids-file results/adaptive/qids_global_83.json \
  --output results/adaptive/global_explore_83.jsonl

# 冻结参数后的独立版本池测试
python -u scripts/eval/run_adaptive_eval.py --scope version \
  --qids-file results/adaptive/heldout_queries.json \
  --output results/adaptive/version_heldout_41.jsonl

# 新融合的开发集调参、冻结评估与逐 Query 失败回溯
python scripts/eval/tune_fusion_dev.py \
  --cache results/fusion/base_dev.jsonl \
  --qrels-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --output results/fusion/dev_tuning.json

python scripts/eval/run_fusion_eval.py \
  --cache results/fusion/base_test.jsonl \
  --qrels-dir /home/three/ir-work/datasets/SWEbenchCodeRetrieval \
  --config results/fusion/frozen_config.json \
  --output results/fusion/test_eval.jsonl
```

每条 Query 的 JSON 记录保留排名、路由证据、耗时和覆盖；汇总写入同名 `.summary.json`。

## 7. 当前边界

- 语料本身是筛选后的 Python 文件视图，快照文件数少于 GitHub 仓库全量文件；`coverage` 会显示快照/语料对齐率与仓库路径覆盖，不会声称拥有完整仓库。
- 结构扩展只使用 imports/invokes 单跳边，测试路径被过滤；它更适合作为候选补充，不适合单独充当精排。
- 本地网页每次查询按需构建快照 BM25，首次请求还包含模型加载时间；后续请求会复用缓存。
- 新融合方法没有在独立测试集上超过固定 RRF；当前最稳的默认性能基线仍是 RRF。
- 自动修复不在本阶段范围内。

## 8. 版本作用域（2026-11-17 新增）

语料按内容哈希去重，导出的 base-commit 快照只含有该 commit 下存储的文件（均值 203 个），继承文件全部缺席，dense 也因查不到对应行而垫底。现在检索默认在 **version 作用域**运行：

- `app/versions.py` 对每个路径取“不晚于 base commit 的最新归档版本”，用公开 SWE-bench 元数据的 instance 创建时间作提交序代理；
- 解析结果物化到 `views/<repo>/<commit>/`，并写入 `view.json`（解析路径数、继承数、只在 base 之后归档的路径数、构建耗时）；
- `SnapshotIndex` 用视图里的路径与 doc_id 建表，BM25、dense、图扩展都在同一份视图上运行；
- 79 个已索引快照的路径级 Gold 覆盖率从 77.3% 提升到 100%，平均可见文件从 203 增至 918。

作用域通过三处开关切换：前端 “Version scope”、CLI `--scope version|commit`、API 请求体 `scope`。`commit` 保留原始快照语义，用于复现历史实验；`SnapshotIndex.get` 的默认值仍是 `commit`，HTTP 与 CLI 默认 `version`。

审计与评测结果见 `reports/stage1_audit.md`、`reports/stage1_evaluation.md`，进度见 `reports/stage1_progress.md`。

2026-11-18 更新：视图现在以真实 Git tree 为准。base commit 若在本地部分镜像中，路径取自 `git ls-tree`，文件内容按 Git blob 哈希与归档匹配，直接来自 Git 的补齐文件会标为无向量。79 个快照、67,385 个文件逐一核对全部一致；旧的提交序推断视图有 9.48% 的路径不在目标 commit、8.07% 的文件内容错误。核对细节与检索影响见 `reports/stage1_version_integrity.md`，逐快照结果见 `results/eval/version_integrity.csv`。

