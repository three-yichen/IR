# CodeIR — Intelligent Code Retrieval & Repair

CodeIR is a local VS Code workbench that turns the frozen research retrieval and repair pipeline into a usable product for arbitrary Python Git projects. It keeps committed revisions and uncommitted working-tree content separate, retrieves file and function evidence from one revision, invokes the real Codex CLI in an isolated clone, runs the user's tests, attributes failures, performs feedback-only or adaptive supplemental retry, and presents a native VS Code diff before any patch is applied.

The installable extension is [codeir-intelligent-code-retrieval-repair-0.2.0.vsix](vscode-extension/codeir-intelligent-code-retrieval-repair-0.2.0.vsix). The detailed Stage 3.1–3.3 development and verification report is [reports/stage3_1_3_3_report.md](reports/stage3_1_3_3_report.md). The six-case D+ retest is documented in [reports/d_plus_report.md](reports/d_plus_report.md).

## Install the VS Code extension

Use VS Code 1.95 or newer.

```powershell
code --install-extension F:\IR\IR\vscode-extension\codeir-intelligent-code-retrieval-repair-0.2.0.vsix --force
```

If `code` is not on `PATH`, use the full path to `Code.exe` with the same arguments. Reload VS Code after installation and open the **CodeIR** activity-bar icon. You can also install manually through **Extensions → … → Install from VSIX**.

## Start the backend

The backend listens on `127.0.0.1:8765` by default and binds only to a local address. It needs Python 3.11+, FastAPI, Uvicorn, Git, NumPy, NetworkX, and the existing retrieval/repair modules. Dense retrieval additionally needs `sentence-transformers`, PyTorch, and a configured encoder asset.

From WSL:

```bash
cd /mnt/f/IR/IR
CODEIR_PYTHON=/home/three/ir-work/venvs/swerank/bin/python \
CODEIR_CODEX=/mnt/f/Tools/codex-bin/codex.exe \
./scripts/start_codeir_backend.sh
```

From Windows PowerShell:

```powershell
$env:CODEIR_PYTHON='/home/three/ir-work/venvs/swerank/bin/python'
$env:CODEIR_CODEX='/mnt/f/Tools/codex-bin/codex.exe'
.\scripts\start_codeir_backend.ps1 -Port 8765
```

The PowerShell script converts `F:\IR\IR` to `/mnt/f/IR/IR` through `wslpath`; no project path is hardcoded in application code. Use `CODEIR_DATA_DIR` (or `-DataDir`) to move indexes, tasks, patches, and event logs away from the default `~/.codeir`.

When the configured Codex executable is a Windows program (`codex.exe`) while the backend runs in WSL, CodeIR runs each repair in an isolated clone on a Windows-visible path. The default location is `%LOCALAPPDATA%\CodeIR\jobs`, discovered once with `cmd.exe` and `wslpath`; set `CODEIR_WINDOWS_WORK_ROOT` (for example `/mnt/c/Users/you/AppData/Local/CodeIR/jobs`) to choose another Windows-visible directory. A Linux Codex build keeps workspaces under `CODEIR_DATA_DIR`, which needs no translation. Indexes, task records, and event logs always stay in `CODEIR_DATA_DIR`.

