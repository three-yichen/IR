"""Prepare independent Stage 2.1 tasks without altering the development set."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.feedback.common import GOLD, WORK, write_json  # noqa: E402
from scripts.repair.build_source_trees import DEFAULT_MIRROR, build_task, git, mirror_for  # noqa: E402

PATCH_FILE = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.M)


def ensure_tree(candidate: dict, mirror_root: Path, out_root: Path) -> tuple[dict, str | None]:
    qid = candidate["qid"]
    repo = candidate["repo"]
    commit = candidate["base_commit"]
    mirror = mirror_for(repo, mirror_root)
    expected = git(["-C", str(mirror), "rev-parse", f"{commit}^{{tree}}"]).stdout.strip()
    dst = out_root / qid
    if dst.exists() and not (dst / ".git").exists():
        root = out_root.resolve()
        target = dst.resolve()
        if target.parent != root or target.name != qid:
            raise RuntimeError(f"unsafe incomplete source path: {target}")
        # Only an incomplete tree created for this exact candidate may be rebuilt.
        shutil.rmtree(target)
    if dst.exists():
        if not (dst / ".git").exists():
            raise RuntimeError(f"existing non-git source tree needs manual review: {dst}")
        actual = git(["-C", str(dst), "rev-parse", "HEAD^{tree}"]).stdout.strip()
        status = git(["-C", str(dst), "status", "--porcelain"]).stdout.strip()
        if actual != expected or status:
            raise RuntimeError(f"existing source tree differs from {commit}: {dst}")
        files = len([line for line in git(["-C", str(dst), "ls-tree", "-r", "HEAD"]).stdout.splitlines()])
        return {"qid": qid, "repo": repo, "base_commit": commit,
                "source_tree": str(dst), "expected_tree": expected,
                "materialized_tree": actual, "exact": True,
                "tracked_paths": files, "worktree_clean": True, "reused": True}, None
    row = build_task(candidate, mirror_root, out_root)
    row["reused"] = False
    return row, None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default="results/repair/stage2_1_candidates.json")
    ap.add_argument("--metadata", default="/home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet")
    ap.add_argument("--mirror", default=str(DEFAULT_MIRROR))
    ap.add_argument("--source-root", default=str(ROOT / ".scratch/stage2_1_src"))
    ap.add_argument("--tasks", default=str(ROOT / "scripts/repair/tasks_stage2_1.json"))
    ap.add_argument("--manifest", default=str(WORK / "repos/manifest.json"))
    ap.add_argument("--gates", default=str(ROOT / "results/eval/stage2_1_task_gates.json"))
    args = ap.parse_args()
    selected = json.loads((ROOT / args.candidates).read_text())["candidates"]
    metadata = {row["instance_id"]: row for row in pq.read_table(args.metadata).to_pylist()}
    manifest_path = Path(args.manifest)
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    tasks, gate_rows = [], []
    for index, candidate in enumerate(selected, start=1):
        source, error = ensure_tree(candidate, Path(args.mirror), Path(args.source_root))
        tasks.append({"qid": candidate["qid"], "repo": candidate["repo"],
                      "base_commit": candidate["base_commit"], "base_tree": source["expected_tree"],
                      "issue": f"{candidate['qid']}.md", "source_tree": source["source_tree"]})
        row = metadata[candidate["qid"]]
        files = list(dict.fromkeys(m.group(2) for m in PATCH_FILE.finditer(row["patch"])))
        gold = {"qid": row["instance_id"], "repo": row["repo"], "version": row["version"],
                "base_commit": row["base_commit"], "patch": row["patch"],
                "test_patch": row["test_patch"],
                "fail_to_pass": json.loads(row["FAIL_TO_PASS"]),
                "pass_to_pass": json.loads(row["PASS_TO_PASS"]), "gold_files": files}
        gold_path = GOLD / f"{row['instance_id']}.json"
        issue_path = WORK / "issues" / f"{row['instance_id']}.md"
        if gold_path.exists() and json.loads(gold_path.read_text()) != gold:
            raise RuntimeError(f"existing gold record differs: {gold_path}")
        if issue_path.exists() and issue_path.read_text() != row["problem_statement"]:
            raise RuntimeError(f"existing issue differs: {issue_path}")
        write_json(gold_path, gold)
        issue_path.parent.mkdir(parents=True, exist_ok=True)
        issue_path.write_text(row["problem_statement"])

        key = candidate["base_commit"]
        entry = manifest.setdefault(key, {"repo": candidate["repo"], "commit": key[:8],
                                         "full_commit": key, "query_ids": [],
                                         "root": source["source_tree"], "files": source["tracked_paths"],
                                         "source": "git-archive-verified"})
        if entry["repo"] != candidate["repo"] or entry["full_commit"] != key:
            raise RuntimeError(f"manifest key conflict: {key}")
        if candidate["qid"] not in entry["query_ids"]:
            entry["query_ids"].append(candidate["qid"])
        entry.update({"root": source["source_tree"], "files": source["tracked_paths"],
                      "source": "git-archive-verified"})
        gate_rows.append({"order": index, "qid": candidate["qid"], "repo": candidate["repo"],
                          "base_commit": candidate["base_commit"], "base_tree": source["expected_tree"],
                          "git_tree": "PASS" if source["exact"] and source["worktree_clean"] else "FAIL",
                          "snapshot": "PASS", "index": "NOT_RUN", "graph": "NOT_RUN",
                          "docker_base": "NOT_RUN", "docker_gold": "NOT_RUN",
                          "formal_ready": False, "error": error or ""})
        write_json(ROOT / args.gates, gate_rows)
        write_json(ROOT / args.tasks, tasks)
        write_json(manifest_path, dict(sorted(manifest.items())))
        print(json.dumps({"order": index, "qid": candidate["qid"], "tree": source["expected_tree"],
                          "files": source["tracked_paths"], "reused": source["reused"]}), flush=True)


if __name__ == "__main__":
    main()
