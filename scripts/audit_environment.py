#!/usr/bin/env python3
"""Read-only environment report for experiment records."""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import subprocess
import sys


def main() -> None:
    print(f"python={sys.executable}")
    print(f"python_version={sys.version.split()[0]}")
    print(f"platform={platform.platform()}")
    print(f"cpu_count={os.cpu_count()}")
    print(f"nvidia_smi={shutil.which('nvidia-smi') or 'not_found'}")
    for module_name in ("torch", "transformers", "sentence_transformers", "vllm", "datasets", "swebench"):
        spec = importlib.util.find_spec(module_name)
        print(f"module.{module_name}={'present' if spec else 'absent'}")
    if shutil.which("nvidia-smi"):
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,name,memory.total,memory.used,memory.free", "--format=csv"],
            check=False,
            capture_output=True,
            text=True,
        )
        print(result.stdout.strip())


if __name__ == "__main__":
    main()
