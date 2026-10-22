"""Render the language inventory and publish one map with a guarded replacement."""
from __future__ import annotations

import os
from pathlib import Path
import re
from urllib.parse import quote
from kaizen_components.language_metadata import header

from kaizen_components.manage.language_inventory import InventoryError, discover, linked
from kaizen_components.manage.translation_drift import translation_drift
from kaizen_components.savmi.catalogue import active_language, word


def destination(root: Path) -> Path:
    language = active_language()
    if not re.fullmatch(r'[a-z][a-z0-9_]*', language):
        raise InventoryError('destination', root, 'path')
    return root / ('docs/LANGUAGE_MAP.md' if language == 'english' else f'docs/languages/{language}/LANGUAGE_MAP.md')


def _cell(value) -> str:
    return str(value).replace('\\', '\\\\').replace('|', '\\|').replace('\n', ' ').replace('\r', ' ')


def _link(root: Path, target: Path, relative: str) -> str:
    label = _cell(relative).replace('[', '\\[').replace(']', '\\]')
    url = os.path.relpath(root / relative, target.parent).replace('\\', '/')
    return f'[{label}]({quote(url, safe="/")})'


def render(root: Path, inventory: dict, target: Path, drift: dict | None = None) -> str:
    text = lambda key: word('doc.language_map.' + key)
    lines = ['# ' + text('title'), '', text('scope'), '', text('limits'), '',
             '| ' + ' | '.join(text(key) for key in ('owner', 'folders', 'formats', 'evidence')) + ' |',
             '| --- | --- | --- | --- |']
    lines.insert(0, header(active_language(), 'inventory', '.md').rstrip('\n'))
    owners = sorted({row['owner'] for row in inventory['languages']})
    if not owners:
        lines += [f"| {text('none')} | {text('empty')} | {text('none')} | {text('none')} |"]
    for owner in owners:
        rows = [row for row in inventory['languages'] if row['owner'] == owner]
        links = '<br>'.join(_link(root, target, row['path']) for row in rows)
        formats = ', '.join(text('format_' + kind) for kind in sorted({kind for row in rows for kind in row['formats']}))
        evidence = '<br>'.join(_cell(row['language']) + ': ' +
            (text('fallback') if row['fallback'] else text('validated')) for row in rows)
        lines.append(f"| {_cell(owner)} | {links} | {formats or text('none')} | {evidence} |")
    for row in inventory['languages']:
        lines += ['', '## ' + _cell(row['path']), '', word('doc.language_map.counts',
            keys=len(row['keys']), reference=row['reference_keys'] if row['reference_keys'] is not None else text('none'),
            missing=len(row['missing']), extra=len(row['extra'])), '']
        if row['manifests']:
            lines += [text('manifest') + ': ' + ', '.join(_link(root, target, path) for path in row['manifests']), '']
        if row['fallback']:
            lines += [text('loader') + ': ' + _link(root, target, 'kaizen_components/savmi/catalogue/__init__.py'), '']
        for path in row['directories']:
            lines.append('- ' + _link(root, target, path) + '/')
        for item in row['files']:
            lines.append('- ' + _link(root, target, item['path']) + ': ' + text('format_' + item['format']))
        for key in ('missing', 'extra'):
            if row[key]:
                lines += ['', text(key) + ': ' + ', '.join(_cell(value) for value in row[key])]
    if drift and drift['documents']:
        lines += ['', '## ' + text('drift'), '', word('doc.language_map.drift_counts', documents=drift['documents'],
            current=drift['current'], source_changed=len(drift['source_changed']),
            translation_changed=len(drift['translation_changed']), header_stale=len(drift['header_stale']),
            missing=len(drift['missing']), untranslated=len(drift['untranslated']))]
        stale = ['- ' + _link(root, target, path) + ': ' + text('drift_' + key)
                 for key in ('source_changed', 'translation_changed', 'header_stale', 'missing', 'untranslated')
                 for path in drift[key]]
        lines += [''] + stale if stale else []
    if inventory['excluded']:
        lines += ['', '## ' + text('excluded'), '']
        lines += ['- ' + _cell(row['path']) + ': ' + text(row['reason']) for row in inventory['excluded']]
    return '\n'.join(lines) + '\n'


def _safe(root: Path, target: Path):
    if not target.is_relative_to(root):
        raise InventoryError('destination', target, 'path')
    path = root
    for part in target.relative_to(root).parts:
        path /= part
        if path.exists() or path.is_symlink():
            if linked(path) or (path != target and not path.is_dir()) or (path == target and not path.is_file()):
                raise InventoryError('destination', path, 'path')


def generate(code: Path, data: Path) -> dict:
    code, data = Path(code).absolute(), Path(data).absolute()
    stage = allocation = None
    created = []
    operation = 'discover'
    target = data
    try:
        target = destination(data)
        _safe(data, target)
        missing = []
        parent = target.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        # The folders this run creates join the walked tree only when the map lives in the code folder.
        inventory = discover(code, planned_directories=tuple(missing) if code == data else ())
        drift = translation_drift(code, data, active_language())
        raw = render(code, inventory, target, drift).encode('utf-8')
        operation = 'write'
        if target.exists() and target.read_bytes() == raw:
            return {'path': target.relative_to(data).as_posix(), 'changed': False, 'folders': len(inventory['languages']),
                'translation_drift': drift}
        from kaizen_components.workspace_allocation import allocate_work_directory
        allocation = allocate_work_directory(data / 'work', 'language_map_generation').path
        stage = allocation / 'LANGUAGE_MAP.md'
        stage.write_bytes(raw)
        for parent in reversed(missing):
            parent.mkdir()
            created.append(parent)
        _safe(data, target)
        if stage.stat().st_dev != target.parent.stat().st_dev:
            raise InventoryError('replace', target, 'filesystem')
        operation = 'replace'
        os.replace(stage, target)
        created.clear()
        return {'path': target.relative_to(data).as_posix(), 'changed': True, 'folders': len(inventory['languages']),
                'translation_drift': drift}
    except OSError as error:
        raise InventoryError(operation, Path(error.filename or target), 'permission') from error
    finally:
        try:
            if stage is not None and stage.exists():
                stage.unlink()
            if allocation is not None:
                allocation.rmdir()
                if allocation.exists():
                    raise OSError('cleanup')
            for path in reversed(created):
                path.rmdir()
        except OSError as error:
            raise InventoryError('cleanup', allocation or target, 'cleanup') from error
