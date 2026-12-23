"""Build the self-contained VSIX and portable QuickStart release assets.

The script stages the product backend inside the VSIX, compiles the TypeScript
extension, packages the installable VSIX, and builds a portable backend/sample
ZIP plus SHA-256 manifests. It does not invoke Codex or run repair experiments.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "vscode-extension"
BACKEND_SCRIPT_DIRS = ("s23", "repair", "feedback")
IGNORED_NAMES = {"__pycache__", ".pytest_cache"}
IGNORED_SUFFIXES = {".pyc", ".pyo"}


def version() -> str:
    return str(json.loads((EXTENSION / "package.json").read_text(encoding="utf-8"))["version"])


def run(command: list[str], *, cwd: Path) -> None:
    print("+ " + " ".join(command), flush=True)
    subprocess.run(command, cwd=str(cwd), check=True)


def is_ignored(path: Path) -> bool:
    return any(part in IGNORED_NAMES for part in path.parts) or path.suffix in IGNORED_SUFFIXES


def copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def copy_product_backend(destination: Path) -> None:
    """Copy only the source needed by the installable product backend."""
    for package in ("codeir", "app"):
        source_root = ROOT / package
        for source in source_root.rglob("*.py"):
            relative = source.relative_to(ROOT)
            if not is_ignored(relative):
                copy_file(source, destination / relative)
    copy_file(ROOT / "scripts" / "__init__.py", destination / "scripts" / "__init__.py")
    for name in BACKEND_SCRIPT_DIRS:
        source_root = ROOT / "scripts" / name
        for source in source_root.glob("*.py"):
            copy_file(source, destination / source.relative_to(ROOT))
    for manifest in ("requirements.txt", "requirements-dense.txt", "LICENSE"):
        copy_file(ROOT / manifest, destination / manifest)


def clean_directory(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def build_vsix(output: Path) -> None:
    staged = EXTENSION / "resources" / "backend"
    clean_directory(staged)
    try:
        copy_product_backend(staged)
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            raise RuntimeError("npm was not found on PATH")
        run([npm, "run", "compile"], cwd=EXTENSION)
        executable_name = "vsce.cmd" if os.name == "nt" else "vsce"
        vsce = EXTENSION / "node_modules" / ".bin" / executable_name
        if not vsce.exists():
            raise RuntimeError(f"vsce is not installed at {vsce}; run npm install first")
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            output.unlink()
        run([
            str(vsce), "package", "--no-dependencies", "--allow-missing-repository",
            "--out", str(output),
        ], cwd=EXTENSION)
    finally:
        shutil.rmtree(staged, ignore_errors=True)
        resources = EXTENSION / "resources"
        if resources.exists() and not any(resources.iterdir()):
            resources.rmdir()
    verify_vsix(output)


def verify_vsix(path: Path) -> None:
    required = {
        "extension/package.json",
        "extension/dist/extension.js",
        "extension/media/main.js",
        "extension/media/icon.svg",
        "extension/resources/backend/codeir/server.py",
        "extension/resources/backend/codeir/bootstrap.py",
        "extension/resources/backend/requirements.txt",
        "extension/resources/backend/requirements-dense.txt",
    }
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        missing = sorted(required - names)
        if missing:
            raise RuntimeError("VSIX is incomplete; missing: " + ", ".join(missing))
        package = json.loads(archive.read("extension/package.json").decode("utf-8"))
        if package.get("version") != version():
            raise RuntimeError("VSIX package.json version mismatch")


def copy_quickstart_tree(stage: Path) -> None:
    backend = stage / "backend"
    copy_product_backend(backend)
    quick = ROOT / "packaging" / "quickstart"
    for name in (
        "install-codeir.ps1", "install-codeir.sh", "start-codeir.ps1",
        "start-codeir.sh", "init-orderflow.ps1", "init-orderflow.sh",
    ):
        copy_file(quick / name, stage / "scripts" / name)
    copy_file(quick / "README.md", stage / "README.md")
    copy_file(ROOT / "LICENSE", stage / "LICENSE")
    for name in ("INSTALL.md", "DEMO_ORDERFLOW.md"):
        copy_file(ROOT / "docs" / name, stage / "docs" / name)

    examples = stage / "examples"
    bundle = ROOT / "examples" / "orderflow-demo.bundle"
    if not bundle.is_file():
        raise RuntimeError(f"Missing OrderFlow bundle: {bundle}")
    copy_file(bundle, examples / "orderflow-demo.bundle")
    case = ROOT / "test_cases" / "codeir_orderflow_demo"
    copy_file(case / "issue.md", examples / "orderflow" / "issue.md")
    for source in (case / "reference").glob("*"):
        copy_file(source, examples / "orderflow" / "reference" / source.name)


def zip_tree(source: Path, output: Path, root_name: str) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(source).as_posix()
            info = zipfile.ZipInfo(f"{root_name}/{relative}")
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if path.suffix in {".sh", ".bundle"} else 0o644) << 16
            archive.writestr(info, path.read_bytes())


def build_quickstart(output: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="codeir-quickstart-") as temporary:
        stage = Path(temporary) / "CodeIR-QuickStart"
        stage.mkdir()
        copy_quickstart_tree(stage)
        zip_tree(stage, output, "CodeIR-QuickStart")
    with zipfile.ZipFile(output) as archive:
        required = {
            "CodeIR-QuickStart/backend/codeir/server.py",
            "CodeIR-QuickStart/backend/codeir/bootstrap.py",
            "CodeIR-QuickStart/scripts/install-codeir.ps1",
            "CodeIR-QuickStart/scripts/install-codeir.sh",
            "CodeIR-QuickStart/examples/orderflow-demo.bundle",
        }
        missing = sorted(required - set(archive.namelist()))
        if missing:
            raise RuntimeError("QuickStart ZIP is incomplete; missing: " + ", ".join(missing))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist" / "release")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    extension_version = version()
    vsix = output / f"CodeIR-v{extension_version}.vsix"
    quickstart = output / "CodeIR-QuickStart.zip"
    build_vsix(vsix)
    build_quickstart(quickstart)
    checksums = [
        f"{sha256(vsix)}  {vsix.name}",
        f"{sha256(quickstart)}  {quickstart.name}",
    ]
    (output / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    for line in checksums:
        print(line)
    print(f"VSIX:       {vsix} ({vsix.stat().st_size} bytes)")
    print(f"QuickStart: {quickstart} ({quickstart.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
