"""Extract a verified Git object store from an official SWE-bench image."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(args: list[str], *, timeout: int = 1800) -> subprocess.CompletedProcess:
    proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} failed: {proc.stderr[-1200:]}")
    return proc


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--qid", required=True)
    ap.add_argument("--out-root", default="/home/three/ir-work/s23/image-git")
    args = ap.parse_args()
    output = Path(args.out_root) / args.qid
    container = f"s23-objects-{args.qid}".lower().replace("_", "-")[:60]
    started = time.time()
    subprocess.run(["docker", "rm", "-f", container], capture_output=True)
    run(["docker", "create", "--name", container, args.image])
    try:
        temporary = output.with_name(output.name + ".tmp")
        if temporary.exists():
            shutil.rmtree(temporary)
        temporary.mkdir(parents=True)
        run(["docker", "cp", f"{container}:/testbed/.git", str(temporary / ".git")])
        # Official images may omit HEAD/index metadata even when their object
        # database is intact. The case's authoritative commit is the probe;
        # never treat a missing HEAD file as proof that objects are unusable.
        probe_commit = os.environ.get("S23_IMAGE_COMMIT")
        probe = run(["git", "-C", str(temporary), "cat-file", "-e",
                     f"{probe_commit}^{{commit}}" if probe_commit else "HEAD^{commit}"])
        tree = run(["git", "-C", str(temporary), "rev-parse",
                    f"{probe_commit}^{{tree}}" if probe_commit else "HEAD^{tree}"])
        if output.exists():
            archived = output.with_name(output.name + ".previous-" + str(int(time.time())))
            output.replace(archived)
        temporary.replace(output)
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)
    image = run(["docker", "image", "inspect", args.image, "--format", "{{.Id}}"]).stdout.strip()
    write_json(output / "provenance.json", {
        "qid": args.qid, "image": args.image, "image_id": image,
        "git_head_tree": tree.stdout.strip(), "probe_commit": probe_commit,
        "seconds": round(time.time() - started, 2),
        "source": "official_swebench_testbed_git_objects",
    })
    print(json.dumps({"qid": args.qid, "image_id": image,
                      "git_tree": tree.stdout.strip(), "output": str(output)}, indent=2))


if __name__ == "__main__":
    main()