Verify the service:

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/health
Invoke-RestMethod http://127.0.0.1:8765/api/diagnostics
```

## Configure Windows VS Code with the WSL backend

Open **Settings** and configure:

```json
{
  "codeir.backend.url": "http://127.0.0.1:8765",
  "codeir.backend.autoStart": true,
  "codeir.backend.transport": "wsl",
  "codeir.backend.cwd": "F:\\IR\\IR",
  "codeir.backend.pythonPath": "/home/three/ir-work/venvs/swerank/bin/python",
  "codeir.backend.pathStyle": "wsl",
  "codeir.codex.path": "/mnt/f/Tools/codex-bin/codex.exe",
  "codeir.codex.model": "gpt-6-sol",
  "codeir.dense.model": "/home/three/ir-work/models/SweRankEmbed-Small",
  "codeir.defaultMethod": "D+"
}
```

`codeir.backend.pathStyle: "wsl"` converts Windows workspace paths such as `F:\code\project` to `/mnt/f/code/project` before registration. Set it to `windows` when the backend itself runs natively on Windows. The extension checks health before starting a process, so it does not spawn a duplicate backend when one is already healthy. A backend process started by the extension is stopped when that extension-host window shuts down.

The optional token mode is supported without exposing secrets: set the same value in `CODEIR_API_TOKEN` for the backend and `codeir.backend.apiToken` for the extension. The extension never logs this token. The backend refuses non-local binding unless `CODEIR_ALLOW_NONLOCAL=1` is explicitly set.

## Connect Codex

Codex is invoked through its real CLI with `codex exec --json`. Install and authenticate Codex on the backend host, then verify:

```bash
/mnt/f/Tools/codex-bin/codex.exe --version
/mnt/f/Tools/codex-bin/codex.exe login status
```

Configure `CODEIR_CODEX` or `codeir.codex.path`, and optionally `CODEIR_CODEX_MODEL` or `codeir.codex.model`. CodeIR gives Codex a workspace-write sandbox with network access disabled for the repair process. The default request includes a 480-second soft limit and a hard stop at 600 seconds. Reaching the hard limit does not automatically discard a patch: any patch already present is captured, and tests can still run.

A Windows `codex.exe` launched from WSL needs a real Windows working directory. CodeIR translates drive mounts directly (`/mnt/f/project` to `F:\project`) and moves isolated workspaces to the Windows work root described above when the data directory lives inside WSL. UNC WSL paths are used only for read-only translation; they are not used as a Codex working directory because the Windows shell helper cannot start there. `/api/diagnostics` reports `windows_binary`, `workspace_path_mode`, and `wslpath_available` so this configuration is easy to check.

## Open and index a user project

1. Open the Python project folder in VS Code. CodeIR currently uses the first workspace folder.
2. Grant workspace trust. Search and index operations are read-only; Codex, tests, patch application, and rollback are blocked in Restricted Mode.
3. Click the CodeIR activity-bar icon and connect the backend.
4. Select **HEAD** for the committed current version or **WORKTREE** for the current uncommitted files. A historical commit can be selected from the revision list.
5. Click **Build / update**.

Each index is keyed by project, source kind, and commit. A working-tree index includes content hashes of dirty paths and becomes stale when their contents change. Incremental rebuilds reuse unchanged file/function records and dense vectors. Historical commit searches read code with `git show <commit>:<path>` and never open the current working-tree copy in place of that revision.

The Workspace panel shows index state, progress, file/function coverage, parse failures, dense coverage, current branch, full commit, and uncommitted paths. A non-Git folder, an unparseable Python file, a configured parser failure, or an unavailable dense asset produces an explicit status and a lexical/structural fallback where possible.

## Search

The Search panel accepts natural-language issue text. Results include file rank, function rank, path, class/function, line range, score, source signals, revision, and a real code snippet. Click a result to open the exact revision. Historical files appear in a read-only virtual document so a same-named current file cannot be shown by mistake.

The original five strategies retain their Stage 2 definitions, and D+ is the default lightweight variant:

| Method | Retrieval | Failure feedback | Supplemental retrieval |
|---|---|---|---|
| A | None; native Codex exploration | Yes | Never |
| B | File-level hybrid | Yes | Never |
| C | File + function joint retrieval | Yes | Never |
| D | File + function adaptive retrieval | Yes | Only when attribution supports it |
| E | File + function retrieval | Yes | Never |
| D+ | Deduplicated function evidence, plus the D retrieval stack | Concise retry feedback | Only one high-confidence targeted gap retrieval |

D+ is the default. D remains available for comparison. On a failed attempt D+ reuses the existing failure attribution, prefers a patch-only revision with concise real test feedback, and permits at most one targeted supplemental retrieval when the evidence shows a high-confidence retrieval gap. This is not a generic “run it again” loop.

## Run repair and tests

1. Enter a Bug description in **Repair**.
2. Choose A–E, revision, test command, target tests, and regression tests.
3. Start the task and watch the observable timeline: indexing, retrieval, evidence pack, isolated workspace, Codex, patch capture, tests, attribution, decision, optional supplemental retrieval, and final status.
4. Use **Cancel** to stop Codex or tests. Existing events, usage records, and any patch remain on disk.

Test commands run inside the isolated attempt workspace. The command may use `{targets}`, `{regression}`, and `{workspace}` placeholders. The Repair form pre-fills `python -m pytest -q {targets} {regression}` when no default is configured. The manual test endpoint runs the real working tree for `WORKTREE` and a disposable snapshot for a committed revision. Target and regression test lists are displayed and used for the conservative verification label. A normal test pass is labelled `repaired`; it is not called a SWE-bench strict success. `strict_subset_verified` is set only when a detected test runner passes at least as many tests as the configured target/regression selectors. `strict_swebench_success` remains `false` because this product does not assume a hidden F2P/P2P harness.

The UI distinguishes patch generated and tests passed, patch generated without tests, tests passed without a patch, tests failed, environment error, test timeout, Codex timeout with/without a patch, Codex unavailable, and user cancellation.

## Review, apply, reject, and roll back

Click any patch file to open VS Code's native Diff Editor. Before application the backend checks the current full commit, working-tree fingerprint, affected dirty files, and `git apply --check`. The user must confirm in a modal dialog. Files touched by the patch are backed up before application. **Safe undo** refuses to overwrite files changed after application and restores the exact pre-application bytes, including creation and deletion states.

Rejecting a patch leaves the task, diff, tests, events, and usage in History. Applying to a different commit, a changed working tree, or a conflicting dirty file returns an actionable `409` error instead of silently forcing the patch.

## Efficiency and token accounting

The extension shows retrieval, Codex, test, and total time; retrieval count; repair attempt count; input, cached-input, output, reasoning-output, and total tokens when available. The Repair summary shows retrieval, round, and timing metrics, and History cards show strategy, revision, retrieval count, rounds, timing, and token status. Usage follows the existing `exact`, `lower_bound`, and `missing` rules. Missing usage is rendered as **未获取完整用量** and is never shown as zero or estimated.

## API

The local FastAPI service exposes health/diagnostics, project registration and Git metadata, commits, read-only revision files, index start/status, search, Evidence Pack, repair creation, task progress, SSE events, history, test results, patch content, apply, reject, rollback, and cancellation. Open `http://127.0.0.1:8765/docs` for the generated API reference.

