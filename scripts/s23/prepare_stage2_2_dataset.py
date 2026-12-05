"""Finalize and validate the frozen Stage 2.2 22+5 dataset manifests."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "datasets/stage2_2/dataset_manifest.json"
DEV_MANIFEST = ROOT / "datasets/stage2_2/development/manifest.json"
FINAL_MANIFEST = ROOT / "datasets/stage2_2/final_test/manifest.json"
INVENTORY = ROOT / "results/repair/stage2_2_dataset_inventory.csv"
HISTORICAL_GATES = ROOT / "results/eval/stage2_2_merged_task_gates.json"

HISTORICAL_GRAPH_PATHS = {
    "django__django-13033": "/home/three/ir-work/graphs/a59de6e89e8dc1f3e71c9a5a5bbceb373ea5247e.pkl",
    "django__django-14053": "/home/three/ir-work/stage2_1_app/graphs/179ee13eb37348cd87169a198aec18fedccc8668.pkl",
    "django__django-10880": "/home/three/ir-work/stage2_1_app/graphs/838e432e3e5519c5383d12018e6c78f8ec7833c1.pkl",
    "django__django-16408": "/home/three/ir-work/stage2_1_app/graphs/ef85b6bf0bc5a8b194f0724cf5bbedbcee402b96.pkl",
    "django__django-12851": "/home/three/ir-work/stage2_1_app/graphs/ccb1cfb64e919e163c51995ed99bff3c92d7d006.pkl",
    "sphinx-doc__sphinx-9698": "/home/three/ir-work/stage2_1_app/graphs/f050a7775dfc9000f55d023d36d925a8d02ccfa8.pkl",
    "sphinx-doc__sphinx-9128": "/home/three/ir-work/stage2_1_app/graphs/dfdc7626b5dd06bff3d326e6efddc492ef00c471.pkl",
    "sphinx-doc__sphinx-8264": "/home/three/ir-work/stage2_1_app/graphs/d1f8dddeff742ca09dca6ab829410248b919a5c5.pkl",
    "sphinx-doc__sphinx-7501": "/home/three/ir-work/stage2_1_app/graphs/50d2d289e150cb429de15770bdd48a723de8c45d.pkl",
}

LEGACY_IMAGES = {
    "django/django": "fb-django310:latest",
    "sphinx-doc/sphinx": "fb-sphinx39:latest",
    "sympy/sympy": "fb-sympy39:latest",
}


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wsl_path(path: str) -> Path | None:
    if path.startswith("/mnt/f/"):
        return Path("F:/") / path.removeprefix("/mnt/f/")
    if path.startswith("/home/"):
        return Path("F:/") / path.removeprefix("/")
    if path.startswith("/"):
        return None
    return ROOT / path


def wsl_exists(paths: list[str]) -> dict[str, bool]:
    if not paths:
        return {}
    script = "\n".join(f"test -e {json.dumps(path)} && printf '1\\n' || printf '0\\n'" for path in paths)
    proc = subprocess.run(
        ["wsl.exe", "-d", "Ubuntu", "-e", "bash", "-lc", script],
        capture_output=True, text=True, timeout=120, encoding="utf-8", errors="replace"
    )
    values = proc.stdout.splitlines()
    if proc.returncode != 0 or len(values) != len(paths):
        raise RuntimeError(f"WSL path probe failed: {proc.stderr[-1000:]}")
    return dict(zip(paths, (value.strip() == "1" for value in values)))


def historical_gate_map() -> dict[str, dict]:
    return {row["qid"]: row for row in load(HISTORICAL_GATES)}


def finalize_case(case: dict, historical: dict[str, dict]) -> dict:
    case = dict(case)
    case_id = case["case_id"]
    case["source_commit_tree_verified"] = bool(case.get("source_tree_matches_commit"))
    case["source_worktree_clean"] = bool(case.get("source_worktree_clean"))

    if case_id in historical:
        gate = historical[case_id]
        if gate.get("git_tree") != "PASS" or gate.get("snapshot") != "PASS":
            raise ValueError(f"historical source gate is not PASS for {case_id}")
        if gate.get("docker_base") != "PASS" or gate.get("docker_gold") != "PASS":
            raise ValueError(f"historical Docker gate is not PASS for {case_id}")
        case["historical_base_gate"] = gate["docker_base"]
        case["historical_gold_gate"] = gate["docker_gold"]
        case["official_base_gate"] = None
        case["official_gold_gate"] = None
        case["verification_basis"] = "historical_task_gate"
        case["verification_source"] = "results/eval/stage2_2_merged_task_gates.json"
        case["index_path"] = f"results/eval/stage2_1_index/{case_id}/retrieval.json"
        case["index_kind"] = "historical_retrieval_record"
        case["graph_path"] = HISTORICAL_GRAPH_PATHS[case_id]
        case["dense_path"] = "/home/three/ir-work/cache/swerank/docs_seq256_path1.npy"
        case["dense_kind"] = "shared_legacy_dense_cache"
        case["dense_documents"] = 58058
        case["dense_complete"] = True
        case["legacy_gate"] = {
            "git_tree": gate["git_tree"],
            "snapshot": gate["snapshot"],
            "index": gate.get("index"),
            "graph": gate.get("graph"),
            "docker_base": gate["docker_base"],
            "docker_gold": gate["docker_gold"],
            "formal_ready": gate.get("formal_ready"),
        }
        case["docker_image"] = LEGACY_IMAGES[case["repo"]]
    else:
        if case.get("official_base_gate") != "PASS" or case.get("official_gold_gate") != "PASS":
            raise ValueError(f"official Base/Gold evidence is not PASS for {case_id}")
        case["verification_basis"] = "official_swebench_harness"
        case["verification_source"] = case.get("official_evidence")
        case["historical_base_gate"] = None
        case["historical_gold_gate"] = None
        case["docker_image"] = (
            "swebench/sweb.eval.x86_64."
            + case_id.replace("__", "_1776_")
            + ":latest"
        )

    case["source_exact"] = bool(case["source_commit_tree_verified"])
    case["source_tree_matches_commit"] = bool(case["source_commit_tree_verified"])
    graph_path = case.get("graph_path")
    if not graph_path and case.get("index_path") and not case["index_path"].startswith("results/"):
        candidate = case["index_path"] + "/graph.pkl"
        if wsl_exists([candidate]).get(candidate, False):
            graph_path = candidate
    case["graph_path"] = graph_path
    if case_id == "astropy__astropy-8707":
        case["source_reference_note"] = (
            "Authoritative Git blob/tree identity passed. The live worktree differs only in "
            "line endings for astropy/config/tests/data/astropy.0.3.windows.cfg; retained "
            "without destructive normalization."
        )
    case["case_status"] = "ADMITTED_HISTORY" if case_id in historical else "ADMITTED"
    case["new_repair_experiment_started"] = False
    return case


def validate(manifest: dict) -> None:
    cases = manifest["cases"]
    ids = [case["case_id"] for case in cases]
    if len(cases) != 27 or len(ids) != len(set(ids)):
        raise ValueError("dataset must contain 27 unique cases")
    development = [case for case in cases if case["group"] in {"development", "development_history"}]
    final = [case for case in cases if case["group"] == "final_test"]
    if (len(development), len(final)) != (22, 5):
        raise ValueError(f"expected 22/5 split, got {len(development)}/{len(final)}")
    if {case["case_id"] for case in development} & {case["case_id"] for case in final}:
        raise ValueError("development and final test sets overlap")
    if sum(case["group"] == "development" for case in development) != 13:
        raise ValueError("new development case count is not 13")
    if sum(case["group"] == "development_history" for case in development) != 9:
        raise ValueError("historical development case count is not 9")

    path_fields = ("source_tree", "gold_path", "issue_path", "test_spec_path", "index_path", "dense_path", "graph_path")
    all_paths = {
        case[field] for case in cases for field in path_fields
        if case.get(field) and not case[field].startswith("results/")
    }
    all_paths.update(
        legacy for case in cases for legacy in case.get("legacy_results", [])
    )
    all_paths = sorted(all_paths)
    probes = wsl_exists(all_paths)
    for case in cases:
        for field in path_fields:
            value = case.get(field)
            if value and not value.startswith("results/") and not probes.get(value, False):
                if case["case_id"] == "mwaskom__seaborn-3069" and field == "dense_path":
                    continue
                raise ValueError(f"missing {field} for {case['case_id']}: {value}")
        evidence = case.get("official_evidence")
        evidence_paths = evidence.values() if isinstance(evidence, dict) else [evidence]
        for relative in evidence_paths:
            if relative and not (ROOT / relative).is_file():
                raise ValueError(f"missing evidence for {case['case_id']}: {relative}")
        for legacy in case.get("legacy_results", []):
            if not probes.get(legacy, False):
                raise ValueError(f"missing legacy result for {case['case_id']}: {legacy}")
        for digest_field in ("gold_patch_sha256", "test_patch_sha256"):
            digest = case[digest_field]
            if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
                raise ValueError(f"invalid {digest_field} for {case['case_id']}")
        if case["verification_basis"] == "official_swebench_harness":
            if (case["official_base_gate"], case["official_gold_gate"]) != ("PASS", "PASS"):
                raise ValueError(f"official gate not PASS for {case['case_id']}")
        else:
            if (case["historical_base_gate"], case["historical_gold_gate"]) != ("PASS", "PASS"):
                raise ValueError(f"historical gate not PASS for {case['case_id']}")

    images = sorted({case["docker_image"] for case in cases})
    image_probe = subprocess.run(
        ["wsl.exe", "-d", "Ubuntu", "-e", "docker", "image", "inspect", *images,
         "--format", "{{.RepoTags}}"],
        capture_output=True, text=True, timeout=120, encoding="utf-8", errors="replace"
    )
    if image_probe.returncode != 0:
        raise ValueError(f"Docker image probe failed: {image_probe.stderr[-1200:]}")


def inventory_rows(manifest: dict) -> list[dict]:
    fields = (
        "case_id", "group", "repo", "version", "base_commit", "expected_tree", "source_tree",
        "source_commit_tree_verified", "source_worktree_clean", "gold_path", "issue_path",
        "test_spec_path", "index_path", "dense_path", "graph_path", "docker_image",
        "f2p_count", "p2p_count",
        "verification_basis", "verification_source", "official_base_gate", "official_gold_gate",
        "historical_base_gate", "historical_gold_gate", "legacy_results", "case_status",
    )
    rows = []
    for case in manifest["cases"]:
        row = {field: case.get(field) for field in fields}
        row["gold_patch_sha256"] = case["gold_patch_sha256"]
        row["test_patch_sha256"] = case["test_patch_sha256"]
        row["legacy_results"] = ";".join(case.get("legacy_results", []))
        rows.append(row)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="validate without rewriting manifests")
    parser.add_argument("--summary", type=Path, default=None, help="write machine-readable summary")
    args = parser.parse_args()
    historical = historical_gate_map()
    manifest = load(MANIFEST)
    manifest["cases"] = [finalize_case(case, historical) for case in manifest["cases"]]
    manifest["historical_verification"] = {
        "source": "results/eval/stage2_2_merged_task_gates.json",
        "sha256": sha256(HISTORICAL_GATES),
        "reused_without_rerun": True,
    }
    manifest["heavy_asset_policy"] = {
        "source": "referenced_in_place",
        "copies_created": False,
        "indexes_or_graphs_rebuilt": False,
    }
    validate(manifest)
    summary = {
        "status": "PASS",
        "counts": manifest["counts"],
        "development_composition": manifest["development_composition"],
        "unique_case_ids": len({case["case_id"] for case in manifest["cases"]}),
        "disjoint": not (
            {case["case_id"] for case in manifest["cases"] if case["group"] in {"development", "development_history"}}
            & {case["case_id"] for case in manifest["cases"] if case["group"] == "final_test"}
        ),
        "historical_results_referenced": sum(len(case.get("legacy_results", [])) for case in manifest["cases"]),
        "official_verified": sum(case["verification_basis"] == "official_swebench_harness" for case in manifest["cases"]),
        "historical_verified": sum(case["verification_basis"] == "historical_task_gate" for case in manifest["cases"]),
        "dense_asset_missing": [
            case["case_id"] for case in manifest["cases"]
            if case.get("dense_path") and case["case_id"] == "mwaskom__seaborn-3069"
        ],
    }
    if args.summary:
        write_json(ROOT / args.summary, summary)
    if args.check:
        print(json.dumps(summary, ensure_ascii=False))
        return
    development = [case for case in manifest["cases"] if case["group"] in {"development", "development_history"}]
    final = [case for case in manifest["cases"] if case["group"] == "final_test"]
    dev = {key: value for key, value in manifest.items() if key != "cases"}
    dev["group"] = "development"
    dev["cases"] = development
    fin = {key: value for key, value in manifest.items() if key != "cases"}
    fin["group"] = "final_test"
    fin["cases"] = final
    write_json(MANIFEST, manifest)
    write_json(DEV_MANIFEST, dev)
    write_json(FINAL_MANIFEST, fin)
    for case in manifest["cases"]:
        group_dir = "development" if case["group"] in {"development", "development_history"} else "final_test"
        write_json(ROOT / f"datasets/stage2_2/{group_dir}/cases/{case['case_id']}.json", case)
    rows = inventory_rows(manifest)
    INVENTORY.parent.mkdir(parents=True, exist_ok=True)
    with INVENTORY.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({**summary, "inventory_rows": len(rows)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
