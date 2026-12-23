# CodeIR QuickStart

This archive provides a portable local backend for the CodeIR VS Code extension.
It contains the backend source, dependency manifests, one-command installers,
launch scripts and a three-commit OrderFlow demonstration repository bundle.

## 1. Install the isolated backend runtime

Windows PowerShell:

```powershell
.\scripts\install-codeir.ps1 -InitOrderFlow
.\scripts\start-codeir.ps1
```

Linux / macOS:

```bash
chmod +x scripts/*.sh
./scripts/install-codeir.sh --init-orderflow
./scripts/start-codeir.sh
```

The installer creates `~/.codeir/runtime/venv` and installs the core backend and
optional Dense dependencies. Use `-CoreOnly` or `--core-only` for a smaller
lexical/structural installation. The encoder weights are not included: CodeIR
downloads the configured public model to the normal Hugging Face cache on the
first Dense index, or uses BM25/structural fallback when Dense is unavailable.

Install `CodeIR-v0.2.0.vsix` in VS Code 1.95 or newer, open the cloned
`OrderFlow-Demo` folder, grant workspace trust, and open the CodeIR activity-bar
view. The extension discovers the installed runtime and backend automatically.

Install and authenticate the Codex CLI separately. CodeIR only detects the CLI;
it never asks for or stores your API key. Codex uses your own local login.

See `docs/INSTALL.md` for configuration and troubleshooting and
`docs/DEMO_ORDERFLOW.md` for the complete demonstration walkthrough.
