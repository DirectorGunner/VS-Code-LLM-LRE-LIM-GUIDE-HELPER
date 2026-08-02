"""Contained vendor process homes and their exact cleanup boundaries."""

from __future__ import annotations

import secrets
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any


def new_vendor_runtime(base: Path, engine: str) -> tuple[Path, dict[str, str]]:
    """Create one workspace-owned vendor home/temp root for a child process."""

    root = (base / f"{engine}-{secrets.token_hex(12)}").resolve()
    if base not in root.parents:
        raise ValueError("vendor runtime escaped the workspace runtime root")
    home = root / "home"
    temp = root / "tmp"
    appdata = home / "appdata"
    localappdata = home / "localappdata"
    config = home / "config"
    cache = root / "cache"
    pycache = root / "pycache"
    for path in (temp, appdata, localappdata, config, cache, pycache):
        path.mkdir(parents=True, exist_ok=True)
    env = {
        "TEMP": str(temp),
        "TMP": str(temp),
        "TMPDIR": str(temp),
        "SQLITE_TMPDIR": str(temp),
        "XDG_CACHE_HOME": str(cache),
        "PYTHONPYCACHEPREFIX": str(pycache),
        "NPM_CONFIG_CACHE": str(cache / "npm"),
        "NODE_REPL_HISTORY": str(root / "node_repl_history"),
    }
    if engine == "codex":
        env.update({
            "HOME": str(home), "USERPROFILE": str(home), "APPDATA": str(appdata),
            "LOCALAPPDATA": str(localappdata), "XDG_CONFIG_HOME": str(config),
        })
        env["CODEX_HOME"] = str(home / "codex")
    return root, env


def retire_empty_runtime_base(base: Path) -> None:
    """Remove an empty shared vendor parent while preserving concurrent children."""

    try:
        base.rmdir()
    except FileNotFoundError:
        return
    except OSError:
        try:
            if any(base.iterdir()):
                return
        except FileNotFoundError:
            return
        raise


def cleanup_vendor_runtime(
    base: Path,
    adapter: Any,
    retire: Callable[[Path], None],
) -> None:
    """Remove one adapter-owned vendor runtime after proving containment."""

    root_value = getattr(adapter, "_kaizen_vendor_runtime", None)
    if not root_value:
        return
    root = Path(root_value).resolve()
    if root == base or base not in root.parents:
        raise RuntimeError("vendor runtime cleanup target escaped its owned runtime base")
    shutil.rmtree(root)
    try:
        setattr(adapter, "_kaizen_vendor_runtime", None)
    except Exception:  # noqa: BLE001 -- cleanup metadata is best-effort
        pass
    retire(base)


def vendor_runtime_key(base: Path, adapter: Any) -> str | None:
    """Return the bounded direct-child key for one adapter runtime."""

    root_value = getattr(adapter, "_kaizen_vendor_runtime", None)
    if not root_value:
        return None
    try:
        root = Path(root_value).resolve()
    except OSError:
        return None
    return root.name if root.parent == base else None


def discard_vendor_runtime_key(
    base: Path,
    key: Any,
    retire: Callable[[Path], None],
) -> bool:
    """Remove one untrusted persisted runtime key after re-proving containment."""

    if not isinstance(key, str) or not (1 <= len(key) <= 64) or not all(
        char.isascii() and (char.isalnum() or char in "-_") for char in key
    ):
        return False
    try:
        root = (base / key).resolve()
        if root == base or root.parent != base:
            return False
        shutil.rmtree(root)
        retire(base)
    except OSError:
        return False
    return True
