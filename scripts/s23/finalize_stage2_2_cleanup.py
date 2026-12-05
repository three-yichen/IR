"""Write the immutable executed-cleanup manifest and before/after summary."""

from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORK = "/home/three/ir-work"

SRC_DELETED = """
psf__requests-1724 sympy__sympy-12489 pytest-dev__pytest-7205
matplotlib__matplotlib-25122 pydata__xarray-7393 scikit-learn__scikit-learn-12682
django__django-16661 pydata__xarray-4356 psf__requests-6028 django__django-16032
pylint-dev__pylint-4970 sphinx-doc__sphinx-8638 psf__requests-2931
astropy__astropy-12907 pylint-dev__pylint-8898 django__django-11885
sphinx-doc__sphinx-7590 matplotlib__matplotlib-20676 pytest-dev__pytest-7521
pydata__xarray-6461 pylint-dev__pylint-6528 psf__requests-1766
astropy__astropy-14508 scikit-learn__scikit-learn-11310 sympy__sympy-18763
pytest-dev__pytest-5262 astropy__astropy-14096 matplotlib__matplotlib-20488
""".split()
INDEX_DELETED = """
psf__requests-1724 sympy__sympy-12489 pytest-dev__pytest-7205 pydata__xarray-7393
scikit-learn__scikit-learn-12682 django__django-16661 pydata__xarray-4356
psf__requests-6028 django__django-16032 pylint-dev__pylint-4970
sphinx-doc__sphinx-8638 psf__requests-2931 astropy__astropy-12907
pylint-dev__pylint-8898 django__django-11885 sphinx-doc__sphinx-7590
matplotlib__matplotlib-20676 pytest-dev__pytest-7521 pydata__xarray-6461
pylint-dev__pylint-6528 psf__requests-1766 astropy__astropy-14508
scikit-learn__scikit-learn-11310 sympy__sympy-18763 pytest-dev__pytest-5262
astropy__astropy-14096 matplotlib__matplotlib-20488
""".split()
DENSE_DELETED = """
psf__requests-1724 sympy__sympy-12489 pytest-dev__pytest-7205 pydata__xarray-7393
scikit-learn__scikit-learn-12682 pydata__xarray-4356 astropy__astropy-12907
pylint-dev__pylint-8898 django__django-11885 sphinx-doc__sphinx-7590
pytest-dev__pytest-7521 pylint-dev__pylint-6528 psf__requests-1766
pytest-dev__pytest-5262
""".split()
IMAGE_GIT_DELETED = """
psf__requests-1724 pytest-dev__pytest-7205 pydata__xarray-7393
scikit-learn__scikit-learn-12682 psf__requests-6028 sphinx-doc__sphinx-8638
pylint-dev__pylint-8898 pytest-dev__pytest-7521 pylint-dev__pylint-6528
astropy__astropy-14508 sympy__sympy-18763 astropy__astropy-14096
""".split()

DOCKER_IMAGES = """
matplotlib__matplotlib-20676 matplotlib__matplotlib-20488 pydata__xarray-7393
pydata__xarray-4356 sympy__sympy-18763 sympy__sympy-12489
sphinx-doc__sphinx-8638 sphinx-doc__sphinx-7590
scikit-learn__scikit-learn-12682 scikit-learn__scikit-learn-11310
pytest-dev__pytest-7521 pytest-dev__pytest-7205 pylint-dev__pylint-8898
pytest-dev__pytest-5262 pylint-dev__pylint-4970 pylint-dev__pylint-6528
pydata__xarray-6461 psf__requests-6028 psf__requests-2931 psf__requests-1766
psf__requests-1724 django__django-16661 django__django-16032
django__django-11885 astropy__astropy-14508 astropy__astropy-14096
""".split()

RESIDUE = [
    "/home/three/ir-work/gitmirror/django__django-179ee13eb37348cd87169a198aec18fedccc8668.tar.gz.corrupt-20261120T200516",
    "/home/three/ir-work/gitmirror/django__django-1136aa5005f0ae70fea12796b7e37d6f027b9263.tar.gz.tmp",
    "/home/three/ir-work/gitmirror/matplotlib__matplotlib-5ec2bd279729ff534719b8bf238dbbca907b93c5.tar.gz.tmp",
    "/home/three/ir-work/gitmirror/sympy__sympy-b9af885473ad7e34b5b0826cb424dd26d8934670.tar.gz.tmp",
]
RESIDUE_BYTES = [1101824, 3637248, 552960, 7569408]


def image_name(case_id: str) -> str:
    suffix = case_id.replace("__", "_1776_")
    return f"docker.1ms.run/swebench/sweb.eval.x86_64.{suffix}:latest"


