# 证据感知自适应代码检索原型

本阶段交付一个可以直接运行的本地检索系统：输入某个已索引仓库快照上的自然语言 Bug 描述，返回严格的文件排序、独立的代码结构邻居、索引覆盖情况和可解释的策略与耗时。系统复用上一阶段的 BM25、SweRankEmbed-Small 嵌入和 LocAgent 代码图，不训练新模型、不调用付费 API。

## 1. 系统组成

| 组件 | 实现 | 作用 |
|---|---|---|
| 快照索引 | `app/index.py` | 读取 manifest、文件、BM25 与 dense 行、代码图，计算真实覆盖率 |
| 证据分析 | `app/evidence.py` | 从 issue 文本抽取代码锚点、路径、异常、traceback、长度等信号 |
| 路由与融合 | `app/search.py` | A/B/C/D 四种策略、加权 RRF 融合、两阶段计时 |
| 结构扩展 | `app/graph.py` | 从 ranked 种子沿 imports/invokes 扩展相邻文件，过滤测试路径 |
| HTTP 服务 | `app/server.py` | 搜索、四方法比较、示例 issue、策略参数与覆盖查询 |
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

## 3. 四种对照

- **A. fixed BM25**：文件内容 + 路径的 Okapi BM25。
- **B. fixed SWERank dense**：官方 SweRankEmbed-Small，seq_len=256，余弦相似度。
- **C. fixed fusion**：BM25 与 dense 的加权 RRF，固定 0.5/0.5，k=60。
- **D. adaptive**：按 R1/R2/R3 规则选择权重，再执行同一套 RRF。

所有方法共享同一快照、同一候选池、同一 Top-K 和同一指标代码。全局池实验使用 58,058 个语料文档与同一 FTS5 索引；版本池使用 issue 的 base-commit 快照。两组数字不混算。

## 4. 双层输出

搜索响应包含：

- `ranked`：严格 Top-K 文件；每项含路径、分数、BM25/dense 名次、匹配来源、命中窗口代码片段与行号。
- `expanded`：从 ranked 种子沿代码图找到的相邻文件；单独列出，含关系字符串、方向、hop、种子与支持数，不挤占 ranked 名额。
- `coverage`：快照文件数、该 commit 的语料文档数、快照/语料对齐率、仓库路径覆盖、dense 覆盖、图节点/边与图覆盖率、实际告警。
- `strategy`：请求的方法、实际权重、规则 id、选择理由、证据信号。
- `timing`：证据分析、BM25 建索引/查询、编码器加载、dense 编码/打分、融合、图加载、扩展、渲染、覆盖计算的耗时。
- `cost`：本次涉及文档数、候选数与图节点数。

coverage 只根据索引、manifest、文件系统与图计算，不读取 Gold。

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
```

每条 Query 的 JSON 记录保留排名、路由证据、耗时和覆盖；汇总写入同名 `.summary.json`。

## 7. 当前边界

- 语料本身是筛选后的 Python 文件视图，快照文件数少于 GitHub 仓库全量文件；`coverage` 会显示快照/语料对齐率与仓库路径覆盖，不会声称拥有完整仓库。
- 结构扩展只使用 imports/invokes 单跳边，测试路径被过滤；它更适合作为候选补充，不适合单独充当精排。
- 本地网页每次查询按需构建快照 BM25，首次请求还包含模型加载时间；后续请求会复用缓存。
- 自动修复不在本阶段范围内。

