"""Run a resumable experiment batch detached from its launching terminal."""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--max-restarts", type=int, default=20)
    parser.add_argument("--tasks", default="scripts/repair/tasks_stage2_3.json")
    parser.add_argument("--groups", nargs="+", default=["development", "development_history"])
    parser.add_argument("--arms", nargs="+", default=["S23-A", "S23-B", "S23-C", "S23-D", "S23-E"])
    parser.add_argument("--codex-timeout", type=int, default=600)
    parser.add_argument("--soft-timeout", type=int, default=480)
    parser.add_argument("--test-timeout", type=int, default=1200)
    parser.add_argument("--context-budget", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=20261207)
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    command = [
        sys.executable, "-u", "-m", "scripts.repair.run_stage2_3_experiment",
        "--tasks", args.tasks, "--groups", *args.groups, "--arms", *args.arms,
        "--run-root", args.run_root, "--codex-timeout", str(args.codex_timeout),
        "--soft-timeout", str(args.soft_timeout), "--test-timeout", str(args.test_timeout),
        "--context-budget", str(args.context_budget), "--seed", str(args.seed),
        "--jobs", str(args.jobs), "--resume", "--batch-id", args.batch_id,
    ]

    state_path = Path(args.run_root) / "supervisor.json"
    child: subprocess.Popen | None = None
    stopping = False

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True
        if child is not None and child.poll() is None:
            child.send_signal(signal.SIGTERM)

    # Each WSL invocation runs in its own session. Ignoring SIGHUP keeps a
    # launcher/session exit from terminating the detached supervisor.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    restarts = 0
    while not stopping:
        started = time.time()
        child = subprocess.Popen(command, cwd=Path(__file__).resolve().parents[2],
                                 start_new_session=True)
        write_json(state_path, {
            "batch_id": args.batch_id,
            "supervisor_pid": os.getpid(),
            "worker_pid": child.pid,
            "status": "RUNNING",
            "restart_count": restarts,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        })
        returncode = child.wait()
        if stopping:
            break
        if returncode == 0:
            write_json(state_path, {
                "batch_id": args.batch_id,
                "supervisor_pid": os.getpid(),
                "worker_pid": child.pid,
                "status": "FINISHED",
                "returncode": 0,
                "restart_count": restarts,
                "last_child_seconds": round(time.time() - started, 2),
                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            })
            return
        restarts += 1
        if restarts > args.max_restarts:
            write_json(state_path, {
                "batch_id": args.batch_id,
                "supervisor_pid": os.getpid(),
                "worker_pid": child.pid,
                "status": "FAILED_MAX_RESTARTS",
                "returncode": returncode,
                "restart_count": restarts - 1,
                "failed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            })
            raise SystemExit(returncode or 1)
        write_json(state_path, {
            "batch_id": args.batch_id,
            "supervisor_pid": os.getpid(),
            "worker_pid": child.pid,
            "status": "RESTARTING",
            "returncode": returncode,
            "restart_count": restarts,
            "last_child_seconds": round(time.time() - started, 2),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        })
        time.sleep(min(60, 5 * restarts))

    write_json(state_path, {
        "batch_id": args.batch_id,
        "supervisor_pid": os.getpid(),
        "worker_pid": child.pid if child else None,
        "status": "STOPPED",
        "restart_count": restarts,
        "stopped_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    })


if __name__ == "__main__":
    main()
