"""Materialize one Hugging Face snapshot as physical files for C11 reconciliation."""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import shutil
import stat
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

_REPO_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
_MAX_FILES = 4096


def _model_id(value: str) -> tuple[str, str]:
    parts = value.split("/")
    if len(parts) != 2 or any(part in {".", ".."} or _REPO_PART.fullmatch(part) is None for part in parts):
        raise ValueError("model id must be one exact owner/repository identifier")
    return parts[0], parts[1]


def _physical_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    info = path.lstat()
    if path.is_symlink() or not path.is_dir() or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("target root must be a physical directory")
    return path.resolve(strict=True)


def _verify_physical_tree(root: Path) -> None:
    seen = 0
    for directory, names, files in os.walk(root, followlinks=False):
        for name in [*names, *files]:
            candidate = Path(directory) / name
            info = candidate.lstat()
            if candidate.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError(f"download produced a link or reparse point: {candidate.name}")
            seen += 1
            if seen > _MAX_FILES:
                raise ValueError(f"download exceeds {_MAX_FILES} files")


def download(model_id: str, target_root: Path) -> Path:
    owner, repository = _model_id(model_id)
    if not target_root.is_absolute():
        raise ValueError("target root must be absolute")
    root = _physical_directory(target_root)
    snapshots = _physical_directory(root / f"models--{owner}--{repository}" / "snapshots")
    partial = snapshots / f".kaizen-download-{uuid.uuid4().hex}"
    partial.mkdir(exist_ok=False)
    try:
        from huggingface_hub import snapshot_download

        options: dict[str, object] = {"repo_id": model_id, "local_dir": str(partial)}
        if "local_dir_use_symlinks" in inspect.signature(snapshot_download).parameters:
            options["local_dir_use_symlinks"] = False
        snapshot_download(**options)
        _verify_physical_tree(partial)
        final = snapshots / f"manual-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
        partial.replace(final)
        return final
    except Exception:
        shutil.rmtree(partial, ignore_errors=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--target-root", required=True, type=Path)
    args = parser.parse_args()
    try:
        location = download(args.model_id, args.target_root)
    except Exception as error:  # noqa: BLE001 - terminal needs one bounded actionable failure
        print(json.dumps({"status": "DENIED", "code": "DENIED_MODEL_DOWNLOAD", "message": str(error)[:512]}), file=sys.stderr)
        return 2
    print(json.dumps({"status": "OK", "model_id": args.model_id, "location": str(location)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
