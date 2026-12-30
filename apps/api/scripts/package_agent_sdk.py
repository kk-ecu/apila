"""Build a standalone, zero-host-dependency apila-agent-sdk tarball using only stdlib.

Single source of truth remains ``apps/api/app/agent_sdk/`` — zero duplicate source files in git.
Rewrites internal imports from ``app.agent_sdk`` -> ``apila_agent_sdk`` and verifies the
Hexagonal AST import boundary before archiving.
"""

from __future__ import annotations

import ast
import io
from pathlib import Path
import tarfile

FORBIDDEN_ROOTS = {
    "sqlalchemy",
    "fastapi",
    "starlette",
    "redis",
    "alembic",
    "langchain",
    "langgraph",
    "deepagents",
}
FORBIDDEN_PREFIXES = ("app.models", "app.core", "app.modules")


def verify_pure_boundary(sdk_dir: Path) -> None:
    violations: list[str] = []
    for py_file in sdk_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in FORBIDDEN_ROOTS or alias.name.startswith(FORBIDDEN_PREFIXES):
                        violations.append(f"{py_file}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                if root in FORBIDDEN_ROOTS or node.module.startswith(FORBIDDEN_PREFIXES):
                    violations.append(f"{py_file}: from {node.module}")
    if violations:
        raise SystemExit("Refusing to package SDK due to host imports:\n- " + "\n- ".join(violations))


def build_bundle(output_tar: Path | None = None) -> Path:
    api_root = Path(__file__).resolve().parents[1]
    repo_root = api_root.parents[1]
    sdk_dir = api_root / "app" / "agent_sdk"
    pkg_dir = repo_root / "packages" / "apila-agent-sdk"
    dist_dir = pkg_dir / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_tar or (dist_dir / "apila-agent-sdk-1.0.0.tar.gz")

    verify_pure_boundary(sdk_dir)

    with tarfile.open(archive_path, "w:gz") as tf:
        for meta_name in ("pyproject.toml", "README.md"):
            meta_file = pkg_dir / meta_name
            if meta_file.exists():
                tf.add(meta_file, arcname=f"apila-agent-sdk-1.0.0/{meta_name}")
        for py_file in sorted(sdk_dir.rglob("*.py")):
            rel = py_file.relative_to(sdk_dir)
            rewritten = py_file.read_text(encoding="utf-8").replace("app.agent_sdk", "apila_agent_sdk")
            raw = rewritten.encode("utf-8")
            info = tarfile.TarInfo(name=f"apila-agent-sdk-1.0.0/src/apila_agent_sdk/{rel.as_posix()}")
            info.size = len(raw)
            tf.addfile(info, io.BytesIO(raw))

    return archive_path


if __name__ == "__main__":
    out = build_bundle()
    print(f"Built standalone SDK bundle: {out} ({out.stat().st_size} bytes)")
