"""Read marked documents under configured roots without repository-specific inventory."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
from typing import NoReturn

from ..denials import KaizenDenied
from .document_metadata import document_metadata
from .exact_packets import ExactPacket, read_exact_packets
from .portable_metadata import unique_documents
from .bootstrap_template import TEMPLATE_PATH
from .integrity_manifest import load_manifest
from .source_configuration import SourceConfiguration, confined_path, is_link

TEXT = {
    "action": "correct the marked source, its configured roots or the rendered instruction files before publication",
    "version": "portable discovery requires version 2 metadata or a configured structural adapter",
    "collision": "a source path is also a rendered instruction file",
    "scope": "source scope does not match the configured namespace",
    "identity": "an entity identity occurs in multiple documents",
    "display": "display IDs must match the configured grammar and be unique within their document",
    "order": "item positions must be unique and increase in document order",
    "read": "source must be readable UTF-8",
    "adapter": "a configured source adapter reader is required",
}


_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _message(name):
    value = TEXT[name]
    if TEXT is not _OWNED_TEXT or value is not _DEFAULT_TEXT.get(name):
        return value
    if name == 'action':
        return display.text('core.manage.source_messages.discovery.action')
    if name == 'version':
        return display.text('core.manage.source_messages.discovery.version')
    if name == 'collision':
        return display.text('core.manage.source_messages.discovery.collision')
    if name == 'scope':
        return display.text('core.manage.source_messages.discovery.scope')
    if name == 'identity':
        return display.text('core.manage.source_messages.discovery.identity')
    if name == 'display':
        return display.text('core.manage.source_messages.discovery.display')
    if name == 'order':
        return display.text('core.manage.source_messages.discovery.order')
    if name == 'read':
        return display.text('core.manage.source_messages.discovery.read')
    return value


def _deny(source: str, reason: str, **details) -> NoReturn:
    owned_reason, action = _message(reason), _message("action")
    raise attach_denial(KaizenDenied('DENIED_RULE_SOURCE_DISCOVERY', {
        "source_doc": source, "reason": owned_reason.canonical if isinstance(owned_reason, display.Message) else owned_reason,
        **details, "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=owned_reason, required_action=action)


@dataclass(frozen=True)
class PortableDocument:
    path: str
    raw: bytes
    metadata: dict
    packets: tuple[ExactPacket, ...]

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.raw).hexdigest()


def _excluded(relative: str, config: SourceConfiguration) -> bool:
    path = PurePosixPath(relative)
    return any(path == PurePosixPath(prefix) or PurePosixPath(prefix) in path.parents
               for prefix in config.exclusions) or bool(set(path.parts) & set(config.excluded_directory_names))


def candidates(root: Path, config: SourceConfiguration) -> tuple[str, ...]:
    config.validate(root)
    found = set(config.adapters)
    for source_root in config.source_roots:
        for directory, children, files in os.walk(confined_path(root, source_root), followlinks=False):
            current = Path(directory)
            relative = current.relative_to(root.resolve()).as_posix()
            if _excluded(relative, config):
                children[:] = []
                continue
            children[:] = [name for name in children if not is_link(current / name)
                           and not _excluded((current / name).relative_to(root.resolve()).as_posix(), config)]
            for name in files:
                path = current / name
                relative = path.relative_to(root.resolve()).as_posix()
                # The instruction-file template is read by its own reader, never as a marked source.
                if path.suffix.lower() in (".md", ".html") and relative != TEMPLATE_PATH and not is_link(path) \
                        and not _excluded(relative, config):
                    found.add(relative)
    return tuple(sorted(found))


def discover_sources(root: Path, config: SourceConfiguration, *, adapter_reader=None,
                     outputs: tuple[str, ...] = ()) -> tuple[PortableDocument, ...]:
    """Read every marked source; `outputs` names the rendered instruction files no marked source may occupy."""
    documents, entities = [], {}
    manifest = load_manifest(root, config)
    for relative in candidates(root, config):
        path = confined_path(root, relative)
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            _deny(relative, "read")
        if relative in config.adapters:
            if adapter_reader is None:
                from .structural_sources import read_structural_source

                adapter_reader = read_structural_source
            document = adapter_reader(relative, raw, config.adapters[relative])
            metadata, packets = document.metadata, document.packets
        else:
            metadata = document_metadata(text, relative)
            if metadata is None:
                continue
            if metadata["schema_version"] != 2:
                _deny(relative, "version")
            packets = () if metadata["kind"] == "design-reference" else read_exact_packets(
                raw, relative, manifest=manifest.get(metadata["document_id"]))
            document = PortableDocument(relative, raw, metadata, packets)
        if relative in outputs:
            _deny(relative, "collision")
        if metadata["scope"] != config.scope:
            _deny(relative, "scope")
        labels = set()
        previous_order = 0
        for packet in packets:
            identity = packet.entity_id
            if identity in entities:
                _deny(relative, "identity", entity_id=identity, other_source=entities[identity])
            entities[identity] = relative
            placement = packet.fields["placement"]
            label = placement["display_id"]
            if len(label) > 128 or not re.fullmatch(config.display_id_pattern, label) or label in labels:
                _deny(relative, "display", display_id=label)
            labels.add(label)
            if placement["order"] <= previous_order:
                _deny(relative, "order", entity_id=identity)
            previous_order = placement["order"]
        documents.append(document)
    unique_documents([(document.path, document.metadata) for document in documents])
    expected = {document.metadata["document_id"] for document in documents
                if document.path not in config.adapters and document.metadata["kind"] in ("rules", "definitions")}
    if set(manifest) != expected:
        from .exact_packets import _deny as invalid_packet

        invalid_packet("integrity manifest", "shape", field="document membership",
                       missing=sorted(expected - set(manifest)), extra=sorted(set(manifest) - expected))
    return tuple(documents)
