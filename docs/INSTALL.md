# CodeIR installation and configuration

CodeIR consists of a VS Code extension and a local Python backend. The released
VSIX bundles the backend source. Dense dependencies and model weights are kept
outside the VSIX, and Codex is always supplied by the user.

## 1. Install the extension

Requirements:

- VS Code 1.95 or newer;
- Python 3.11 or newer for the backend runtime;
- Git for opening and versioning user projects;
- the Codex CLI, installed and signed in with your own account, before starting a repair.

Download `CodeIR-v0.2.0.vsix` from the GitHub Release and install it with
**Extensions → … → Install from VSIX**. From a terminal, the equivalent command is:

```bash
code --install-extension CodeIR-v0.2.0.vsix
```

Reload VS Code and open the **CodeIR** activity-bar view.

## 2. Automatic runtime setup from the extension

Open a Python Git project, trust the workspace, and select **Install dependencies
& connect** in the Local runtime card. CodeIR then:

1. finds Python 3.11+ on the local host;
2. creates an isolated environment at `~/.codeir/runtime/venv`;
3. installs `requirements.txt` and, by default, the CPU PyTorch wheel plus
   `requirements-dense.txt`;
4. starts the backend on `127.0.0.1:8765`;
5. reports Python, Git, Codex and Dense availability in the runtime card.

Disable `codeir.runtime.installDenseDependencies` before this step to skip
PyTorch and Sentence Transformers for a lexical/structural installation. Dense
retrieval is optional; BM25 and structural signals continue when it is missing.

No API key is requested by the installer. If Codex is not detected, install the
CLI separately and verify your own login:

```bash
codex --version
codex login status
```

Set `codeir.codex.path` only when the executable is not found on `PATH`.

## 3. Portable Quick Start archive

Download `CodeIR-QuickStart.zip` from the same Release. It contains the backend
source, both requirements manifests, isolated-runtime installers, launch scripts
and a three-commit OrderFlow Git bundle.

### Windows PowerShell

```powershell
Expand-Archive .\CodeIR-QuickStart.zip -DestinationPath .\CodeIR-QuickStart
.\CodeIR-QuickStart\scripts\install-codeir.ps1 -InitOrderFlow
.\CodeIR-QuickStart\scripts\start-codeir.ps1
```

### Linux or macOS

```bash
unzip CodeIR-QuickStart.zip
chmod +x CodeIR-QuickStart/scripts/*.sh
./CodeIR-QuickStart/scripts/install-codeir.sh --init-orderflow
./CodeIR-QuickStart/scripts/start-codeir.sh
```

Add `-CoreOnly` to the PowerShell installer or `--core-only` to the shell
installer to omit Dense dependencies. The OrderFlow repository is cloned to
`~/CodeIR-Projects/OrderFlow-Demo` by default. Open that Git repository as the
VS Code folder.

The Quick Start scripts create `~/.codeir/runtime/venv`. Set
`CODEIR_RUNTIME_DIR` before running them to choose another location. The VS Code
extension uses the default location automatically.

### WSL

When VS Code uses Remote-WSL, run the Quick Start shell installer inside WSL and
leave `codeir.backend.transport` at `auto`. The extension runs directly inside
the WSL extension host.

For a Windows VS Code window that should launch the backend in WSL, set
`codeir.backend.transport` to `wsl`. Windows drive paths are translated to
`/mnt/<drive>/...`; the isolated runtime is created in the WSL user's home.

## 4. Dense encoder and caches

The default encoder id is `Salesforce/SweRankEmbed-Small`. The model weights are
not redistributed by CodeIR. On the first Dense index, Sentence Transformers
downloads the configured model to the standard Hugging Face cache. Set
`codeir.dense.model` to a valid local path for offline use, or to `off` to force
lexical-only operation. The public model remains subject to its upstream license.

CodeIR stores projects, indexes, patches and logs under the backend data directory
(`~/.codeir` by default). Paths, API tokens, model caches and task workspaces are
local and are excluded from source control.

## 5. Recommended settings

Most installations need no settings. Optional values include:

| Setting | Purpose |
|---|---|
| `codeir.backend.url` | Local backend URL; default `http://127.0.0.1:8765` |
| `codeir.backend.transport` | `auto`/`direct`, or explicit `wsl` |
| `codeir.backend.dataDir` | Alternative backend data directory |
| `codeir.codex.path` | Codex executable when it is not on `PATH` |
| `codeir.dense.model` | Model id, local path, or `off` |
| `codeir.runtime.installDenseDependencies` | Include optional Dense Python packages |
| `codeir.test.command` | Default test command with `{python}`, `{targets}`, `{regression}` placeholders |

## 6. Verification and troubleshooting

Once connected, open the backend documentation at `http://127.0.0.1:8765/docs`
or query:

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/health
Invoke-RestMethod http://127.0.0.1:8765/api/diagnostics
```

| Symptom | Action |
|---|---|
| Python is not found | Install Python 3.11+, reopen VS Code, or set `codeir.backend.pythonPath` to the system Python used to create the venv |
| Dependency installation fails | Open **CodeIR Backend** output and inspect the failing pip step. On Debian/Ubuntu install the `python3-venv` package if `venv` creation fails |
| Backend stays offline | Select **Reconnect**, then inspect **CodeIR: Show Backend Logs** and `/api/health` |
| Codex is not detected | Install the Codex CLI, run `codex login status`, and set `codeir.codex.path` if necessary |
| Dense is unavailable | Verify `sentence-transformers` and `torch`; lexical and structural retrieval still work. Set a local model path for offline use |
| WSL path is not accepted | Use `codeir.backend.transport: "wsl"`; choose `direct` inside Remote-WSL |
| Patch cannot be applied | Refresh the repository or choose the matching revision. The backend refuses to overwrite conflicting user changes |
| Usage is missing | The UI reports **token usage unavailable**; it never substitutes zero or an estimate |

CodeIR does not provide Codex credentials and does not publish to the VS Code
Marketplace in the 0.2.0 release.

---

## 中文安装说明

CodeIR 由 VS Code 插件和本地 Python 后端组成。0.2.0 的 VSIX 已内置产品后端源码，不再依赖开发者的 F 盘路径或已有虚拟环境。

1. 安装 VS Code 1.95+、Python 3.11+ 和 Git；修复功能另需用户自行安装并登录 Codex CLI。
2. 从 Release 下载 `CodeIR-v0.2.0.vsix`，在 VS Code 中选择“从 VSIX 安装”。
3. 打开一个 Python Git 项目并信任工作区。在 CodeIR 的 Local runtime 卡片点击“Install dependencies & connect”。插件会创建 `~/.codeir/runtime/venv`、安装依赖、在 `127.0.0.1:8765` 启动后端并检测 Python、Git、Codex 与 Dense 环境。
4. 也可下载 `CodeIR-QuickStart.zip`。Windows 运行 `install-codeir.ps1 -InitOrderFlow`，Linux/macOS 运行 `install-codeir.sh --init-orderflow`。脚本完成后，用对应的 `start-codeir.ps1` 或 `start-codeir.sh` 启动后端。
5. 默认 Dense 模型为 `Salesforce/SweRankEmbed-Small`。模型权重不随安装包分发，首次构建 Dense 索引时按需下载到 Hugging Face 缓存；设置 `codeir.dense.model = off` 可仅用 BM25 与结构检索。
6. API Key、Codex 登录信息、模型缓存、索引和任务日志都保留在本机，不会写入源码仓库。CodeIR 不收集或代管任何凭据。
