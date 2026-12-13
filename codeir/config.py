"""Runtime configuration for the local CodeIR service."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path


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

    def resolved_dense_model(self) -> str | None:
        """Return a configured model; only auto-detect known local assets."""
        if self.dense_model:
            return self.dense_model
        candidates = [
            Path("/home/three/ir-work/models/SweRankEmbed-Small"),
        ]
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
        return None


settings = Settings()
