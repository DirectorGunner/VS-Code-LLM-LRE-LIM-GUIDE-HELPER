"""Read feature-owned language data without importing feature implementations."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import stat


ROOT = Path(__file__).resolve().parent.parent
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_LANGUAGE = re.compile(r"[a-z][a-z0-9_]*\Z")


class PackDataError(ValueError):
    """Malformed known data, distinct from an absent optional language package."""

    def __init__(self, reason: str, **fields: object) -> None:
        self.reason = reason
        self.fields = fields
        super().__init__(reason)


def _shown(path: Path) -> str:
    """The path relative to ROOT in POSIX form, or its name outside ROOT, the form paths.shown_path gives.

    This module loads during the catalogue import that paths depends on, so it cannot import paths.
    """
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def _contained(path: Path, reason: str) -> None:
    try:
        path.resolve().relative_to(ROOT.resolve())
    except (OSError, RuntimeError, ValueError) as error:
        raise PackDataError(reason, path=_shown(path), issue="containment") from error


def _directory(owner: str, language: str) -> Path:
    if not isinstance(owner, str) or not all(_IDENTIFIER.fullmatch(part) for part in owner.split(".")):
        raise PackDataError("parts", component_type=type(owner).__name__, issue="owner")
    if not isinstance(language, str) or not _LANGUAGE.fullmatch(language):
        raise PackDataError("name", value_type=type(language).__name__)
    directory = ROOT.joinpath(*owner.split("."), "languages", language)
    _contained(directory, "parts")
    try:
        mode = directory.stat().st_mode
    except FileNotFoundError:
        # A present dangling link is malformed data, not a missing optional package.
        if directory.is_symlink():
            raise PackDataError("parts", path=_shown(directory), issue="directory") from None
        package = f"{owner}.languages.{language}"
        raise ModuleNotFoundError(f"No module named {package!r}", name=package) from None
    except OSError as error:
        raise PackDataError("parts", path=_shown(directory), issue="read", error_type=type(error).__name__) from error
    if not stat.S_ISDIR(mode):
        raise PackDataError("parts", path=_shown(directory), issue="directory")
    return directory


def _statements(path: Path, reason: str) -> list[ast.stmt]:
    _contained(path, reason)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, UnicodeError, SyntaxError) as error:
        fields: dict[str, object] = {"path": _shown(path), "issue": "read", "error_type": type(error).__name__}
        if isinstance(error, SyntaxError):
            fields.update(issue="syntax", line=error.lineno)
        raise PackDataError(reason, **fields) from error
    statements = tree.body
    if statements and isinstance(statements[0], ast.Expr) and isinstance(statements[0].value, ast.Constant):
        if isinstance(statements[0].value.value, str):
            statements = statements[1:]
    return statements


def _value(statement: ast.stmt, name: str) -> ast.expr | None:
    if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
        target = statement.targets[0]
        if isinstance(target, ast.Name) and target.id == name:
            return statement.value
    if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
        if statement.target.id == name:
            return statement.value
    return None


def _topic(directory: Path, topic: str) -> dict[str, str]:
    if not isinstance(topic, str) or not _IDENTIFIER.fullmatch(topic) or topic == "__init__":
        raise PackDataError("mapping", path=_shown(directory), issue="topic", value_type=type(topic).__name__)
    path = directory / f"{topic}.py"
    statements = _statements(path, "mapping")
    if statements and isinstance(statements[0], ast.ImportFrom):
        declaration = statements[0]
        if (declaration.level == 0 and declaration.module == "__future__"
                and len(declaration.names) == 1 and declaration.names[0].name == "annotations"
                and declaration.names[0].asname is None):
            statements = statements[1:]
    value = _value(statements[0], "PACK") if len(statements) == 1 else None
    if not isinstance(value, ast.Dict):
        raise PackDataError("mapping", path=_shown(path), issue="declaration")
    seen: dict[str, int] = {}
    for key_node, value_node in zip(value.keys, value.values):
        if not isinstance(key_node, ast.Constant) or not isinstance(key_node.value, str):
            raise PackDataError("key_type", path=_shown(path), line=getattr(key_node, "lineno", value.lineno))
        key = key_node.value
        if key in seen:
            raise PackDataError("duplicate_key", path=_shown(path), key=key,
                                line=key_node.lineno, first_line=seen[key])
        seen[key] = key_node.lineno
        if not isinstance(value_node, ast.Constant) or not isinstance(value_node.value, str):
            raise PackDataError("value_type", path=_shown(path), key=key, line=value_node.lineno)
    # Literal evaluation happens only after every key, value and duplicate has been checked.
    return ast.literal_eval(value)


def read_topic(owner: str, language: str, topic: str) -> dict[str, str]:
    """Read one exact topic module stem; never resolve active configuration or imports."""

    return _topic(_directory(owner, language), topic)


def declaring_file(owner: str, language: str, key: str) -> str | None:
    """The shown path of the topic file of one owner and language that declares key, or None.

    Topic files that cannot be read are skipped, so a warning about one broken file can still name another. Called
    only when a problem or a warning is reported, never on a command's ordinary path.
    """
    try:
        directory = _directory(owner, language)
    except (PackDataError, ModuleNotFoundError):
        return None
    for path in sorted(directory.glob("*.py")):
        if path.stem == "__init__":
            continue
        try:
            words = _topic(directory, path.stem)
        except PackDataError:
            continue
        if key in words:
            return _shown(path)
    return None


def load_parts(owner: str, language: str) -> tuple[dict[str, str], ...]:
    """Read sibling PACK declarations in the manifest's explicit PARTS order."""

    directory = _directory(owner, language)
    manifest = directory / "__init__.py"
    imports: dict[str, str] = {}
    parts: ast.Tuple | None = None
    for statement in _statements(manifest, "parts"):
        if isinstance(statement, ast.ImportFrom):
            if (statement.level != 1 or statement.module is None
                    or not _IDENTIFIER.fullmatch(statement.module) or statement.module == "__init__"
                    or len(statement.names) != 1 or statement.names[0].name != "PACK"):
                raise PackDataError("parts", path=str(manifest), line=statement.lineno, issue="import")
            alias = statement.names[0].asname or "PACK"
            if alias in imports or statement.module in imports.values() or parts is not None:
                raise PackDataError("parts", path=str(manifest), line=statement.lineno, issue="import")
            imports[alias] = statement.module
            continue
        value = _value(statement, "PARTS")
        if parts is not None or not isinstance(value, ast.Tuple):
            raise PackDataError("parts", path=str(manifest), line=statement.lineno, issue="declaration")
        parts = value
    if parts is None:
        raise PackDataError("parts", path=str(manifest), issue="missing")
    aliases: list[str] = []
    for item in parts.elts:
        if not isinstance(item, ast.Name) or item.id not in imports or item.id in aliases:
            raise PackDataError("parts", path=str(manifest), line=item.lineno, issue="entry")
        aliases.append(item.id)
    if set(aliases) != set(imports):
        raise PackDataError("parts", path=str(manifest), issue="unused_import")
    return tuple(_topic(directory, imports[alias]) for alias in aliases)
