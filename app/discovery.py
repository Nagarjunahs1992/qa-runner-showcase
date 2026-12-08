"""Discover the automation suite: tests grouped by folder, with docstrings as descriptions."""
from __future__ import annotations

import ast
import subprocess
from functools import lru_cache
from pathlib import Path

from . import settings


def _collect() -> list[str]:
    cmd = [settings.PYTHON, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", settings.TESTS_DIR]
    out = subprocess.run(cmd, cwd=settings.SUITE_PATH, capture_output=True, text=True, timeout=120)
    ids = [line.strip() for line in out.stdout.splitlines() if "::" in line and not line.startswith(" ")]
    if not ids and out.returncode not in (0, 5):
        raise RuntimeError(f"pytest collection failed:\n{out.stdout[-2000:]}\n{out.stderr[-2000:]}")
    return ids


def _docstrings(file: Path) -> dict[str, str]:
    """Map 'func' and 'Class.func' to the first line of their docstring."""
    try:
        tree = ast.parse(file.read_text())
    except (OSError, SyntaxError):
        return {}
    docs: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    docs[f"{node.name}.{item.name}"] = (ast.get_docstring(item) or "").split("\n")[0]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            docs.setdefault(node.name, (ast.get_docstring(node) or "").split("\n")[0])
    return docs


@lru_cache(maxsize=8)
def discover(cache_key: str = "") -> dict:
    """Returns {"total": n, "folders": [{"name", "count", "files": [{"path", "tests": [...]}]}]}."""
    ids = _collect()
    doc_cache: dict[str, dict[str, str]] = {}
    folders: dict[str, dict] = {}
    for nodeid in ids:
        path, *parts = nodeid.split("::")
        func = parts[-1].split("[")[0]
        param = parts[-1][len(func):].strip("[]") or None
        key = ".".join(parts[:-1] + [func]) if len(parts) > 1 else func
        if path not in doc_cache:
            doc_cache[path] = _docstrings(settings.SUITE_PATH / path)
        rel = Path(path).relative_to(settings.TESTS_DIR) if path.startswith(settings.TESTS_DIR) else Path(path)
        folder = rel.parts[0] if len(rel.parts) > 1 else "(root)"
        f = folders.setdefault(folder, {"name": folder, "count": 0, "files": {}})
        f["count"] += 1
        f["files"].setdefault(path, []).append({
            "id": nodeid, "name": func.removeprefix("test_").replace("_", " "),
            "param": param, "description": doc_cache[path].get(key, "")})
    result = [{"name": f["name"], "count": f["count"],
               "files": [{"path": p, "tests": t} for p, t in f["files"].items()]}
              for f in sorted(folders.values(), key=lambda x: x["name"])]
    return {"total": len(ids), "folders": result}


def all_ids(cache_key: str = "") -> set[str]:
    return {t["id"] for f in discover(cache_key)["folders"] for fl in f["files"] for t in fl["tests"]}
