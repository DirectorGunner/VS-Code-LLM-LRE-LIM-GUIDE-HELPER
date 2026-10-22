"""Write the basic Claude Code and Codex settings of a project's Kaizen folder, and follow a renamed code folder.

A project session opens in the Kaizen folder with the code folder as an additional directory (specification sections
2.4 and 6, ruling 11). Initialize writes .claude/settings.json, whose permissions.additionalDirectories names the code
folder, and .codex/config.toml, whose [sandbox_workspace_write] writable_roots names it, with the compaction keys of
$KAIZEN/.codex/config.toml at the limit the owner set. A file that exists is left as it is, since the owner customizes
both after initialize. A rename rewrites the code folder entry of each and nothing else.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from kaizen_components.json_text import json_text

CLAUDE_SETTINGS = Path(".claude") / "settings.json"
CODEX_CONFIG = Path(".codex") / "config.toml"
_COMPACT_TOKEN_LIMIT = 555000
_COMPACT_PROMPT = "../docs/COMPACTION.md"


def _toml_string(text: str) -> str:
    """A TOML literal string, which needs no escaping; a basic string when the text holds a quote or a newline."""

    if "'" in text or "\n" in text:
        return json_text(text)
    return f"'{text}'"


def _replace(path: Path, text: str) -> None:
    """Write text as LF bytes through a temporary file in the same folder."""

    path.parent.mkdir(exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(text.encode("utf-8"))
    os.replace(temporary, path)


def _codex_text(code_folder: str) -> str:
    return (f"model_auto_compact_token_limit = {_COMPACT_TOKEN_LIMIT}\n"
            'model_auto_compact_token_limit_scope = "total"\n'
            f'experimental_compact_prompt_file = "{_COMPACT_PROMPT}"\n'
            "\n"
            "[sandbox_workspace_write]\n"
            f"writable_roots = [{_toml_string(code_folder)}]\n")


def write(data_root: Path, code_folder: Path) -> list[Path]:
    """Create whichever of the two settings files is missing; answers the files created."""

    folder = str(Path(code_folder).resolve())
    created = []
    claude = data_root / CLAUDE_SETTINGS
    if not claude.exists():
        _replace(claude, json_text({"permissions": {"additionalDirectories": [folder]}}, indent=2) + "\n")
        created.append(claude)
    codex = data_root / CODEX_CONFIG
    if not codex.exists():
        _replace(codex, _codex_text(folder))
        created.append(codex)
    return created


def rewrite(data_root: Path, old_folder: Path, new_folder: Path) -> list[Path]:
    """Move the code folder entry of each settings file from old_folder to new_folder, keeping every other setting;
    a file that does not name old_folder is unchanged. Answers the files changed."""

    old, new = str(Path(old_folder)), str(Path(new_folder).resolve())
    changed = []
    claude = data_root / CLAUDE_SETTINGS
    if claude.is_file():
        settings = json.loads(claude.read_text(encoding="utf-8"))
        folders = settings.get("permissions", {}).get("additionalDirectories")
        if isinstance(folders, list) and any(os.path.normcase(str(entry)) == os.path.normcase(old)
                                             for entry in folders):
            settings["permissions"]["additionalDirectories"] = [
                new if os.path.normcase(str(entry)) == os.path.normcase(old) else entry for entry in folders]
            _replace(claude, json_text(settings, indent=2) + "\n")
            changed.append(claude)
    codex = data_root / CODEX_CONFIG
    if codex.is_file():
        text = codex.read_text(encoding="utf-8")
        if _toml_string(old) in text:
            _replace(codex, text.replace(_toml_string(old), _toml_string(new)))
            changed.append(codex)
    return changed


__all__ = ["CLAUDE_SETTINGS", "CODEX_CONFIG", "rewrite", "write"]
