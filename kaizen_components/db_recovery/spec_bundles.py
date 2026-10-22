"""Verify and install complete specification bundles with their restored control records."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import stat
from typing import NoReturn

from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from ..paths import shown_path
from ..design_specs.references import bindings
from ..design_specs.validation import decode, digest, safe_path, sha
from .verification import open_immutable
from .backup_root import rooted

TEXT = {
    "action": "restore from a complete verified specification backup and retain conflicting destination bytes",
    "cleanup_outside": "cleanup path is outside its owned root",
    "cleanup_reparse": "cleanup path contains a reparse entry",
    "cleanup_failed": "owned cleanup did not remove its directory",
    "artifact": "backed-up artifact does not authenticate its specification",
    "manifest_absent": "required specification manifest is absent",
    "manifest_hash": "specification manifest hash differs",
    "manifest_inventory": "specification manifest has no file inventory",
    "owner": "specification ownership marker differs",
    "receipt": "specification ownership receipt is absent",
    "duplicate": "duplicate specification backup entry",
    "coverage": "specification backup coverage differs from retained bindings",
    "backup_bytes": "specification backup bytes differ",
    "destination": "existing specification bundle is incomplete or conflicting",
    "changed": "specification changed before installation",
    "installed": "installed specification differs",
}


_SOURCE_TEXT = TEXT
_SOURCE_VALUES = TEXT.copy()


def _display_source(key):
    """Attach only declared defaults from the original source map; custom values stay opaque."""
    if TEXT is not _SOURCE_TEXT or TEXT.get(key) != _SOURCE_VALUES.get(key):
        return None
    recipes = {
        'action': lambda: display.text('core.manage.restore_display.specification.action'),
        'cleanup_outside': lambda: display.text('core.manage.restore_display.specification.cleanup_outside'),
        'cleanup_reparse': lambda: display.text('core.manage.restore_display.specification.cleanup_reparse'),
        'cleanup_failed': lambda: display.text('core.manage.restore_display.specification.cleanup_failed'),
        'changed': lambda: display.text('core.manage.restore_display.specification.changed'),
        'installed': lambda: display.text('core.manage.restore_display.specification.installed'),
    }
    factory = recipes.get(key)
    return None if factory is None else factory()


def _deny(reason: str, **fields) -> NoReturn:
    shown = {key: shown_path(value) if isinstance(value, Path) else value for key, value in fields.items()}
    raise attach_denial(KaizenDenied("DENIED_RESTORE_DESIGN_SPEC", {
        "reason": TEXT[reason], "required_action": TEXT["action"],
        **shown}, exit_code=2), reason=_display_source(reason), required_action=_display_source("action"))


def remove_owned_tree(directory: Path, root: Path) -> None:
    """Remove only a caller-owned descendant tree after checking every entry for reparse redirects."""
    if not directory.exists():
        return
    if directory.resolve() == root.resolve() or not directory.resolve().is_relative_to(root.resolve()):
        _deny("cleanup_outside", path=directory)
    for path in (directory, *directory.rglob("*")):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            _deny("cleanup_reparse", path=path)
    shutil.rmtree(directory)
    if directory.exists():
        _deny("cleanup_failed", path=directory)


def _source(backup_dir: Path, bundle: str, name: str) -> Path:
    return safe_path(backup_dir, f"design_specs/{sha(bundle)}/{name}")


def _required(conn, inventory: dict, backup_dir: Path) -> dict:
    required = {}
    for binding in bindings(conn):
        bundle = binding["sha256"]
        row = conn.execute("SELECT path,sha256,body,content_hash FROM artifacts WHERE id=?",
                           (binding["artifact_id"],)).fetchone()
        if row is None or row[1] != bundle or row[3] != utc_text_hash({
                "id": binding["artifact_id"], "path": row[0], "sha256": row[1], "body": row[2]}):
            _deny("artifact", artifact_id=binding["artifact_id"])
        if (bundle, "MANIFEST.json") not in inventory:
            _deny("manifest_absent", bundle_sha256=bundle)
        manifest_bytes = _source(backup_dir, bundle, "MANIFEST.json").read_bytes()
        if digest(manifest_bytes) != bundle:
            _deny("manifest_hash", bundle_sha256=bundle)
        manifest = decode(manifest_bytes)
        if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
            _deny("manifest_inventory", bundle_sha256=bundle)
        required[(bundle, "MANIFEST.json")] = bundle
        for name, expected in manifest["files"].items():
            _source(backup_dir, bundle, name)
            required[(bundle, name)] = sha(expected)
        marker = inventory.get((bundle, ".owner.json"))
        if marker is not None:
            data = _source(backup_dir, bundle, ".owner.json").read_bytes()
            owner = decode(data)
            if not isinstance(owner, dict) or set(owner) != {"request_id", "sha256"} or owner["sha256"] != bundle:
                _deny("owner", bundle_sha256=bundle)
            receipt = conn.execute("SELECT input_sha256 FROM operation_receipt WHERE request_id=? AND operation='design_spec/import'",
                                   (owner["request_id"],)).fetchone()
            if receipt is None or receipt[0] != bundle:
                _deny("receipt", bundle_sha256=bundle)
            required[(bundle, ".owner.json")] = digest(data)
    return required


def plan_spec_bundles(targets, backup_dir: Path, manifest: dict, control_snapshot: Path) -> list[dict]:
    """Bind exact backup coverage to the backed-up database without reading original bundle files."""
    inventory = {}
    for entry in manifest.get("files", []):
        if entry.get("role") != "design_spec":
            continue
        bundle, name = sha(entry.get("bundle_sha256")), entry.get("bundle_path")
        _source(backup_dir, bundle, name)
        key = (bundle, name)
        if key in inventory:
            _deny("duplicate", bundle_sha256=bundle, path=name)
        inventory[key] = entry
    conn = open_immutable(control_snapshot)
    try:
        required = _required(conn, inventory, backup_dir)
    finally:
        conn.close()
    if set(inventory) != set(required):
        _deny("coverage")
    root = safe_path(targets.target_db.parent, "design_specs")
    results = []
    for (bundle, name), expected in sorted(required.items()):
        source = _source(backup_dir, bundle, name)
        data = source.read_bytes()
        entry = inventory[(bundle, name)]
        if entry.get("sha256") != expected or digest(data) != expected or len(data) != entry.get("bytes"):
            _deny("backup_bytes", bundle_sha256=bundle, path=name)
        target = safe_path(root, f"{bundle}/{name}")
        if (root / bundle).exists() and (not target.is_file() or digest(target.read_bytes()) != expected):
            _deny("destination", path=target)
        results.append({"bundle_sha256": bundle, "bundle_path": name, "sha256": expected,
                        "source": rooted(targets.repo_root, source), "target": rooted(targets.repo_root, target)})
    return results


@contextmanager
def installed_spec_bundles(records: list[dict], targets):
    """Remove owned bundles only while the caller proves control cannot reference them."""
    root = safe_path(targets.target_db.parent, "design_specs")
    owned = []
    made_root = not root.exists()
    state = {"control_may_reference": False}
    try:
        if records:
            root.mkdir(parents=True, exist_ok=True)
        for bundle in sorted({record["bundle_sha256"] for record in records}):
            directory = safe_path(root, sha(bundle))
            items = [record for record in records if record["bundle_sha256"] == bundle]
            if not directory.exists():
                directory.mkdir()
                owned.append(directory)
                for item in items:
                    source = Path(item["source"])
                    source = source if source.is_absolute() else targets.repo_root / source
                    data = source.read_bytes()
                    if digest(data) != item["sha256"]:
                        _deny("changed", path=source)
                    target = safe_path(directory, item["bundle_path"])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
            for item in items:
                path = safe_path(directory, item["bundle_path"])
                if not path.is_file() or digest(path.read_bytes()) != item["sha256"]:
                    _deny("installed", path=path)
        yield state
    except BaseException:
        if state["control_may_reference"]:
            raise
        for directory in reversed(owned):
            remove_owned_tree(directory, root)
        if made_root and root.exists() and not any(root.iterdir()):
            root.rmdir()
        raise
