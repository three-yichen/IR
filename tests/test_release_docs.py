from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def release_markdown() -> list[Path]:
    return [
        ROOT / "README.md",
        *sorted((ROOT / "docs").glob("*.md")),
        *sorted((ROOT / "reports" / "release").glob("*.md")),
    ]


def test_release_markdown_local_links_exist():
    missing: list[str] = []
    for source in release_markdown():
        text = source.read_text(encoding="utf-8")
        for raw_target in LINK.findall(text):
            target = raw_target.strip().split(" ", 1)[0].strip("<>")
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            local = target.split("#", 1)[0].split("?", 1)[0]
            if local and not (source.parent / local).resolve().exists():
                missing.append(f"{source.relative_to(ROOT)} -> {target}")
    assert not missing, "missing Markdown targets:\n" + "\n".join(missing)


def test_readme_exposes_release_assets_and_frozen_results():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "releases/download/v0.2.0/CodeIR-v0.2.0.vsix" in text
    assert "releases/download/v0.2.0/CodeIR-QuickStart.zip" in text
    assert "15/22" in text and "78/110" in text and "1/6" in text
    assert "17/22" in text and "not reported as an independent D+ result" in text
    assert "985.26" in text and "726.84" in text
    assert "569.71" in text and "408.29" in text


def test_release_inputs_do_not_depend_on_developer_paths():
    roots = [
        ROOT / "codeir",
        ROOT / "app",
        ROOT / "docs",
        ROOT / "packaging",
        ROOT / "README.md",
        ROOT / "requirements.txt",
        ROOT / "requirements-dense.txt",
        ROOT / "pyproject.toml",
    ]
    forbidden = ("/home/three", "F:\\IR", "C:\\Users\\30500", "/mnt/f/Tools")
    offenders: list[str] = []
    for item in roots:
        files = [item] if item.is_file() else [path for path in item.rglob("*") if path.is_file()]
        for path in files:
            if any(part in {"__pycache__", "node_modules", "dist"} for part in path.parts):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if any(value in text for value in forbidden):
                offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, "developer-specific path found in release inputs: " + ", ".join(offenders)
