"""Acceptance test for a freshly extracted CodeIR QuickStart and VSIX.

The test uses a temporary directory and a new virtual environment. It starts the
backend, clones OrderFlow, builds an offline lexical/structural index, executes a
D+ search, and verifies that Codex detection is exposed. It never invokes Codex
or starts a repair task.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def request(base: str, path: str, payload: dict | None = None) -> dict | list:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        base + path,
        data=data,
        headers={
            "Content-Type": "application/json",
            "X-CodeIR-Workspace-Trusted": "true",
        },
        method="GET" if payload is None else "POST",
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for_json(base: str, path: str, timeout: float = 60) -> dict:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        try:
            return request(base, path)  # type: ignore[return-value]
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            time.sleep(0.3)
    raise RuntimeError(f"Backend did not become ready: {last_error}")


def verify_vsix(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        required = {
            "extension/package.json",
            "extension/dist/extension.js",
            "extension/resources/backend/codeir/server.py",
            "extension/resources/backend/requirements.txt",
        }
        missing = sorted(required - names)
        if missing:
            raise RuntimeError("VSIX missing required files: " + ", ".join(missing))
        package = json.loads(archive.read("extension/package.json"))
        return {
            "entries": len(names),
            "name": package.get("name"),
            "display_name": package.get("displayName"),
            "version": package.get("version"),
            "bundled_backend_files": sum("/resources/backend/" in name for name in names),
        }


def install_quickstart(quickstart: Path, runtime: Path, example: Path, *, include_dense: bool) -> None:
    scripts = quickstart / "scripts"
    if os.name == "nt":
        powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
        if not powershell:
            raise RuntimeError("PowerShell is required for the Windows installer")
        command = [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(scripts / "install-codeir.ps1")]
        if not include_dense:
            command.append("-CoreOnly")
        command.extend(["-InitOrderFlow", "-RuntimeDir", str(runtime), "-ExampleDir", str(example)])
        subprocess.run(command, check=True)
    else:
        command = [
            "bash", str(scripts / "install-codeir.sh"), "--init-orderflow",
            "--runtime-dir", str(runtime), "--example-dir", str(example),
        ]
        if not include_dense:
            command.insert(3, "--core-only")
        subprocess.run(command, check=True)


def runtime_python(runtime: Path) -> Path:
    candidate = runtime / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not candidate.is_file():
        raise RuntimeError(f"Installed runtime interpreter is missing: {candidate}")
    return candidate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quickstart", type=Path, default=ROOT / "dist/release/CodeIR-QuickStart.zip")
    parser.add_argument("--vsix", type=Path, default=ROOT / "dist/release/CodeIR-v0.2.0.vsix")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--include-dense", action="store_true", help="Install optional Dense Python dependencies")
    args = parser.parse_args()
    quickstart_zip = args.quickstart.resolve()
    vsix = args.vsix.resolve()
    summary: dict = {"platform": platform.platform(), "vsix": verify_vsix(vsix)}

    with tempfile.TemporaryDirectory(prefix="codeir-release-accept-") as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(quickstart_zip) as archive:
            archive.extractall(root)
        quickstart = root / "CodeIR-QuickStart"
        runtime = root / "runtime"
        project = root / "OrderFlow-Demo"
        install_quickstart(quickstart, runtime, project, include_dense=args.include_dense)
        python = runtime_python(runtime)
        prefix_check = subprocess.run(
            [str(python), "-c", "import sys; print(sys.prefix)"], capture_output=True,
            text=True, check=True,
        ).stdout.strip()
        if Path(prefix_check).resolve() != (runtime / "venv").resolve():
            raise RuntimeError("Backend dependencies are not isolated in the temporary venv")

        commit_count = subprocess.run(
            ["git", "-C", str(project), "rev-list", "--count", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        if commit_count != "3":
            raise RuntimeError(f"OrderFlow should have three commits, found {commit_count}")

        port = free_port()
        base = f"http://127.0.0.1:{port}"
        env = dict(os.environ)
        backend = quickstart / "backend"
        env["PYTHONPATH"] = str(backend)
        env["CODEIR_DATA_DIR"] = str(root / "data")
        env["CODEIR_DENSE_MODEL"] = "off"
        process = subprocess.Popen(
            [str(python), "-m", "codeir.server", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(backend), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        try:
            health = wait_for_json(base, "/api/health")
            diagnostics = request(base, "/api/diagnostics")
            project_record = request(base, "/api/projects/register", {"path": str(project)})
            project_id = str(project_record["project_id"])
            request(base, f"/api/projects/{project_id}/index", {
                "revision": "HEAD", "include_dense": False, "force": False,
            })
            deadline = time.monotonic() + 120
            status: dict = {}
            while time.monotonic() < deadline:
                status = request(base, f"/api/projects/{project_id}/index/status?revision=HEAD")  # type: ignore[assignment]
                if status.get("status") in {"ready", "error", "missing"}:
                    break
                time.sleep(0.4)
            if status.get("status") != "ready":
                raise RuntimeError(f"HEAD indexing did not complete: {status}")

            issue = (quickstart / "examples" / "orderflow" / "issue.md").read_text(encoding="utf-8")
            search = request(base, "/api/search", {
                "project_id": project_id, "query": issue, "method": "D+",
                "revision": "HEAD", "top_k": 10, "include_functions": True,
                "context_budget_tokens": 5000,
            })
            functions = search.get("functions", [])
            top_names = [str(item.get("qualified_name", "")) for item in functions[:10]]
            if not any("InventoryService.release_reservation" in name for name in top_names):
                raise RuntimeError(f"Expected OrderFlow function was not retrieved: {top_names}")
            raw_codex = diagnostics.get("codex") if isinstance(diagnostics.get("codex"), dict) else {}
            codex_detection = {
                key: raw_codex.get(key)
                for key in ("available", "version", "windows_binary", "workspace_path_mode", "wslpath_available")
                if key in raw_codex
            }
            summary.update({
                "backend_started": True,
                "backend_version": health.get("version"),
                "isolated_venv": True,
                "dense_dependencies_installed": args.include_dense,
                "git_detected": bool(diagnostics.get("git")),
                "codex_detection": codex_detection,
                "dense_status": diagnostics.get("dense"),
                "orderflow_commits": int(commit_count),
                "index_status": status.get("status"),
                "retrieval_method": search.get("method"),
                "retrieval_top_functions": top_names,
                "repair_invoked": False,
                "ok": True,
            })
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()

    payload = json.dumps(summary, indent=2, ensure_ascii=False)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
