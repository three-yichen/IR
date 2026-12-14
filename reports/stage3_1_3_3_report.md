# Stage 3.1–3.3 开发与验收报告

## 范围与基线

本阶段将第二阶段冻结的研究系统产品化为可安装的 VS Code 插件。冻结基线为 `df7f1ed`，22 个案例、110 个 Arm 的 Stage 2 实验结果未重新运行，检索算法和冻结数据未改写。本轮没有开始 3.4 展示案例、论文或 PPT 工作。

产品暂定名称为 **CodeIR — Intelligent Code Retrieval & Repair**，扩展 ID 为 `codeir.codeir-intelligent-code-retrieval-repair`，版本为 `0.1.0`。默认修复策略保持为 D Adaptive，A/B/C/D/E 的真实方法定义和切换能力保留。

## 3.1 后端产品化完成内容

- 新增通用 Git 项目注册、仓库发现、分支/HEAD/提交历史、已提交版本读取和工作树读取。项目信息区分 `HEAD` 与 `WORKTREE`；工作树索引使用内容指纹并在源码变化后标记为 stale。
- 新增版本键控索引，按项目、source kind 和 Commit 隔离。文件与函数索引支持 Python 解析、调用/文件图、BM25、Dense、结构检索和混合排序；工作树支持增量重建并复用未变化记录与 Dense 向量。
- 索引异步构建，持久化进度和覆盖范围，并通过 SSE 返回事件。索引缺失、解析失败、Dense 资产不可用和非 Git 目录都有明确状态或错误。
- 保留完整修复闭环：问题描述、版本感知检索、Evidence Pack、隔离工作区、真实 Codex、真实测试、失败归因、反馈重试，以及 D 方法下有条件补充检索。
- Codex 通过真实 `codex exec --json` 调用，保留 480 秒软时限、600 秒硬时限、取消、事件落盘和实时 Token 持久化。超时前已有 Patch 可被保留并继续测试。
- 修复 Windows Codex 与 WSL 后端的路径边界：Windows `codex.exe` 不能把 UNC 或仅 WSL 可见的工作区作为进程 cwd，实测表现为 `helper_unknown_error: setup refresh had errors` 且任务完成但没有 Patch。现在按可执行文件类型翻译 `-C` 路径，并在 Windows Codex 下把隔离工作区放到 Windows 可见根目录（自动发现 `%LOCALAPPDATA%\CodeIR\jobs`，可用 `CODEIR_WINDOWS_WORK_ROOT` 覆盖）；Linux Codex 继续使用数据目录内的原生路径。
- 后端异步修复任务支持进度、事件历史、取消、测试结果、Patch、Diff 文件、应用、拒绝和撤销。
- Patch 只应用到用户明确确认的路径。应用前检查 HEAD、工作树指纹、脏文件和 `git apply --check`；应用时备份原文件；撤销拒绝覆盖应用后又被用户修改的文件。
- 服务默认绑定 `127.0.0.1`，非本地绑定需要显式配置；可选本地 API Token 不写入日志或前端事件。Codex 与测试是受限操作，要求 VS Code 工作区信任头。
- 成功标签保持保守：普通测试通过只标记 `repaired`；只有配置了目标/回归测试并通过时标记 `strict_subset_verified`；不声明未经 SWE-bench harness 验证的严格成功。

## 3.2 VS Code 插件完成内容

- 交付 TypeScript Extension，使用 VS Code 原生 Activity Bar、Webview、虚拟只读文档、命令、设置、Diff Editor 和生命周期 API。
- 工作台提供 Workspace、Search、Repair、History 四个功能区，支持深色/浅色主题、加载/空/失败/成功状态、长列表滚动和即时操作反馈。
- Workspace 显示项目、分支、完整 Commit、提交历史、HEAD/WORKTREE、脏文件提示、索引状态、进度、文件/函数覆盖、解析失败和 Dense 状态。
- Search 支持 A–E、revision、文件/函数范围、自然语言查询；结果展示路径、类/函数、行号、分数、来源、Git 版本、片段和结构关系。历史版本代码通过只读虚拟文档读取。
- Repair 支持 Bug 描述、策略、revision、测试命令、目标测试、回归测试、最大轮数、启动与取消；时间线只显示真实可观察事件，不展示模型私有思维过程。
- Patch 使用 VS Code 原生 Diff Editor。用户可以查看实际补丁后确认应用、拒绝或安全撤销；冲突时显示后端的可操作错误。
- 测试区展示命令、总数、通过/失败数、日志、目标与回归验证、耗时和最终状态。
- 统计区展示检索、Codex、测试和总耗时，以及检索次数、修复轮数和 Input/Cached/Output/Total Token。缺失用量显示“未获取完整用量”，不会显示为零或估算值。
- Windows VS Code 可以自动连接已有后端或通过 WSL 启动后端；支持 Windows/WSL 路径转换、后端地址、Python、Codex、Dense 和 Data Dir 配置，并通过健康检查避免重复启动。

