"""Materialize and freeze the Stage 2.3 case inputs on WSL ext4."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.repair.build_source_trees import (  # noqa: E402
    build_task,
    git as source_git,
    mirror_for,
    tree_entries,
)
from scripts.s23.code_index import write_index  # noqa: E402

DIFF_PATH = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.MULTILINE)
GROUPS = ("final", "development", "reserve")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


def parse_list(value: str) -> list[str]:
    parsed = json.loads(value or "[]")
    if not isinstance(parsed, list):
        raise ValueError("metadata test selector is not a JSON list")
    return [str(item) for item in parsed]


def git(*args: str, cwd: Path | None = None) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr[-1000:]}")
    return proc.stdout.strip()


def ensure_source(task: dict, mirror_root: Path, work: Path) -> dict:
    """Materialize the complete commit tree and prove that every path is exact."""
    qid = task["qid"]
    mirror = mirror_for(task["repo"], Path(mirror_root))
    expected = git("-C", str(mirror), "rev-parse", f"{task['base_commit']}^{{tree}}")
    dst = work / "src" / qid
    expected_entries = tree_entries(mirror, task["base_commit"])

    # A clean worktree with the authoritative tree id proves that tracked paths,
    # modes, symlink payloads and bytes all match. Untracked files are rejected by
    # status so the retrieval index cannot silently include non-commit content.
    if dst.exists():
        actual = source_git(["-C", str(dst), "rev-parse", "HEAD^{tree}"], check=False)
        status = source_git(["-C", str(dst), "status", "--porcelain"], check=False)
        if actual.returncode == 0 and status.returncode == 0 and not status.stdout.strip() \
                and actual.stdout.strip() == expected \
                and tree_entries(dst, "HEAD") == expected_entries:
            return {
                "qid": qid, "repo": task["repo"], "base_commit": task["base_commit"],
                "source_tree": str(dst), "expected_tree": expected,
                "materialized_tree": expected, "exact": True,
                "tracked_paths": len(expected_entries),
                "materialized_paths": len(expected_entries),
                "symlinks": sum(mode == "120000" for mode, _ in expected_entries.values()),
                "repaired_paths": 0, "differing_paths": 0, "diff_sample": "",
                "worktree_clean": True, "git_status": "", "seconds": 0.0,
                "reused": True, "verification": "version_scope_git_blob_hash_exact",
            }

    # build_task streams a complete archive and then repairs and verifies every
    # tracked blob against the mirror. It also preserves symlinks and modes.
    result = build_task(task, Path(mirror_root), work / "src")
    result.update({
        "reused": False,
        "verification": "version_scope_git_blob_hash_exact",
    })
    if not result["exact"] or not result["worktree_clean"]:
        raise RuntimeError(
            f"source tree failed exact validation for {qid}: "
            f"expected={result.get('expected_tree')} actual={result.get('materialized_tree')} "
            f"diff={result.get('diff_sample')} status={result.get('git_status')}"
        )
    return result


def image_git_store(object_store: Path, qid: str, repo: str,
                    commit: str) -> Path:
    """Find a complete per-case store, then reuse a same-repository store."""
    stores = [Path(object_store) / qid, *sorted(Path(object_store).glob("*"))]
    failures: list[str] = []
    for store in dict.fromkeys(stores):
        if not (store / ".git").is_dir() and not (store / "objects").is_dir():
            continue
        check = subprocess.run(
            ["git", "-C", str(store), "cat-file", "-e", f"{commit}^{{commit}}"],
            capture_output=True, text=True,
        )
        if check.returncode == 0:
            return store
        failures.append(f"{store.name}: {check.stderr.strip()[-200:]}")
    raise RuntimeError(
        f"no audited image Git store contains {repo} commit {commit}; "
        f"checked={len(stores)} details={failures[-3:]}"
    )


def import_image_git(image: str, qid: str, object_store: Path,
                     commit: str | None = None) -> Path:
    """Extract an official image's Git object store only when it is not cached."""
    output = Path(object_store) / qid
    if (output / ".git").is_dir() and commit:
        probe = subprocess.run(
            ["git", "-C", str(output), "cat-file", "-e", f"{commit}^{{commit}}"],
            capture_output=True, text=True,
        )
        if probe.returncode == 0:
            return output
    script = ROOT / "scripts/s23/import_image_git.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--image", image, "--qid", qid,
         "--out-root", str(object_store)],
        capture_output=True, text=True, timeout=1800,
        env={**os.environ, **({"S23_IMAGE_COMMIT": commit} if commit else {})},
    )
    if proc.returncode != 0:
        raise RuntimeError(f"official image Git import failed for {qid}: {proc.stderr[-1200:]}")
    return output


