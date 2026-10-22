"""Managed local ComfyUI runtime control, served by `manage runtime start|stop|reconcile`.

``provision`` NEVER installs: it validates the runtime and emits the exact installer command, and
the owner runs installers. ``start`` and ``stop`` manage a detached local server process with a
pidfile under ``runtime/comfyui/``. ``doctor`` composes the ``runtime_profile`` recorded on runs.
No C-drive writes: state lives under the repo and the runtime under ``$DEVROOT``.

Every entry point takes one payload mapping.
"""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import command, word

import json
import os
import signal
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .comfyui import _PROBE_TIMEOUT, _endpoint, _timeout_arg, probe
from .db import now
from .denials import KaizenDenied
from .model_roots import download_cache_environment
from .paths import RUNTIME_ROOT, TOOL_ROOT, shown_error, shown_path, stored_path

_STATE_DIR = RUNTIME_ROOT / "comfyui"
_PIDFILE = _STATE_DIR / "runtime.json"
_ACTIONS = ("status", "provision", "start", "stop", "doctor")


def _runtime_home() -> Path:
    """The ComfyUI install: KAIZEN_COMFYUI_HOME, which must lie inside $DEVROOT or $KAIZEN, else $DEVROOT/ComfyUI.

    No folder stands in for an undeclared DEVROOT, and the override alone opens no other folder.
    """
    declared = os.environ.get("DEVROOT", "").strip()
    devroot = Path(declared).expanduser().resolve() if declared else None
    override = os.environ.get("KAIZEN_COMFYUI_HOME", "").strip()
    if override:
        home = Path(override).expanduser().resolve()
        if not any(home == root or root in home.parents for root in (devroot, TOOL_ROOT) if root is not None):
            raise KaizenDenied(
                "DENIED_RUNTIME_HOME_OUTSIDE_ROOTS",
                {"field": "KAIZEN_COMFYUI_HOME", "roots": ["DEVROOT", "KAIZEN"],
                 "required_action": word('core.manage.comfy.home_inside')},
                exit_code=2,
            )
        return home
    if devroot is None:
        raise KaizenDenied(
            "DENIED_DEVROOT_UNDECLARED",
            {"required_action": word('core.manage.comfy.devroot_required')},
            exit_code=2,
        )
    return devroot / "ComfyUI"


def _venv_dir(home: Path) -> Path:
    """ComfyUI venv location. COMFYUI_VENV overrides the default ``<home>/.venv`` so the venv
    can live under a custom root (e.g. $DEVROOT/Python/venvs/comfyui) to match a venv layout."""
    override = os.environ.get("COMFYUI_VENV")
    return Path(override) if override else home / ".venv"


def _venv_python(home: Path) -> Path:
    return _venv_dir(home) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _runtime_endpoint(payload: dict[str, Any]) -> tuple[str, str, int]:
    """Return the exact managed listen host, probe URL, and port for a loopback endpoint."""
    import urllib.parse

    parsed = urllib.parse.urlparse(_endpoint(payload))
    host = parsed.hostname or "127.0.0.1"
    listen_host = "127.0.0.1" if host == "localhost" else host
    port = parsed.port or 8188
    display_host = f"[{listen_host}]" if ":" in listen_host else listen_host
    return listen_host, f"http://{display_host}:{port}", port


def _pid_alive(pid: Any) -> bool:
    """Non-destructive existence check. On Windows os.kill(pid, 0) would TerminateProcess,
    so use OpenProcess instead; on POSIX signal 0 is a safe probe."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):  # garbage in a hand-edited pidfile reads as dead, not a crash
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read_pidfile() -> dict[str, Any] | None:
    if not _PIDFILE.is_file():
        return None
    try:
        data = json.loads(_PIDFILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _write_pidfile(data: dict[str, Any]) -> None:
    _STATE_DIR.mkdir(parents=True, exist_ok=True)
    _PIDFILE.write_text(json_text(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def _probe_if_reachable(endpoint: str, probe_timeout: float = _PROBE_TIMEOUT) -> dict[str, Any] | None:
    """Return system stats when reachable, else ``None`` without masking the caller's deadline."""
    try:
        return probe(endpoint, timeout=probe_timeout)
    except Exception:  # noqa: BLE001 (unreachable is a valid, non-fatal status signal)
        return None


