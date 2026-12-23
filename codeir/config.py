"""Runtime configuration for the local CodeIR service."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path


DEFAULT_DENSE_MODEL = "Salesforce/SweRankEmbed-Small"
DISABLED_VALUES = {"off", "none", "disabled", "false", "0"}


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    host: str = field(default_factory=lambda: os.environ.get("CODEIR_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("CODEIR_PORT", "8765")))
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("CODEIR_DATA_DIR", "~/.codeir")).expanduser()
    )
    api_token: str = field(default_factory=lambda: os.environ.get("CODEIR_API_TOKEN", ""))
    codex_path: str = field(
        default_factory=lambda: os.environ.get("CODEIR_CODEX")
        or shutil.which("codex")
        or shutil.which("codex.exe")
        or "codex"
    )
    codex_model: str = field(
        default_factory=lambda: os.environ.get("CODEIR_CODEX_MODEL", "gpt-6-sol")
    )
    reasoning_effort: str = field(
        default_factory=lambda: os.environ.get("CODEIR_REASONING_EFFORT", "medium")
    )
    dense_model: str = field(default_factory=lambda: os.environ.get("CODEIR_DENSE_MODEL", ""))
    test_python_path: str = field(
        default_factory=lambda: (
            os.environ.get("CODEIR_TEST_PYTHON")
            or os.environ.get("CODEIR_PYTHON")
            or sys.executable
        )
    )
    windows_work_root: str = field(
        default_factory=lambda: os.environ.get("CODEIR_WINDOWS_WORK_ROOT", "")
    )
    dense_batch_size: int = field(
        default_factory=lambda: int(os.environ.get("CODEIR_DENSE_BATCH_SIZE", "24"))
    )
    require_trust_header: bool = field(
        default_factory=lambda: _bool("CODEIR_REQUIRE_TRUST_HEADER", True)
    )
    max_file_bytes: int = field(
        default_factory=lambda: int(os.environ.get("CODEIR_MAX_FILE_BYTES", str(2 * 1024 * 1024)))
    )
    max_index_files: int = field(
        default_factory=lambda: int(os.environ.get("CODEIR_MAX_INDEX_FILES", "20000"))
    )
    codex_soft_timeout: int = field(
        default_factory=lambda: int(os.environ.get("CODEIR_CODEX_SOFT_TIMEOUT", "480"))
    )
    codex_hard_timeout: int = field(
        default_factory=lambda: int(os.environ.get("CODEIR_CODEX_HARD_TIMEOUT", "600"))
    )

    @property
    def projects_dir(self) -> Path:
        return self.data_dir / "projects"

    @property
    def indexes_dir(self) -> Path:
        return self.data_dir / "indexes"

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.projects_dir, self.indexes_dir, self.jobs_dir, self.cache_dir):
            path.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.data_dir, 0o700)
        except OSError:
            pass

    def resolved_windows_work_root(self) -> Path | None:
        """A Windows-visible directory for isolated workspaces used by a Windows Codex binary.

        A native (Linux) Codex build can work inside the Linux filesystem. A Windows
        codex.exe cannot: its shell helper fails when the working directory is a WSL-only
        path or a UNC share. In that case the repair workspace must live on a mounted
        Windows drive. CODEIR_WINDOWS_WORK_ROOT wins when set; otherwise the Windows
        %LOCALAPPDATA% folder is discovered and translated with wslpath.
        """
        if self.windows_work_root:
            return Path(self.windows_work_root).expanduser()
        translated = _windows_local_appdata()
        if translated is None:
            return None
        return translated / "CodeIR" / "jobs"

    def resolved_dense_model(self) -> str | None:
        """Return the configured encoder or the public on-demand model id.

        The model weights are not redistributed with CodeIR. Sentence Transformers
        downloads them into the user's Hugging Face cache on the first dense index.
        Set ``CODEIR_DENSE_MODEL=off`` to require lexical-only operation.
        """
        configured = self.dense_model.strip()
        if configured.lower() in DISABLED_VALUES:
            return None
        return configured or DEFAULT_DENSE_MODEL


def _windows_local_appdata() -> Path | None:
    if not shutil.which("cmd.exe") or not shutil.which("wslpath"):
        return None
    try:
        proc = subprocess.run(
            ["cmd.exe", "/c", "echo", "%LOCALAPPDATA%"],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    windows_path = proc.stdout.strip()
    if proc.returncode != 0 or not windows_path or windows_path.startswith("%"):
        return None
    try:
        converted = subprocess.run(
            ["wslpath", "-u", windows_path], capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    unix_path = converted.stdout.strip()
    if converted.returncode != 0 or not unix_path:
        return None
    return Path(unix_path)


settings = Settings()