def ensure_source_from_image_git(task: dict, object_store: Path, work: Path) -> dict:
    """Materialize a base tree from an audited official-image Git object store."""
    qid = task["qid"]
    commit = task["base_commit"]
    store = image_git_store(Path(object_store), qid, task["repo"], commit)
    expected = git("-C", str(store), "rev-parse", f"{commit}^{{tree}}")
    expected_entries = {}
    raw = subprocess.run(["git", "-C", str(store), "ls-tree", "-r", "-z", commit],
                         capture_output=True, timeout=300)
    if raw.returncode != 0:
        raise RuntimeError(f"cannot read official image tree for {qid}: {raw.stderr[-800:]!r}")
    for record in raw.stdout.split(b"\0"):
        if not record:
            continue
        header, path = record.split(b"\t", 1)
        mode, kind, sha = header.decode().split()
        # ``git archive`` cannot materialize Gitlinks. Keep them in the expected
        # inventory so the validation can prove that only these entries were
        # intentionally omitted.
        if kind in ("blob", "commit"):
            expected_entries[path.decode("utf-8", "surrogateescape")] = (mode, sha)
    dst = work / "src" / qid
    if dst.exists():
        actual = subprocess.run(["git", "-C", str(dst), "rev-parse", "HEAD^{tree}"],
                                capture_output=True, text=True)
        status = subprocess.run(["git", "-C", str(dst), "status", "--porcelain"],
                                capture_output=True, text=True)
        if actual.returncode == 0 and status.returncode == 0 and actual.stdout.strip() == expected \
                and not status.stdout.strip() and tree_entries(dst, "HEAD") == expected_entries:
            return {
                "qid": qid, "repo": task["repo"], "base_commit": commit,
                "source_tree": str(dst), "expected_tree": expected,
                "materialized_tree": expected, "exact": True,
                "tracked_paths": len(expected_entries), "materialized_paths": len(expected_entries),
                "symlinks": sum(mode == "120000" for mode, _ in expected_entries.values()),
                "repaired_paths": 0, "differing_paths": 0, "diff_sample": "",
                "worktree_clean": True, "git_status": "", "seconds": 0.0,
                "reused": True, "verification": "version_scope_git_blob_hash_exact",
                "source_objects": "official_swebench_image_git",
            }
    if dst.exists():
        # A verified tree is reused above. A partial tree, including a sibling
        # process interrupted midway through extraction, is rebuilt in place from
        # the audited object store without touching historical result directories.
        import shutil

        def writable_remove(function, path, _exception):
            # Git pack files are read-only on Windows. Restore write permission
            # before removing only the already-validated current case source tree.
            os.chmod(path, 0o700)
            function(path)

        shutil.rmtree(dst, onerror=writable_remove)
    dst.mkdir(parents=True)
    archive_path = dst.parent / f".{qid}.base.tar"
    try:
        created = subprocess.run(
            ["git", "-C", str(store), "archive", "--format=tar",
             f"--output={archive_path}", commit],
            capture_output=True, timeout=1800,
        )
        if created.returncode != 0:
            detail = created.stderr[-800:].decode("utf-8", "replace")
            raise RuntimeError(f"official image archive failed for {qid}: {detail}")
        archive = subprocess.run(
            ["tar", "-xf", str(archive_path), "-C", str(dst)],
            capture_output=True, timeout=1800,
        )
        if archive.returncode != 0:
            detail = archive.stderr[-800:].decode("utf-8", "replace")
            raise RuntimeError(f"official image tree extraction failed for {qid}: {detail}")
    finally:
        archive_path.unlink(missing_ok=True)
    from scripts.repair.build_source_trees import commit_tree, repair_path
    commit_tree(dst, qid, commit)
    actual_entries = tree_entries(dst, "HEAD")
    differing = sorted(
        path for path in set(expected_entries) | set(actual_entries)
        if expected_entries.get(path) != actual_entries.get(path)
    )
    for path in differing:
        if path not in expected_entries:
            target = dst / path
            if target.is_symlink() or target.is_file():
                target.unlink()
            continue
        mode, sha = expected_entries[path]
        repair_path(store, dst, path, mode, sha, None)
    if differing:
        git("-C", str(dst), "add", "-A", "-f")
        git("-C", str(dst), "commit", "-q", "--amend", "--no-verify", "-m",
            f"Stage 2 base tree for {qid} @ {commit}")
    # ``git archive`` omits Gitlinks because their content lives in another
    # repository. Remove the empty placeholder without ever deleting the
    # historical task or result directories.
    gitlinks = sorted(path for path, (mode, _sha) in expected_entries.items()
                      if mode == "160000")
    for path in gitlinks:
        target = dst / path
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            target.rmdir()
        git("-C", str(dst), "update-index", "--force-remove", "--", path,
            check=False)
    if gitlinks:
        git("-C", str(dst), "commit", "-q", "--amend", "--no-verify", "-m",
            f"Stage 2 base tree for {qid} @ {commit}")
    actual = git("-C", str(dst), "rev-parse", "HEAD^{tree}")
    status = git("-C", str(dst), "status", "--porcelain")
    actual_entries = tree_entries(dst, "HEAD")
    expected_blobs = {path: value for path, value in expected_entries.items()
                      if value[0] != "160000"}
    actual_blobs = {path: value for path, value in actual_entries.items()
                    if value[0] != "160000"}
    gitlinks = sorted(path for path, (mode, _sha) in expected_entries.items()
                      if mode == "160000")
    # ``git archive`` cannot materialize a Gitlink/submodule directory. The
    # authoritative base commit is still recoverable exactly; record the omitted
    # links explicitly instead of claiming the materialized tree id is identical.
    exact = (actual_blobs == expected_blobs and not status and
             not any(path not in expected_entries for path in actual_entries))
    verification = ("version_scope_git_blob_hash_exact_gitlinks_omitted"
                    if gitlinks else "version_scope_git_blob_hash_exact")
    result = {
        "qid": qid, "repo": task["repo"], "base_commit": commit,
        "source_tree": str(dst), "expected_tree": expected,
        "materialized_tree": actual, "exact": exact,
        "tracked_paths": len(expected_blobs), "materialized_paths": len(actual_blobs),
        "gitlink_paths": gitlinks,
        "gitlink_count": len(gitlinks),
        "symlinks": sum(mode == "120000" for mode, _ in expected_entries.values()),
        "repaired_paths": len(expected_entries), "differing_paths": 0 if exact else -1,
        "diff_sample": "", "worktree_clean": not status,
        "git_status": status[:500], "seconds": 0.0, "reused": False,
        "verification": verification,
        "source_objects": "official_swebench_image_git",
    }
    if not exact:
        raise RuntimeError(f"official image tree failed exact validation for {qid}: "
                           f"expected={expected} actual={actual}")
    return result


