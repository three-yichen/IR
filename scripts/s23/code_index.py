"""Build deterministic function-level indexes from verified Python source trees."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import pickle
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import networkx as nx


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "surrogateescape")).hexdigest()


def qualified_name(node: ast.AST, parents: list[str]) -> str:
    name = getattr(node, "name", None)
    return ".".join([*parents, str(name)]) if name else ".".join(parents)


@dataclass
class FunctionRecord:
    repo: str
    commit: str
    path: str
    name: str
    qualified_name: str
    kind: str
    signature: str
    docstring: str
    start_line: int
    end_line: int
    parent_class: str | None
    parent_module: str
    imports: list[str] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    code: str = ""
    content_sha256: str = ""

    @property
    def function_id(self) -> str:
        return f"{self.repo}@{self.commit}:{self.path}:{self.qualified_name}"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["function_id"] = self.function_id
        return data


@dataclass
class ParseFailure:
    path: str
    error: str


def _signature(source: str, node: ast.AST) -> str:
    try:
        segment = ast.get_source_segment(source, node) or ""
    except Exception:  # noqa: BLE001
        segment = ""
    return segment.split(":", 1)[0].splitlines()[0].strip()


def parse_python(source: str, *, repo: str, commit: str, path: str,
                 imports: list[str] | None = None) -> tuple[list[FunctionRecord], ParseFailure | None]:
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, UnicodeError) as exc:
        return [], ParseFailure(path=path, error=f"{type(exc).__name__}: {exc}")
    lines = source.splitlines()
    records: list[FunctionRecord] = []
    module = path[:-3].replace("/", ".") if path.endswith(".py") else path

    def visit(node: ast.AST, parents: list[str], parent_class: str | None = None,
              parent_function: str | None = None, in_class_body: bool = False) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = qualified_name(node, parents)
            kind = "class" if isinstance(node, ast.ClassDef) else (
                "method" if parent_class and in_class_body else
                "nested_function" if parent_function else "function")
            calls: list[str] = []
            if not isinstance(node, ast.ClassDef):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call):
                        target = child.func
                        if isinstance(target, ast.Name):
                            call = target.id
                        elif isinstance(target, ast.Attribute):
                            call = target.attr
                        else:
                            continue
                        if call not in calls:
                            calls.append(call)
            end = getattr(node, "end_lineno", node.lineno)
            body = "\n".join(lines[node.lineno - 1:end])
            records.append(FunctionRecord(
                repo=repo, commit=commit, path=path, name=node.name,
                qualified_name=name, kind=kind, signature=_signature(source, node),
                docstring=ast.get_docstring(node) or "", start_line=node.lineno,
                end_line=end, parent_class=parent_class, parent_module=module,
                imports=list(imports or []), calls=calls, code=body,
                content_sha256=digest(body),
            ))
            child_parent = parent_function if isinstance(node, ast.ClassDef) else name
            next_class = name if isinstance(node, ast.ClassDef) else parent_class
            for child in node.body:
                visit(child, [*parents, node.name], next_class, child_parent,
                      isinstance(node, ast.ClassDef))
            return
        for child in ast.iter_child_nodes(node):
            visit(child, parents, parent_class, parent_function, in_class_body)

    visit(tree, [])
    return records, None


def import_names(tree: ast.AST) -> list[str]:
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            out.extend(f"{base}.{alias.name}" if base else alias.name for alias in node.names)
    return list(dict.fromkeys(out))


def file_id(record: FunctionRecord) -> str:
    return f"{record.repo}@{record.commit}:{record.path}"


def class_id(record: FunctionRecord) -> str:
    return f"{record.repo}@{record.commit}:{record.path}:{record.qualified_name}"


def build_graph(records: list[FunctionRecord]) -> nx.DiGraph:
    """Build the deterministic call/class graph used by function expansion."""
    graph = nx.DiGraph()
    by_name: dict[str, list[str]] = {}
    file_nodes: set[str] = set()
    for record in records:
        graph.add_node(record.function_id, type=record.kind, path=record.path)
        source_file = file_id(record)
        if source_file not in file_nodes:
            graph.add_node(source_file, type="file", path=record.path)
            file_nodes.add(source_file)
        graph.add_edge(source_file, record.function_id, type="contains")
        for imported in record.imports:
            import_node = f"import:{imported}"
            graph.add_node(import_node, type="import", module=imported)
            graph.add_edge(source_file, import_node, type="imports")
        by_name.setdefault(record.name, []).append(record.function_id)
        if record.parent_class:
            owner = class_id(record)
            graph.add_node(owner, type="class", path=record.path,
                           qualified_name=record.qualified_name.rsplit(".", 1)[0])
            graph.add_edge(owner, record.function_id, type="contains")
    for record in records:
        if record.kind == "class":
            graph.add_node(class_id(record), type="class", path=record.path,
                           qualified_name=record.qualified_name)
    for record in records:
        for call in record.calls:
            for target in by_name.get(call, []):
                graph.add_edge(record.function_id, target, type="invokes")
    return graph


def build_index(root: Path, *, repo: str, commit: str) -> tuple[list[FunctionRecord], dict]:
    records: list[FunctionRecord] = []
    failures: list[ParseFailure] = []
    files = []
    started = time.perf_counter()
    for path in sorted(root.rglob("*.py")):
        if ".git" in path.parts or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        source = ""
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
            imports: list[str] = []
            try:
                imports = import_names(ast.parse(source, filename=rel))
            except SyntaxError:
                pass
            parsed, failure = parse_python(source, repo=repo, commit=commit, path=rel,
                                           imports=imports)
        except OSError as exc:
            parsed, failure = [], ParseFailure(path=rel, error=f"OSError: {exc}")
        records.extend(parsed)
        if failure:
            failures.append(failure)
        files.append({"path": rel, "sha256": digest(source),
                      "functions": len(parsed), "parse_error": failure.error if failure else None})
    graph = build_graph(records)
    manifest = {
        "repo": repo, "commit": commit, "python_files": len(files),
        "parsed_files": len(files) - len(failures), "parse_failures": [asdict(x) for x in failures],
        "functions": sum(r.kind in ("function", "method", "nested_function") for r in records),
        "classes": sum(r.kind == "class" for r in records),
        "graph_nodes": graph.number_of_nodes(), "graph_edges": graph.number_of_edges(),
        "build_seconds": round(time.perf_counter() - started, 3),
        "files": files,
        "index_sha256": digest(json.dumps([r.to_dict() for r in records], sort_keys=True)),
    }
    return records, manifest


def write_index(root: Path, output: Path, *, repo: str, commit: str) -> dict:
    records, manifest = build_index(root, repo=repo, commit=commit)
    output.mkdir(parents=True, exist_ok=True)
    (output / "functions.jsonl").write_text(
        "".join(json.dumps(r.to_dict(), ensure_ascii=False) + "\n" for r in records))
    tree_probe = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD^{tree}"],
        capture_output=True, text=True,
    )
    # Unit-test roots need not be Git repositories. Production source roots
    # are already proven exact before this function is called.
    manifest["source_tree"] = tree_probe.stdout.strip() if tree_probe.returncode == 0 else None
    manifest["function_index_sha256"] = hashlib.sha256(
        (output / "functions.jsonl").read_bytes()).hexdigest()
    temporary_manifest = output / "manifest.json.tmp"
    temporary_manifest.write_text(json.dumps(manifest, indent=2) + "\n")
    os.replace(temporary_manifest, output / "manifest.json")
    graph_path = output / "graph.pkl"
    temporary = output / "graph.pkl.tmp"
    with temporary.open("wb") as handle:
        pickle.dump(build_graph(records), handle, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(temporary, graph_path)
    manifest["graph_path"] = str(graph_path)
    manifest["graph_sha256"] = hashlib.sha256(graph_path.read_bytes()).hexdigest()
    temporary_manifest = output / "manifest.json.tmp"
    temporary_manifest.write_text(json.dumps(manifest, indent=2) + "\n")
    os.replace(temporary_manifest, output / "manifest.json")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    print(json.dumps(write_index(args.root, args.output, repo=args.repo, commit=args.commit),
                     indent=2)[:5000])


if __name__ == "__main__":
    main()
