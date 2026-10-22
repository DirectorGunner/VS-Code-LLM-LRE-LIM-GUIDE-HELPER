"""Immutable structured packages in registered ingest and digest SQLite stores."""
from __future__ import annotations

from contextlib import contextmanager
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
from pathlib import PurePosixPath
import re
import sqlite3
import stat
from typing import Any, NoReturn

from . import intake_store_schema as schema
from .denials import KaizenDenied
from .hashing import utc_text_hash
from .intake_io import object_path
from .intake_source_parser import TRANSCRIPT_CORPUS, package_hash
from .paths import DB_ROOT, TOOL_ROOT, shown_error
from .savmi.catalogue import word

# Each role's store is one fixed SQLite file in Kaizen's db folder, named by its tool-root-relative location.
STORE_FILES = {role: (DB_ROOT / f"{role}.db").relative_to(TOOL_ROOT).as_posix() for role in schema.CONTRACTS}


def deny(code: str, remedy: str, **facts) -> NoReturn:
    raise KaizenDenied(code, {**facts, "required_action": word(f"intake.{remedy}")}, exit_code=2)


def safe_path(location: str, root=None):
    """A store or asset location beneath root, the tool root unless a caller names another, refused through a link or
    reparse point or outside the root."""
    root = TOOL_ROOT if root is None else root
    target = object_path(location, root=root)
    raw = root / location
    if not target.is_relative_to(root.resolve()):
        deny("DENIED_INTAKE_PATH", "store_location", path=location)
    for path in (raw, *raw.parents):
        if path.is_symlink() or (path.exists() and getattr(path.lstat(), "st_file_attributes", 0)
                                 & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            deny("DENIED_INTAKE_PATH", "store_location", path=location)
        if path == root:
            break
    return target


@contextmanager
def connection(location: str, role: str, writable: bool = False):
    if role not in schema.CONTRACTS:
        deny("DENIED_CONTENT_STORE_ROLE", "store_role", role=role)
    if location != STORE_FILES[role]:
        deny("DENIED_INTAKE_STORE_LOCATION", "store_location", location=location)
    path = safe_path(location)
    existed = path.exists()
    if not existed and not writable:
        deny("DENIED_STAGED_STORE_MISSING", "store_missing", location=location)
    conn = None
    try:
        if not existed:
            path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path.as_uri() + ("?mode=rwc" if writable else "?mode=ro"), uri=True)
        if not writable:
            conn.execute("PRAGMA query_only=ON")
        if not existed:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                schema.initialize(conn, role)
        if not schema.schema_matches(conn, role):
            deny("DENIED_INTAKE_STORE_SCHEMA", "store_schema", location=location)
        yield conn
    except (sqlite3.Error, OSError) as error:
        deny("DENIED_INTAKE_STORE_IO", "store_io", location=location, detail=shown_error(error))
    finally:
        if conn is not None:
            conn.close()


def _identity(object_key, generation):
    if not isinstance(object_key, str) or not object_key.strip() or type(generation) is not int or generation < 1:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")


def _sha(value):
    return isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def _number(value, positive=False):
    try:
        if not isinstance(value, str):
            raise ValueError
        result = Decimal(value)
        if not result.is_finite() or result < 0 or positive and result == 0:
            raise ValueError
        return result
    except (InvalidOperation, ValueError):
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")


def _bundle_path(value, bundle=None):
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    parts = value.split("/")
    corpus = list(TRANSCRIPT_CORPUS.parts)
    if any(part in ("", ".", "..") for part in parts) or parts[:len(corpus)] != corpus:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    path = PurePosixPath(value)
    if bundle is None:
        if len(parts) != len(corpus) + 3:
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
        return path.parent
    if not path.is_relative_to(bundle) or path == bundle:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    return path


def _assets(package):
    assets = package["assets"]
    if not isinstance(assets, list) or not assets:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    bundle = _bundle_path(package["transcript_path"])
    paths = {}
    for asset in assets:
        if (not isinstance(asset, dict) or set(asset) != set(schema.ASSET_FIELDS)
                or asset["kind"] not in ("transcript", "frame_manifest", "frame")
                or not _sha(asset["sha256"]) or type(asset["byte_count"]) is not int or asset["byte_count"] < 0):
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
        _bundle_path(asset["path"], bundle)
        if asset["path"] in paths:
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
        paths[asset["path"]] = asset
    transcript = {"kind": "transcript", "path": package["transcript_path"],
                  "sha256": package["transcript_sha256"], "byte_count": package["transcript_bytes"]}
    if assets[0] != transcript:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    manifest_path = package["frame_manifest_path"]
    if manifest_path is None:
        if package["frame_manifest_sha256"] is not None or len(assets) != 1:
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    elif (len(assets) < 2 or assets[1]["kind"] != "frame_manifest" or assets[1]["path"] != manifest_path
          or assets[1]["sha256"] != package["frame_manifest_sha256"] or any(asset["kind"] != "frame" for asset in assets[2:])):
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    return paths


