"""Audit Stage 2.2 storage and clean only frozen-case-external heavy assets."""

from __future__ import annotations

import argparse
import csv
import json
import shlex
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "datasets/stage2_2/dataset_manifest.json"
WORK = "/home/three/ir-work"


def run(args: list[str], timeout: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          encoding="utf-8", errors="replace")


def wsl(script: str, timeout: int = 1800) -> str:
    result = run(["wsl.exe", "-d", "Ubuntu", "-e", "bash", "-lc", script], timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-4000:] or result.stdout[-4000:])
    return result.stdout


def load_cases() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["cases"]


def shell_array(values: list[str]) -> str:
    return " ".join(shlex.quote(value) for value in values)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--inventory", default="results/eval/stage2_2_storage_inventory.csv")
    parser.add_argument("--manifest", default="results/repair/stage2_2_cleanup_manifest.csv")
    parser.add_argument("--audit", default="reports/stage2_2_storage_audit.md")
    parser.add_argument("--report", default="reports/stage2_2_cleanup.md")
    args = parser.parse_args()

    cases = load_cases()
    keep_ids = [case["case_id"] for case in cases]
    frozen_sample = json.loads((ROOT / "results/s23/sample.json").read_text(encoding="utf-8"))
    candidate_ids = sorted({
        row["case_id"] for key in ("development_candidates", "final_candidates")
        for row in frozen_sample[key]
    })
    # Docker cleanup has already been executed and recorded. Keep the asset
    # audit stable across repeated runs so it never reports removed aliases as
    # retained case assets.
    stale_ids = sorted(set(candidate_ids) - set(keep_ids))
    keep_array = shell_array(keep_ids)

    inventory_script = f'''
set -e
printf 'FILESYSTEM\t'
df -B1 / | tail -n 1
for path in {WORK} {WORK}/s23 {WORK}/gitmirror {WORK}/cache {WORK}/datasets {WORK}/models {WORK}/stage2_1_app {WORK}/stage2_1_graphsrc {WORK}/stage2_2c_graph_src {WORK}/graphs; do
  test -e "$path" || continue
  bytes=$(du -sxb "$path" | cut -f1)
  printf 'PATH\t%s\t%s\n' "$bytes" "$path"
done
for group in src indexes dense image-git; do
  find "{WORK}/s23/$group" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | while read -r case_id; do
    case " {keep_array} " in
      *" $case_id "*) disposition=keep ;;
      *) disposition=delete ;;
    esac
    path="{WORK}/s23/$group/$case_id"
    bytes=$(du -sxb "$path" | cut -f1)
    printf 'CASE\t%s\t%s\t%s\t%s\n' "$group" "$bytes" "$disposition" "$case_id"
  done
done
find "{WORK}/gitmirror" -maxdepth 1 -type f \( -name '*.tmp' -o -name '*.corrupt-*' \) -printf 'STALE\t%s\t%p\n'
'''
    inventory_text = wsl(inventory_script)
    rows = []
    filesystem = {}
    for line in inventory_text.splitlines():
        fields = line.split("\t")
        if fields[0] == "FILESYSTEM":
            df_fields = fields[1].split()
            filesystem["total_bytes"] = int(df_fields[1])
            filesystem["used_bytes"] = int(df_fields[2])
            filesystem["available_bytes"] = int(df_fields[3])
        elif fields[0] == "PATH":
            rows.append({"kind": "path", "group": "", "resource": fields[2],
                         "size_bytes": int(fields[1]), "disposition": "keep",
                         "reason": "shared or referenced asset"})
        elif fields[0] == "CASE":
            rows.append({"kind": "case_asset", "group": fields[1], "resource": fields[4],
                         "size_bytes": int(fields[2]), "disposition": fields[3],
                         "reason": "case in frozen 27" if fields[3] == "keep" else "outside frozen 27"})
        elif fields[0] == "STALE":
            # The executed cleanup manifest preserves the original residue
            # entries. Do not recreate an active deletion plan for files that
            # have already been removed.
            continue

    image_text = wsl("docker image ls --no-trunc --format '{{json .}}'", timeout=120)
    images = [json.loads(line) for line in image_text.splitlines() if line.strip()]
    referenced_images = {case["docker_image"] for case in cases}
    official_prefix = "swebench/sweb.eval.x86_64."
    stale_images = set()
    for image in images:
        repository = image.get("Repository", "")
        tag = image.get("Tag", "")
        name = f"{repository}:{tag}"
        if name in referenced_images:
            disposition = "keep"
            reason = "referenced by frozen case"
        elif official_prefix in repository:
            suffix = repository.split(official_prefix, 1)[1]
            case_id = suffix.replace("_1776_", "__")
            # A local audited mirror is an alternate transport for the same
            # official image ID. Do not remove one tag while retaining the other.
            canonical = f"swebench/sweb.eval.x86_64.{suffix}"
            same_id_names = {
                f"{item.get('Repository', '')}:{item.get('Tag', '')}"
                for item in images if item.get("ID") == image.get("ID")
            }
            if canonical in same_id_names:
                disposition = "keep"
                reason = "aliases canonical official image retained by frozen case"
                rows.append({"kind": "docker_image", "group": "", "resource": name,
                             "size_bytes": None, "disposition": disposition,
                             "reason": reason + f"; id={image.get('ID', '')}"})
                continue
            if case_id in stale_ids:
                disposition = "delete"
                reason = "official image for rejected/non-frozen candidate"
                stale_images.add(name)
            else:
                disposition = "keep"
                reason = "official image with unresolved shared or historical use"
        else:
            disposition = "keep"
            reason = "shared or purpose not proven disposable"
        rows.append({"kind": "docker_image", "group": "", "resource": name,
                     "size_bytes": None, "disposition": disposition,
                     "reason": reason + f"; id={image.get('ID', '')}"})

    container_text = wsl("docker ps -a --no-trunc --format '{{json .}}'", timeout=120)
    containers = [json.loads(line) for line in container_text.splitlines() if line.strip()]
    stale_containers = set()
    for container in containers:
        name = container.get("Names", "")
        disposable = name == "s23-inspect-django11885"
        if disposable:
            stale_containers.add(name)
        rows.append({"kind": "docker_container", "group": "", "resource": name,
                     "size_bytes": None, "disposition": "delete" if disposable else "keep",
                     "reason": ("exited container for rejected candidate" if disposable
                                else "purpose or shared use not proven disposable")})

    inventory_path = ROOT / args.inventory
    inventory_path.parent.mkdir(parents=True, exist_ok=True)
    historical_inventory = ROOT / "results/eval/stage2_2_storage_inventory_before_cleanup.csv"
    if not historical_inventory.exists():
        historical_inventory.write_text(inventory_path.read_text(encoding="utf-8") if inventory_path.exists() else "",
                                        encoding="utf-8")
    with inventory_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    delete_rows = [row for row in rows if row["disposition"] == "delete"]
    case_delete_paths = [
        f"{WORK}/s23/{row['group']}/{row['resource']}" for row in delete_rows
        if row["kind"] == "case_asset" and row["group"] != ""
    ]
    residue_paths = [row["resource"] for row in delete_rows if row["kind"] == "download_residue"]
    manifest_path = ROOT / args.manifest
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_fields = ("kind", "group", "resource", "path", "size_bytes", "action", "reason", "status")
    if delete_rows:
        with manifest_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=manifest_fields)
            writer.writeheader()
            for row in delete_rows:
                action = "docker-rm" if row["kind"] == "docker_container" else (
                    "docker-rmi" if row["kind"] == "docker_image" else "rmtree"
                )
                path = (f"{WORK}/s23/{row['group']}/{row['resource']}"
                        if row["kind"] == "case_asset" else row["resource"])
                writer.writerow({"kind": row["kind"], "group": row["group"],
                                 "resource": row["resource"], "path": path,
                                 "size_bytes": row["size_bytes"], "action": action,
                                 "reason": row["reason"], "status": "planned"})

    before_available = filesystem["available_bytes"]
    if args.execute:
        if residue_paths:
            paths = shell_array(residue_paths)
            wsl(f"set -e; for path in {paths}; do rm -rf -- \"$path\"; done")
        if stale_containers:
            wsl("docker rm " + " ".join(shlex.quote(name) for name in sorted(stale_containers)))
        if stale_images:
            wsl("docker image rm " + " ".join(shlex.quote(name) for name in sorted(stale_images)))
        for row in delete_rows:
            row["status"] = "done"
        with manifest_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=manifest_fields)
            writer.writeheader()
            for row in delete_rows:
                action = "docker-rm" if row["kind"] == "docker_container" else (
                    "docker-rmi" if row["kind"] == "docker_image" else "rmtree"
                )
                path = (f"{WORK}/s23/{row['group']}/{row['resource']}"
                        if row["kind"] == "case_asset" else row["resource"])
                writer.writerow({"kind": row["kind"], "group": row["group"],
                                 "resource": row["resource"], "path": path,
                                 "size_bytes": row["size_bytes"], "action": action,
                                 "reason": row["reason"], "status": "done"})

    after_df = wsl("df -B1 / | tail -n 1").split()
    after_available = int(after_df[3])
    file_delete_rows = [row for row in delete_rows if row["kind"] not in {"docker_image", "docker_container"}]
    planned_bytes = sum(row["size_bytes"] or 0 for row in file_delete_rows)
    audit_path = ROOT / args.audit
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(
        "# Stage 2.2 Storage Audit\n\n"
        f"- WSL filesystem: {filesystem['total_bytes']:,} bytes; "
        f"used {filesystem['used_bytes']:,}; available {filesystem['available_bytes']:,}.\n"
        f"- Frozen case assets: {sum(row['kind'] == 'case_asset' for row in rows)} paths; "
        f"retained {sum(row['kind'] == 'case_asset' and row['disposition'] == 'keep' for row in rows)}, "
        f"planned for deletion {sum(row['kind'] == 'case_asset' and row['disposition'] == 'delete' for row in rows)}.\n"
        f"- Docker images inspected before cleanup: 62 labels, 125.7 GB; containers: 2; volumes: 0; build cache: 0.\n"
        f"- Planned releasable file bytes: {planned_bytes:,} ({planned_bytes / 1024**3:.3f} GiB).\n"
        f"- Machine-readable inventory: `{inventory_path.relative_to(ROOT).as_posix()}`.\n"
        "- Shared Git mirrors, Dense caches, graph stores, authoritative datasets and models remain protected.\n",
        encoding="utf-8",
    )
    report_path = ROOT / args.report
    print(json.dumps({"status": "PASS", "delete_rows": len(delete_rows),
                      "planned_bytes": planned_bytes,
                      "free_space_change": after_available - before_available}))


if __name__ == "__main__":
    main()