## 3.3 前后端集成完成内容

插件已连接真实 FastAPI 服务，而非模拟数据。已实现的项目到修复链路如下：

1. 打开 Git 项目并注册后端。
2. 获取真实分支、HEAD、历史和脏文件状态。
3. 自动连接或启动后端，并检查健康状态。
4. 建立或复用真实 revision 索引。
5. 执行真实文件/函数检索并组织 Evidence Pack。
6. 创建异步修复任务并订阅真实 SSE 事件。
7. 在隔离克隆中调用真实 Codex。
8. 捕获实际 Patch，在用户指定测试命令下执行测试。
9. 对失败执行归因和策略允许的反馈/补充检索。
10. 展示 Patch、测试、耗时、Token 和最终结果。
11. 用户确认后应用 Patch，或拒绝/安全撤销。
12. 搜索、任务、Patch、测试、事件和统计持久化到历史目录。

FastAPI 提供的真实接口包括：健康检查、诊断、元数据、项目注册/列表/详情、提交、只读 revision 文件、索引创建/状态、搜索、Evidence Pack、修复创建、任务查询/取消、SSE 与事件历史、测试结果、Patch/Diff 文件、应用/拒绝/撤销、历史和手动测试。

## 复用的现有模块

| 现有模块 | 产品中的用途 |
|---|---|
| `scripts/s23/code_index.py` | Python 函数/类解析、调用图和结构化记录 |
| `scripts/s23/hybrid.py` | 文件/函数混合排序与 RRF 融合 |
| `scripts/s23/token_usage.py` | exact、lower_bound、missing Token 记录与聚合 |
| `scripts/s23/experiment.py` | A/B/C/D/E Arm 的冻结定义 |
| `scripts/repair/profile.py` | 仓库 profile 和上下文组织辅助 |
| `scripts/repair/attribution.py` | 可观察测试失败归因 |
| `scripts/repair/control.py` | D 方法的补充检索/继续修复决策 |
| `scripts/feedback/feedback.py` | 失败反馈文本 |
| `app/evidence.py` | Evidence Pack 预算与组织 |
| `app/text.py` | 文本 tokenization 和代码片段 |
| `app/product_models.py` | 产品 API 请求模型，扩展了 `project_id` 等工作台字段 |

现有检索算法、冻结实验运行器和 Stage 2 结果没有被重写。

## 重要新增与修改文件

- `codeir/`：产品后端。包含 Git、项目注册、索引、搜索、隔离工作区、Codex、测试、修复、Patch、事件、任务和 FastAPI 服务。
- `vscode-extension/`：插件源码、编译产物、Webview/CSS、Extension manifest、图标、LICENSE 和 CHANGELOG。
- `scripts/start_codeir_backend.sh`、`scripts/start_codeir_backend.ps1`：Linux/WSL 与 Windows PowerShell 启动脚本。
- `scripts/codeir_smoke.py`：运行中后端的真实项目/索引/检索/可选 Codex 冒烟客户端。
- `scripts/package_codeir_extension.ps1`、`scripts/run_codeir_extension_dev.ps1`：打包和 Extension Development Host 启动脚本。
- `.vscode/launch.json`、`.vscode/tasks.json`：F5 调试、编译、后端和打包任务。
- `tests/test_codeir_product.py`：产品核心自动化测试。
- `tests/test_s23_hybrid.py`：修正 pytest 把辅助函数当作测试收集的兼容问题，不改变排序实现。
- `README.md`、`pyproject.toml`、`.gitignore`：安装、配置、依赖、入口和构建产物规则。
- `reports/stage3_1_3_3_report.md`：本报告。

## 真实可用功能

- 已通过运行中后端验证：项目注册、Git 元数据、索引建立、文件级搜索、函数级搜索、Evidence Pack、异步任务、SSE、真实测试、真实 Codex、Patch 捕获、应用和撤销。
- 已验证 Dense 索引：使用 `SweRankEmbed-Small` 成功编码 3 个文件、4 个函数，Dense coverage 为 `1.0`；实现保留 Dense 不可用时的 BM25/结构降级路径。
- 已通过真实 Codex 成功修复一个轻量 Git 项目：输出实际一行算子 Patch，目标测试和回归测试共 2/2 通过。
- VS Code Extension 已成功编译、打包、安装到本机 VS Code，扩展版本出现在扩展列表中，CodeIR Activity Bar/Webview 已实际渲染，并在后端健康时显示 Local connected。

## 自动化与端到端验收

### 产品自动化测试

```text
11 passed, 1 warning in 3.60s
```

命令：

```bash
cd /mnt/f/IR/IR
/home/three/ir-work/venvs/swerank/bin/python -m pytest -q tests/test_codeir_product.py
```

