"""Stored extraction frames of commit revisions, so a reconcile reads a commit it extracted before instead of
extracting it again. A commit never changes, so its frame holds while the extractor that made it is the same: the
frame key is the component's source hash, the Python version, the TypeScript package and node versions, the compiler
gap, the excluded paths and the relationship version. A frame holds what assembly reads from a revision, its nodes,
edges, unresolved calls and pattern methods, as compressed JSON whose tuples and keys other than text are tagged, so
decoding gives back equal values of the same types."""
import json
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace

from .assemble import component_identity
from .relationship_contract import VERSION

PARTS = ("nodes", "edges", "unresolved", "methods")
_TUPLE, _PAIRS = "\x00t", "\x00m"
LEVEL = 6


def frame_key(typescript_dir, node_version, typescript_gap, excluded):
    """The extractor identity a stored frame must carry to be read in place of extracting its commit."""
    try:
        typescript = json.loads((Path(typescript_dir) / "package.json").read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        typescript = None
    return {"component_sha256": component_identity(), "python": sys.version.split()[0], "typescript": typescript,
            "node": node_version, "typescript_gap": typescript_gap, "excluded": sorted(excluded), "relationship_version": VERSION}


def _tagged(value):
    if isinstance(value, dict):
        if all(isinstance(key, str) and not key.startswith("\x00") for key in value):
            return {key: _tagged(item) for key, item in value.items()}
        return {_PAIRS: [[_tagged(key), _tagged(item)] for key, item in value.items()]}
    if isinstance(value, tuple):
        return {_TUPLE: [_tagged(item) for item in value]}
    if isinstance(value, list):
        return [_tagged(item) for item in value]
    return value


def _untagged(value):
    if len(value) == 1:
        tag = next(iter(value))
        if tag == _TUPLE:
            return tuple(value[tag])
        if tag == _PAIRS:
            return {key: item for key, item in value[tag]}
    return value


def encode(graph):
    """The compressed frame of an extracted revision."""
    text = json.dumps(_tagged({part: getattr(graph, part) for part in PARTS}), separators=(",", ":"), ensure_ascii=False)
    return zlib.compress(text.encode("utf-8"), LEVEL)


def decode(frame):
    """The revision a frame was encoded from, with the parts assembly reads."""
    return SimpleNamespace(**json.loads(zlib.decompress(frame).decode("utf-8"), object_hook=_untagged))


__all__ = ["PARTS", "decode", "encode", "frame_key"]
