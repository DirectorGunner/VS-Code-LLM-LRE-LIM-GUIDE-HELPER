"""Journal-captured publication bytes and disposable per-request promotion staging beneath the project data root's runtime folder."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import base64
import hashlib
import os
import shutil
from pathlib import Path
from typing import NoReturn

from ..denials import KaizenDenied
from ..paths import DATA_ROOT, DB_PATH, PROJECT_RUNTIME_ROOT, ensure_data_folder, shown_path
from .authored_hashes import envelope_sha256
from .source_configuration import confined_path

ACTION = "recover this publication from its retained journal; preserve unexpected file changes"


_OWNED_ACTION = ACTION


def _action():
    if ACTION is not _OWNED_ACTION:
        return ACTION
    return display.text('core.manage.generation_messages.archive.action')


def _deny(path: Path) -> NoReturn:
    """Refuse over one file or folder, shown as every denial shows a path and never absolutely."""
    action = _action()
    raise attach_denial(KaizenDenied("DENIED_RULE_PUBLICATION_ARCHIVE", {"path": shown_path(path),
        "required_action": action.canonical if isinstance(action, display.Message) else action}, exit_code=2),
        required_action=action)


def operation_directory(request_id: str) -> str:
    """Data-root-relative staging folder, keyed by the journal database and the request."""
    key = envelope_sha256({"database": str(DB_PATH.resolve()), "request_id": request_id})
    return (PROJECT_RUNTIME_ROOT / "doctrine" / "publication" / key).relative_to(DATA_ROOT).as_posix()


def capture_outputs(root, outputs, files, metadata) -> list[dict]:
    captured = []
    for output in outputs:
        path = confined_path(root, output["path"])
        original = path.read_bytes() if path.is_file() else None
        if (hashlib.sha256(original).hexdigest() if original is not None else None) != output["before_sha256"]:
            _deny(path)
        candidate = files[output["path"]]
        if (hashlib.sha256(candidate).hexdigest() if candidate is not None else None) != output["after_sha256"]:
            _deny(path)
        captured.append({**output, "metadata": metadata[output["path"]],
                         "original": base64.b64encode(original).decode() if original is not None else None,
                         "content": base64.b64encode(candidate).decode() if candidate is not None else None})
    return captured


def _write_exact(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() == data:
            return
        _preserve_interrupted(path)
    pending = path.with_name(path.name + ".pending")
    if pending.exists():
        _preserve_interrupted(pending)
    try:
        with pending.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if pending.read_bytes() != data:
            _deny(pending)
        os.replace(pending, path)
    except BaseException:
        if pending.exists():
            _preserve_interrupted(pending)
        raise
    if path.read_bytes() != data:
        _deny(path)


def _preserve_interrupted(path: Path) -> None:
    """Retain unexpected operation-owned bytes before reconstructing from the verified journal."""
    data = path.read_bytes()
    retained = path.with_name(path.name + ".interrupted-" + hashlib.sha256(data).hexdigest())
    if retained.exists():
        if retained.read_bytes() != data:
            _deny(retained)
        path.unlink()
    else:
        path.rename(retained)


def staged_file(root, request_id: str, index: int, output: dict, *, restore=False) -> str:
    field, checksum = ("original", "before_sha256") if restore else ("content", "after_sha256")
    data = base64.b64decode(output[field], validate=True)
    if hashlib.sha256(data).hexdigest() != output[checksum]:
        _deny(root.resolve() / output["path"])
    relative = f"{operation_directory(request_id)}/staging/{index}.bin"
    staging = confined_path(root, relative)
    if staging.exists() and staging.read_bytes() != data:
        if hashlib.sha256(staging.read_bytes()).hexdigest() not in (output["before_sha256"], output["after_sha256"]):
            _deny(staging)
        staging.unlink()
    ensure_data_folder(staging.parent)
    _write_exact(staging, data)
    return relative


def cleanup_staging(root, request_id: str, outputs: list[dict]) -> None:
    """Remove the whole per-request runtime folder once every staged file holds this request's recorded bytes."""
    relative = operation_directory(request_id)
    directory = confined_path(root, relative)
    if not directory.exists():
        return
    for index, output in enumerate(outputs):
        path = confined_path(root, f"{relative}/staging/{index}.bin")
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() not in (output["before_sha256"], output["after_sha256"]):
            _deny(path)
    shutil.rmtree(directory)
    if directory.exists():
        _deny(directory)


def verify_outputs(root, outputs: list[dict], *, restored=False) -> None:
    for output in outputs:
        path = confined_path(root, output["path"])
        expected = output["before_sha256" if restored else "after_sha256"]
        actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        if actual != expected:
            _deny(path)
