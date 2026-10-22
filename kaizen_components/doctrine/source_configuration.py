"""Doctrine sources, fixed in code and checked against the selected root: Kaizen's namespace, source roots, exclusions,
numbering grammar and framework adapter, and for every other project one namespace whose sources are its docs/."""

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
from typing import NoReturn

from ..denials import KaizenDenied

TEXT = {
    "action": "select a repository holding the doctrine source folders",
    "path": "source, exclusion and adapter paths must remain inside the repository without links",
    "shape": "invalid doctrine source configuration fields",
    "roots": "source_roots must name existing repository directories",
    "pattern": "display_id_pattern must be a valid bounded pattern",
}
_LISTS = ("source_roots", "exclusions", "excluded_directory_names")


_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _message(name):
    value = TEXT[name]
    if TEXT is not _OWNED_TEXT or value is not _DEFAULT_TEXT.get(name):
        return value
    if name == 'action':
        return display.text('core.manage.source_messages.configuration.action')
    if name == 'path':
        return display.text('core.manage.source_messages.configuration.path')
    if name == 'shape':
        return display.text('core.manage.source_messages.configuration.shape')
    if name == 'roots':
        return display.text('core.manage.source_messages.configuration.roots')
    if name == 'pattern':
        return display.text('core.manage.source_messages.configuration.pattern')
    return value


def invalid_configuration(reason: str, **details) -> NoReturn:
    owned_reason, action = _message(reason), _message("action")
    raise attach_denial(KaizenDenied('DENIED_RULE_SOURCE_CONFIGURATION', {
        "reason": owned_reason.canonical if isinstance(owned_reason, display.Message) else owned_reason,
        **details, "required_action": action.canonical if isinstance(action, display.Message) else action,
    }, exit_code=2), reason=owned_reason, required_action=action)


def is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def confined_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative or "\\" in relative or \
            PureWindowsPath(relative).drive or PurePosixPath(relative).is_absolute() or \
            ".." in PurePosixPath(relative).parts:
        invalid_configuration("path", path=str(relative))
    base = root.resolve()
    cursor = base
    for component in PurePosixPath(relative).parts:
        cursor /= component
        if is_link(cursor):
            invalid_configuration("path", path=relative)
    if not cursor.resolve().is_relative_to(base):
        invalid_configuration("path", path=relative)
    return cursor


@dataclass(frozen=True)
class SourceConfiguration:
    namespace_id: str
    source_roots: tuple[str, ...]
    exclusions: tuple[str, ...] = ("user", ".git", "node_modules")
    excluded_directory_names: tuple[str, ...] = ("backup", "backups", "generated", "__pycache__")
    display_id_pattern: str = r"[A-Za-z][A-Za-z0-9_-]*"
    scope: str = "project"
    adapters: dict = field(default_factory=dict)
    comparison_min_percent: int = 90
    comparison_min_words: int = 12

    def validate(self, root: Path) -> None:
        if type(self.comparison_min_percent) is not int or not 1 <= self.comparison_min_percent <= 100 or \
                type(self.comparison_min_words) is not int or self.comparison_min_words < 1:
            invalid_configuration("shape", field="comparison thresholds")
        if type(self.adapters) is not dict:
            invalid_configuration("shape", field="adapters")
        for name in _LISTS:
            values = getattr(self, name)
            if type(values) not in (tuple, list) or any(type(value) is not str for value in values):
                invalid_configuration("shape", field=name)
        if not isinstance(self.namespace_id, str) or not self.namespace_id.strip() or \
                self.scope not in ("project", "machine") or not self.source_roots:
            invalid_configuration("shape")
        for value in (*self.source_roots, *self.exclusions, *self.adapters):
            confined_path(root, value)
        for relative in self.source_roots:
            if not confined_path(root, relative).is_dir():
                invalid_configuration("roots", path=relative)
        if not isinstance(self.display_id_pattern, str) or len(self.display_id_pattern) > 256:
            invalid_configuration("pattern")
        try:
            re.compile(self.display_id_pattern)
        except re.error:
            invalid_configuration("pattern")


NAMESPACE_ID = "agent-kaizen"
SOURCE_ROOTS = ("docs", "setup")
PROJECT_NAMESPACE_ID = "project"
PROJECT_SOURCE_ROOTS = ("docs",)
FRAMEWORK_DOCUMENT = "docs/KAIZEN_SYSTEM.md"


def framework_adapter() -> dict:
    """The framework document's reader: its six numbered sections as framework rules, and its document metadata."""
    return {
        "reader": "framework-paragraphs",
        "sections": {
            "1. The Blueprint of this framework": {"entity_id": "framework_blueprint", "display_id": "KS-0"},
            "2. Scope": {"entity_id": "framework_scope", "display_id": "KS-1"},
            "3. Adapt": {"entity_id": "framework_adapt", "display_id": "KS-2"},
            "4. Verify": {"entity_id": "framework_verify", "display_id": "KS-3"},
            "5. Manage": {"entity_id": "framework_manage", "display_id": "KS-4"},
            "6. Improve": {"entity_id": "framework_improve", "display_id": "KS-5"},
        },
        "metadata": {
            "schema_version": 2, "document_id": "kaizen_framework", "kind": "rules", "title": "Kaizen System",
            "coverage": "Human framework and the six framework rules",
            "load_when": "When auditing framework extraction or reviewing framework drift",
            "edit_ownership": "human", "scope": "project", "targets": ["all"],
        },
    }


def load_source_configuration(root: Path) -> SourceConfiguration:
    """Kaizen's doctrine sources for the tool root, and a project's for any other root: its docs/ under the project
    namespace, without adapters; checked against the root."""
    from ..paths import TOOL_ROOT

    if Path(root).resolve() == TOOL_ROOT:
        config = SourceConfiguration(namespace_id=NAMESPACE_ID, source_roots=SOURCE_ROOTS,
                                     adapters={FRAMEWORK_DOCUMENT: framework_adapter()})
    else:
        config = SourceConfiguration(namespace_id=PROJECT_NAMESPACE_ID, source_roots=PROJECT_SOURCE_ROOTS)
    config.validate(root)
    return config