## Develop and test

```powershell
cd F:\IR\IR\vscode-extension
npm install
npm run compile
npm run package
```

Press `F5` with the root folder open to launch the **CodeIR Extension Development Host**. The launch configuration compiles the extension first. `scripts\run_codeir_extension_dev.ps1` is an alternative launcher, and `scripts\package_codeir_extension.ps1` builds or installs the VSIX.

Backend tests:

```bash
cd /mnt/f/IR/IR
/home/three/ir-work/venvs/swerank/bin/python -m pytest -q tests/test_codeir_product.py
/home/three/ir-work/venvs/swerank/bin/python scripts/codeir_smoke.py --real-codex
```

The automated suite covers Git discovery, version-separated indexes, worktree staleness and incremental reuse, file/function search, Evidence Pack generation, API endpoints, trust blocking, real test execution, adaptive failure feedback and supplemental retrieval, cancellation, patch conflict blocking, application, and rollback. The smoke client additionally invokes the real Codex CLI when `--real-codex` is used.

## Common errors

| Symptom | Action |
|---|---|
| Backend offline | Verify `http://127.0.0.1:8765/api/health`; set `codeir.backend.command` or `backend.cwd` plus `pythonPath`; inspect **CodeIR: Show Backend Logs**. |
| `not a Git repository` | Initialize/commit the project with Git or open the repository root. |
| Wrong Windows path | Set `codeir.backend.pathStyle` to `wsl` or `windows`, matching where the backend runs. |
| Codex unavailable | Set the backend-visible executable path and run `codex login status`. |
| Codex runs but no patch appears, or events mention `helper_unknown_error` | The Windows Codex was pointed at a WSL-only or UNC workspace. Set `CODEIR_WINDOWS_WORK_ROOT` to a Windows-visible directory, or configure a Linux Codex build. Check `/api/diagnostics` for `workspace_path_mode`. |
| Workspace untrusted | Trust the folder in VS Code; CodeIR will not run external processes otherwise. |
| Dense unavailable | Configure `codeir.dense.model`; BM25 and structural retrieval continue with a visible warning. |
| Index stale | Select the revision and run **Build / update**. Worktree updates are incremental. |
| Patch conflict | Refresh/rebase your worktree or choose the correct task/revision. CodeIR never forces an overwritten patch. |
| Token usage missing | Inspect the task event stream; the UI intentionally shows missing usage rather than zero. |
| Test pass is not a strict SWE-bench result | Supply the appropriate harness and target/regression configuration; the product keeps `strict_swebench_success=false`. |