def _prune_logs(*, keep: int = 10) -> None:
    """Bound managed-runtime log accumulation to the newest ``keep`` files."""
    logs = sorted(_STATE_DIR.glob("server-*.log"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in logs[keep:]:
        path.unlink(missing_ok=True)


def _missing_denial(home: Path) -> KaizenDenied:
    return KaizenDenied(
        "DENIED_RUNTIME_MISSING",
        {
            "runtime_home": shown_path(home),
            "required_action": (
                word('core.manage.comfy.install_required')
            ),
        },
        exit_code=1,
    )


def runtime_status(payload: dict[str, Any]) -> dict[str, Any]:
    """Report managed runtime installation, pidfile, endpoint, and reachability without mutation."""
    home = _runtime_home()
    _listen_host, endpoint, _port_number = _runtime_endpoint(payload)
    return {
        "status": "OK",
        "action": "status",
        "runtime_home": shown_path(home),
        "venv_dir": shown_path(_venv_dir(home)),
        "main_py": (home / "main.py").is_file(),
        "venv_python": _venv_python(home).is_file(),
        "pidfile": _read_pidfile(),
        "endpoint": endpoint,
        "reachable": _probe_if_reachable(endpoint) is not None,
    }


def runtime_provision(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate the managed runtime layout; never download or install anything."""
    home = _runtime_home()
    if (home / "main.py").is_file() and _venv_python(home).is_file():
        return {"status": "OK", "action": "provision", "provisioned": True, "runtime_home": shown_path(home)}
    raise _missing_denial(home)


def runtime_start(payload: dict[str, Any]) -> dict[str, Any]:
    """Start one detached loopback process, record its pid/log, and verify readiness by deadline."""
    home = _runtime_home()
    if not ((home / "main.py").is_file() and _venv_python(home).is_file()):
        raise _missing_denial(home)
    existing = _read_pidfile()
    listen_host, endpoint, port = _runtime_endpoint(payload)
    if existing and _pid_alive(existing.get("pid")):
        raise KaizenDenied(
            "DENIED_RUNTIME_ALREADY_RUNNING",
            {"pid": existing.get("pid"), "endpoint": endpoint,
             "required_action": word('core.manage.comfy.stop_first', command_stop=command("manage", "runtime", "stop"))},
            exit_code=2,
        )
    _STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = _STATE_DIR / "tmp"
    cache = _STATE_DIR / "cache"
    pycache = _STATE_DIR / "pycache"
    for directory in (temporary, cache, pycache):
        directory.mkdir(parents=True, exist_ok=True)
    # Downloads go to the declared model root, not into this runtime's cache: weights are
    # durable model assets, and a second multi-gigabyte copy under runtime/ is waste.
    child_env = download_cache_environment()
    child_env.update({
        "TEMP": str(temporary),
        "TMP": str(temporary),
        "TMPDIR": str(temporary),
        "SQLITE_TMPDIR": str(temporary),
        "XDG_CACHE_HOME": str(cache),
        "TORCH_HOME": str(cache / "torch"),
        "PYTHONPYCACHEPREFIX": str(pycache),
    })
    _prune_logs(keep=9)
    stamp = "".join(ch for ch in now() if ch.isdigit())
    log_path = _STATE_DIR / f"server-{stamp}.log"
    flags = 0
    if os.name == "nt":
        # detached + CREATE_NO_WINDOW: a background server must not flash a console (GOTCHA g_20260707024705)
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    with log_path.open("ab") as log:
        proc = subprocess.Popen(
            [str(_venv_python(home)), "main.py", "--port", str(port), "--listen", listen_host],
            cwd=str(home), env=child_env, stdout=log, stderr=subprocess.STDOUT, creationflags=flags,
        )
    _write_pidfile({"pid": proc.pid, "port": port, "started_at": now(), "log": stored_path(log_path)})
    deadline = time.monotonic() + _timeout_arg(payload, "timeout", 120.0)
    while time.monotonic() < deadline:
        stats = _probe_if_reachable(
            endpoint,
            probe_timeout=min(_timeout_arg(payload, "probe_timeout", _PROBE_TIMEOUT), max(0.1, deadline - time.monotonic())),
        )
        if stats is not None:
            system = stats.get("system", {}) if isinstance(stats, dict) else {}
            return {
                "status": "OK",
                "action": "start",
                "pid": proc.pid,
                "port": port,
                "endpoint": endpoint,
                "log": stored_path(log_path),
                "comfyui_version": system.get("comfyui_version"),
            }
        time.sleep(1.0)
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    _PIDFILE.unlink(missing_ok=True)
    raise KaizenDenied(
        "DENIED_RUN_TIMEOUT",
        {"log": stored_path(log_path),
         "required_action": word('core.manage.comfy.timeout_or_log', field_timeout=word("field.timeout"))},
        exit_code=1,
    )


def runtime_stop(payload: dict[str, Any]) -> dict[str, Any]:
    """Signal the pidfile process and report stopped only after process death is observed."""
    data = _read_pidfile()
    if data is None:
        return {"status": "OK", "action": "stop", "stopped": False, "reason": word('runtime.core.answer.no_pidfile')}
    pid: Any = data.get("pid")
    if not _pid_alive(pid):
        _PIDFILE.unlink(missing_ok=True)
        return {"status": "OK", "action": "stop", "stopped": False, "stale_pidfile_removed": True}
    try:
        os.kill(int(pid), signal.SIGTERM)  # Windows: maps to TerminateProcess
    except OSError as error:
        _PIDFILE.unlink(missing_ok=True)
        return {"status": "OK", "action": "stop", "stopped": False, "reason": shown_error(error), "stale_pidfile_removed": True}
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            break
        time.sleep(0.5)
    if _pid_alive(pid):
        raise KaizenDenied(
            "DENIED_RUNTIME_STOP_TIMEOUT",
            {"pid": pid, "required_action": word('core.manage.comfy.stop_timeout')},
            exit_code=1,
        )
    _PIDFILE.unlink(missing_ok=True)
    return {"status": "OK", "action": "stop", "stopped": True, "pid": pid}


def _torch_report(home: Path) -> dict[str, Any]:
    py = _venv_python(home)
    if not py.is_file():
        return {"torch_version": None, "cuda": None, "torch_error": "venv python not found"}
    try:
        proc = subprocess.run(
            [str(py), "-c", "import torch;print(torch.__version__);print(torch.cuda.is_available())"],
            capture_output=True, text=True, timeout=120,
        )
    except Exception as error:  # noqa: BLE001
        return {"torch_version": None, "cuda": None, "torch_error": shown_error(error)}
    if proc.returncode != 0:
        return {"torch_version": None, "cuda": None, "torch_error": (proc.stderr or "").strip()[:300]}
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    version = lines[0] if lines else None
    cuda = lines[1].lower() == "true" if len(lines) > 1 else None
    return {"torch_version": version, "cuda": cuda}


def runtime_doctor(payload: dict[str, Any]) -> dict[str, Any]:
    """Probe the managed runtime and report ComfyUI, Python, Torch, CUDA, GPU, and disk metadata."""
    home = _runtime_home()
    _listen_host, endpoint, _port_number = _runtime_endpoint(payload)
    stats = probe(endpoint, timeout=_timeout_arg(payload, "probe_timeout", _PROBE_TIMEOUT))
    system = stats.get("system", {}) if isinstance(stats, dict) else {}
    devices = stats.get("devices", []) if isinstance(stats, dict) else []
    torch = _torch_report(home)
    ckpt_dir = home / "models" / "checkpoints"
    checkpoints = sorted(p.name for p in ckpt_dir.glob("*") if p.is_file()) if ckpt_dir.is_dir() else []
    free_bytes = shutil.disk_usage(home).free if home.is_dir() else None
    gpu_name = devices[0].get("name") if devices and isinstance(devices[0], dict) else None
    runtime_profile = (
        f"comfyui={system.get('comfyui_version')};python={system.get('python_version')};"
        f"torch={torch.get('torch_version')};cuda={torch.get('cuda')};gpu={gpu_name}"
    )
    return {
        "status": "OK",
        "action": "doctor",
        "runtime_home": shown_path(home),
        "endpoint": endpoint,
        "comfyui_version": system.get("comfyui_version"),
        "python_version": system.get("python_version"),
        "gpu": gpu_name,
        "devices": devices,
        "checkpoints": checkpoints,
        "free_disk_bytes": free_bytes,
        "runtime_profile": runtime_profile,
        **torch,
    }


_DISPATCH = {
    "status": runtime_status,
    "provision": runtime_provision,
    "start": runtime_start,
    "stop": runtime_stop,
    "doctor": runtime_doctor,
}


def comfy_runtime(payload: dict[str, Any]) -> dict[str, Any]:
    """Control the managed local ComfyUI runtime. An absent action reads status."""
    action = str(payload.get("action") or "status").lower()
    if action not in _ACTIONS:
        raise KaizenDenied(
            "DENIED_ACTION_UNKNOWN",
            {"action": action, "allowed": list(_ACTIONS),
             "required_action": word('runtime.core.required_action.resubmit_action_allowed_list')},
            exit_code=2,
        )
    return _DISPATCH[action](payload)