def _unit_semantics(unit, package, assets, caption_index, frame_index):
    asset = assets.get(unit["asset_path"])
    if asset is None or asset["sha256"] != unit["asset_sha256"]:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid", unit_key=unit["unit_key"])
    if unit["kind"] == "caption":
        if (frame_index or unit["unit_key"] != f"caption/{caption_index}" or unit["text"] is None
                or asset["kind"] != "transcript" or unit["time_basis"] != "declared_caption"
                or unit["source_pointer"] != f"{package['transcript_path']}#/snippets/{caption_index}"):
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
        start, duration, end = (_number(unit[name], positive=name == "duration_seconds")
                                for name in ("start_seconds", "duration_seconds", "end_seconds"))
        # _number admits only finite values, whose exponents are integers.
        start_exponent, duration_exponent = start.as_tuple().exponent, duration.as_tuple().exponent
        assert isinstance(start_exponent, int) and isinstance(duration_exponent, int)
        with localcontext() as context:
            context.prec = max(start.adjusted(), duration.adjusted()) - min(start_exponent, duration_exponent) + 2
            if start + duration != end:
                deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    else:
        if (not re.fullmatch(r"frame/[0-9]+", unit["unit_key"]) or asset["kind"] != "frame"
                or package["frame_manifest_path"] is None or unit["time_basis"] != "declared_capture"
                or unit["source_pointer"] != f"{package['frame_manifest_path']}#/frames/{frame_index}"
                or any(unit[name] is not None for name in ("text", "text_sha256", "duration_seconds", "end_seconds"))):
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
        if unit["start_seconds"] is not None:
            _number(unit["start_seconds"])


def _validate_package(package: dict) -> None:
    """Validate the closed reconstructible shape and both canonical identity levels."""
    expected = {*schema.PACKAGE_FIELDS, "assets", "units", "package_sha256"}
    if not isinstance(package, dict) or set(package) != expected or package.get("adapter") != "youtube-v1":
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    if any(value is not None and not isinstance(value, str) for key, value in package.items()
           if key in schema.PACKAGE_FIELDS and key != "transcript_bytes"):
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    if type(package["transcript_bytes"]) is not int or package["transcript_bytes"] < 0:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    required = ("source_key", "video_id", "video_url", "track", "language", "transcript_path", "transcript_sha256")
    if (any(not isinstance(package[name], str) or not package[name].strip() for name in required)
            or not re.fullmatch(r"[A-Za-z0-9_-]{11}", package["video_id"])
            or not re.fullmatch(r"[A-Za-z0-9_-]+", package["language"]) or package["track"] not in ("manual", "generated")
            or package["source_key"] != f"youtube/{package['video_id']}/{package['track']}/{package['language']}"):
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    assets, units = _assets(package), package["units"]
    if not isinstance(units, list) or not units:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    keys, frame_paths, caption_index, frame_index = set(), [], 0, 0
    for unit in units:
        if (not isinstance(unit, dict) or not set(schema.UNIT_FIELDS) <= set(unit)
                or set(unit) - {*schema.UNIT_FIELDS, "label", "note"}
                or any(value is not None and not isinstance(value, str) for value in unit.values())
                or unit["kind"] not in ("caption", "frame") or not unit["unit_key"] or unit["unit_key"] in keys
                or utc_text_hash({key: value for key, value in unit.items() if key != "unit_hash"}) != unit["unit_hash"]):
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
        keys.add(unit["unit_key"])
        expected_text_hash = hashlib.sha256(unit["text"].encode("utf-8")).hexdigest() if unit["text"] is not None else None
        if unit["text_sha256"] != expected_text_hash:
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid", unit_key=unit["unit_key"])
        _unit_semantics(unit, package, assets, caption_index, frame_index)
        if unit["kind"] == "caption":
            caption_index += 1
        else:
            frame_paths.append(unit["asset_path"])
            frame_index += 1
    if not caption_index or frame_paths != [asset["path"] for asset in package["assets"] if asset["kind"] == "frame"]:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    if package_hash(package) != package["package_sha256"]:
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")


def validate_package(package: dict) -> None:
    try:
        _validate_package(package)
    except (UnicodeError, ArithmeticError, TypeError, ValueError):
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")


def _lineage(conn, key, generation):
    row = conn.execute(f"SELECT {','.join(schema.LINEAGE_FIELDS)},lineage_hash FROM {schema.TABLES['lineage']} "
                       "WHERE object_key=? AND generation=?", (key, generation)).fetchone()
    if row is None:
        return None
    lineage = dict(zip(schema.LINEAGE_FIELDS, row[:-1]))
    if (not all(isinstance(value, str) and value.strip() for value in lineage.values())
            or utc_text_hash({"object_key": key, "generation": generation, **lineage}) != row[-1]):
        deny("DENIED_INTAKE_LINEAGE", "lineage", object_key=key)
    return lineage


