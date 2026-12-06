"""Run a task's real test suite in an isolated Docker container.

The tree under test is copied out of the agent's workspace, the SWE-bench test patch
is applied to that copy only, and the container runs with no network, capped CPU /
memory / PIDs and a writable tmpfs. Test patches never enter the repair workspace.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import GOLD, RUNS, read_json, windows_path, write_json  # noqa: E402

LEGACY_IMAGES = {"django/django": "fb-django310", "sympy/sympy": "fb-sympy39",
                 "sphinx-doc/sphinx": "fb-sphinx39"}
OFFICIAL_IMAGE = "swebench/sweb.eval.x86_64.{repo}-{instance}:latest"
IMAGE_MIRRORS = tuple(filter(None, os.environ.get(
    "S23_IMAGE_MIRRORS", "docker.1ms.run,docker.xuanyuan.me").split(",")))
IMAGE_AUTOPULL = os.environ.get("S23_IMAGE_AUTOPULL", "1").lower() not in ("0", "false", "no")
RUN_ARGS = ["--rm", "--network", "none", "--cpus", "2", "--memory", "3g", "--pids-limit", "256",
            "--tmpfs", "/tmp:rw,size=512m"]
ROBOCOPY = "/mnt/c/Windows/system32/robocopy.exe"
CMD = "/mnt/c/Windows/system32/cmd.exe"


def remove_tree(path: Path) -> None:
    if not path.exists():
        return
    subprocess.run([CMD, "/c", "rmdir", "/s", "/q", windows_path(path)], capture_output=True)


def copy_tree(src: Path, dst: Path) -> None:
    remove_tree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    subprocess.run([ROBOCOPY, windows_path(src), windows_path(dst), "/E", "/SL",
                    "/XD", ".git", "__pycache__",
                    "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/R:1", "/W:1"], capture_output=True)


def django_modules(f2p: list[str]) -> list[str]:
    modules = []
    for item in f2p:
        m = re.search(r"\(([^()]+)\)$", item)
        if not m:
            continue
        module = m.group(1).rsplit(".", 1)[0]
        if module not in modules:
            modules.append(module)
    return modules


def test_files(gold: dict) -> list[str]:
    return sorted({ln.split(" ", 1)[1][2:] for ln in gold["test_patch"].splitlines() if ln.startswith("--- a/")})


def django_test_patch_modules(gold: dict) -> list[str]:
    """Derive runnable Django test modules when F2P text has no test address."""
    modules = []
    for path in test_files(gold):
        if not path.startswith("tests/") or not path.endswith(".py"):
            continue
        module = path[len("tests/"):-len(".py")].replace("/", ".")
        if module and module not in modules:
            modules.append(module)
    return modules


def command(gold: dict) -> tuple[list[str], str]:
    repo = gold["repo"]
    if repo == "django/django":
        mods = django_modules(gold["fail_to_pass"]) or django_test_patch_modules(gold)
        return ["python", "tests/runtests.py", "--settings=test_sqlite", *mods, "--parallel", "1", "-v", "2"], " ".join(mods)
    if repo == "sympy/sympy":
        files = [f for f in test_files(gold) if f.startswith("sympy/") and "/tests/" in f]
        return ["python", "-m", "pytest", *files, "-v", "-p", "no:cacheprovider", "--tb=long"], " ".join(files)
    if repo == "sphinx-doc/sphinx":
        files = [f for f in test_files(gold) if f.startswith("tests/")]
        return ["python", "-m", "pytest", *files, "-v", "-p", "no:cacheprovider", "--tb=long"], " ".join(files)
    if repo in ("astropy/astropy", "matplotlib/matplotlib", "mwaskom/seaborn", "pallets/flask",
                "psf/requests", "pydata/xarray", "pylint-dev/pylint", "pytest-dev/pytest",
                "scikit-learn/scikit-learn"):
        files = test_files(gold)
        if not files:
            raise SystemExit(f"no test files in patch for {repo}")
        return ["python", "-m", "pytest", *files, "-v", "-p", "no:cacheprovider", "--tb=long"], " ".join(files)
    raise SystemExit(f"no runner configured for {repo}")


def official_image(gold: dict) -> str:
    """Return the exact SWE-bench image name used by the official harness.

    SWE-bench names images with the repository owner/repo encoded by ``_1776_``
    and only the issue suffix from the instance id.  For example,
    ``django__django-13033`` maps to
    ``sweb.eval.x86_64.django_1776_django-13033``.
    """
    repo = gold["repo"].replace("/", "_1776_")
    instance = gold.get("qid") or gold.get("instance_id")
    if not instance or "-" not in instance:
        raise ValueError(f"invalid SWE-bench instance id: {instance!r}")
    issue = instance.rsplit("-", 1)[-1]
    return OFFICIAL_IMAGE.format(repo=repo, instance=issue)


def _inspect_image(candidate: str) -> tuple[bool, dict, str]:
    proc = subprocess.run(
        ["docker", "image", "inspect", candidate, "--format",
         "{{.Id}}\n{{json .RepoDigests}}\n{{json .Config.Env}}"],
        capture_output=True, text=True, timeout=60,
    )
    payload = {"available": proc.returncode == 0, "exit_code": proc.returncode}
    if proc.returncode == 0:
        lines = proc.stdout.splitlines()
        payload["image_id"] = lines[0] if lines else None
        try:
            payload["repo_digests"] = json.loads(lines[1]) if len(lines) > 1 else []
        except json.JSONDecodeError:
            payload["repo_digests"] = []
        payload["inspect_stdout_sha256"] = hashlib.sha256(proc.stdout.encode()).hexdigest()
    else:
        payload["stderr_tail"] = proc.stderr[-1000:]
    return proc.returncode == 0, payload, proc.stderr


def resolve_image(gold: dict, *, autopull: bool | None = None) -> tuple[str, dict]:
    """Resolve and, when needed, pull the official image through audited mirrors."""
    base = official_image(gold)
    mirror_candidates = [(mirror, f"{mirror}/{base}") for mirror in IMAGE_MIRRORS]
    candidates = [("official", base), *(("mirror", item) for _, item in mirror_candidates)]
    if gold["repo"] in LEGACY_IMAGES:
        candidates.append(("legacy", LEGACY_IMAGES[gold["repo"]]))
    attempts = []
    pull_enabled = IMAGE_AUTOPULL if autopull is None else autopull
    for source, candidate in candidates:
        available, metadata, _ = _inspect_image(candidate)
        attempt = {"source": source, "image": candidate, "inspect": metadata}
        attempts.append(attempt)
        if not available and pull_enabled and source != "legacy":
            try:
                pulled = subprocess.run(["docker", "pull", candidate], capture_output=True,
                                        text=True, timeout=1800)
                attempt["pull"] = {
                    "exit_code": pulled.returncode,
                    "stdout_tail": pulled.stdout[-1500:],
                    "stderr_tail": pulled.stderr[-1500:],
                }
            except subprocess.TimeoutExpired as exc:
                attempt["pull"] = {"exit_code": None, "timed_out": True,
                                   "stderr_tail": str(exc)[-1000:]}
            available, metadata, _ = _inspect_image(candidate)
            attempt["post_pull_inspect"] = metadata
        if available:
            resolved = metadata
            return candidate, {"requested": base, "resolved": candidate,
                               "source": source, "autopull": pull_enabled,
                               "mirrors": list(IMAGE_MIRRORS), "attempts": attempts,
                               "image_id": resolved.get("image_id"),
                               "repo_digests": resolved.get("repo_digests", [])}
    raise RuntimeError(f"no runnable image for {gold['qid']}: {attempts}")


def parse(python_cmd: list[str], stdout: str, gold: dict) -> dict:
    status: dict[str, str] = {}
    description_keys: dict[str, str] = {}
    if gold["repo"] == "django/django":
        pat = re.compile(r"^(\w+) \((\S+)\) \.\.\. (ok|FAIL|ERROR|skipped.*)$")
        pat_block = re.compile(r"^(\w+) \((\S+)\) (failed|error):$")
        pat_description = re.compile(r"^(\w+) \((\S+)\)$")
        lines = stdout.splitlines()
        for index, line in enumerate(lines):
            m = pat.match(line.strip())
            if m:
                status[f"{m.group(1)} ({m.group(2)})"] = "passed" if m.group(3) == "ok" else (
                    "skipped" if m.group(3).startswith("skipped") else m.group(3).lower())
                continue
            m = pat_block.match(line.strip())
            if m:
                status[f"{m.group(1)} ({m.group(2)})"] = "failed" if m.group(3) == "failed" else "error"
                continue
            m = pat_description.match(line.strip())
            if not m or index + 1 >= len(lines):
                continue
            outcome = re.search(r"\.\.\. (ok|FAIL|ERROR|skipped.*)$", lines[index + 1].strip())
            if outcome:
                value = outcome.group(1)
                key = f"{m.group(1)} ({m.group(2)})"
                status[key] = "passed" if value == "ok" else (
                    "skipped" if value.startswith("skipped") else value.lower())
                description = re.sub(r" \.\.\. (?:ok|FAIL|ERROR|skipped.*)$", "",
                                     lines[index + 1].strip())
                description_keys[description] = key
    else:
        for line in stdout.splitlines():
            m = re.match(r"^(\S+::\S+) (PASSED|FAILED|ERROR|SKIPPED)", line.strip())
            if m:
                status[m.group(1)] = m.group(2).lower()
    def lookup(item: str) -> str:
        if item in status:
            return status[item]
        if item in description_keys:
            return status[description_keys[item]]
        m = re.match(r"^(\w+) \((.+)\)$", item)
        if m and m.group(2).endswith("." + m.group(1)):
            shortened = f"{m.group(1)} ({m.group(2)[: -len(m.group(1)) - 1]})"
            if shortened in status:
                return status[shortened]
        matches = [v for k, v in status.items() if k.endswith("::" + item) or k.split("::")[-1] == item]
        if matches:
            return matches[0]
        # Some Django metadata records a test docstring rather than a test address.
        # Recover a unique test method from a leading phrase such as
        # "post_processing behaves correctly.". Ambiguous matches remain not-run.
        phrase = re.sub(r"[^a-z0-9_]+", "_", item.lower()).strip("_")
        words = [part for part in phrase.split("_") if part]
        for end in range(len(words), 0, -1):
            prefix = "_".join(words[:end])
            phrase_matches = [v for k, v in status.items()
                              if k.startswith("test_" + prefix + " (")]
            if len(phrase_matches) == 1:
                return phrase_matches[0]
            if phrase_matches:
                break
        return "not-run"
    f2p = {item: lookup(item) for item in gold["fail_to_pass"]}
    p2p = {item: lookup(item) for item in gold["pass_to_pass"]}
    ran_p2p = {k: v for k, v in p2p.items() if v != "not-run"}
    return {
        "fail_to_pass": f2p,
        "pass_to_pass_ran": ran_p2p,
        "p2p_regressions": sorted(k for k, v in ran_p2p.items() if v not in ("passed", "skipped")),
        "resolved_f2p": all(v == "passed" for v in f2p.values()),
        "resolved": all(v == "passed" for v in f2p.values()) and not any(
            v not in ("passed", "skipped") for v in ran_p2p.values()),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", required=True)
    ap.add_argument("--tree", required=True, help="patched working tree to evaluate")
    ap.add_argument("--base-tree", default=None,
                    help="pristine base commit tree; test files are restored from it")
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--test-command", default=None,
                    help="JSON list overriding the repository's frozen test command")
    args = ap.parse_args()

    gold = read_json(GOLD / f"{args.qid}.json")
    # `patch -d <eval_dir>` changes directory before opening -i. Resolve the
    # output path up front so a relative caller path cannot lose the test patch.
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    eval_dir = RUNS / args.qid / f"eval_{args.label}"
    copy_tree(Path(args.tree), eval_dir)
    # SWE-bench semantics: the official test patch is applied on top of the pristine
    # test files, so edits the agent made to test files never reach evaluation.
    base_tree = Path(args.base_tree) if args.base_tree else RUNS / args.qid / "repo"
    for rel in test_files(gold):
        src = base_tree / rel
        dst = eval_dir / rel
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        elif dst.exists():
            dst.unlink()
    patch_file = out / "test_patch.diff"
    patch_file.write_text(gold["test_patch"])
    applied = subprocess.run(["patch", "-p1", "--batch", "--forward", "-i", str(patch_file), "-d", str(eval_dir)],
                             capture_output=True, text=True)
    if applied.returncode != 0:
        write_json(out / "result.json", {"qid": args.qid, "label": args.label, "status": "test-patch-failed",
                                         "stderr": applied.stderr})
        print("TEST PATCH FAILED:", applied.stderr[:1000])
        raise SystemExit(3)

    if args.test_command:
        cmd = json.loads(args.test_command)
        modules = " ".join(cmd[3:] if cmd[:2] == ["python", "-m"] else cmd)
    else:
        cmd, modules = command(gold)
    # Historical Stage 2.1 cases were admitted and Base/Gold gated with their
    # pinned repository image. Prefer that image when the caller explicitly
    # supplies it; otherwise resolve the official SWE-bench image as before.
    requested_image = os.environ.get("S23_EVAL_IMAGE")
    if requested_image:
        available, image_metadata, _ = _inspect_image(requested_image)
        if not available:
            raise RuntimeError(f"requested evaluation image is unavailable: {requested_image}")
        image = requested_image
        image_resolution = {"requested": requested_image, "resolved": requested_image,
                            "source": "pinned_environment", "image_id": image_metadata.get("image_id"),
                            "repo_digests": image_metadata.get("repo_digests", [])}
    else:
        image, image_resolution = resolve_image(gold)
    started = time.time()
    container = re.sub(r"[^a-z0-9_.-]", "-", f"ir-repair-{args.qid}-{args.label}".lower())[:60]
    timed_out = False
    try:
        proc = subprocess.run(
            ["docker", "run", "--name", container, *RUN_ARGS, "-e", "PYTHONPATH=/repo",
             "-v", f"{eval_dir}:/repo", "-w", "/repo", image, *cmd],
            capture_output=True, text=True, timeout=args.timeout,
        )
        stdout, stderr = proc.stdout, proc.stderr
        exit_code = proc.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)
        stdout = (exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout) or ""
        stderr = (exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr) or ""
        exit_code = None
    elapsed = time.time() - started
    log = stdout + ("\n--- stderr ---\n" + stderr if stderr.strip() else "")
    (out / f"tests_{args.label}.log").write_text(log)
    parsed = parse(cmd, log, gold)
    result = {"qid": args.qid, "label": args.label, "repo": gold["repo"], "modules": modules,
              "command": cmd, "image": image, "image_resolution": image_resolution,
              "exit_code": exit_code, "seconds": round(elapsed, 2),
              "timed_out": timed_out, **parsed,
              "f2p_passed": sum(1 for v in parsed["fail_to_pass"].values() if v == "passed"),
              "f2p_total": len(parsed["fail_to_pass"]),
              "p2p_ran": len(parsed["pass_to_pass_ran"]),
              "log_path": str(out / f"tests_{args.label}.log")}
    write_json(out / "result.json", result)
    print(json.dumps({k: result[k] for k in ("label", "exit_code", "seconds", "resolved", "resolved_f2p",
                                             "f2p_passed", "f2p_total", "p2p_ran")}, indent=1))
    print("f2p:", json.dumps(parsed["fail_to_pass"], indent=1)[:1200])


if __name__ == "__main__":
    main()

