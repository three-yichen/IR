<div align="center">

# CodeIR

### Adaptive Hybrid Code Retrieval and Automated Bug Repair

Revision-aware evidence retrieval, isolated Codex repair, executable test feedback,
rule-based failure attribution and safe patch review for Python Git projects.

[![Release](https://img.shields.io/github/v/release/three-yichen/IR?display_name=tag)](https://github.com/three-yichen/IR/releases/tag/v0.2.0)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![VS Code](https://img.shields.io/badge/VS%20Code-%3E%3D1.95-0078D4.svg)](https://code.visualstudio.com/)

[**Download VSIX**](https://github.com/three-yichen/IR/releases/download/v0.2.0/CodeIR-v0.2.0.vsix) ·
[**Download Quick Start**](https://github.com/three-yichen/IR/releases/download/v0.2.0/CodeIR-QuickStart.zip) ·
[**Installation Guide**](docs/INSTALL.md) ·
[**OrderFlow Demo**](docs/DEMO_ORDERFLOW.md) ·
[**Experimental Results**](docs/EXPERIMENTS.md) ·
[**中文说明**](#中文说明)

Downloads are also available on the [GitHub Release](https://github.com/three-yichen/IR/releases/tag/v0.2.0).

</div>

## Why CodeIR

Large language models can repair code when given the right context, but locating
that context in a changing repository is difficult. A search result can be stale,
come from another revision, exceed the prompt budget, or contain a file body that
duplicates a retrieved function. CodeIR treats retrieval, evidence assembly and
repair as one observable workflow:

1. bind the query, index and evidence to one Git revision;
2. combine lexical, neural, symbol, path, graph and test-aware signals;
3. keep file and function rankings explicit and auditable;
4. deduplicate evidence under a context budget before invoking Codex;
5. execute repair and tests in an isolated clone;
6. attribute failures with rules, retry with real feedback, and allow at most one
   targeted supplemental retrieval;
7. show a native VS Code diff for explicit approval before touching user files.

The formal extension presents one production workflow (the D+ policy). The A–E
research arms remain available through backend APIs and experiment scripts for
reproducibility.

## Core capabilities

- **Revision-aware indexing**: committed HEAD, explicit historical commits and the
  uncommitted working tree use separate index IDs and caches.
- **Six retrieval signals**: BM25, Dense, Symbol, Path, Graph and Test.
- **Adaptive fusion**: query features select a fusion route; weighted RRF combines
  all available rankings.
- **File and function retrieval**: coarse file candidates and independently ranked
  functions are both retained.
- **Budgeted evidence**: D+ delivers function evidence, skips duplicate file
  bodies when functions exist, and estimates context size against a Token budget.
- **Feedback loop**: real pytest failures become concise feedback; attribution
  distinguishes retrieval gaps, patch errors, environment failures and unknowns.
- **Safe application**: expected commit, worktree fingerprint and dirty-file
  checks precede `git apply`; undo restores exact pre-application bytes.
- **Portable setup**: one VSIX contains the product backend; an isolated runtime
  is created on the user's machine. No developer path, saved API key or bundled
  model weight is required.

## System architecture

```mermaid
flowchart LR
    U[Issue / Bug report] --> E[Query feature extractor]
    R[Selected Git revision] --> I[Revision-keyed index]

    subgraph IR[Hybrid retrieval]
        B[BM25]
        D[Dense encoder]
        S[Symbol / Path]
        G[AST call graph]
        T[Test signal]
        F[Adaptive route + weighted RRF]
        B --> F
        D --> F
        S --> F
        G --> F
        T --> F
    end

    E --> F
    I --> B
    I --> D
    I --> S
    I --> G
    I --> T
    F --> P[Evidence Pack + deduplication]
    P --> W[Isolated Git workspace]
    W --> C[Codex CLI]
    C --> X[Patch capture]
    X --> Y[Real test run]
    Y --> A[Rule-based failure attribution]
    A --> Q{Passed?}
    Q -->|Yes| V[Native diff review]
    Q -->|Patch / retrieval gap| R2[Bounded feedback retry]
    R2 --> W
    V --> H{User approves?}
    H -->|Yes| AP[Apply with backup]
    H -->|No| RJ[Reject or keep in history]
```

## Retrieval and fusion

### Six signals

| Signal | Input | Main role |
|---|---|---|
| **BM25** | tokenized issue and code | Exact identifiers, error names and rare terms |
| **Dense** | issue vector and file/function vectors | Semantic similarity across vocabulary gaps |
| **Symbol** | qualified symbol, class and function names | Direct identifier matching |
| **Path** | directory and file names | Module and package locality |
| **Graph** | AST-derived caller/callee and contains edges | One-hop structural expansion from retrieval seeds |
| **Test** | test-file/test-symbol indicators | Down-weight test evidence when production code is requested |

CodeIR does not train the Dense encoder. It uses the external pretrained
`Salesforce/SweRankEmbed-Small` model for inference and downloads its weights to
the user's Hugging Face cache on demand. The model is not redistributed here.
BM25, structural expansion, routing, fusion, evidence deduplication, attribution
and the D+ decision policy are designed rules or settings selected in offline
experiments.

### BM25

For query term `t` in candidate `c`:

```text
IDF(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
BM25(c) = Σ IDF(t) · tf · (k1 + 1) / (tf + k1 · (1 - b + b · |c| / avgdl))
```

The product uses `k1 = 1.2`, `b = 0.75`, identifier-aware tokenization, lowercase
normalization and stopword filtering. It does not stem terms or expand the query.

### Adaptive weights

Query features select one of three routes. When Dense is unavailable, retrieval
falls back to lexical/structural signals.

| Route | Trigger summary | BM25 share | Dense share |
|---|---|---:|---:|
| Lexical-first | Many code identifiers | 0.7 | 0.3 |
| Semantic-first | Long natural language with few explicit symbols | 0.3 | 0.7 |
| Hedged fusion | Mixed or uncertain queries | 0.5 | 0.5 |

For function ranking, the primary weights are derived as:

```text
w_bm25  = 0.60 · route_w_bm25
w_dense = 0.50 · route_w_dense
w_symbol = 0.20, w_path = 0.10, w_graph = 0.10, w_test = 0.02
```

### Weighted RRF and consistency adjustment

```text
S0(c)    = Σ_s w_s / (60 + rank_s(c))
S(c)     = S0(c) · (1 + 0.05 · agreement(c) / 6)
S_final(c) = S(c) · (1 + 0.15 / (60 + rank_coarse(path(c))))
```

The current product implementation includes Path in the base RRF sum but not in
the consistency counter, whose maximum is therefore 5/6. Ties are resolved with a
stable candidate identifier. This detail is preserved from the actual source in
the [technical manual](reports/final_presentation/07_complete_technical_manual.md).

### File and function ranking

Files receive a coarse ranking from file-level BM25, Dense and path signals.
Functions are ranked with the signals above. The displayed file score is:

```text
file_score(path) = max(coarse_file_score(path), best_function_final_score(path))
```

Thus a strong function can promote its containing file without discarding the
coarse file view.

### Evidence Pack and context control

- D+ orders evidence by structural relations and final score.
- A function body is capped at 12,000 characters; the default evidence budget is
  5,000 Tokens, estimated as approximately `characters / 3.6`.
- When function evidence exists, the file-body block is skipped to avoid adding
  the same code twice.
- New supplemental evidence can only be appended under the remaining budget and
  is deduplicated by function identifier.
- Missing API usage is reported as unavailable; cached input is a subset of input
  and is never added again.

## Failure attribution and adaptive repair

CodeIR uses deterministic rules rather than a trained classifier. Failure classes
are `RETRIEVAL_GAP`, `PATCH_ERROR`, `ENVIRONMENT_ERROR` and `UNKNOWN`.

- A patch that regresses previously passing tests receives `PATCH_ERROR` with
  high confidence.
- Recognized dependency, interpreter and environment errors become
  `ENVIRONMENT_ERROR`.
- An empty or scratch-only patch with little evidence can become `RETRIEVAL_GAP`.
- The formal workflow allows only one supplemental retrieval, and only when the
  decision policy accepts a sufficiently strong retrieval-gap signal.
- A normal failed patch is retried with its real test feedback. Codex never runs
  with write access to the user's live worktree.

The 0.75 threshold used by D+ is a conservative hard-coded policy choice. The
repository does not claim that it was learned or optimized on a hidden test set.
Logarithmic structural weighting is not implemented in this release and remains
a future direction.

## Install and run

### Option A: VSIX with one-click runtime setup

1. Download [CodeIR-v0.2.0.vsix](https://github.com/three-yichen/IR/releases/download/v0.2.0/CodeIR-v0.2.0.vsix).
2. In VS Code 1.95+, choose **Extensions → … → Install from VSIX**.
3. Open a Python Git project and grant workspace trust.
4. Open the **CodeIR** activity-bar view and select **Install dependencies & connect**.
5. Install and sign in to the Codex CLI with your own account before starting repair.

The extension creates an isolated runtime at `~/.codeir/runtime/venv` and starts
the local backend on `127.0.0.1:8765`. Full installation instructions and
troubleshooting are in [docs/INSTALL.md](docs/INSTALL.md).

### Option B: portable Quick Start

Download [CodeIR-QuickStart.zip](https://github.com/three-yichen/IR/releases/download/v0.2.0/CodeIR-QuickStart.zip), then run:

```powershell
.\CodeIR-QuickStart\scripts\install-codeir.ps1 -InitOrderFlow
.\CodeIR-QuickStart\scripts\start-codeir.ps1
```

```bash
chmod +x CodeIR-QuickStart/scripts/*.sh
CodeIR-QuickStart/scripts/install-codeir.sh --init-orderflow
CodeIR-QuickStart/scripts/start-codeir.sh
```

Use `-CoreOnly` / `--core-only` to omit optional Dense Python packages. The
installer never needs a developer directory or pre-existing virtual environment.

### Dense configuration

| Setting | Default | Meaning |
|---|---|---|
| `codeir.dense.model` | `Salesforce/SweRankEmbed-Small` | Model id, local directory, or `off` |
| `codeir.runtime.installDenseDependencies` | `true` | Install PyTorch and Sentence Transformers |
| `codeir.codex.path` | auto-detect | Codex CLI executable |
| `codeir.backend.transport` | `auto` | Native/direct or explicit `wsl` |

## OrderFlow demonstration

The repository includes a Git bundle with three meaningful revisions of a small
order/inventory/shipping system. The bug concerns partial dispatch: four of ten
units have shipped before cancellation, so cancellation must restore only the six
outstanding units.

Initialize it from a source checkout:

```bash
git clone examples/orderflow-demo.bundle OrderFlow-Demo
cd OrderFlow-Demo
```

Open that folder in VS Code. Build the HEAD index, paste the report from
[`test_cases/codeir_orderflow_demo/issue.md`](test_cases/codeir_orderflow_demo/issue.md)
into Search and Repair, inspect the diff, and confirm application explicitly.

The saved research run measured **569.71 seconds** for native Codex and
**408.29 seconds** for D+; both passed all **13 configured tests**. Follow the
complete bilingual walkthrough in [docs/DEMO_ORDERFLOW.md](docs/DEMO_ORDERFLOW.md).

## Experimental results

### Frozen 22-case repair matrix

| Arm | Final success | Rate | Average total time |
|---|---:|---:|---:|
| A — native Codex | 15/22 | 68.18% | 985.26 s |
| B — file retrieval | 14/22 | 63.64% | 792.57 s |
| C — file + function | **17/22** | **77.27%** | 745.15 s |
| D — adaptive retrieval | 16/22 | 72.73% | 726.84 s |
| E — feedback retry | 16/22 | 72.73% | 812.55 s |
| **Total** | **78/110** | **70.91%** | — |

The D+ experiment targeted only the six cases where D failed. Its independent
result is **1/6**, with **0/6 first-round successes**. Matplotlib-25775 succeeded
on round two after a concise feedback retry; the saved log did not trigger
supplemental retrieval. Any `17/22` figure is only a conditional scenario and is
not reported as an independent D+ result.

The main matrix contains 89 exact and 71 missing Usage records, so no four-digit
exact Token or cost total is claimed for the five arms. See
[docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) and the full
[experiment comparison](reports/final_presentation/04_experiment_comparisons.md).

### Retrieval-only benchmark summary

On the 45-query independent set, Recall@10 was `0.523` for BM25, `0.611` for
Dense, `0.842` for fixed RRF and `0.842` for route-v2. These values are kept
separate from the 22-case repair study and from the separate 79-snapshot study.

## Project layout and dependencies

| Path | Contents |
|---|---|
| `codeir/` | Product backend: versions, indexing, search, repair control, tests, patches and API |
| `app/` | Reusable retrieval, evidence routing, BM25/Dense helpers and revision views |
| `vscode-extension/` | VS Code extension TypeScript source, webview and release packaging metadata |
| `scripts/` | Reproducible research, Stage 2.3, A–E/D+ experiments and release packaging |
| `tests/` | Product, retrieval, versioning and repair-control regression tests |
| `test_cases/codeir_orderflow_demo/` | Self-built case source snapshots, issue and reference verification material |
| `examples/orderflow-demo.bundle` | Portable Git bundle of the three OrderFlow commits |
| `reports/` | Audits, closed-loop reports, technical manual and presentation evidence |
| `results/` | Frozen experiment artifacts; large raw payloads remain local |

Core product dependencies are listed in `requirements.txt`; optional Dense
dependencies are in `requirements-dense.txt`. Development tests need `pytest` and
`httpx`. The extension development build uses Node.js and the packages in
`vscode-extension/package.json`.

```bash
python -m pytest -q tests/test_codeir_product.py tests/test_repair_control.py \
  tests/test_s23_code_index.py tests/test_s23_hybrid.py tests/test_s23_render.py \
  tests/test_s23_token_usage.py tests/test_git_versions.py
python scripts/verify_orderflow_demo.py
```

## Screenshots and demo video

No synthetic screenshots or results are embedded. Real captures can be added at
`docs/media/workspace.png`, `docs/media/search.png`, `docs/media/repair.png` and
`docs/media/demo.mp4`; the intended capture checklist is documented in
[docs/media/README.md](docs/media/README.md).

## Limitations and responsible use

- Automated repair can be wrong. Every patch requires user review; isolated
  execution does not replace source review or security testing.
- Codex is an external service/CLI. Users supply their own login and are
  responsible for its availability, pricing and data-handling terms.
- The pretrained encoder is external and follows its own upstream license; its
  weights are downloaded rather than redistributed.
- Results from 22 SWE-bench cases and the OrderFlow case are evidence for this
  implementation, not guarantees for arbitrary repositories.
- The current formal UI exposes the production D+ workflow only. Experimental
  methods are reproducibility interfaces, not user-facing strategy choices.

## References and acknowledgements

- Reyes et al., *SWE-bench: Can Language Models Resolve Real-World GitHub Issues?*
  and the [SWE-bench repository](https://github.com/SWE-bench/SWE-bench).
- Robertson and Zaragoza, *The Probabilistic Relevance Framework: BM25 and Beyond*.
- Cormack, Clarke and Buettcher, *Reciprocal Rank Fusion Outperforms Condorcet
  and Individual Rank Learning Methods* (SIGIR 2009).
- Salesforce Research, [SweRank](https://github.com/SalesforceAIResearch/SweRank)
  and the `Salesforce/SweRankEmbed-Small` encoder.
- The [LocAgent](https://github.com/gersteinlab/LocAgent) repository for
  graph-guided code-localization research.

CodeIR is released under the [MIT License](LICENSE). Third-party models, tools and
datasets are not relicensed by CodeIR and remain subject to their own terms.

---

## 中文说明

CodeIR 是一个面向 Python Git 项目的本地 VS Code 智能检索与自动修复工作台。它把“版本隔离检索—证据去重—隔离工作区修复—真实测试反馈—失败归因—补丁审查与安全撤销”连成可观察闭环。正式界面只展示产品默认的自适应修复流程，A–E 等研究策略保留在后台 API 与实验脚本中用于复现。

### 核心创新

1. **版本感知**：HEAD、WORKTREE 和历史 commit 使用独立索引标识；历史证据只从对应 Git revision 读取。
2. **六路信号**：BM25、Dense、Symbol、Path、Graph、Test。Dense 使用外部预训练 `Salesforce/SweRankEmbed-Small`，本项目不训练或微调编码器。
3. **自适应加权 RRF**：查询特征决定词法优先、语义优先或稳健融合权重，并使用一致性因子与文件粗排因子调整最终分数。
4. **文件与函数联合排序**：分别建立文件和函数排序，文件显示分取粗排分与其最佳函数最终分的较大值。
5. **证据预算与去重**：先保留高价值函数证据；已有函数证据时跳过重复文件正文，追加补充证据时按函数标识去重并受原 Token 预算约束。
6. **规则化失败归因**：区分 `RETRIEVAL_GAP`、`PATCH_ERROR`、`ENVIRONMENT_ERROR` 和 `UNKNOWN`；D+ 最多允许一次有条件的补充检索。
7. **安全应用**：应用补丁前核对 HEAD、工作树指纹、脏文件和 `git apply --check`；用户确认后才写入，撤销前校验当前文件未被再次修改。

### 快速安装

在 GitHub Release 下载 `CodeIR-v0.2.0.vsix`：

1. 点击 VS Code 的“扩展 → … → 从 VSIX 安装”；
2. 打开 Python Git 项目并授予工作区信任；
3. 打开活动栏中的 CodeIR，点击 **Install dependencies & connect**；
4. 插件会在 `~/.codeir/runtime/venv` 创建隔离环境、安装依赖并启动 `127.0.0.1:8765` 本地后端；
5. 修复前需要用户自行安装并登录 Codex CLI。CodeIR 不保存 API Key。

也可以下载 `CodeIR-QuickStart.zip`，Windows 使用 `scripts/install-codeir.ps1 -InitOrderFlow`，Linux/macOS 使用 `scripts/install-codeir.sh --init-orderflow`。详细步骤和 WSL 配置见 [安装指南](docs/INSTALL.md)。

Dense 模型权重不随安装包分发。默认模型在首次构建 Dense 索引时按需下载并缓存；设置 `codeir.dense.model = off` 可只使用 BM25 与结构检索。Dense 不可用时产品自动降级，不影响打开项目和进行词法/结构检索。

### OrderFlow 实机案例

运行初始化脚本后，工作区会得到包含三个真实提交的 `OrderFlow-Demo` Git 仓库。案例描述“10 件商品已发运 4 件后取消剩余订单，库存只应恢复尚未发运的 6 件”。在 VS Code 中构建 HEAD 索引，将 [原始 Bug 描述](test_cases/codeir_orderflow_demo/issue.md) 粘贴到 Search 和 Repair，即可观察函数证据、测试反馈、补丁 Diff、应用及安全撤销。完整教程见 [OrderFlow 演示](docs/DEMO_ORDERFLOW.md)。

冻结运行中，原生 Codex 耗时 569.71 秒，D+ 耗时 408.29 秒，两者均通过 13 项测试。该结果是单案例观测，不代表任意环境和模型的时延保证。

### 实验结果与边界

- 冻结 22 案例矩阵 A/B/C/D/E 最终成功数为 15、14、17、16、16，总计 **78/110（70.91%）**。
- 原生 Codex 平均耗时 **985.26 秒**，D 平均耗时 **726.84 秒**，D 的五方案总耗时最低。
- D+ 只复测原 D 失败的 6 个案例，独立结果为 **1/6**，首轮 **0/6**；仅 Matplotlib-25775 第二轮成功，日志未触发补充检索。
- 因此不能把推算的 `17/22` 当作完整 D+ 实验结果。
- 主矩阵 160 次调用中 89 次 Usage exact、71 次 missing，缺失值不补零，也不报告不完整的五方案总 Token/费用。
- 预训练编码器属于外部模型；本项目实际实现的是 BM25、结构图、路由、融合、证据管理、归因和修复控制。尚未实现或验证的对数结构加权仅列为未来方向。

完整实验数据见 [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) 和 [最终实验对照](reports/final_presentation/04_experiment_comparisons.md)。

### 目录、依赖与复现

- `codeir/`、`app/`：成熟产品后端与检索组件；
- `vscode-extension/`：VS Code 插件源码与 0.2.0 打包配置；
- `scripts/`：Stage 2.3、A–E/D+ 实验及发布脚本；
- `tests/`：后端、检索、版本隔离和修复控制回归测试；
- `test_cases/codeir_orderflow_demo/` 与 `examples/orderflow-demo.bundle`：自建案例；
- `reports/`：技术手册、展示材料和冻结审计；较大的原始实验工作副本不进入安装包。

核心依赖见 `requirements.txt`，可选 Dense 依赖见 `requirements-dense.txt`。发布前执行的离线回归不调用付费模型；110 组实验需原始 SWE-bench 环境、隐藏测试和 Codex 账号，不属于普通安装步骤。

### 截图、视频与引用

仓库暂未嵌入合成截图或伪造演示视频，预留素材清单见 [docs/media/README.md](docs/media/README.md)。参考文献及致谢包括 SWE-bench、BM25、Reciprocal Rank Fusion、Salesforce SweRank 与 LocAgent；许可证为 MIT，第三方模型、工具和数据仍遵循各自许可。
