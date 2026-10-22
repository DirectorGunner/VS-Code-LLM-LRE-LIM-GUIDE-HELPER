"""Discover, validate, freeze, and identify source-controlled content definitions."""
from __future__ import annotations

from kaizen_components.message_display import capture as owned_capture, exception as display_exception

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import tomllib
from typing import Any
from types import MappingProxyType
from typing import Mapping

from .bounded_regex import ClassificationError, Pattern
from .schema import validate

ROOT = Path(__file__).resolve().parents[1] / "content_templates"
_ACTIVE: ContextVar = ContextVar("reprose_content_catalog", default=None)


def freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(map(freeze, value))
    return value


@dataclass(frozen=True)
class Catalog:
    digest: str
    profile: str
    rules: tuple
    patterns: Mapping
    files: Mapping
    profiles: Mapping
    authoring: tuple = ()
    presentations: Mapping = field(default_factory=dict)
    words: Mapping = field(default_factory=dict)
    maps: Mapping = field(default_factory=dict)
    numbers: Mapping = field(default_factory=dict)
    # The guidance addenda by id, each with its Markdown file, its description and the finding codes it answers.
    guidance: Mapping = field(default_factory=dict)


# Each named definition section and the field that holds its value.
DEFINITIONS = {"words": "values", "maps": "values", "numbers": "value"}


def load_catalog(root: Path = ROOT, *, profile: str | None = None, files: Mapping | None = None) -> Catalog:
    contents = dict(files) if files is not None else {}
    if files is None:
        if not root.is_dir() or root.is_symlink() or root.is_junction():
            raise display_exception(
                ClassificationError,
                'template.validation.catalog.directory_missing',
                root=owned_capture(root),
            )
        for path in sorted(root.rglob("*")):
            if path.is_symlink() or path.is_junction():
                raise display_exception(
                    ClassificationError,
                    'template.validation.catalog.link_refused',
                    path=owned_capture(path),
                )
            if path.is_file() and path.suffix in {".toml", ".json", ".txt", ".md"} and path.name != "README.md":
                if not path.resolve().is_relative_to(root.resolve()):
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.path_outside',
                        path=owned_capture(path),
                    )
                contents[path.relative_to(root).as_posix()] = path.read_bytes().decode("utf-8")
    try:
        if any(not isinstance(name, str) or ".." in Path(name).parts or Path(name).is_absolute()
               or "\\" in name or ":" in name or Path(name).as_posix() != name
               or not isinstance(content, str) for name, content in contents.items()):
            raise display_exception(ClassificationError, 'template.validation.catalog.unsafe_entry')
        if len({name.casefold() for name in contents}) != len(contents):
            raise display_exception(ClassificationError, 'template.validation.catalog.case_collision')
        schema = json.loads(contents["schema.json"])
        profiles = tomllib.loads(contents["profiles.toml"])
        if (set(profiles) != {"schema_version", "default", "profiles", "mandatory_rules"}
                or type(profiles["schema_version"]) is not int or profiles["schema_version"] != 1):
            raise display_exception(ClassificationError, 'template.validation.catalog.profile_schema')
        chosen: str = profile or profiles["default"]
        packs = profiles["profiles"][chosen]
        if not isinstance(packs, list) or "common" not in packs or any(not isinstance(pack, str) for pack in packs):
            raise display_exception(ClassificationError, 'template.validation.catalog.common_pack')
        available_packs = {name.split("/")[0] for name in contents if "/" in name and name.endswith(".toml")}
        for label, selected in profiles["profiles"].items():
            if (not isinstance(label, str) or not label or not isinstance(selected, list)
                    or any(not isinstance(pack, str) for pack in selected)
                    or "common" not in selected or not set(selected) <= available_packs
                    or len(selected) != len(set(selected))):
                raise display_exception(
                    ClassificationError,
                    'template.validation.catalog.profile_invalid',
                    profile=owned_capture(label),
                )
        if not set(packs) <= available_packs or len(packs) != len(set(packs)):
            raise display_exception(ClassificationError, 'template.validation.catalog.pack_invalid')
        mandatory = profiles["mandatory_rules"]
        if not isinstance(mandatory, list) or any(not isinstance(key, str) for key in mandatory):
            raise display_exception(ClassificationError, 'template.validation.catalog.mandatory_ids')
        patterns, rules, identities = {}, [], set()
        authoring, presentations, guidance = [], {}, {}
        definitions: dict[str, dict] = {kind: {} for kind in DEFINITIONS}
        for name, text in sorted(contents.items()):
            if not name.endswith(".toml") or name == "profiles.toml":
                continue
            if ".." in Path(name).parts or Path(name).is_absolute():
                raise display_exception(
                    ClassificationError,
                    'template.validation.catalog.unsafe_path',
                    name=owned_capture(name),
                )
            data = tomllib.loads(text)
            validate(data, schema, location=name)
            for policy in data.get("authoring", []):
                if policy["id"] in identities:
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.duplicate_definition',
                        name=owned_capture(name),
                        definition_id=owned_capture(policy['id']),
                    )
                identities.add(policy["id"])
                if name.split("/")[0] in packs:
                    authoring.append({**policy, "file": name})
            for presentation in data.get("presentations", []):
                if presentation["id"] in identities:
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.duplicate_definition',
                        name=owned_capture(name),
                        definition_id=owned_capture(presentation['id']),
                    )
                identities.add(presentation["id"])
                if name.split("/")[0] in packs:
                    presentations[presentation["id"]] = presentation
            for addendum in data.get("guidance", []):
                if addendum["id"] in identities:
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.duplicate_definition',
                        name=owned_capture(name),
                        definition_id=owned_capture(addendum['id']),
                    )
                identities.add(addendum["id"])
                if name.split("/")[0] in packs:
                    guidance[addendum["id"]] = addendum
            for key, definition in data.get("patterns", {}).items():
                if key in patterns:
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.duplicate_pattern',
                        name=owned_capture(name),
                        pattern_id=owned_capture(key),
                    )
                Pattern(definition["expression"], definition.get("flags", 0), key)
                patterns[key] = definition
            for kind in DEFINITIONS:
                for key, definition in data.get(kind, {}).items():
                    if any(key in named for named in definitions.values()):
                        raise display_exception(
                            ClassificationError,
                            'template.validation.catalog.duplicate_definition',
                            name=owned_capture(name),
                            definition_id=owned_capture(key),
                        )
                    definitions[kind][key] = definition
            for rule in data.get("rules", []):
                if rule["id"] in identities:
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.duplicate_rule',
                        name=owned_capture(name),
                        rule_id=owned_capture(rule['id']),
                    )
                identities.add(rule["id"])
                if name.split("/")[0] in packs or rule["id"] in mandatory:
                    rules.append({**rule, "file": name})
        if not set(mandatory) <= {rule["id"] for rule in rules}:
            raise display_exception(ClassificationError, 'template.validation.catalog.mandatory_missing')
        for addendum in guidance.values():
            if addendum["file"] not in contents or not addendum["file"].endswith(".md"):
                raise display_exception(
                    ClassificationError,
                    'template.validation.authoring.markdown',
                    presentation_id=owned_capture(addendum['id']),
                    name=owned_capture(addendum['file']),
                )
        from .matchers import validate_match
        for rule in rules:
            validate_match(rule["match"], patterns, rule["id"])
            for field in ("heading", "previous_line", "next_line"):
                if field in rule["scope"]:
                    Pattern(rule["scope"][field], rule_id=rule["id"])
            names = set()
            for fixture in rule["fixtures"]:
                if fixture["name"] in names:
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.duplicate_fixture',
                        rule_id=owned_capture(rule['id']),
                    )
                names.add(fixture["name"])
                if ("input" in fixture) == ("input_file" in fixture):
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.fixture_input',
                        rule_id=owned_capture(rule['id']),
                    )
                if "input_file" in fixture and fixture["input_file"] not in contents:
                    raise display_exception(
                        ClassificationError,
                        'template.validation.catalog.fixture_file',
                        rule_id=owned_capture(rule['id']),
                    )
        payload = json.dumps({"profile": chosen, "files": contents}, sort_keys=True, ensure_ascii=False).encode("utf-8")
        catalog = Catalog(sha256(payload).hexdigest(), chosen, tuple(map(freeze, rules)),
                          freeze(patterns), freeze(contents), freeze(profiles["profiles"]),
                          tuple(map(freeze, authoring)), freeze(presentations),
                          *(freeze(definitions[kind]) for kind in DEFINITIONS), guidance=freeze(guidance))
        from .authoring_definitions import validate_definitions
        validate_definitions(catalog)
        from .fixtures import validate_fixtures

        failures = validate_fixtures(catalog)["failures"]
        if failures:
            raise display_exception(
                ClassificationError,
                'template.validation.catalog.fixtures_failed',
                failures=owned_capture(failures),
            )
        return catalog
    except (KeyError, OSError, ValueError, TypeError) as exc:
        if isinstance(exc, ClassificationError):
            raise
        raise display_exception(ClassificationError, 'template.validation.catalog.invalid', error=owned_capture(exc)) from exc


