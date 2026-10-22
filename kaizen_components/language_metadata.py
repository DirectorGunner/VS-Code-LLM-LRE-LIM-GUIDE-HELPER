"""Read inert, canonical language identity headers independently of content format."""
from __future__ import annotations

import json
from pathlib import Path
import re
from kaizen_components.json_text import json_text

MARKER = 'kaizen-language-pack'
JSON_KEY = '_kaizen_language_pack'
ROLES = frozenset({'messages', 'manifest', 'documentation', 'provenance', 'inventory'})


class MetadataError(ValueError):
    """Machine fields for a caller-owned localized diagnostic."""

    language: str | None = None

    def __init__(self, path, field, issue):
        self.path, self.field, self.issue = str(path), field, issue
        super().__init__(self.path, field, issue)


def declaration(language: str, role: str) -> dict:
    return {'kind': 'language_pack', 'language': language, 'schema_version': 1, 'role': role}


def header(language: str, role: str, suffix: str = '.py') -> str:
    payload = json_text(declaration(language, role), separators=(',', ':'))
    return f'<!-- {MARKER} {payload} -->\n' if suffix.lower() in {'.md', '.html'} else f'# {MARKER} {payload}\n'


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate')
        result[key] = value
    return result


def _validate(value, path, language):
    expected = declaration(language or 'english', 'messages')
    if not isinstance(value, dict) or list(value) != list(expected):
        raise MetadataError(path, 'header', 'fields')
    if value['kind'] != 'language_pack':
        raise MetadataError(path, 'kind', 'value')
    if type(value['schema_version']) is not int or value['schema_version'] != 1:
        raise MetadataError(path, 'schema_version', 'version')
    if not isinstance(value['language'], str) or not re.fullmatch(r'[a-z][a-z0-9_]*', value['language']):
        raise MetadataError(path, 'language', 'value')
    if language is not None and value['language'] != language:
        raise MetadataError(path, 'language', 'mismatch')
    if not isinstance(value['role'], str) or value['role'] not in ROLES:
        raise MetadataError(path, 'role', 'value')
    return value


def inspect(raw: bytes, path: Path, language: str | None = None, *, required: bool = True):
    """Return metadata and header-free text; never evaluate language content."""
    try:
        text = raw.decode('utf-8')
    except UnicodeError as error:
        raise MetadataError(path, 'encoding', 'utf8') from error
    if path.suffix.lower() == '.json':
        try:
            value = json.loads(text, object_pairs_hook=_pairs)
        except ValueError as error:
            raise MetadataError(path, 'header', 'json') from error
        metadata = value.get(JSON_KEY) if isinstance(value, dict) else None
        if metadata is not None:
            if next(iter(value)) != JSON_KEY:
                raise MetadataError(path, 'header', 'position')
            return _validate(metadata, path, language), text
    else:
        lines = text.splitlines(keepends=True)
        positions = [index for index, line in enumerate(lines)
                     if line.startswith(('# ' + MARKER, '<!-- ' + MARKER))]
        if positions:
            if len(positions) != 1:
                raise MetadataError(path, 'header', 'duplicate')
            index = positions[0]
            allowed = all(line.startswith(('#!', '# -*-', '# coding', '<!DOCTYPE', '<!doctype'))
                          for line in lines[:index])
            if not allowed or index > 2:
                raise MetadataError(path, 'header', 'position')
            line = lines[index]
            prefix = '<!-- ' + MARKER + ' ' if path.suffix.lower() in {'.md', '.html'} else '# ' + MARKER + ' '
            end = ' -->\n' if prefix.startswith('<') else '\n'
            if not line.startswith(prefix) or not line.endswith(end):
                raise MetadataError(path, 'header', 'envelope')
            try:
                metadata = json.loads(line[len(prefix):-len(end)], object_pairs_hook=_pairs)
            except ValueError as error:
                raise MetadataError(path, 'header', 'json') from error
            _validate(metadata, path, language)
            if line != header(metadata['language'], metadata['role'], path.suffix):
                raise MetadataError(path, 'header', 'canonical')
            return metadata, ''.join(lines[:index] + lines[index + 1:])
    if required:
        raise MetadataError(path, 'header', 'missing')
    return None, text


def read(path: Path, language: str | None = None, *, required: bool = True):
    return inspect(path.read_bytes(), path, language, required=required)
