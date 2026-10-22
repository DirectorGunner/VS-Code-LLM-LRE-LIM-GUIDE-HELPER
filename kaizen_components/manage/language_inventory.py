"""Discover language directories and inspect data without executing discovered code."""
from __future__ import annotations

import ast
from pathlib import Path
import stat
import unicodedata
from kaizen_components.language_metadata import MetadataError, read as read_metadata

EXCLUDED = frozenset({'.git', '.hg', '.svn', 'work', 'db', 'runtime', 'generation',
                      'node_modules', '.venv', 'venv', '__pycache__', 'build', 'dist',
                      '.pytest_cache', '.mypy_cache', '_workspace'})


class InventoryError(Exception):
    """Stable machine fields; presentation belongs to the caller's language pack."""

    def __init__(self, operation: str, path: Path, reason: str):
        self.operation, self.path, self.reason = operation, str(path), reason
        super().__init__(operation, str(path), reason)


def linked(path: Path) -> bool:
    attributes = path.lstat()
    return stat.S_ISLNK(attributes.st_mode) or bool(getattr(attributes, 'st_file_attributes', 0) & 1024)


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError) as error:
        raise InventoryError('read', path, 'encoding' if isinstance(error, UnicodeError) else 'permission') from error


def _metadata(path, language=None, *, required=True):
    try:
        return read_metadata(path, language, required=required)
    except MetadataError as error:
        error.language = language
        raise
    except OSError as error:
        raise InventoryError('read', path, 'permission') from error


def _assignment(tree, name):
    return [node.value for node in tree.body if
            isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
            or isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name]


def _python(path: Path):
    try:
        tree = ast.parse(_text(path), filename=str(path))
        declarations = _assignment(tree, 'PACK')
        if not declarations:
            return tree, None
        if len(declarations) != 1 or not isinstance(declarations[0], ast.Dict):
            raise ValueError('declaration')
        result = {}
        for key, value in zip(declarations[0].keys, declarations[0].values):
            if key is None:
                raise ValueError("literal")
            key, value = ast.literal_eval(key), ast.literal_eval(value)
            if not isinstance(key, str) or not isinstance(value, str):
                raise ValueError('literal')
            if key in result:
                raise InventoryError('parse', path, 'duplicate')
            result[key] = value
        return tree, result
    except (SyntaxError, ValueError, TypeError) as error:
        raise InventoryError('parse', path, 'data') from error


def _tsv(path: Path):
    result = {}
    for row in _metadata(path)[1].splitlines():
        key, separator, value = row.partition('\t')
        if not separator or not key or '\t' in value or '\0' in row:
            raise InventoryError('parse', path, 'data')
        if key in result:
            raise InventoryError('parse', path, 'duplicate')
        result[key] = value
    return result


def _manifest(path: Path, tree, packs: dict):
    declarations = _assignment(tree, 'PARTS')
    if not declarations:
        return None
    imports = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module != '__future__':
            if node.level != 1 or not node.module or len(node.names) != 1 or node.names[0].name != 'PACK':
                raise InventoryError('manifest', path, 'manifest')
            alias = node.names[0].asname or 'PACK'
            if alias in imports:
                raise InventoryError('manifest', path, 'duplicate')
            imports[alias] = path.parent / (node.module + '.py')
    if len(declarations) != 1 or not isinstance(declarations[0], ast.Tuple):
        raise InventoryError('manifest', path, 'manifest')
    names = [node.id for node in declarations[0].elts if isinstance(node, ast.Name)]
    if len(names) != len(declarations[0].elts) or len(names) != len(set(names)) or set(names) != set(imports):
        raise InventoryError('manifest', path, 'manifest')
    if any(imports[name] not in packs for name in names):
        raise InventoryError('manifest', path, 'manifest')
    return [imports[name] for name in names]


