"""Software Development Engine — repo inspection, manifest, and safe checkpointed edits."""

from __future__ import annotations

import hashlib
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _confine_path(root: Path, rel_path: str) -> Path:
    resolved_root = root.resolve()
    target = (resolved_root / rel_path).resolve()
    if target != resolved_root and resolved_root not in target.parents:
        raise ValueError("Path escapes project root boundary.")
    return target


def inspect_project_dir(root_path: str, *, max_files: int = 150) -> dict[str, Any]:
    root = Path(root_path).resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Project directory does not exist: {root}")
    skip_dirs = {".git", ".venv", "node_modules", ".next", "__pycache__", ".pytest_cache"}
    files: list[str] = []
    manifests: list[str] = []
    for p in sorted(root.rglob("*")):
        if any(part in skip_dirs for part in p.parts):
            continue
        if p.is_file():
            rel = str(p.relative_to(root))
            files.append(rel)
            if p.name in {
                "pyproject.toml",
                "package.json",
                "Cargo.toml",
                "README.md",
                "docker-compose.yml",
            }:
                manifests.append(rel)
        if len(files) >= max_files:
            break
    return {
        "root_path": str(root),
        "file_count_sampled": len(files),
        "manifests": manifests,
        "files": files,
    }


def write_file_with_backup(
    root_path: str, rel_path: str, content: str, *, backup_dir: Path
) -> dict[str, Any]:
    root = Path(root_path).resolve()
    target = _confine_path(root, rel_path)
    backup_path: str | None = None
    if target.exists() and target.is_file():
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup_dir.mkdir(parents=True, exist_ok=True)
        bp = backup_dir / f"{target.name}.{stamp}.bak"
        shutil.copy2(target, bp)
        backup_path = str(bp)
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = content.encode("utf-8")
    target.write_bytes(raw)
    return {
        "path": str(target),
        "size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "backup_path": backup_path,
    }
