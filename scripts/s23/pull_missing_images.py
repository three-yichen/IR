from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path("/mnt/f/IR/IR")
LOG_ROOT = Path("/home/three/ir-work/s23/image-pull-logs")
REGISTRY = "docker.1ms.run"


def image_name(qid: str) -> str:
    return f"{REGISTRY}/swebench/sweb.eval.x86_64.{qid.replace('__', '_1776_')}:latest"


def main() -> None:
    sample = json.loads((ROOT / "results/s23/sample.json").read_text())
    groups = sys.argv[1:] or ["development_candidates"]
    LOG_ROOT.mkdir(parents=True, exist_ok=True)
    for group in groups:
        for case in sample[group]:
            qid = case["case_id"]
            image = image_name(qid)
            if subprocess.run(
                ["docker", "image", "inspect", image], capture_output=True
            ).returncode == 0:
                print(qid, "already-present", flush=True)
                continue
            print(qid, "pull-start", time.strftime("%FT%T%z"), flush=True)
            # Docker progress bars use carriage returns and can remain hidden
            # in a file for many minutes. Capture only the stream's tail so the
            # launch log exposes progress without unbounded disk growth.
            with (LOG_ROOT / f"{qid}.pull.log").open("w") as log:
                proc = subprocess.Popen(
                    ["docker", "pull", image], stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, bufsize=1,
                )
                tail = []
                assert proc.stdout is not None
                for line in proc.stdout:
                    log.write(line)
                    log.flush()
                    clean = line.replace("\r", "\n").strip()
                    if clean:
                        tail.append(clean)
                        tail = tail[-6:]
                    if clean and any(token in clean for token in (
                            "Downloading", "Extracting", "Pull complete",
                            "Digest:", "Status:", "error")):
                        print(qid, clean, flush=True)
                proc.wait()
            print(qid, "pull-status", proc.returncode, flush=True)
            if proc.returncode != 0:
                print(qid, "last-output", " | ".join(tail), flush=True)


if __name__ == "__main__":
    main()