def discover(root: Path, *, planned_directories: tuple[Path, ...] = ()) -> dict:
    """List all physical language children, including unregistered and empty folders."""
    root = Path(root)
    directories, files, excluded = [], [], []
    folder = root
    stack = [(root, False)]
    try:
        if linked(root):
            raise InventoryError('discover', root, 'path')
        while stack:
            folder, inside = stack.pop()
            entries = sorted(folder.iterdir(), key=lambda item: item.name)
            identities = set()
            for path in entries:
                identity = unicodedata.normalize('NFC', path.name).casefold()
                if identity in identities:
                    raise InventoryError('discover', path, 'collision')
                identities.add(identity)
                relative = path.relative_to(root).as_posix()
                if path.name == '__pycache__' or path.suffix in {'.pyc', '.pyo'}:
                    excluded.append({'path': relative, 'reason': 'artifact'})
                    continue
                if linked(path):
                    excluded.append({'path': relative, 'reason': 'link'})
                    continue
                if path.is_dir():
                    if not inside and path.name in EXCLUDED:
                        continue
                    directories.append(path)
                    stack.append((path, inside or folder.name == 'languages'))
                elif path.is_file():
                    files.append(path)
                elif inside:
                    raise InventoryError('discover', path, 'path')
    except OSError as error:
        raise InventoryError('discover', Path(error.filename or folder), 'permission') from error
    # Include destination directories that this operation will create, so the
    # first map describes the same tree as subsequent idempotent generations.
    directories = sorted(set(directories) | set(planned_directories))
    records = []
    for folder in sorted(path for path in directories if path.parent.name == 'languages'):
        owner = folder.parent.parent.relative_to(root).as_posix()
        record = {'owner': owner, 'language': folder.name, 'path': folder.relative_to(root).as_posix(),
                  'files': [], 'directories': [], 'manifests': [], 'keys': [], 'formats': [], 'fallback': False}
        paths = [path for path in files if path.is_relative_to(folder) and path.name != 'LANGUAGE_MAP.md']
        metadata = {}
        for path in sorted(paths):
            value, body = _metadata(path, folder.name, required=False)
            if value is not None and value['role'] != 'inventory':
                metadata[path] = value
            elif value is None and path.suffix == '.py':
                tree, _ = _python(path)
                if _assignment(tree, 'PACK') or _assignment(tree, 'PARTS'):
                    raise MetadataError(path, 'header', 'missing')
        if not metadata:
            continue
        for path in paths:
            if path not in metadata:
                value, _ = _metadata(path, folder.name)
                assert value is not None
                if value['role'] != 'inventory':
                    metadata[path] = value
        paths = list(metadata)
        packs, trees, seen = {}, {}, set()
        for path in sorted(paths):
            kind, values = metadata[path]['role'], None
            if path.suffix == '.py':
                trees[path], values = _python(path)
                kind = 'python' if values is not None else 'manifest'
                if values is not None:
                    packs[path] = values
            elif path.suffix == '.tsv':
                kind, values = 'tsv', _tsv(path)
            elif path.suffix.lower() in {'.md', '.html', '.rst', '.txt'}:
                _text(path)
                kind = 'documents'
            if values is not None:
                if seen & values.keys():
                    raise InventoryError('parse', path, 'duplicate')
                seen.update(values)
            record['files'].append({'path': path.relative_to(root).as_posix(), 'format': kind,
                                    'role': metadata[path]['role'], 'metadata_validated': True,
                                    'keys': len(values) if values is not None else None})
        for path, tree in trees.items():
            members = _manifest(path, tree, packs)
            if members is not None:
                record['manifests'].append(path.relative_to(root).as_posix())
        record['directories'] = sorted(path.relative_to(root).as_posix() for path in directories if path.is_relative_to(folder))
        record['keys'] = sorted(seen)
        record['formats'] = sorted({item['format'] for item in record['files']})
        # Registration only annotates known loader behavior; it never selects discovery roots.
        from kaizen_components.savmi.catalogue.owners import OWNERS
        record['fallback'] = owner.replace('/', '.') in OWNERS and bool(record['manifests'])
        records.append(record)
    references = {row['owner']: row for row in records if row['language'] == 'english'}
    for row in records:
        reference = references.get(row['owner'])
        if row['keys'] and reference is None:
            raise InventoryError('compare', root / row['path'], 'reference')
        row['reference_keys'] = len(reference['keys']) if reference else None
        row['missing'] = sorted(set(reference['keys']) - set(row['keys'])) if reference else []
        row['extra'] = sorted(set(row['keys']) - set(reference['keys'])) if reference else []
    return {'languages': records, 'excluded': sorted(excluded, key=lambda row: row['path'])}