def _read(conn, role, key, generation):
    fields = ("package_sha256", *schema.PACKAGE_FIELDS)
    row = conn.execute(f"SELECT {','.join(fields)} FROM {schema.TABLES['package']} WHERE object_key=? AND generation=?",
                       (key, generation)).fetchone()
    if row is None:
        deny("DENIED_STAGED_OBJECT_MISSING", "package_missing", object_key=key, generation=generation)
    package: dict[str, Any] = dict(zip(fields, row))
    assets = conn.execute(f"SELECT ordinal,{','.join(schema.ASSET_FIELDS)} FROM {schema.TABLES['asset']} "
                          "WHERE object_key=? AND generation=? ORDER BY ordinal", (key, generation)).fetchall()
    units = conn.execute(f"SELECT ordinal,{','.join(schema.UNIT_FIELDS)},has_label,label,has_note,note "
                         f"FROM {schema.TABLES['unit']} WHERE object_key=? AND generation=? ORDER BY ordinal", (key, generation)).fetchall()
    if [row[0] for row in assets] != list(range(len(assets))) or [row[0] for row in units] != list(range(len(units))):
        deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid", object_key=key)
    package["assets"] = [dict(zip(schema.ASSET_FIELDS, row[1:])) for row in assets]
    package["units"] = []
    for row in units:
        unit: dict[str, Any] = dict(zip(schema.UNIT_FIELDS, row[1:1 + len(schema.UNIT_FIELDS)]))
        has_label, label, has_note, note = row[-4:]
        if has_label:
            unit["label"] = label
        if has_note:
            unit["note"] = note
        package["units"].append(unit)
    validate_package(package)
    lineage = _lineage(conn, key, generation)
    if (role == "digest") != (lineage is not None):
        deny("DENIED_INTAKE_LINEAGE", "lineage", object_key=key)
    return package


def _index(conn, role):
    for table in (schema.TABLES[name] for name in ("asset", "unit", "lineage")):
        orphan = conn.execute(f"SELECT 1 FROM {table} c LEFT JOIN {schema.TABLES['package']} p "
                              "ON p.object_key=c.object_key AND p.generation=c.generation WHERE p.object_key IS NULL LIMIT 1").fetchone()
        if orphan:
            deny("DENIED_INTAKE_PACKAGE_INVALID", "package_invalid")
    rows = conn.execute(f"SELECT object_key,generation,package_sha256 FROM {schema.TABLES['package']} "
                        "ORDER BY object_key,generation").fetchall()
    entries = []
    for key, generation, digest in rows:
        _read(conn, role, key, generation)
        entry = {"object_key": key, "generation": generation, "package_sha256": digest}
        if role == "digest":
            entry["lineage"] = _lineage(conn, key, generation)
        entries.append(entry)
    return entries


def put_package(location, role, object_key, generation, package, lineage=None):
    _identity(object_key, generation)
    validate_package(package)
    if (role == "digest" and (not isinstance(lineage, dict) or set(lineage) != set(schema.LINEAGE_FIELDS)
                             or not all(isinstance(value, str) and value.strip() for value in lineage.values()))
            or role != "digest" and lineage is not None):
        deny("DENIED_INTAKE_LINEAGE", "lineage")
    with connection(location, role, writable=True) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(f"SELECT package_sha256 FROM {schema.TABLES['package']} WHERE object_key=? AND generation=?",
                                (object_key, generation)).fetchone()
        if existing:
            prior = _read(conn, role, object_key, generation)
            if prior != package or _lineage(conn, object_key, generation) != lineage:
                deny("DENIED_INTAKE_PACKAGE_CONFLICT", "package_conflict", object_key=object_key, generation=generation)
        else:
            fields = ("object_key", "generation", "package_sha256", *schema.PACKAGE_FIELDS)
            values = (object_key, generation, package["package_sha256"], *(package[name] for name in schema.PACKAGE_FIELDS))
            conn.execute(f"INSERT INTO {schema.TABLES['package']} ({','.join(fields)}) VALUES({','.join('?' for _ in values)})", values)
            for ordinal, asset in enumerate(package["assets"]):
                values = (object_key, generation, ordinal, *(asset[name] for name in schema.ASSET_FIELDS))
                conn.execute(f"INSERT INTO {schema.TABLES['asset']} VALUES({','.join('?' for _ in values)})", values)
            for ordinal, unit in enumerate(package["units"]):
                values = (object_key, generation, ordinal, *(unit[name] for name in schema.UNIT_FIELDS),
                          int("label" in unit), unit.get("label"), int("note" in unit), unit.get("note"))
                conn.execute(f"INSERT INTO {schema.TABLES['unit']} VALUES({','.join('?' for _ in values)})", values)
            if lineage is not None:
                values = (object_key, generation, *(lineage[name] for name in schema.LINEAGE_FIELDS))
                digest = utc_text_hash({"object_key": object_key, "generation": generation, **lineage})
                conn.execute(f"INSERT INTO {schema.TABLES['lineage']} VALUES(?,?,?,?,?,?)", (*values, digest))
        _read(conn, role, object_key, generation)
        digest = utc_text_hash({"packages": _index(conn, role)})
    return {"package_sha256": package["package_sha256"], "store_digest": digest}


def read_package(location, role, object_key, generation):
    _identity(object_key, generation)
    with connection(location, role) as conn:
        return _read(conn, role, object_key, generation)


def package_index(location, role):
    with connection(location, role) as conn:
        return _index(conn, role)


def store_digest(location, role):
    return utc_text_hash({"packages": package_index(location, role)})