## Try the OrderFlow demonstration case

A self-contained Python Git project is available at:

    F:\IR\IR\test_cases\codeir_orderflow_demo\repository

Open that repository folder in VS Code (not the parent case directory). It is a small
order and inventory service with three meaningful commits. HEAD contains a real
partial-shipping cancellation bug, while the tests are deterministic and need no
network, database or payment provider.

1. Open `test_cases/codeir_orderflow_demo/repository` and grant workspace trust.
2. Open the CodeIR activity bar, connect, and build or reuse the HEAD index.
3. Copy the customer report from `test_cases/codeir_orderflow_demo/issue.md` into Search.
4. Use strategy D+ and inspect file and function evidence.
5. In Repair, keep strategy D+ and the default `python -m pytest -q {targets} {regression}`
   command, or use `python -m pytest -q`. Target and regression selectors are listed in
   the case README.
6. Review the generated native diff, apply it, and use safe undo.

The reference answer lives in `test_cases/codeir_orderflow_demo/reference/`, outside the
target repository, so it is never indexed or sent to Codex. Verify the case with:

    python scripts/verify_orderflow_demo.py

That script copies the repository to a temporary directory, applies the reference patch
there, and checks Base (11 passed, 2 failed) and Gold (13 passed).

## Research background and frozen Stage 2 record

The following material documents the research system and frozen second-stage experiments that CodeIR reuses. The Stage 2 result table and 110 Arm records are unchanged.

本仓库在真实 SWE-bench Code Retrieval 数据上实现了 BM25、SweRank dense、LocAgent 结构检索、固定 RRF、route-v2 自适应路由和三种 training-free 新融合。检索实验使用 CPU，不训练检索模型；第二阶段另提供受预算约束的 Codex 修复与失败反馈实验闭环。

## 第一阶段：版本感知的多策略检索

检索默认在 **version 作用域**下运行：先重建 base commit 时刻的完整仓库视图（对每个路径取不晚于 base commit 的最新归档版本），再在视图内做 BM25、dense、结构扩展与融合。这样结果里不会出现同一路径的其他版本，也不会因为内容哈希去重而漏掉继承文件。开关见前端 “Version scope”、CLI `--scope`、API `scope` 字段；`commit` 保留旧的原始快照语义，用于复现历史实验。

- 审计：[reports/stage1_audit.md](reports/stage1_audit.md)
- 统一评测：[reports/stage1_evaluation.md](reports/stage1_evaluation.md)
- 进度与下一轮入口：[reports/stage1_progress.md](reports/stage1_progress.md)
- 第二阶段暂停快照：[reports/stage2_final.md](reports/stage2_final.md)、[reports/stage2_progress.md](reports/stage2_progress.md)

## 第二阶段：修复闭环（暂停于正式对照实验）

`scripts/repair/` 提供固定 RRF 上下文、隔离 Codex 修复、Docker 测试、失败归因、选择性补充检索与 A/B/C/D 统一运行器。正式 Version Scope 已验证 6 个 Stage 2 Commit 的全部 9,935 个可索引文件；正式四组实验尚未完成，详见第二阶段报告。

```bash
/home/three/ir-work/venvs/swerank/bin/python -m scripts.repair.run_experiment \
  --tasks scripts/repair/tasks_all.json --workers 3 \
  --codex-timeout 300 --test-timeout 900
```

运行前应核对 `results/eval/stage2_task_git_integrity.csv`，运行后使用 `scripts.repair.summarize` 汇总。Gold 与测试补丁只用于离线评测。

