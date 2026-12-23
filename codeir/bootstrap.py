"""Create and verify an isolated CodeIR Python runtime.

This module uses only the Python standard library so it can run before any
CodeIR dependency is installed. The VS Code extension and Quick Start scripts
invoke it with the user's system Python.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import venv
from datetime import datetime, timezone
from pathlib import Path


MIN_PYTHON = (3, 11)
CORE_MODULES = ("fastapi", "uvicorn", "pydantic", "numpy", "networkx")
DENSE_MODULES = ("sentence_transformers", "torch", "transformers", "einops", "safetensors")


def _venv_python(runtime_dir: Path) -> Path:
    if os.name == "nt":
        return runtime_dir / "venv" / "Scripts" / "python.exe"
    return runtime_dir / "venv" / "bin" / "python"


def _version() -> tuple[int, int]:
    return sys.version_info.major, sys.version_info.minor


def _module_check(python: str | Path, modules: tuple[str, ...]) -> dict[str, bool]:
    code = (
        "import importlib.util, json, sys; "
        "mods=json.loads(sys.argv[1]); "
        "print(json.dumps({m: importlib.util.find_spec(m) is not None for m in mods}))"
    )
    proc = subprocess.run(
        [str(python), "-c", code, json.dumps(list(modules))],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode != 0:
        return {name: False for name in modules}
    try:
        payload = json.loads(proc.stdout.strip() or "{}")
    except json.JSONDecodeError:
        payload = {}
    return {name: bool(payload.get(name)) for name in modules}


def _run(command: list[str], *, cwd: Path | None = None) -> None:
    print("+ " + " ".join(command), flush=True)
    env = dict(os.environ)
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    subprocess.run(command, cwd=str(cwd) if cwd else None, env=env, check=True)


def check_runtime(python: str | Path, *, require_dense: bool = False) -> dict:
    core = _module_check(python, CORE_MODULES)
    dense = _module_check(python, DENSE_MODULES)
    result = {
        "python": str(python),
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "core_modules": core,
        "dense_modules": dense,
        "core_ready": all(core.values()),
        "dense_ready": all(dense.values()),
        "ready": all(core.values()) and (not require_dense or all(dense.values())),
    }
    return result


def install_runtime(
    backend_dir: Path,
    runtime_dir: Path,
    *,
    core_only: bool = False,
) -> dict:
    if _version() < MIN_PYTHON:
        required = ".".join(str(part) for part in MIN_PYTHON)
        raise RuntimeError(f"Python {required}+ is required; found {sys.version.split()[0]}")
    requirements = backend_dir / "requirements.txt"
    dense_requirements = backend_dir / "requirements-dense.txt"
    if not requirements.is_file():
        raise RuntimeError(f"Missing package manifest: {requirements}")

    runtime_dir.mkdir(parents=True, exist_ok=True)
    venv_dir = runtime_dir / "venv"
    python = _venv_python(runtime_dir)
    if not python.exists():
        _run([sys.executable, "-m", "venv", str(venv_dir)])
    if not python.exists():
        raise RuntimeError(f"Virtual environment was not created at {venv_dir}")

    _run([str(python), "-m", "pip", "install", "-r", str(requirements)])
    if not core_only:
        if not dense_requirements.is_file():
            raise RuntimeError(f"Missing dense package manifest: {dense_requirements}")
        # PyPI's Linux torch wheel pulls multi-GB CUDA packages. CodeIR runs the
        # encoder on CPU, so install the official CPU wheel first for a portable
        # and much smaller first-use environment.
        _run([
            str(python), "-m", "pip", "install",
            "--only-binary=:all:", "--index-url", "https://download.pytorch.org/whl/cpu",
            "torch>=2.2,<3",
        ])
        _run([str(python), "-m", "pip", "install", "-r", str(dense_requirements)])

    status = check_runtime(python, require_dense=not core_only)
    payload = {
        **status,
        "backend_dir": str(backend_dir),
        "runtime_dir": str(runtime_dir),
        "core_only": core_only,
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    (runtime_dir / "runtime.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if not status["ready"]:
        raise RuntimeError("Dependency verification failed: " + json.dumps(status, ensure_ascii=False))
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare an isolated CodeIR runtime")
    parser.add_argument("--backend-dir", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--runtime-dir", type=Path, default=Path.home() / ".codeir" / "runtime")
    parser.add_argument("--install", action="store_true", help="Create a venv and install requirements")
    parser.add_argument("--check", action="store_true", help="Verify the current interpreter")
    parser.add_argument("--core-only", action="store_true", help="Skip optional dense dependencies")
    parser.add_argument("--dense", action="store_true", help="Require dense dependencies during checks")
    args = parser.parse_args()

    try:
        if args.install:
            payload = install_runtime(args.backend_dir, args.runtime_dir, core_only=args.core_only)
        else:
            payload = check_runtime(sys.executable, require_dense=args.dense)
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0 if payload.get("ready") else 1
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(json.dumps({"ready": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