def selected_cases(sample: dict, groups: set[str], qids: set[str]) -> list[tuple[str, int, dict]]:
    rows: list[tuple[str, int, dict]] = []
    for group in GROUPS:
        if group not in groups:
            continue
        key = f"{group}_candidates"
        for index, candidate in enumerate(sample[key], start=1):
            if not qids or candidate["case_id"] in qids:
                rows.append((group, index, candidate))
    unknown = qids - {row[2]["case_id"] for row in rows}
    if unknown:
        raise ValueError(f"unknown or excluded case ids: {sorted(unknown)}")
    return rows


def read_metadata(path: Path) -> dict[str, dict]:
    import pyarrow.parquet as pq

    rows = pq.read_table(path).to_pylist()
    return {row["instance_id"]: row for row in rows}


def load_swebench() -> tuple[object, object]:
    """Load the pinned harness from a known environment, independent of the caller."""
    candidates = [
        Path("/home/three/ir-work/venvs/swebench_legacy/lib/python3.12/site-packages"),
        Path("/home/three/ir-work/venvs/s23_harness/lib/python3.12/site-packages"),
    ]
    for candidate in candidates:
        if candidate.is_dir() and str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
        try:
            test_spec = importlib.import_module("swebench.harness.test_spec.python")
            constants = importlib.import_module("swebench.harness.constants")
            return test_spec.make_eval_script_list_py, constants.MAP_REPO_VERSION_TO_SPECS
        except (ImportError, ModuleNotFoundError):
            if str(candidate) in sys.path:
                sys.path.remove(str(candidate))
    raise RuntimeError("pinned SWE-bench TestSpec generator is not importable")


