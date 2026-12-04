"""Run official SWE-bench Base/Gold controls in fresh Docker containers."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, ROOT)
SWEBENCH_SITE = "/home/three/ir-work/venvs/swebench_legacy/lib/python3.12/site-packages"
sys.path.insert(0, SWEBENCH_SITE)

try:
    from swebench.harness.grading import (
        get_eval_report,
        get_eval_tests_report,
        get_logs_eval,
    )
    from swebench.harness.test_spec.python import make_eval_script_list_py
    from swebench.harness.constants import MAP_REPO_VERSION_TO_SPECS
except ModuleNotFoundError:
    # Marker helpers remain testable on hosts without the pinned package.
    get_eval_report = get_eval_tests_report = get_logs_eval = None
    make_eval_script_list_py = None
    MAP_REPO_VERSION_TO_SPECS = None

MIRRORS = tuple(filter(None, os.environ.get(
    "S23_IMAGE_MIRRORS", "docker.1ms.run,docker.xuanyuan.me").split(",")))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


def image_name(gold: dict) -> str:
    return f"swebench/sweb.eval.x86_64.{gold['qid'].replace('__', '_1776_')}:latest"


def docker(*args: str, timeout: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def docker_stream(*args: str, timeout: int = 1800) -> subprocess.CompletedProcess:
    """Run Docker with stdout/stderr merged in their original write order.

    SWE-bench's marker parser expects the test markers and pytest output in one
    chronological stream. Capturing the two streams separately and concatenating
    them moves conda's xtrace markers ahead of stdout and can make a non-empty test
    section look empty.
    """
    return subprocess.run(
        ["docker", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, timeout=timeout,
    )


def marker_diagnostics(log: str) -> dict:
    return {
        "start_markers": log.count(">>>>> Start Test Output"),
        "end_markers": log.count(">>>>> End Test Output"),
    }


def resolve_image(gold: dict, gate: Path, autopull: bool) -> tuple[str, dict]:
    base = image_name(gold)
    attempts = []
    # The native Docker Hub endpoint is blocked in this environment and Docker's
    # automatic pull may spend its entire timeout there before trying a mirror.
    # Existing local images are inspected first; pulls then use the audited mirrors.
    candidates = [(f"local-{mirror}", f"{mirror}/{base}") for mirror in MIRRORS]
    candidates += [("official", base)]
    for source, candidate in candidates:
        inspect = docker("image", "inspect", candidate, "--format", "{{.Id}}\n{{json .RepoDigests}}", timeout=60)
        attempt = {"source": source, "image": candidate, "inspect_exit_code": inspect.returncode}
        attempts.append(attempt)
        if inspect.returncode != 0 and autopull:
            pulled = docker("pull", candidate, timeout=1800)
            attempt["pull_exit_code"] = pulled.returncode
            attempt["pull_stdout_tail"] = pulled.stdout[-2000:]
            attempt["pull_stderr_tail"] = pulled.stderr[-2000:]
            inspect = docker("image", "inspect", candidate, "--format", "{{.Id}}\n{{json .RepoDigests}}", timeout=60)
            attempt["post_pull_exit_code"] = inspect.returncode
        if inspect.returncode == 0:
            lines = inspect.stdout.splitlines()
            resolution = {"requested": base, "resolved": candidate, "source": source,
                          "image_id": lines[0] if lines else None,
                          "repo_digests": json.loads(lines[1]) if len(lines) > 1 else [],
                          "attempts": attempts}
            write_json(gate / "image_resolution.json", resolution)
            return candidate, resolution
    write_json(gate / "image_resolution.json", {"status": "FAIL", "attempts": attempts})
    raise RuntimeError(f"no runnable image for {gold['qid']}")


class Spec:
    def __init__(self, gold: dict):
        self.instance_id = gold["qid"]
        self.repo = gold["repo"]
        self.version = gold["version"]
        self.FAIL_TO_PASS = gold["fail_to_pass"]
        self.PASS_TO_PASS = gold["pass_to_pass"]


def eval_script(gold: dict) -> str:
    if make_eval_script_list_py is None or MAP_REPO_VERSION_TO_SPECS is None:
        raise RuntimeError(f"SWE-bench 3.0.17 is not importable from {SWEBENCH_SITE}")
    instance = {
        "repo": gold["repo"], "instance_id": gold["qid"], "version": gold["version"],
        "base_commit": gold["base_commit"], "test_patch": gold["test_patch"],
        "FAIL_TO_PASS": json.dumps(gold["fail_to_pass"]),
        "PASS_TO_PASS": json.dumps(gold["pass_to_pass"]),
    }
    specs = MAP_REPO_VERSION_TO_SPECS[gold["repo"]][gold["version"]]
    commands = make_eval_script_list_py(instance, specs, "testbed", "/testbed",
                                        gold["base_commit"], gold["test_patch"])
    # The official image already contains the pinned runtime and editable install.
    # Reinstalling inside a network-disabled container can invoke an isolated PEP 517
    # build that fails to resolve setuptools. Tests import directly from /testbed.
    commands = [command for command in commands
                if command.strip() not in {"python -m pip install -e .", specs.get("install")}]
    return "\n".join(["#!/bin/bash", "set -uxo pipefail", *commands]) + "\n"


def run_control(qid: str, image: str, script: str, label: str, gate: Path,
                gold: dict, timeout: int, network: bool = False) -> dict:
    label_dir = gate / label
    attempt = 1
    while (label_dir / "result.json").exists():
        attempt += 1
        label_dir = gate / f"{label}-{attempt:02d}"
    label_dir.mkdir(parents=True, exist_ok=True)
    eval_path = label_dir / "eval.sh"
    eval_path.write_text(script)
    gold_path = label_dir / "gold.patch"
    gold_path.write_text(gold["patch"])
    image_path = label_dir / "image.txt"
    image_path.write_text(image + "\n")
    mount_name = label_dir.name
    command = (f"cd /testbed; git checkout -q {gold['base_commit']}; git clean -fdq; "
               f"git reset -q --hard {gold['base_commit']}; "
               + (f"git apply -v /gate/{mount_name}/gold.patch; " if label == "gold" else "")
               + f"bash /gate/{mount_name}/eval.sh")
    # Pin the runtime selected above inside the mounted attempt directory. This
    # permits exact, read-only reproduction without relying on a later image pull.
    # Docker's outer command is evaluated after the read-only mount exists, while
    # eval.sh's marker output remains in a single chronological stream.
    command = (f"cd /testbed; git checkout -q {gold['base_commit']}; git clean -fdq; "
               f"git reset -q --hard {gold['base_commit']}; "
               + (f"git apply -v /gate/{mount_name}/gold.patch; " if label == "gold" else "")
               + f"bash /gate/{mount_name}/eval.sh")
    container = f"s23-{qid}-{label}".lower().replace("_", "-")[:60]
    docker("rm", "-f", container, timeout=60)
    started = time.time()
    try:
        network_args = [] if network else ["--network", "none"]
        proc = docker_stream("run", "--name", container, *network_args,
                             "--cpus", "2", "--memory", "4g", "--pids-limit", "512",
                             "-v", f"{gate}:/gate:ro", image, "bash", "-c", command,
                             timeout=timeout)
        log, exit_code, timed_out = proc.stdout, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        log = (exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout) or ""
        exit_code = None
        docker("rm", "-f", container, timeout=60)
    elapsed = round(time.time() - started, 2)
    cleanup = docker("rm", "-f", container, timeout=60)
    log_path = label_dir / "tests.log"
    log_path.write_text(log)
    prediction = {"instance_id": qid, "model_name_or_path": f"s23-{label}",
                  "model_patch": None if label == "base" else gold["patch"]}
    diagnostics = marker_diagnostics(log)
    try:
        spec = Spec(gold)
        status_map, found = get_logs_eval(spec, str(log_path))
        if label == "base":
            tests_status = get_eval_tests_report(
                status_map,
                {"FAIL_TO_PASS": gold["fail_to_pass"], "PASS_TO_PASS": gold["pass_to_pass"]},
            )
            report = {"patch_is_None": True, "patch_exists": False,
                      "patch_successfully_applied": found, "resolved": False,
                      "tests_status": tests_status}
        else:
            report = get_eval_report(spec, prediction, str(log_path), include_tests_status=True)[qid]
        if not found or diagnostics["start_markers"] != 1 or diagnostics["end_markers"] != 1 or not status_map:
            report = {**report, "resolved": False,
                      "parser_error": "official marker/status validation failed"}
    except Exception as exc:  # noqa: BLE001
        report = {"resolved": False, "parser_error": f"{type(exc).__name__}: {exc}"}
    result = {"label": label, "command": command, "network": "enabled" if network else "none",
              "exit_code": exit_code,
              "timed_out": timed_out, "seconds": elapsed, "report": report,
              "cleanup_exit_code": cleanup.returncode,
              "log_path": str(log_path), "log_sha256": sha256(log_path),
              "eval_script_sha256": sha256(eval_path),
              "gold_patch_sha256": sha256(gold_path), "image_sha256": sha256(image_path),
              "markers": diagnostics,
              "parsed_statuses": len(status_map) if "status_map" in locals() else None}
    write_json(label_dir / "result.json", result)
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", nargs="+", required=True)
    ap.add_argument("--work-root", default="/home/three/ir-work/s23")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--no-pull", action="store_true")
    ap.add_argument("--network", action="store_true",
                    help="allow tests to contact the fixture services required by the official suite")
    args = ap.parse_args()
    work = Path(args.work_root)
    results_path = work / "gates" / "official_results.json"
    existing = json.loads(results_path.read_text()) if results_path.exists() else {}
    for qid in args.qids:
        gate = work / "gates" / qid
        gold = json.loads((work / "gold" / f"{qid}.json").read_text())
        image, resolution = resolve_image(gold, gate, not args.no_pull)
        script = eval_script(gold)
        (gate / "official_eval.sh").write_text(script)
        base = run_control(qid, image, script, "base", gate, gold, args.timeout,
                           network=args.network)
        gold_result = run_control(qid, image, script, "gold", gate, gold, args.timeout,
                                  network=args.network)
        base_tests = base["report"].get("tests_status", {})
        base_status = "PASS" if base["report"].get("patch_successfully_applied") is True and \
            base_tests.get("FAIL_TO_PASS", {}).get("failure") and \
            not base_tests.get("FAIL_TO_PASS", {}).get("success") and \
            not base_tests.get("PASS_TO_PASS", {}).get("failure") else "FAIL"
        gold_status = "PASS" if gold_result["report"].get("resolved") is True else "FAIL"
        if base["timed_out"] or gold_result["timed_out"]:
            base_status = gold_status = "NEEDS_REVIEW"
        existing[qid] = {"qid": qid, "image": image, "image_resolution": resolution,
                         "base_status": base_status, "gold_status": gold_status,
                         "base": base, "gold": gold_result,
                         "formal_ready": base_status == gold_status == "PASS"}
        write_json(results_path, existing)
        print(json.dumps({"qid": qid, "base": base_status, "gold": gold_status,
                          "base_report": base["report"], "gold_report": gold_result["report"]},
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
