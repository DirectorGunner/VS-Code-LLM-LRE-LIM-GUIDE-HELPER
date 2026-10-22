"""Copy retained specification bytes selected by an immutable control snapshot."""

from kaizen_components.language_text import word
from kaizen_components import message_display as display

from pathlib import Path
import os

from ..db_recovery.verification import open_immutable
from ..design_specs import referenced_spec_files
from ..design_specs.storage import located, spec_root
from ..design_specs.validation import digest, safe_path
from ..denials import KaizenDenied
from ..paths import stored_path

TEXT = {
    "restore": "restore the specification's pinned bytes before backing up",
    "copy": "specification backup copy did not verify",
}


_SOURCE_TEXT = TEXT
_SOURCE_VALUES = TEXT.copy()


def _restore_action():
    if TEXT is _SOURCE_TEXT and TEXT["restore"] == _SOURCE_VALUES["restore"]:
        return word('core.manage.database.specification_restore')
    return TEXT["restore"]


def _copy_error():
    error = OSError(TEXT["copy"])
    if TEXT is _SOURCE_TEXT and TEXT["copy"] == _SOURCE_VALUES["copy"]:
        return display.attach(error, display.text('core.manage.database.specification_copy'))
    return error


def snapshot_spec_bundles(control_snapshot: Path, out_dir: Path) -> list[dict]:
    """Return backup-manifest entries after every copied byte verifies against its pinned identity."""
    conn = open_immutable(control_snapshot)
    try:
        files = referenced_spec_files(conn)
    finally:
        conn.close()
    if not files:
        return []
    destination = safe_path(out_dir, "design_specs")
    destination.mkdir()
    entries = []
    try:
        for item in files:
            source = located(item["path"])
            relative = source.relative_to(spec_root()).as_posix()
            target = safe_path(destination, relative)
            data = source.read_bytes()
            if digest(data) != item["sha256"]:
                raise KaizenDenied("DENIED_DESIGN_SPEC_INTEGRITY", {
                    "path": item["path"], "required_action": _restore_action()}, exit_code=2)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if digest(target.read_bytes()) != item["sha256"]:
                raise _copy_error()
            bundle, name = relative.split("/", 1)
            entries.append({"role": "design_spec", "path": stored_path(target),
                            "bundle_sha256": bundle, "bundle_path": name,
                            "sha256": item["sha256"], "bytes": len(data)})
        return entries
    except BaseException:
        from ..db_recovery.spec_bundles import remove_owned_tree

        remove_owned_tree(destination, out_dir)
        raise
