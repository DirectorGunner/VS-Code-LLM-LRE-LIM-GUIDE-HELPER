"""Confined immutable bundle installation and operation-owned file cleanup."""

import os
from pathlib import Path
import shutil
import stat

from .. import paths
from ..denials import KaizenDenied
from .text import deny
from .validation import canonical, decode, digest, safe_path, sha


def spec_root() -> Path:
    return paths.DB_PATH.parent / "design_specs"


def managed_path(relative: str) -> Path:
    """Keep every managed operation beneath the data root's record folder."""
    base = paths.DB_PATH.parent
    for part in (base, spec_root()):
        if part.exists():
            info = part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                deny("integrity", path=part)
    return safe_path(spec_root(), relative)


def portable(path: Path) -> str:
    """The stored form, the only form of a specification path a record or packet holds: the POSIX path below the tool
    root, or $DATA_ROOT and the path below it when the data root lies outside the tool root."""
    return paths.stored_path(path)


def located(relative: str) -> Path:
    """The file a recorded specification path names, its parent segments folded, confined beneath the specification
    root."""
    target = Path(os.path.normpath(paths.named_join(relative)[1]))
    try:
        inner = target.relative_to(spec_root()).as_posix()
    except ValueError:
        deny("integrity", path=relative)
    return managed_path(inner)


def verify_files(root: Path, expected: dict[str, str]) -> None:
    for name, expected_hash in expected.items():
        target = safe_path(root, name)
        try:
            actual = digest(target.read_bytes())
        except OSError:
            deny("integrity", path=target)
        if actual != expected_hash:
            deny("integrity", path=target, expected=expected_hash, actual=actual)


def owner_marker(directory: Path, request_id: str, bundle_hash: str) -> None:
    """Exclusive creation provides proof before any source file is installed."""
    with (directory / ".owner.json").open("xb") as stream:
        stream.write(canonical({"request_id": request_id, "sha256": bundle_hash}).encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())


def owns(directory: Path, request_id: str, bundle_hash: str) -> bool:
    try:
        return decode((directory / ".owner.json").read_bytes()) == {"request_id": request_id, "sha256": bundle_hash}
    except (OSError, ValueError, KaizenDenied):
        return False


def install(request_id: str, bundle_hash: str, files: dict[str, bytes]) -> tuple[Path, bool]:
    """Install while the caller holds the database writer; never overwrite an existing bundle."""
    sha(bundle_hash)
    root = spec_root()
    root.mkdir(parents=True, exist_ok=True)
    target = managed_path(bundle_hash)
    expected = {name: digest(data) for name, data in files.items()}
    if target.exists():
        verify_files(target, expected)
        return target, False
    stage = managed_path(f".imports/{request_id}")
    stage.parent.mkdir(parents=True, exist_ok=True)
    if stage.exists():
        deny("recovery", request_id=request_id, path=stage)
    stage.mkdir()
    owner_marker(stage, request_id, bundle_hash)
    for name, data in files.items():
        path = safe_path(stage, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    verify_files(stage, expected)
    stage.rename(target)
    verify_files(target, expected)
    return target, True


def remove_owned(directory: Path, request_id: str, bundle_hash: str) -> None:
    """Remove only a verified operation-owned directory without following reparse entries."""
    if not directory.exists():
        return
    if not owns(directory, request_id, bundle_hash):
        deny("recovery", request_id=request_id, path=directory)
    for entry in directory.rglob("*"):
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            deny("recovery", request_id=request_id, path=entry)
    if not directory.resolve().is_relative_to(spec_root().resolve()):
        deny("recovery", request_id=request_id, path=directory)
    shutil.rmtree(directory)
    if directory.exists():
        deny("recovery", request_id=request_id, path=directory)


def clean_staging(request_id: str, bundle_hash: str) -> None:
    stage = managed_path(f".imports/{request_id}")
    remove_owned(stage, request_id, bundle_hash)
    if stage.parent.exists() and not any(stage.parent.iterdir()):
        stage.parent.rmdir()