覆盖 Git 发现、HEAD/WORKTREE 隔离、工作树 staleness、增量复用、文件/函数检索、Evidence Pack、API 端点、信任阻断、真实测试、自适应反馈/补充检索、取消、Patch 冲突、应用与撤销。新增的注册性能回归测试确认：没有 WORKTREE 索引时，状态查询不应执行工作树内容哈希。 本轮新增回归测试覆盖 Windows Codex 可执行文件的路径翻译、Windows 可见修复工作区选择，以及 Patch Diff 从任务记录的工作区读取修改前/后内容。

### 原有检索与 Token 回归

```text
45 passed, 1 warning, 14 subtests passed in 5.46s
```

命令：

```bash
cd /mnt/f/IR/IR
/home/three/ir-work/venvs/swerank/bin/python -m pytest -q \
  tests/test_codeir_product.py tests/test_adaptive_search.py \
  tests/test_fusion.py tests/test_s23_hybrid.py \
  tests/test_s23_token_usage.py tests/test_git_versions.py
```

### 大仓库注册性能复测

在 Windows + WSL、`F:\IR\IR` 的真实工作树上，最终注册耗时约 **7.56 秒**，而不是先前的 60 秒超时。返回分支 `stage2.3`、Commit `df7f1ede4eb96de7fbaff0620ea463845f5fb276`、188 个状态条目，状态扫描完成，HEAD/WORKTREE 索引均为 `missing`。

针对该路径做了两项修复：注册复用一次项目信息；没有 WORKTREE manifest 时跳过昂贵的内容指纹。工作树指纹只读取可索引源码，排除 `results/`、`.scratch/`、缓存、构建目录和超过单文件索引上限的内容。

### 运行中后端冒烟

```text
health: ok
index: ready 100% ready
files: 3
functions: add, divide, test_add, ...
smoke passed without invoking Codex
```

该冒烟使用新创建的真实 Git 仓库，验证注册、索引轮询和函数级检索。真实 Codex 冒烟此前也已经成功执行。

### 真实 Codex 端到端证据

- 本轮复核 Task：`665e5b3ca130441e9fde0a6b770facc6`
- 环境：Windows Codex CLI（`codex-cli 0.177.4`）由 WSL 后端调用；修复工作区位于 Windows 可见目录 `C:\Users\30500\AppData\Local\CodeIR\jobs\665e5b3ca130441e9fde0a6b770facc6\workspace`
- 策略：D，revision HEAD，隔离工作区
- 结果：`repaired`，1 轮完成
- 测试：2/2 通过（目标 `test_add`、回归 `test_divide`）
- 总耗时：173.64 秒；Codex 169.13 秒；测试 0.75 秒；检索 0.001 秒
- Token：Input 59,415；Cached Input 47,703；Output 487；Total 59,902；记录完整度 `exact`
- Patch：`sample_app/math_utils.py`，将 `left - right` 修为 `left + right`
- Patch 读取：`/patch` 与实际 Diff 一致；Diff Editor 的 before/after 内容分别从基线和工作区读取
- 应用与撤销：真实 `git apply` 成功，应用后为 `left + right`；安全撤销后恢复为 `left - right`

- 上一轮 Task：`149fd8ab97f942d08a880fbb224d30fa`，同样以 D 方法 2/2 测试通过并完成应用/撤销（Input 63,114；Cached Input 49,867；Output 998；Total 64,112）。

### 扩展构建与打包

- `npm run compile`：通过。
- `npm run package`：通过，23 个文件，VSIX 44.88 KB。
- VSIX 安装：成功（VS Code 1.104.1，CLI 位于 `D:\Microsoft VS Code\_\bin\code.cmd`）。
- 安装列表：`codeir.codeir-intelligent-code-retrieval-repair@0.1.0`。

## 尚未实际验证或存在验收边界

以下项目没有被宣称已经完成人工 UI 点击验收：

- 从最终重装后的 VSIX 中人工点击历史检索结果并打开只读虚拟文档跳转。
- 在最终重装后的界面中人工点击 Patch 文件并检查原生 Diff Editor 的完整交互。
- 在最终性能修复后端上人工观察 Running Repair 的完整 SSE 实时时间线。
- 在最终安装包内从 Workspace 注册 -> 索引 -> 修复 -> Patch -> 应用的人工全路径。
- 历史 Commit 的只读文档和 Patch Diff 已有后端/自动化覆盖，但没有图形界面点击自动化。
- Dense 成功路径已真实执行；Dense 资产缺失时的视觉提示与降级虽已实现，但没有进行人工故障注入验收。
- 真实 Codex 成功闭环已在轻量测试仓库完成；未在本轮对任意大型用户项目执行完整 Codex 修复。
- 本轮没有运行 22 案例/110 Arm 对照实验，也没有进行 SWE-bench 严格评分；不会把普通测试通过写作严格修复成功。

