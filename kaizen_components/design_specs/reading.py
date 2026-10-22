"""Read pinned specification indexes and verify managed bytes without expanding conditional prose."""

from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from .storage import located, managed_path, portable, verify_files
from .text import deny
from .validation import canonical, decode, digest, keys, sha, text


def parse_binding(value) -> dict:
    if value is None:
        deny("missing")
    binding = decode(value.encode("utf-8")) if isinstance(value, str) else value
    keys(binding, {"artifact_id", "sha256"})
    text(binding["artifact_id"], "artifact_id")
    sha(binding["sha256"])
    if isinstance(value, str) and canonical(binding) != value:
        deny("integrity", field="design_spec_json")
    return binding


def read_spec(conn, binding_json, *, include_core=True, strict=True) -> dict:
    """Return the immutable file index; tolerant reads report evidence without substituting sources."""
    result = {"binding": None, "integrity_ok": False}
    try:
        binding = parse_binding(binding_json)
        result["binding"] = binding
        row = conn.execute("SELECT path,sha256,body,content_hash FROM artifacts WHERE id=?",
                           (binding["artifact_id"],)).fetchone()
        if row is None:
            deny("integrity", artifact_id=binding["artifact_id"])
        path = managed_path(f"{binding['sha256']}/MANIFEST.json")
        if row[0] != portable(path) or row[1] != binding["sha256"]:
            deny("integrity", artifact_id=binding["artifact_id"])
        expected_record_hash = utc_text_hash({"id": binding["artifact_id"], "path": row[0],
                                              "sha256": row[1], "body": row[2]})
        if expected_record_hash != row[3]:
            deny("integrity", artifact_id=binding["artifact_id"])
        data = path.read_bytes()
        if digest(data) != binding["sha256"]:
            deny("integrity", path=path)
        manifest = decode(data)
        keys(manifest, {"format", "core", "sections", "sources", "coverage", "files"})
        core = managed_path(f"{binding['sha256']}/{manifest['core']['path']}")
        result.update({"core_path": portable(core), "index_path": portable(path.parent / "INDEX.md"),
                       "manifest_path": portable(path), "sections": [
                           {**section, "path": portable(managed_path(f"{binding['sha256']}/{section['path']}"))}
                           for section in manifest["sections"]]})
        verify_files(path.parent, manifest["files"])
        if include_core:
            result["core"] = core.read_bytes().decode("utf-8")
        result["integrity_ok"] = True
        return result
    except (KaizenDenied, OSError, UnicodeError, KeyError, TypeError, ValueError) as error:
        if strict:
            if isinstance(error, KaizenDenied):
                raise
            deny("integrity", artifact_id=(result.get("binding") or {}).get("artifact_id"))
        result["problems"] = [error.payload() if isinstance(error, KaizenDenied)
                              else {"code": "DENIED_DESIGN_SPEC_INTEGRITY"}]
        return result


def spec_files(conn, binding_json) -> list[dict]:
    """Enumerate exact verified files for the caller's managed backup."""
    metadata = read_spec(conn, binding_json, include_core=False)
    path = located(metadata["manifest_path"])
    manifest = decode(path.read_bytes())
    result = [{"path": portable(path), "sha256": metadata["binding"]["sha256"]}, *[
        {"path": portable(path.parent / name), "sha256": expected} for name, expected in manifest["files"].items()]]
    marker = managed_path(f"{metadata['binding']['sha256']}/.owner.json")
    if marker.exists():
        from .journal import receipt

        data = marker.read_bytes()
        owner = decode(data)
        _state, facts = receipt(conn, owner["request_id"])
        if facts["sha256"] != metadata["binding"]["sha256"] or owner["sha256"] != facts["sha256"]:
            deny("recovery", path=marker)
        result.append({"path": portable(marker), "sha256": digest(data)})
    return result