def gold_record(metadata: dict, candidate: dict) -> dict:
    files = list(dict.fromkeys(match.group(2) for match in DIFF_PATH.finditer(metadata["patch"])))
    return {
        "qid": metadata["instance_id"], "repo": metadata["repo"],
        "version": metadata["version"], "base_commit": metadata["base_commit"],
        "environment_setup_commit": metadata.get("environment_setup_commit"),
        "patch": metadata["patch"], "test_patch": metadata["test_patch"],
        "fail_to_pass": parse_list(metadata["FAIL_TO_PASS"]),
        "pass_to_pass": parse_list(metadata["PASS_TO_PASS"]),
        "gold_files": files,
        "metadata_instance_sha256": hashlib.sha256(json.dumps(
            metadata, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest(),
        "gold_patch_sha256": hashlib.sha256(metadata["patch"].encode()).hexdigest(),
        "test_patch_sha256": hashlib.sha256(metadata["test_patch"].encode()).hexdigest(),
        "sample_case_id": candidate["case_id"],
    }


def spec_payload(gold: dict, cache_dir: Path | None = None) -> dict:
    make_eval_script_list_py, repo_specs = load_swebench()

    instance = {
        "repo": gold["repo"], "instance_id": gold["qid"], "version": gold["version"],
        "base_commit": gold["base_commit"],
        "environment_setup_commit": gold["environment_setup_commit"],
        "patch": gold["patch"], "test_patch": gold["test_patch"],
        "problem_statement": "", "hints_text": "", "created_at": "",
        "FAIL_TO_PASS": json.dumps(gold["fail_to_pass"]),
        "PASS_TO_PASS": json.dumps(gold["pass_to_pass"]),
    }
    specs = repo_specs[gold["repo"]][gold["version"]]
    cached = (Path(cache_dir) / f"{gold['qid']}.json") if cache_dir else None
    if cached and cached.is_file():
        cached_data = json.loads(cached.read_text())
        if cached_data.get("test_patch_sha256") != gold["test_patch_sha256"]:
            raise ValueError(f"TestSpec cache test patch mismatch for {gold['qid']}")
        eval_script_list = cached_data["eval_script_list"]
    else:
        eval_script_list = make_eval_script_list_py(instance, specs, "testbed",
                                                    "/testbed", gold["base_commit"],
                                                    gold["test_patch"])
        if cached:
            cached.parent.mkdir(parents=True, exist_ok=True)
            write_json(cached, {"instance_id": gold["qid"],
                                "test_patch_sha256": gold["test_patch_sha256"],
                                "eval_script_list": eval_script_list})
    eval_script = "\n".join(["#!/bin/bash", "set -uxo pipefail", *eval_script_list]) + "\n"
    native_key = f"sweb.eval.x86_64.{gold['qid'].lower()}:latest"
    return {
        "instance_id": gold["qid"], "repo": gold["repo"], "version": gold["version"],
        "instance_image_key": f"swebench/sweb.eval.x86_64.{gold['qid'].replace('__', '_1776_')}:latest",
        "native_instance_image_key": native_key,
        "spec_generator": "swebench==3.0.17",
        "eval_script": eval_script, "fail_to_pass": gold["fail_to_pass"],
        "pass_to_pass": gold["pass_to_pass"],
        "eval_script_sha256": hashlib.sha256(eval_script.encode()).hexdigest(),
        "test_command": eval_script_list[-4] if len(eval_script_list) >= 4 else None,
    }


def harness_metadata(gold: dict) -> dict:
    """Return the authoritative instance fields consumed by official TestSpec."""
    return {
        "repo": gold["repo"], "instance_id": gold["qid"], "version": gold["version"],
        "base_commit": gold["base_commit"],
        "environment_setup_commit": gold.get("environment_setup_commit"),
        "patch": gold["patch"], "test_patch": gold["test_patch"],
        "problem_statement": "", "hints_text": "", "created_at": "",
        "FAIL_TO_PASS": json.dumps(gold["fail_to_pass"]),
        "PASS_TO_PASS": json.dumps(gold["pass_to_pass"]),
    }


def index_dense_coverage(root: Path, repo: str, commit: str,
                         qid: str | None = None,
                         dense_root: Path = Path("/home/three/ir-work/s23/dense")) -> dict:
    paths = sorted(str(path.relative_to(root)).replace("\\", "/") for path in root.rglob("*")
                   if path.is_file() and ".git" not in path.parts)
    ids_path = Path("/home/three/ir-work/cache/swerank/docs_ids.json")
    shared = json.loads(ids_path.read_text()) if ids_path.exists() else {"ids": []}
    ids = set()
    for doc_id in shared.get("ids", []):
        if not doc_id.startswith(f"{repo}:"):
            continue
        _repo, shared_commit, path = doc_id.split(":", 2)
        if commit.startswith(shared_commit):
            ids.add(f"{repo}:{commit}:{path}")
    # Case ids are not always equal to source-directory names. Resolve the
    # version-scoped cache by case id and keep the source path only as a
    # compatibility fallback for older callers.
    scoped_ids = Path(dense_root) / (qid or root.name) / "docs_ids.json"
    if scoped_ids.exists():
        ids.update(json.loads(scoped_ids.read_text())["ids"])
    exact = {f"{repo}:{commit}:{path}" for path in paths}
    return {"paths": len(paths), "dense_exact_ids": len(ids & exact),
            "dense_path_coverage": round(len(ids & exact) / len(paths), 6) if paths else 0.0}


def refresh_dense_coverage(work: Path, qid: str, dense_root: Path | None = None) -> dict:
    """Refresh only the persisted Dense fingerprint from an existing cache.

    This deliberately does not materialize source, build an index, or run a
    test. It is safe to repeat after an interrupted encoding job and prevents a
    stale zero coverage value from being mistaken for a failed encoding.
    """
    provenance_path = work / "gates" / qid / "provenance.json"
    index_path = work / "gates" / qid / "index.json"
    if not provenance_path.is_file() or not index_path.is_file():
        raise RuntimeError(f"prepared gate metadata missing for {qid}")
    provenance = json.loads(provenance_path.read_text())
    source = provenance["source"]
    coverage = index_dense_coverage(
        Path(source["source_tree"]), source["repo"], source["base_commit"], qid,
        dense_root or work / "dense",
    )
    payload = json.loads(index_path.read_text())
    payload["dense"] = coverage
    write_json(index_path, payload)
    return coverage


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", default="results/s23/sample.json")
    ap.add_argument("--metadata", default="/home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet")
    ap.add_argument("--mirror", default="/home/three/ir-work/gitmirror")
    ap.add_argument("--work-root", default="/home/three/ir-work/s23")
    ap.add_argument("--groups", nargs="+", choices=GROUPS, default=["final", "development"])
    ap.add_argument("--qids", nargs="*")
    ap.add_argument("--skip-index", action="store_true")
    ap.add_argument("--skip-spec", action="store_true")
    ap.add_argument("--prepare-only", action="store_true",
                    help="materialize source, metadata and TestSpec without writing tasks.json")
    ap.add_argument("--image-git-root", default=None,
                    help="use extracted official image Git stores under this root")
    ap.add_argument("--image-registry", default="docker.1ms.run")
    ap.add_argument("--spec-cache", default=None)
    args = ap.parse_args()

    sample = json.loads((ROOT / args.sample).read_text())
    metadata = read_metadata(Path(args.metadata))
    rows = selected_cases(sample, set(args.groups), set(args.qids or []))
    work = Path(args.work_root)
    tasks = []
    for group, order, candidate in rows:
        qid = candidate["case_id"]
        row = metadata[qid]
        task = {"qid": qid, "repo": candidate["repo"], "base_commit": candidate["base_commit"]}
        if args.image_git_root:
            try:
                image_git_store(Path(args.image_git_root), qid, candidate["repo"],
                                candidate["base_commit"])
            except RuntimeError:
                image = (f"{args.image_registry}/swebench/"
                         f"sweb.eval.x86_64.{qid.replace('__', '_1776_')}:latest")
                import_image_git(image, qid, Path(args.image_git_root),
                                 candidate["base_commit"])
            source = ensure_source_from_image_git(task, Path(args.image_git_root), work)
        else:
            source = ensure_source(task, Path(args.mirror), work)
        if not source["exact"] or not source["worktree_clean"]:
            raise RuntimeError(f"source tree failed exact validation: {qid}")
        source.update({"group": group, "order": order})
        gold = gold_record(row, candidate)
        spec = None if args.skip_spec else spec_payload(gold, Path(args.spec_cache) if args.spec_cache else None)
        gate = work / "gates" / qid
        gate.mkdir(parents=True, exist_ok=True)
        write_json(work / "gold" / f"{qid}.json", gold)
        write_json(gate / "harness_metadata.json", harness_metadata(gold))
        (work / "issues").mkdir(parents=True, exist_ok=True)
        issue_path = work / "issues" / f"{qid}.md"
        issue_path.write_text(row["problem_statement"])
        if spec:
            (gate / "eval.sh").write_text(spec["eval_script"])
            write_json(gate / "test_spec.json", spec)
        elif (gate / "test_spec.json").exists():
            spec = json.loads((gate / "test_spec.json").read_text())
        write_json(gate / "provenance.json", {
            "case_id": qid, "group": group, "order": order,
            "source": source, "metadata": {
                "path": args.metadata, "sha256": sha256(Path(args.metadata)),
                "instance_sha256": gold["metadata_instance_sha256"],
                "gold_patch_sha256": gold["gold_patch_sha256"],
                "test_patch_sha256": gold["test_patch_sha256"],
            },
            "issue_sha256": sha256(issue_path),
            "eval_script_sha256": spec["eval_script_sha256"] if spec else None,
        })
        result = {
            **source, "gold_path": str(work / "gold" / f"{qid}.json"),
            "issue_path": str(issue_path),
            "spec_path": str(gate / "test_spec.json") if spec else None,
            "eval_script_path": str(gate / "eval.sh") if spec else None,
            "gold_files": gold["gold_files"], "fail_to_pass_count": len(gold["fail_to_pass"]),
            "pass_to_pass_count": len(gold["pass_to_pass"]),
        }
        if not args.skip_index:
            index_dir = work / "indexes" / qid
            manifest = write_index(Path(source["source_tree"]), index_dir,
                                   repo=source["repo"], commit=source["base_commit"])
            coverage = index_dense_coverage(Path(source["source_tree"]), source["repo"],
                                            source["base_commit"], qid)
            result.update({"index_path": str(index_dir), "index_manifest": manifest,
                           "dense": coverage})
            write_json(gate / "index.json", {"index": manifest, "dense": coverage})
        if args.prepare_only:
            print(json.dumps({"qid": qid, "exact": source["exact"],
                              "tracked_paths": source["tracked_paths"],
                              "spec": spec is not None}, ensure_ascii=False), flush=True)
            continue
        tasks.append(result)
        tasks_path = work / "tasks.json"
        merged = {item["qid"]: item for item in (
            json.loads(tasks_path.read_text()) if tasks_path.exists() else [])}
        merged[qid] = result
        write_json(tasks_path, sorted(merged.values(), key=lambda item: (
            GROUPS.index(item["group"]), item["order"])))
        print(json.dumps({"qid": qid, "exact": source["exact"],
                          "tracked_paths": source["tracked_paths"],
                          "functions": result.get("index_manifest", {}).get("functions"),
                          "dense": result.get("dense")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
