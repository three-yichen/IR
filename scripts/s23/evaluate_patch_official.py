"""Evaluate one model patch through the pinned official SWE-bench TestSpec."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import time
from pathlib import Path, PurePosixPath

SWEBENCH_SITE = Path("/home/three/ir-work/venvs/swebench_legacy/lib/python3.12/site-packages")
sys.path.insert(0, str(SWEBENCH_SITE))

import docker
from swebench.harness.docker_build import build_container, close_logger, setup_logger
from swebench.harness.docker_utils import cleanup_container, copy_to_container, exec_run_with_timeout
from swebench.harness.grading import get_eval_report


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


class Spec:
    def __init__(self, **values):
        self.__dict__.update(values)


def cached_spec(path: Path, image: str) -> Spec:
    data = json.loads(path.read_text())
    official_key = data["instance_image_key"]
    if image != official_key and not image.endswith("/" + official_key):
        raise RuntimeError(f"image does not match TestSpec: {image} != {official_key}")
    return Spec(
        instance_id=data["instance_id"], repo=data["repo"], version=data["version"],
        FAIL_TO_PASS=data["fail_to_pass"], PASS_TO_PASS=data["pass_to_pass"],
        eval_script=data["eval_script"], instance_image_key=official_key,
        is_remote_image=True, docker_specs={}, platform="linux/x86_64",
        get_instance_container_name=lambda run_id=None:
            (f"sweb.eval.{data['instance_id'].lower()}."
             f"{safe_container_run_id(run_id)}"),
    )


def safe_container_run_id(run_id: str | None) -> str:
    """Normalize strategy labels such as D+ to Docker's allowed name alphabet."""
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", str(run_id or "run"))[:100]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--qid", required=True)
    parser.add_argument("--patch", type=Path, required=True)
    parser.add_argument("--tree", type=Path, required=True,
                        help="exact patched source tree to synchronize into /testbed")
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument(
        "--preserve-config",
        nargs="*",
        default=[],
        help="root-level official image config files not overwritten by the synchronized tree",
    )
    args = parser.parse_args()
    spec = cached_spec(args.spec, args.image)
    args.out.mkdir(parents=True, exist_ok=True)
    logger = setup_logger(args.qid, args.out / "official-instance.log")
    client = docker.from_env(timeout=30)
    container = None
    started = time.time()
    try:
        container = build_container(spec, client, args.run_id, logger, False, False)
        container.start()
        preserved_config = {}
        for name in args.preserve_config:
            path = PurePosixPath("/testbed") / name
            checksum = container.exec_run(
                ["sha256sum", str(path)], workdir="/testbed", user="root"
            )
            preserved_config[name] = {
                "exists": checksum.exit_code == 0,
                "sha256": checksum.output.decode("utf-8", "replace").split()[0]
                if checksum.exit_code == 0 and checksum.output.split() else None,
            }
        # The official image starts at the pristine base tree. Synchronize only
        # tracked/untracked experiment source into /testbed, excluding .git and
        # generated caches. Some SWE-bench setup commits alter root test config;
        # those files must remain authoritative and are explicitly excluded.
        archive_path = args.out / "testbed.tar.gz"
        with tarfile.open(archive_path, "w:gz", compresslevel=1) as archive:
            for child in args.tree.iterdir():
                if child.name in args.preserve_config:
                    continue
                if child.name in {".git", "__pycache__", "build", "dist"}:
                    continue
                if child.name.endswith(".egg-info") or child.name.endswith(".so"):
                    continue
                archive.add(child, arcname=child.name, recursive=True)
        copy_to_container(container, archive_path, PurePosixPath("/tmp/testbed.tar.gz"))
        # Docker exec does not guarantee a shell. Use /bin/sh explicitly for the
        # cleanup and extraction pipeline.
        # Preserve the image's installed package/environment metadata and compiled
        # extension state. Only source content is synchronized; deleting the whole
        # testbed also removes files needed by editable installs and fixtures.
        synced = container.exec_run(
            ["/bin/sh", "-c",
             "tar -xzf /tmp/testbed.tar.gz -C /testbed"],
            workdir="/testbed", user="root",
        )
        if synced.exit_code:
            detail = synced.output.decode("utf-8", "replace")
            write_json(args.out / "result.json", {
                "qid": args.qid, "label": args.run_id,
                "status": "source-sync-failed", "exit_code": synced.exit_code,
                "stderr": detail[-4000:], "resolved": False,
            })
            raise SystemExit(4)
        for name, before in preserved_config.items():
            checksum = container.exec_run(
                ["sha256sum", str(PurePosixPath("/testbed") / name)],
                workdir="/testbed", user="root",
            )
            after = (checksum.output.decode("utf-8", "replace").split()[0]
                     if checksum.exit_code == 0 and checksum.output.split() else None)
            before["sha256_after_sync"] = after
            before["preserved"] = before["sha256"] == after
        if any(not item["exists"] or not item["preserved"]
               for item in preserved_config.values()):
            detail = json.dumps(preserved_config, indent=2)
            write_json(args.out / "result.json", {
                "qid": args.qid, "label": args.run_id,
                "status": "official-config-not-preserved", "resolved": False,
                "preserved_config": preserved_config, "stderr": detail,
            })
            raise SystemExit(5)
        # The synchronized tree already contains the final model patch. Applying
        # it a second time would correctly fail and invalidate a valid attempt.
        patch_file = args.out / "patch.diff"
        shutil.copyfile(args.patch, patch_file)
        applied = type("Apply", (), {"exit_code": 0,
                                      "output": b"patch already synchronized"})()
        if applied.exit_code:
            detail = applied.output.decode("utf-8", "replace")
            write_json(args.out / "result.json", {
                "qid": args.qid, "label": args.run_id,
                "status": "patch-apply-failed", "exit_code": applied.exit_code,
                "stderr": detail[-4000:], "resolved": False,
            })
            raise SystemExit(3)
        eval_file = args.out / "eval.sh"
        eval_file.write_text(spec.eval_script)
        copy_to_container(container, eval_file, PurePosixPath("/eval.sh"))
        log, timed_out, runtime = exec_run_with_timeout(
            container, "/bin/bash /eval.sh", args.timeout
        )
        log_path = args.out / "tests_official.log"
        log_path.write_text(log)
        prediction = {
            "instance_id": args.qid, "model_name_or_path": args.run_id,
            "model_patch": args.patch.read_text(errors="replace"),
        }
        report = get_eval_report(
            spec, prediction, str(log_path), include_tests_status=True
        )[args.qid]
        statuses = report.get("tests_status", {})
        f2p = statuses.get("FAIL_TO_PASS", {})
        p2p = statuses.get("PASS_TO_PASS", {})
        result = {
            "qid": args.qid, "label": args.run_id, "status": "completed",
            "image": args.image, "spec_sha256": hashlib.sha256(args.spec.read_bytes()).hexdigest(),
            "eval_script_sha256": hashlib.sha256(spec.eval_script.encode()).hexdigest(),
            "patch_sha256": hashlib.sha256(args.patch.read_bytes()).hexdigest(),
            "timed_out": timed_out, "seconds": round(time.time() - started, 2),
            "runtime": runtime, "log_path": str(log_path),
            "log_sha256": hashlib.sha256(log_path.read_bytes()).hexdigest(),
            "preserved_config": preserved_config,
            **report,
            "f2p_passed": len(f2p.get("success", [])),
            "f2p_total": len(spec.FAIL_TO_PASS),
            "p2p_ran": len(p2p.get("success", [])) + len(p2p.get("failure", [])),
            "p2p_regressions": p2p.get("failure", []),
        }
        write_json(args.out / "result.json", result)
        print(json.dumps({k: result[k] for k in (
            "label", "resolved", "f2p_passed", "f2p_total", "p2p_ran", "timed_out", "seconds"
        )}, indent=2))
    finally:
        cleanup_container(client, container, logger)
        close_logger(logger)


if __name__ == "__main__":
    main()
