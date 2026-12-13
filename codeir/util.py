"""Small, auditable helpers shared by the CodeIR backend."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

_WRITE_LOCK = threading.RLock()
_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s]+"),
    re.compile(r"(?i)(api[_-]?key\s*[=:]\s*)[^\s,]+"),
)


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
    with _WRITE_LOCK:
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n")


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, default=str)
    with _WRITE_LOCK, path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()


def utc_stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def now_iso() -> str:
    return utc_stamp()


def safe_relative_path(path: str) -> str:
    text = path.replace("\\", "/").strip("/")
    if not text or text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        raise ValueError("file path must be repository-relative")
    parts = text.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("unsafe repository-relative path")
    return "/".join(parts)


def redact(value: str) -> str:
    result = value
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(r"\1[redacted]", result)
    return result


def run_command(
    args: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = 120,
    env: dict[str, str] | None = None,
) -> dict:
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, **(env or {})},
        )
        return {
            "command": args,
            "exit_code": proc.returncode,
            "stdout": redact(proc.stdout or ""),
            "stderr": redact(proc.stderr or ""),
            "timed_out": False,
            "seconds": round(time.perf_counter() - started, 3),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "command": args,
            "exit_code": None,
            "stdout": redact(str(exc.stdout or "")),
            "stderr": redact(str(exc.stderr or "")),
            "timed_out": True,
            "seconds": round(time.perf_counter() - started, 3),
        }
    except OSError as exc:
        return {
            "command": args,
            "exit_code": None,
            "stdout": "",
            "stderr": redact(f"{type(exc).__name__}: {exc}"),
            "timed_out": False,
            "seconds": round(time.perf_counter() - started, 3),
        }


def tail(text: str, limit: int = 12000) -> str:
    return text[-limit:] if len(text) > limit else text


def likelihood(value: float) -> float:
    return max(0.0, min(1.0, float(value)))
