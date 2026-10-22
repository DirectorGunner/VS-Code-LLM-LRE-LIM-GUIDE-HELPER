"""Validate the destination and current ownership for individual draft operations."""

from kaizen_components.language_text import word

from pathlib import Path, PurePosixPath

from ..denials import KaizenDenied
from .bootstrap_template import TEMPLATE_PATH
from .document_metadata import document_metadata
from .portable_metadata import validate_document_metadata
from .source_configuration import confined_path
from .source_ownership import assert_model_editable


def authoring_target(root: Path, config, path: str, document: dict, kind: str) -> dict:
    action = word('runtime.manage.doctrine_authoring.authoring_context.target')

    def refuse():
        raise KaizenDenied("DENIED_RULE_AUTHORING_TARGET", {"required_action": action}, exit_code=2)

    if kind not in ("rule", "definition") or type(document) is not dict:
        refuse()
    target = confined_path(root, path)
    location = PurePosixPath(path)
    if path == TEMPLATE_PATH or not any(PurePosixPath(source) in location.parents for source in config.source_roots):
        refuse()
    metadata = validate_document_metadata(document, path)
    if metadata["kind"] != ("rules" if kind == "rule" else "definitions") or metadata["scope"] != config.scope:
        refuse()
    assert_model_editable(metadata, path)
    if path in config.adapters:
        assert_model_editable(config.adapters[path]["metadata"], path)
    if target.is_file():
        current = document_metadata(target.read_bytes().decode("utf-8"), path)
        if current and current.get("schema_version") == 2:
            assert_model_editable(current, path)
            if current["document_id"] != metadata["document_id"]:
                refuse()
    return metadata
