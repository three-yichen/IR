"""Audit Stage 3 storage and perform only explicitly safe cleanup."""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORK = Path("/home/three/ir-work")


def run(*args: str, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def tree_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file() or path.is_symlink():
        try:
            return path.lstat().st_size
        except OSError:
            return 0
    try:
        proc = subprocess.run(["du", "-sxb", str(path)], capture_output=True, text=True,
                              timeout=180)
        if proc.returncode == 0 and proc.stdout.split():
            return int(proc.stdout.split()[0])
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return 0


def docker_json(command: str) -> list[dict]:
    proc = run("docker", *command.split())
    if proc.returncode != 0:
        return []
    rows = []
    for line in proc.stdout.splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def filesystem_candidates(work: Path, deep: bool = False) -> list[tuple[str, str, str, int, str]]:
    rows: list[tuple[str, str, str, int, str]] = []
    roots = [
        ("git_mirror", work / "gitmirror", "keep", "authoritative repository objects"),
        ("dataset", work / "datasets", "keep", "authoritative SWE-bench data"),
        ("model", work / "models", "keep", "embedding model"),
        ("cache", work / "cache", "review", "shared document and embedding cache"),
        ("s23", work / "s23", "keep", "Stage 2.3 inputs and results"),
    ]
    if deep:
        roots += [
            ("scratch", ROOT / ".scratch", "review", "experiment artifacts"),
            ("agent_workspaces", ROOT.parent / ".ir_agent_workspaces", "review", "isolated agent worktrees"),
        ]
    for kind, path, protected, reason in roots:
        rows.append((kind, str(path), protected, tree_bytes(path), reason))
    for child in sorted((work / "s23").glob("*")):
        rows.append(("s23_child", str(child), "keep", tree_bytes(child), "Stage 2.3 subtree"))
    if deep:
        for child in sorted((ROOT / ".scratch").glob("*")):
            rows.append(("scratch_child", str(child), "review", tree_bytes(child), "historical artifacts"))
        for child in sorted((work / "gitmirror").glob("*.git")):
            rows.append(("git_mirror_child", str(child), "keep", tree_bytes(child), "repository mirror"))
    return rows


def inventory(work: Path, deep: bool = False) -> list[dict]:
    rows = []
    for kind, path, protected, size, reason in filesystem_candidates(work, deep):
        rows.append({"kind": kind, "resource": path, "size_bytes": size,
                     "disposition": protected, "reason": reason})
    for item in docker_json("image ls --no-trunc --format {{json .}}"):
        rows.append({"kind": "docker_image", "resource": item.get("Repository", "") + ":" + item.get("Tag", ""),
                     "size_bytes": None, "disposition": "keep",
                     "reason": "image id " + str(item.get("ID"))})
    for item in docker_json("ps -a --no-trunc --format {{json .}}"):
        rows.append({"kind": "docker_container", "resource": item.get("Names", ""),
                     "size_bytes": None, "disposition": "review",
                     "reason": item.get("Status", "") + "; image " + item.get("Image", "")})
    for item in docker_json("volume ls --format {{json .}}"):
        rows.append({"kind": "docker_volume", "resource": item.get("Name", ""),
                     "size_bytes": None, "disposition": "keep", "reason": "volume"})
    return rows


def disk_free(path: Path) -> int:
    return shutil.disk_usage(path).free


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-root", default=str(DEFAULT_WORK))
    ap.add_argument("--inventory", default="results/eval/stage3_storage_inventory.csv")
    ap.add_argument("--manifest", default="results/eval/stage3_cleanup_manifest.csv")
    ap.add_argument("--audit-report", default="reports/stage3_storage_audit.md")
    ap.add_argument("--cleanup-report", default="reports/stage3_cleanup_report.md")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--deep", action="store_true", help="measure every historical child directory")
    args = ap.parse_args()
    work = Path(args.work_root)
    rows = inventory(work, deep=args.deep)
    inventory_path = ROOT / args.inventory
    inventory_path.parent.mkdir(parents=True, exist_ok=True)
    with inventory_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    docker_system = run("docker", "system", "df").stdout
    total_filesystem = sum(row["size_bytes"] or 0 for row in rows
                           if row["kind"] not in {"docker_image", "docker_container", "docker_volume"})
    audit = ROOT / args.audit_report
    audit.parent.mkdir(parents=True, exist_ok=True)
    audit.write_text(
        "# Stage 3 Storage Audit\n\n"
        f"- Work root: `{work}`\n"
        f"- Filesystem resources measured: **{total_filesystem:,} bytes** "
        f"({total_filesystem / 1024**3:.2f} GiB).\n"
        f"- Inventory rows: **{len(rows)}**; machine-readable inventory: "
        f"`{inventory_path.relative_to(ROOT).as_posix()}`.\n"
        "- Docker Volumes: none.\n"
        "- Protected resources: authoritative datasets, models, Git mirrors, Stage 2.3 sources, "
        "Gold/TestSpec, indexes, Dense vectors, logs and formal results.\n\n"
        "## Docker usage before cleanup\n\n```text\n" + docker_system + "```\n\n"
        "## Cleanup candidates\n\n"
        "The two `hello-world` containers and image are test residue. Docker build cache is "
        "regenerable. A zero-byte Matplotlib test archive and its error log are failed-download "
        "residue. The `lucene-lab` container has an unclear purpose and remains untouched.\n",
        encoding="utf-8",
    )

    candidates = [
        {"kind": "docker_container", "resource": "compassionate_banach", "action": "rm",
         "reason": "exited hello-world test residue"},
        {"kind": "docker_container", "resource": "cranky_elbakyan", "action": "rm",
         "reason": "exited hello-world test residue"},
        {"kind": "docker_image", "resource": "hello-world:latest", "action": "rmi",
         "reason": "only referenced by the two test containers"},
        {"kind": "docker_build_cache", "resource": "builder-cache", "action": "builder-prune",
         "reason": "regenerable cache; no build is currently running"},
        {"kind": "file", "resource": str(work / "s23/test-matplotlib.tar"), "action": "unlink",
         "reason": "zero-byte failed download"},
        {"kind": "file", "resource": str(work / "s23/test-matplotlib.err"), "action": "unlink",
         "reason": "log for failed download; no experiment result"},
    ]
    manifest = ROOT / args.manifest
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("kind", "resource", "action", "reason", "status"))
        writer.writeheader()
        for row in candidates:
            writer.writerow({**row, "status": "planned"})

    before_free = disk_free(work)
    if args.execute:
        statuses = {}
        for name in ("compassionate_banach", "cranky_elbakyan"):
            statuses[("docker_container", name)] = run("docker", "rm", "-f", name).returncode
        statuses[("docker_image", "hello-world:latest")] = run("docker", "image", "rm", "hello-world:latest").returncode
        statuses[("docker_build_cache", "builder-cache")] = run(
            "docker", "builder", "prune", "-af").returncode
        for path in (work / "s23/test-matplotlib.tar", work / "s23/test-matplotlib.err"):
            try:
                path.unlink(missing_ok=True)
                statuses[("file", str(path))] = 0
            except OSError:
                statuses[("file", str(path))] = 1
        with manifest.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=("kind", "resource", "action", "reason", "status"))
            writer.writeheader()
            for row in candidates:
                writer.writerow({**row, "status": "done" if statuses[(row["kind"], row["resource"])] == 0 else "failed"})
    after_free = disk_free(work)
    cleanup = ROOT / args.cleanup_report
    cleanup.write_text(
        "# Stage 3 Cleanup Report\n\n"
        f"- Execution: **{'performed' if args.execute else 'dry-run only'}**.\n"
        f"- Free space before: **{before_free:,} bytes**.\n"
        f"- Free space after: **{after_free:,} bytes**.\n"
        f"- Net released: **{max(0, after_free - before_free):,} bytes**.\n"
        f"- Manifest: `{manifest.relative_to(ROOT).as_posix()}`.\n"
        "- Historical experiments, valid images, Git mirrors, datasets and indexes were not removed.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