@lru_cache(maxsize=1)
def default_catalog() -> Catalog:
    return load_catalog()


def active_catalog() -> Catalog:
    return _ACTIVE.get() or default_catalog()


def identity_catalog(*, fresh: bool = False) -> Catalog:
    return _ACTIVE.get() or (load_catalog() if fresh else default_catalog())


@contextmanager
def using_catalog(catalog: Catalog):
    token = _ACTIVE.set(catalog)
    try:
        yield catalog
    finally:
        _ACTIVE.reset(token)


class CatalogPattern:
    """Resolve a structural grammar's pattern against its pinned catalog."""

    def __init__(self, key: str):
        self.key = key

    def __getattr__(self, name):
        catalog = active_catalog()
        try:
            definition = catalog.patterns[self.key]
        except KeyError as exc:
            raise display_exception(
                ClassificationError,
                'template.validation.catalog.pattern_missing',
                pattern_id=owned_capture(self.key),
            ) from exc
        return getattr(_pattern(self.key, definition["expression"], definition.get("flags", 0)), name)


@lru_cache(maxsize=2048)
def _pattern(key: str, expression: str, flags: int):
    return Pattern(expression, flags, key)


def pattern(key: str) -> CatalogPattern:
    return CatalogPattern(key)


def definition(kind: str, key: str, catalog: Catalog | None = None) -> Any:
    """A named word list, table of strings or whole number of ``kind`` (``words``, ``maps`` or ``numbers``) in a
    catalog, the active one unless given; a name the catalog lacks is refused."""
    found = getattr(catalog or active_catalog(), kind).get(key)
    if found is None:
        raise display_exception(
            ClassificationError,
            'template.validation.catalog.definition_missing',
            definition_id=owned_capture(key),
        )
    return found[DEFINITIONS[kind]]
