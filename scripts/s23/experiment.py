"""Stage 2.3 experiment primitives shared by the runner and its unit tests."""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path


S23_A = "S23-A"
S23_B = "S23-B"
S23_C = "S23-C"
S23_D = "S23-D"
S23_E = "S23-E"
S23_F = "S23-F"
S23_G = "S23-G"
S23_D_PLUS = "S23-D+"
ARMS = (S23_A, S23_B, S23_C, S23_D, S23_E, S23_F, S23_G, S23_D_PLUS)


@dataclass(frozen=True)
class ArmDefinition:
    name: str
    retrieval: str | None
    failure_feedback: bool
    supplemental_retrieval: str
    context_optimized: bool


ARM_DEFINITIONS = {
    S23_A: ArmDefinition(S23_A, None, True, "never", True),
    S23_B: ArmDefinition(S23_B, "file", True, "never", True),
    S23_C: ArmDefinition(S23_C, "function", True, "never", True),
    S23_D: ArmDefinition(S23_D, "function", True, "adaptive", True),
    S23_E: ArmDefinition(S23_E, "function", True, "never", True),
    S23_F: ArmDefinition(S23_F, "function", True, "fixed", True),
    S23_G: ArmDefinition(S23_G, "function", True, "adaptive", False),
    # D+ is an additive, lightweight variant. The original 110-Arm definitions
    # and results remain unchanged; D+ reuses the same retrieval and test stack.
    S23_D_PLUS: ArmDefinition(S23_D_PLUS, "function", True, "selective", True),
}


def definitions() -> dict[str, dict]:
    return {name: asdict(value) for name, value in ARM_DEFINITIONS.items()}


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Concurrent arms may publish different manifests to the same directory.
    # A fixed ".tmp" name lets one writer replace another writer's temporary
    # file before it can be renamed, which previously produced false
    # infrastructure failures in otherwise valid arms.
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp"
    )
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def canonical_sha256(value: object) -> str:
    import hashlib
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