def main() -> None:
    manifest = ROOT / "results/repair/stage2_2_cleanup_manifest.csv"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    fields = ("kind", "group", "resource", "path", "count", "size_bytes",
              "size_measurement", "action", "reason", "status")
    rows = []
    for group, case_ids in (
        ("src", SRC_DELETED), ("indexes", INDEX_DELETED),
        ("dense", DENSE_DELETED), ("image-git", IMAGE_GIT_DELETED),
    ):
        for case_id in case_ids:
            rows.append({
                "kind": "case_asset", "group": group, "resource": case_id,
                "path": f"{WORK}/s23/{group}/{case_id}", "count": 1,
                "size_bytes": "", "size_measurement": "not_captured_before_deletion",
                "action": "rmtree",
                "reason": "case-specific heavy asset outside frozen 27", "status": "done",
            })
    for path, size in zip(RESIDUE, RESIDUE_BYTES):
        rows.append({"kind": "download_residue", "group": "", "resource": path,
                     "path": path, "count": 1, "size_bytes": size,
                     "size_measurement": "exact_bytes_before_deletion",
                     "action": "unlink", "reason": "aborted or corrupt download",
                     "status": "done"})
    for case_id in DOCKER_IMAGES:
        name = image_name(case_id)
        rows.append({"kind": "docker_image", "group": "", "resource": name,
                     "path": name, "count": 1, "size_bytes": "",
                     "size_measurement": "image_layer_not_attributed",
                     "action": "docker-rmi",
                     "reason": "official image for non-frozen candidate", "status": "done"})
    rows.append({"kind": "docker_container", "group": "",
                 "resource": "s23-inspect-django11885",
                 "path": "s23-inspect-django11885", "count": 1,
                 "size_bytes": "", "size_measurement": "container_layer_not_attributed",
                 "action": "docker-rm",
                 "reason": "exited inspection container for rejected candidate", "status": "done"})
    with manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    before_after = {
        "filesystem": {
            "before": {"used_bytes": 190077050880, "available_bytes": 836031549440},
            "after": {"used_bytes": 141005422592, "available_bytes": 885111947264},
            "released_bytes": 49080397824,
            "released_gib": 45.71,
        },
        "docker": {
            "before": {"labels": 62, "images_bytes_gb": 125.7, "containers": 2,
                       "volumes": 0, "build_cache_bytes": 0},
            "after": {"labels": 36, "images_bytes_gb": 79.24, "containers": 1,
                      "volumes": 0, "build_cache_bytes": 0},
        },
        "explicit_deleted_files_bytes": 3662273147,
        "case_directories_deleted": len(SRC_DELETED) + len(INDEX_DELETED)
        + len(DENSE_DELETED) + len(IMAGE_GIT_DELETED),
        "docker_images_deleted": len(DOCKER_IMAGES),
    }
    (ROOT / "results/eval/stage2_2_storage_before_after.json").write_text(
        json.dumps(before_after, indent=2) + "\n", encoding="utf-8"
    )

    report = ROOT / "reports/stage2_2_cleanup.md"
    report.write_text(
        "# Stage 2.2 Cleanup\n\n"
        "## Result\n\n"
        "Cleanup was executed with an explicit manifest. WSL available space increased from "
        "836,031,549,440 bytes to 885,111,947,264 bytes, releasing 49,080,397,824 bytes "
        "(45.71 GiB). Docker storage decreased from 125.7 GB to 79.24 GB, and image labels "
        "decreased from 62 to 36.\n\n"
        "The cleanup removed 28 source snapshots, 27 file-index directories, 14 case Dense "
        "directories, 12 image-Git directories, 26 rejected-candidate image labels, one exited "
        "inspection container, and four aborted/corrupt Git download files. These assets belonged "
        "to candidates outside the frozen 27. The manifest records one row per exact case-directory "
        "path, image label, container and download residue.\n\n"
        "The exact byte size of each of the 81 deleted case directories was not captured before "
        "deletion, so those cells remain blank and are marked `not_captured_before_deletion`; they "
        "are not reported as zero. The measured aggregate explicit-file deletion was 3,662,273,147 "
        "bytes. Docker layer sizes are not attributed to individual labels. The authoritative total "
        "storage effect is the before/after filesystem and Docker measurements below.\n\n"
        "## Preserved assets\n\n"
        "All 27 frozen-case sources, Gold patches, TestSpecs, valid indexes and graphs remain. "
        "`mwaskom__seaborn-3069` has no case-specific Dense directory; this is explicitly recorded "
        "as a retrieval-stage asset gap and does not change its official Base/Gold admission. "
        "All nine historical development cases retain their separate A-E results. "
        "The authoritative Git mirrors, shared 58,058-document Dense cache, embedding model, "
        "SWE-bench metadata, historical logs and prompts were preserved. `lucene-lab` remains "
        "because its purpose is not established.\n\n"
        "## Evidence\n\n"
        "- `results/repair/stage2_2_cleanup_manifest.csv`\n"
        "- `results/eval/stage2_2_storage_before_after.json`\n"
        "- `results/eval/stage2_2_storage_inventory.csv`\n"
        "- `reports/stage2_2_storage_audit.md`\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