这些是后续短时人工验收项，不影响后端、API、扩展编译和已执行自动化测试的真实性。

## 最终问题回答

### 1. 3.1、3.2、3.3 分别完成了什么？

- 3.1：完成通用 Git 项目后端、版本隔离索引、真实检索/Codex/测试/归因/重试、异步任务/SSE、Patch 安全和历史持久化。
- 3.2：完成可编译安装的 TypeScript VS Code Extension、四区工作台、版本感知结果、实时任务、原生 Diff、历史和配置。
- 3.3：插件与真实 FastAPI 服务已打通，完成项目 -> 索引 -> 检索 -> Codex -> 测试 -> Patch -> 应用/撤销 -> 历史的真实接口链路。

### 2. 复用了哪些现有后端模块？

复用 `scripts.s23.code_index`、`scripts.s23.hybrid`、`scripts.s23.token_usage`、`scripts.s23.experiment`、`scripts.repair.profile`、`scripts.repair.attribution`、`scripts.repair.control`、`scripts.feedback.feedback`、`app.evidence`、`app.text` 和 `app.product_models`。

### 3. 新增和修改了哪些重要文件？

见“重要新增与修改文件”一节；核心是 `codeir/`、`vscode-extension/`、启动/打包/冒烟脚本、`.vscode/`、`tests/test_codeir_product.py`、`README.md` 和 `pyproject.toml`。

### 4. 插件目前有哪些真实可用功能？

真实 Git/Commit/工作树识别、HEAD/WORKTREE/历史索引、BM25/Dense/结构/混合检索、文件/函数结果、Evidence Pack、A–E 修复、真实 Codex、测试与归因、D 补充检索、SSE、取消、Patch Diff、应用/拒绝/撤销、历史、耗时和完整 Token 记录。

### 5. 哪些功能尚未通过实际验证？

本轮已用自动化/API 复核真实 Codex 修复、Patch 读取、应用和安全撤销，并将 VSIX 重新安装到 VS Code 1.104.1。仍未点击验收：最终安装包内的人工 UI 全路径（历史虚拟文档跳转、原生 Diff、SSE 时间线、大项目从界面到应用/撤销）；真实 Codex 未在大型任意项目上重跑；Dense 缺失的视觉降级未做人工故障注入。

### 6. 前后端是否已经完整打通？

是。插件调用真实本地 FastAPI API；项目注册、索引、搜索、任务、SSE、测试、Patch、应用、撤销和历史接口均已实现并进行了 API/自动化或真实 Codex 验证。

### 7. 自动化测试和端到端测试结果是什么？

产品测试 11/11 通过；产品加检索/Token/Git 回归 45 个测试和 14 个 subtests 通过；运行中后端冒烟通过；真实 Codex D 方法任务 665e5b3ca130441e9fde0a6b770facc6 以 1 轮、2/2 测试通过生成并应用、撤销实际 Patch；SSE 与 Dense 成功路径已验证。

### 8. VSIX 安装包在哪里？

`F:\IR\IR\vscode-extension\codeir-intelligent-code-retrieval-repair-0.1.0.vsix`

### 9. 如何安装、启动和体验？

```powershell
# 1. 启动后端。CODEIR_PYTHON/CODEIR_CODEX 可使用你自己的路径。
cd F:\IR\IR
$env:CODEIR_PYTHON='/home/three/ir-work/venvs/swerank/bin/python'
$env:CODEIR_CODEX='/mnt/f/Tools/codex-bin/codex.exe'
.\scripts\start_codeir_backend.ps1 -Port 8765

# 2. 安装 VSIX。
& 'D:\Microsoft VS Code\_\bin\code.cmd' --install-extension 'F:\IR\IR\vscode-extension\codeir-intelligent-code-retrieval-repair-0.1.0.vsix' --force

# 3. 在 VS Code 中重载窗口，打开 CodeIR Activity Bar，选择 Workspace。
```

如果 `code` 不在 PATH，使用本机 VS Code 的 `bin\code.cmd` 完整路径。详细 Windows/WSL、Codex、Dense、测试和故障处理配置见根目录 `README.md`。

### 10. 最新 Git commit 是什么？

本报告随最终 Stage 3 提交一起写入版本库。由于报告无法包含自身所在提交的哈希，准确的最新 HEAD 由最终交付回复中的 `git rev-parse HEAD` 结果给出。

### 11. 是否可以进入 3.4 自建展示案例阶段？

可以。3.1–3.3 的主要产品闭环和真实后端/API 验证已经完成。建议 3.4 开始前安排一次短时人工 UI 验收，重点点击项目注册、历史虚拟文档、原生 Diff、SSE 实时任务线以及最终 VSIX 内的应用/撤销流程。
