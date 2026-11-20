"""Freeze a deterministic, outcome-blind Stage 2.1 candidate set.

Selection uses issue metadata, test-id counts and patch size, never retrieval or
repair outcomes. The output marks environmental/index prerequisites separately
from basic Git commit availability so candidates cannot be mistaken for ready
experiments.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq


DEV_QIDS = {
    "django__django-14311", "django__django-16315", "django__django-16560",
    "sphinx-doc__sphinx-9229", "sympy__sympy-23262", "sympy__sympy-24213",
}
REPO_QUOTAS = {"django/django": 5, "sphinx-doc/sphinx": 5, "sympy/sympy": 5}
SEED = 20261120
PATCH_FILE = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.M)


def parse_list(value: str) -> list[str]:
    try:
        parsed = json.loads(value)
        return [str(item) for item in parsed] if isinstance(parsed, list) else []
    except (TypeError, json.JSONDecodeError):
        return []


def gold_files(patch: str) -> list[str]:
    return list(dict.fromkeys(match.group(2) for match in PATCH_FILE.finditer(patch or "")))


def commit_tree(mirror_root: Path, repo: str, commit: str) -> str | None:
    mirror = mirror_root / (repo.replace("/", "__") + ".git")
    if not mirror.exists():
        return None
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1")
    check = subprocess.run(["git", "-C", str(mirror), "cat-file", "-e", f"{commit}^{{commit}}"],
                           capture_output=True, env=env, timeout=15)
    if check.returncode != 0:
        return None
    tree = subprocess.run(["git", "-C", str(mirror), "rev-parse", f"{commit}^{{tree}}"],
                          capture_output=True, text=True, env=env, timeout=15)
    return tree.stdout.strip() if tree.returncode == 0 else None


def available_commits(mirror_root: Path, repo: str) -> set[str]:
    mirror = mirror_root / (repo.replace("/", "__") + ".git")
    if not mirror.exists():
        return set()
    proc = subprocess.run(
        ["git", "-C", str(mirror), "cat-file", "--batch-all-objects",
         "--batch-check=%(objectname) %(objecttype)"],
        capture_output=True, text=True, env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),
        timeout=120,
    )
    if proc.returncode != 0:
        return set()
    return {line.split()[0] for line in proc.stdout.splitlines()
            if line.endswith(" commit")}


def stable_key(row: dict) -> tuple[str, str]:
    digest = hashlib.sha256(f"{SEED}:{row['instance_id']}".encode()).hexdigest()
    return row.get("version", ""), digest


def select(rows: list[dict], commits_by_repo: dict[str, set[str]]) -> tuple[list[dict], dict]:
    pools: dict[str, list[dict]] = defaultdict(list)
    rejected = Counter()
    for row in rows:
        repo = row.get("repo")
        if repo not in REPO_QUOTAS:
            rejected["repository_outside_existing_evaluator"] += 1
            continue
        qid = row.get("instance_id")
        if qid in DEV_QIDS:
            rejected["development_or_diagnostic_qid"] += 1
            continue
        if row.get("base_commit") not in commits_by_repo.get(repo, set()):
            rejected["base_commit_unavailable_in_local_mirror"] += 1
            continue
        files = gold_files(row.get("patch", ""))
        f2p = parse_list(row.get("FAIL_TO_PASS", ""))
        p2p = parse_list(row.get("PASS_TO_PASS", ""))
        if not f2p:
            rejected["no_fail_to_pass"] += 1
            continue
        if len(f2p) > 20:
            rejected["fail_to_pass_too_broad"] += 1
            continue
        if not p2p or len(p2p) > 100:
            rejected["p2p_empty_or_too_broad"] += 1
            continue
        if not 1 <= len(files) <= 4:
            rejected["patch_files_outside_1_to_4"] += 1
            continue
        item = dict(row)
        item["gold_files"] = files
        item["f2p_tests"] = f2p
        item["p2p_tests"] = p2p
        pools[repo].append(item)

    selected = []
    strata = {}
    for repo, quota in REPO_QUOTAS.items():
        pool = sorted(pools[repo], key=stable_key)
        by_version: dict[str, list[dict]] = defaultdict(list)
        for row in pool:
            by_version[row.get("version") or "unknown"].append(row)
        versions = sorted(by_version, key=lambda version: hashlib.sha256(
            f"{SEED}:{repo}:{version}".encode()).hexdigest())
        picked: list[dict] = []
        # One deterministic pick per version first, then fill from the hash order.
        while len(picked) < quota and any(by_version.values()):
            for version in versions:
                if by_version[version] and len(picked) < quota:
                    picked.append(by_version[version].pop(0))
        for row in pool:
            if row not in picked and len(picked) < quota:
                picked.append(row)
        selected.extend(picked)
        strata[repo] = {"eligible_pool": len(pool), "quota": quota,
                        "versions": sorted({row.get("version") for row in picked})}
    return selected, {"eligible_by_repo": strata, "rejected": dict(rejected)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metadata", default="/home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet")
    ap.add_argument("--mirror-root", default="/home/three/ir-work/gitmirror")
    ap.add_argument("--out", default="results/repair/stage2_1_candidates.json")
    args = ap.parse_args()
    rows = pq.read_table(args.metadata).to_pylist()
    commits_by_repo = {repo: available_commits(Path(args.mirror_root), repo)
                       for repo in REPO_QUOTAS}
    picked, audit = select(rows, commits_by_repo)
    output = {
        "schema_version": 1,
        "status": "CANDIDATES_ONLY_NOT_VALIDATED_EXPERIMENTS",
        "seed": SEED,
        "selection_rules": {
            "repositories": list(REPO_QUOTAS),
            "quota_per_repository": REPO_QUOTAS,
            "exclude_development_qids": sorted(DEV_QIDS),
            "requirements": [
                "nonempty FAIL_TO_PASS and 1..20 F2P tests",
                "nonempty PASS_TO_PASS and at most 100 tests",
                "gold patch touches 1..4 files (used only to bound task/offline evaluation size)",
                "deterministic SHA256 order with version round-robin",
            ],
            "never_used_for_selection": ["retrieval results", "A/B/C/D/E outcomes", "Codex trajectory"],
        },
        "audit": audit,
        "candidates": [],
    }
    for row in picked:
        tree = commit_tree(Path(args.mirror_root), row["repo"], row["base_commit"])
        output["candidates"].append({
            "qid": row["instance_id"], "repo": row["repo"], "version": row.get("version"),
            "base_commit": row["base_commit"], "base_tree": tree,
            "created_at": row.get("created_at"), "gold_files": row["gold_files"],
            "f2p_tests": row["f2p_tests"], "p2p_tests": row["p2p_tests"],
            "validation": {
                "git_commit_available": tree is not None,
                "snapshot_exported": False, "graph_ready": False,
                "test_image_validated": False, "version_retrieval_validated": False,
                "f2p_p2p_baseline_validated": False,
            },
        })
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(path), "candidates": len(picked), "audit": audit}, indent=2))


if __name__ == "__main__":
    main()
