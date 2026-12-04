"""Materialize and freeze the Stage 2.3 case inputs on WSL ext4."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.repair.build_source_trees import build_task, mirror_for  # noqa: E402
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
    """Build exact trees, repairing partial-mirror omissions from the corpus."""
    qid = task["qid"]
    mirror = mirror_for(task["repo"], mirror_root)
    expected = git("-C", str(mirror), "rev-parse", f"{task['base_commit']}^{{tree}}")
    entries = {}
    output = git("-C", str(mirror), "ls-tree", "-r", "-z", task["base_commit"])
    for record in output.split("\0"):
        if not record:
            continue
        header, path = record.split("\t", 1)
        mode, kind, sha = header.split()
        if kind == "blob":
            entries[path] = (mode, sha)
    # Existing complete views or previous exact builds are preferred.
    candidates = [work / "src" / qid,
                  Path("/home/three/ir-work/views") / task["repo"].replace("/", "__") /
                  task["base_commit"][:8]]
    for candidate in candidates:
        if not candidate.exists():
            continue
        actual = git("-C", str(candidate), "rev-parse", "HEAD^{tree}")
        status = git("-C", str(candidate), "status", "--porcelain")
        if actual == expected and not status:
            return {"qid": qid, "repo": task["repo"], "base_commit": task["base_commit"],
                    "source_tree": str(candidate), "expected_tree": expected,
                    "materialized_tree": actual, "exact": True,
                    "tracked_paths": len(entries), "materialized_paths": len(entries),
                    "symlinks": sum(mode == "120000" for mode, _ in entries.values()),
                    "repaired_paths": 0, "differing_paths": 0, "diff_sample": "",
                    "worktree_clean": True, "git_status": "", "seconds": 0.0,
                    "reused": True}
    try:
        result = build_task(task, mirror_root, work / "src")
        if result["exact"] and result["worktree_clean"]:
            return result
    except Exception as exc:  # noqa: BLE001
        build_error = f"{type(exc).__name__}: {exc}"
    else:
        build_error = "tree differs from Git"

    # Corpus text is usable only when its Git blob hash is identical to the tree.
    dst = work / "src" / qid
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    corpus_text = {}
    corpus_root = ROOT / "datasets/SWEbenchCodeRetrieval/corpus"
    prefixes = [f"{task['repo']}:{task['base_commit'][:8]}:",
                f"{task['repo']}:{task['base_commit']}:"]
    import pyarrow.parquet as pq
    for path in sorted(corpus_root.glob("*.parquet")):
        table = pq.read_table(path, columns=["id", "text"])
        for doc_id, text in zip(table["id"].to_pylist(), table["text"].to_pylist()):
            doc_id = str(doc_id)
            prefix = next((item for item in prefixes if doc_id.startswith(item)), None)
            if prefix:
                corpus_text[doc_id[len(prefix):]] = text or ""
    def blob_sha(data: bytes) -> str:
        return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    repaired = 0
    missing = []
    for rel, (mode, sha) in entries.items():
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        data = None
        if rel in corpus_text:
            encoded = corpus_text[rel].encode("utf-8")
            if blob_sha(encoded) == sha:
                data = encoded
        if data is None:
            proc = subprocess.run(["git", "-C", str(mirror), "cat-file", "blob", sha],
                                  capture_output=True, timeout=60)
            if proc.returncode == 0 and blob_sha(proc.stdout) == sha:
                data = proc.stdout
        if data is None:
            missing.append(rel)
            continue
        if mode == "120000":
            target.symlink_to(data.decode("utf-8", "surrogateescape"))
        else:
            target.write_bytes(data)
            target.chmod(0o755 if mode == "100755" else 0o644)
        repaired += 1
    if missing:
        raise RuntimeError(f"cannot recover {len(missing)} exact blobs for {qid}: {missing[:8]}")
    from scripts.repair.build_source_trees import commit_tree
    commit_tree(dst, qid, task["base_commit"])
    actual = git("-C", str(dst), "rev-parse", "HEAD^{tree}")
    return {"qid": qid, "repo": task["repo"], "base_commit": task["base_commit"],
            "source_tree": str(dst), "expected_tree": expected, "materialized_tree": actual,
            "exact": actual == expected, "tracked_paths": len(entries),
            "materialized_paths": len(entries), "symlinks": sum(mode == "120000" for mode, _ in entries.values()),
            "repaired_paths": repaired, "differing_paths": 0 if actual == expected else -1,
            "diff_sample": "", "worktree_clean": not git("-C", str(dst), "status", "--porcelain"),
            "git_status": "", "seconds": 0.0, "reused": False,
            "recovery": "corpus-or-mirror-blob-exact", "build_error": build_error}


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


def spec_payload(gold: dict) -> dict:
    from swebench.harness.test_spec.python import make_eval_script_list_py
    from swebench.harness.constants import MAP_REPO_VERSION_TO_SPECS

    instance = {
        "repo": gold["repo"], "instance_id": gold["qid"], "version": gold["version"],
        "base_commit": gold["base_commit"],
        "environment_setup_commit": gold["environment_setup_commit"],
        "patch": gold["patch"], "test_patch": gold["test_patch"],
        "problem_statement": "", "hints_text": "", "created_at": "",
        "FAIL_TO_PASS": json.dumps(gold["fail_to_pass"]),
        "PASS_TO_PASS": json.dumps(gold["pass_to_pass"]),
    }
    specs = MAP_REPO_VERSION_TO_SPECS[gold["repo"]][gold["version"]]
    eval_script_list = make_eval_script_list_py(instance, specs, "testbed",
                                                "/testbed", gold["base_commit"],
                                                gold["test_patch"])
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


def index_dense_coverage(root: Path, repo: str, commit: str) -> dict:
    paths = sorted(str(path.relative_to(root)).replace("\\", "/") for path in root.rglob("*")
                   if path.is_file() and ".git" not in path.parts)
    ids_path = Path("/home/three/ir-work/cache/swerank/docs_ids.json")
    ids = set(json.loads(ids_path.read_text())["ids"]) if ids_path.exists() else set()
    scoped_ids = Path("/home/three/ir-work/s23/dense") / root.name / "docs_ids.json"
    if scoped_ids.exists():
        ids.update(json.loads(scoped_ids.read_text())["ids"])
    exact = {f"{repo}:{commit}:{path}" for path in paths}
    return {"paths": len(paths), "dense_exact_ids": len(ids & exact),
            "dense_path_coverage": round(len(ids & exact) / len(paths), 6) if paths else 0.0}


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
        source = ensure_source(task, Path(args.mirror), work)
        if not source["exact"] or not source["worktree_clean"]:
            raise RuntimeError(f"source tree failed exact validation: {qid}")
        source.update({"group": group, "order": order})
        gold = gold_record(row, candidate)
        spec = None if args.skip_spec else spec_payload(gold)
        gate = work / "gates" / qid
        gate.mkdir(parents=True, exist_ok=True)
        write_json(work / "gold" / f"{qid}.json", gold)
        (work / "issues").mkdir(parents=True, exist_ok=True)
        issue_path = work / "issues" / f"{qid}.md"
        issue_path.write_text(row["problem_statement"])
        if spec:
            (gate / "eval.sh").write_text(spec["eval_script"])
            write_json(gate / "test_spec.json", spec)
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
                                            source["base_commit"])
            result.update({"index_path": str(index_dir), "index_manifest": manifest,
                           "dense": coverage})
            write_json(gate / "index.json", {"index": manifest, "dense": coverage})
        tasks.append(result)
        merged = {item["qid"]: item for item in (
            json.loads((work / "tasks.json").read_text()) if (work / "tasks.json").exists() else [])}
        merged[qid] = result
        write_json(work / "tasks.json", sorted(merged.values(), key=lambda item: (
            GROUPS.index(item["group"]), item["order"])))
        print(json.dumps({"qid": qid, "exact": source["exact"],
                          "tracked_paths": source["tracked_paths"],
                          "functions": result.get("index_manifest", {}).get("functions"),
                          "dense": result.get("dense")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
