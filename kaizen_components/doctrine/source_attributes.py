"""Per-source Git transport attributes preserve authored bytes through checkout."""

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import re

from ..denials import KaizenDenied

OPEN = b"# kaizen-authored-bytes"
CLOSE = b"# /kaizen-authored-bytes"


def _integrity_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def render_attributes(original: bytes, paths) -> bytes:
    """Retain unrelated attributes and regenerate only the selected literal paths."""
    lines = []
    for path in sorted(set(paths)):
        if not isinstance(path, str) or not path or path.startswith("/") or ".." in path.split("/"):
            raise display.exception(ValueError, 'core.manage.integrity_messages.attributes.path')
        literal = re.sub(r"([\\*?\[\]])", r"\\\1", "/" + path)
        pattern = json_text(literal)
        lines.append((pattern + " -text -eol -filter -ident -working-tree-encoding\n").encode("utf-8"))
    block = OPEN + b"\n" + b"".join(lines) + CLOSE + b"\n"
    count = original.count(OPEN), original.count(CLOSE)
    if count == (0, 0):
        separator = b"" if not original or original.endswith(b"\n") else b"\n"
        return original + separator + block
    if count != (1, 1) or original.index(CLOSE) < original.index(OPEN):
        raise _integrity_denial("DENIED_RULE_SOURCE_ATTRIBUTES", {
            "required_action": display.text('core.manage.integrity_messages.attributes.region')}, exit_code=2)
    start = original.index(OPEN)
    end = original.index(CLOSE) + len(CLOSE)
    if original[end:end + 2] == b"\r\n":
        end += 2
    elif original[end:end + 1] == b"\n":
        end += 1
    return original[:start] + block + original[end:]


def published_attributes(root, config, documents, *, outputs=()):
    """Machine-private paths never become tracked transport metadata; the rendered instruction files join the sources."""
    from .source_configuration import confined_path
    from .integrity_manifest import manifest_path

    if config.scope != "project":
        return {}
    path = confined_path(root, ".gitattributes")
    original = path.read_bytes() if path.is_file() else b""
    sources = [relative for relative, metadata in documents if metadata["scope"] == "project"]
    return {".gitattributes": render_attributes(original, [*sources, manifest_path(config), *outputs])}