首次使用前需生成文档归档（一次性，约 3 秒；也可由 `IR_WORK` 指向其他数据根目录）：

```bash
/home/three/ir-work/venvs/swerank/bin/python scripts/build_doc_archive.py
```

统一评测（复用已有 dense 向量与图，不重新编码）：

```bash
/home/three/ir-work/venvs/swerank/bin/python scripts/eval/evaluate_app_methods.py \
  --qids results/adaptive/qids_version_22.json \
  --output results/eval/app_methods_22.jsonl \
  --summary results/eval/app_methods_22.summary.json
```

## 本轮新增：可运行的自适应代码检索原型

`app/` 现在提供一个真实的本地搜索应用：选择已索引仓库快照、粘贴 Bug 描述，查看严格文件排序、独立的结构扩展、检索策略、实际耗时和索引覆盖。后端支持 fixed BM25、fixed SweRank dense、fixed RRF、route-v2，以及 protected、confidence、selective 三种新融合，共七种策略。

启动（WSL Ubuntu，复用已有 CPU 环境与索引）：

```powershell
wsl.exe -- bash -lc 'cd /mnt/f/IR/IR && /home/three/ir-work/venvs/swerank/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port 8010'
```

设计与接口见 `ADAPTIVE_RETRIEVAL.md` 和 `FUSION_DESIGN.md`；真实结果与消融见 `FUSION_EXPERIMENTS.md`；失败案例见 `FUSION_FAILURE_ANALYSIS.md`。

## 当前交付物

- `LITERATURE_REVIEW.md`：SWERank、LocAgent、SWE-Explore 与检索/修复基准的事实审计。
- `REPRODUCTION.md`：官方实现、版本、依赖、资源与复现边界。
- `BASELINE_RESULTS.md`：10 条真实 Bug Query 的 BM25 指标、逐 Query 排名与耗时。
- `FAILURE_ANALYSIS.md`：这 10 条 Query 的逐条失败归因，区分已确认、已否定与假设。
- `EVALUATION_AUDIT.md`：Recall@K / Hit@K / MRR@K / nDCG@K 的定义审计与多 Gold 处理。
- `PROTOCOL_CONTROLS.md`：版本感知检索对照（repo / base-commit 池）的设计、结果与局限。
- `RESEARCH_OPPORTUNITIES.md`：基于已审计局限提出的研究机会。
- `SWERANK_REPRODUCTION.md`：官方 SweRankEmbed-Small 在 CPU 上复现推理的资产审计、环境修复、协议与结果。
- `LOCAGENT_REPRODUCTION.md`：LocAgent 官方代码图构建与结构检索基线（无 LLM）的复现边界与结果。
- `METHOD_COMPARISON.md`：BM25 / SWERank / 结构检索 / 组合方法的同池对照。
- `RESEARCH_GAPS.md`：基于真实检索结果的痛点、失败案例与自适应检索证据。
- `REPRODUCTION_FEASIBILITY.md`、`BASELINE_PLAN.md`、`RESEARCH_GAPS.md`：首轮复现审计的补充版本。
- `configs/`、`results/`、`logs/`：样例配置、原始 smoke-test 结果和运行记录。

## 最小工具

`ir_tool/` 提供无第三方依赖的 JSONL 数据格式、BM25 风格稀疏检索和 Recall@K、MRR、NDCG@K 评价。它可以在 CPU 上用合成数据运行，用于先验证工程链路；真实数据和官方模型需要单独准备并通过配置显式传入。

```bash
python3 -m unittest discover -s tests -v
python3 -m ir_tool.cli --help
```

建议后续流程：先用 3--10 个脱敏/公开样例完成端到端 smoke test，再在获得批准后准备有限数据；任何模型下载、GPU 使用、外部 API 调用或 SWE-bench harness 运行都应单独记录并先确认资源预算。

## 数据隔离约定

检索器只接收 issue/query 与 base-commit 代码库。Gold patch、修改文件列表和测试标签只进入离线评价器；它们不得写入 query、索引文本、reranker 输入或运行时提示。所有逐 Query 原始排名和配置应保留，不以汇总表替代原始结果。
