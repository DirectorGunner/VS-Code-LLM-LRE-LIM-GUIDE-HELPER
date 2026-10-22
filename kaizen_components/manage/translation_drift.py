"""Compare one language's translated documents with the sha256 pins its SOURCES.json records."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

FIELDS = ('source', 'destination', 'source_sha256', 'translation_sha256')
HEADER = re.compile(r'SHA-256: (?:`|<code>)([0-9a-f]{64})')
DOCUMENT_SUFFIXES = frozenset({'.md', '.html'})
# Documents that need no translation.
NOT_TRANSLATED = frozenset({'AGENTS.md', 'CLAUDE.md', 'setup/COMFYUI.md', 'setup/OLLAMA.md', 'setup/PYTORCH.md'})


def _digest(root: Path, relative: str) -> str | None:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _header_digest(path: Path) -> str | None:
    """The source digest the translation's header names within its first 60 lines."""
    match = HEADER.search('\n'.join(path.read_text(encoding='utf-8', errors='replace').split('\n')[:60]))
    return match.group(1) if match else None


def _untranslated(code: Path, data: Path, language: str, tracked: set[str]) -> list[str]:
    """English documents in the code folder beside a tracked source with no entry and no same-path file in the data
    root's language folder."""
    found = []
    for folder in sorted({Path(source).parent.as_posix() for source in tracked}):
        directory = code / folder
        if not directory.resolve().is_relative_to(code.resolve()) or not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            relative = path.relative_to(code).as_posix()
            if (not path.is_file() or path.suffix not in DOCUMENT_SUFFIXES or relative in tracked
                    or relative in NOT_TRANSLATED):
                continue
            if relative.startswith('docs/') and (data / 'docs/languages' / language / relative[5:]).exists():
                continue
            found.append(relative)
    return found


def translation_drift(code: Path, data: Path, language: str) -> dict:
    """Count the documents the language's SOURCES.json pins, name each one not current, and name each untranslated
    English document beside a tracked source; empty without a SOURCES.json. SOURCES.json and the documents it pins
    are read from the data root, the folders beside them from the code folder."""
    result = {'documents': 0, 'current': 0, 'source_changed': [], 'translation_changed': [], 'header_stale': [],
              'missing': [], 'untranslated': []}
    code, data = Path(code), Path(data)
    sources = data / 'docs' / 'languages' / language / 'SOURCES.json'
    if language == 'english' or not sources.is_file():
        return result
    manifest = json.loads(sources.read_text(encoding='utf-8'))
    documents = manifest.get('documents') if isinstance(manifest, dict) else None
    tracked = set()
    for entry in documents if isinstance(documents, list) else []:
        result['documents'] += 1
        if not isinstance(entry, dict) or not all(isinstance(entry.get(field), str) for field in FIELDS):
            result['missing'].append(str(entry.get('destination') if isinstance(entry, dict) else entry))
            continue
        tracked.add(entry['source'])
        source, translation = _digest(data, entry['source']), _digest(data, entry['destination'])
        if source is None or translation is None:
            result['missing'].append(entry['destination'])
            continue
        if source != entry['source_sha256']:
            result['source_changed'].append(entry['destination'])
        if translation != entry['translation_sha256']:
            result['translation_changed'].append(entry['destination'])
        header = _header_digest(data / entry['destination']) == entry['source_sha256']
        if not header:
            result['header_stale'].append(entry['destination'])
        if source == entry['source_sha256'] and translation == entry['translation_sha256'] and header:
            result['current'] += 1
    result['untranslated'] = _untranslated(code, data, language, tracked)
    return result
