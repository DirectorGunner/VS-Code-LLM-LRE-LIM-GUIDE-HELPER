"""Model monitor: read-only view of which model backends are live right now.

A dev/user monitoring surface for the model-capability layer. It aggregates four cheap, read-only
signals and renders them as a terminal "lane" view (or ``--output_json`` for machine use):

- GPU snapshot (``nvidia-smi``): temp, fan, util, VRAM, power, the 'is it hot / how full' panel.
- Ollama loaded models (``/api/ps``): the only persistently resident kaizen backend + keep-alive.
- Configured kaizen lanes (embed / text / rerank / pii): model + requested device, via
  ``describe_backends``, what WOULD run on the next op (torch lanes are ephemeral, not resident).
- Recent model activity: the last N model-use traces from the DB, labelled by lane: ``embedding``
  / ``rerank`` / ``pii`` (from the trace ``name``), text-gen ``model_call``, and ``judge`` --
  so EVERY model call shows, not just text-gen/judge.

Thermal-safe by construction: it runs NO model inference. ``--watch`` re-renders on an interval
using only these read-only probes; it NEVER loads a model on the loop. ``--probe`` (one-shot, opt-in)
is the only path that instantiates backends (loads weights into VRAM) to report real
device/dim/reachability.
"""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from kaizen_components import message_display as display
from kaizen_components.payload_display import owned_payload

import csv
import io
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

from .backends import (
    describe_backends,
    get_embedding_backend,
    get_pii_backend,
    get_rerank_backend,
    get_text_backend,
)
from .denials import KaizenDenied
from .paths import shown_error
from . import model_monitor_display as monitor_display
from . import process_identity

_DEFAULT_INTERVAL = 2.0
_MIN_INTERVAL = 0.5
_DEFAULT_RECENT = 5
_GPU_TIMEOUT = 4.0
_OLLAMA_TIMEOUT = 2.0
_GPU_FIELDS = (
    "index",
    "name",
    "temperature.gpu",
    "fan.speed",
    "utilization.gpu",
    "memory.used",
    "memory.total",
    "power.draw",
    "power.limit",
)
# Suppress the console window Windows would flash for each nvidia-smi spawn, otherwise, under a
# no-console host (pythonw GUI, or the --watch loop), a black rectangle blinks every poll AND steals
# focus mid-drag. 0 on POSIX (the flag does not exist there).
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------------- GPU (nvidia-smi)

def _num(text: str) -> float | int | None:
    """Parse a CSV cell to int/float; blank / `N/A` / `[N/A...]` → None; int when integral."""
    text = text.strip()
    if not text or text.upper().startswith("[N/A") or text.upper() == "N/A":
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return int(value) if value.is_integer() else value


def gpu_snapshot() -> dict[str, Any]:
    """Run the fixed nvidia-smi query; return ``available: False`` when the tool is absent/failing."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", f"--query-gpu={','.join(_GPU_FIELDS)}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=_GPU_TIMEOUT, creationflags=_NO_WINDOW,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as error:
        return {"available": False, "reason": type(error).__name__}
    if proc.returncode != 0:
        detail = proc.stderr
        if detail:
            return {"available": False, "reason": detail.strip()[:200]}
        message = display.text('core.manage.monitor_messages.gpu.exit')
        return owned_payload({"available": False, "reason": message.canonical.strip()[:200]}, reason=message)
    devices: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        cells = [c.strip() for c in line.split(",")]
        if len(cells) != len(_GPU_FIELDS):
            continue
        devices.append({
            "index": _num(cells[0]),
            "name": cells[1],
            "temp_c": _num(cells[2]),
            "fan_pct": _num(cells[3]),
            "util_pct": _num(cells[4]),
            "mem_used_mb": _num(cells[5]),
            "mem_total_mb": _num(cells[6]),
            "power_w": _num(cells[7]),
            "power_limit_w": _num(cells[8]),
        })
    return {"available": bool(devices), "devices": devices}


# Executables that mean "a model workload", used to filter the GPU process list down from the WDDM
# firehose (explorer, browsers, Discord, ...) to actual AI processes, ANY project's, no config.
_AI_PROC_HINTS = ("python", "ollama", "llama-server", "llama_server", "comfyui", "koboldcpp", "vllm")


def gpu_processes(exclude_pid: int | None = None) -> dict[str, Any]:
    """Processes using the GPU, filtered to AI-workload executables (python / ollama / llama-server /
    ComfyUI / ...). Cross-project by construction: it reads the driver, not any env, so every project's
    model process shows regardless of how this monitor is configured. Per-process VRAM is frequently
    ``[N/A]`` on Windows WDDM -> reported as None (the header still shows aggregate VRAM). A process whose
    creation stamp the operating system reports carries it as ``created`` (see ``_creation_stamp``), so a
    later stop can prove the pid has not been reused. Never raises."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=_GPU_TIMEOUT, creationflags=_NO_WINDOW,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return {"available": False, "procs": []}
    if proc.returncode != 0:
        return {"available": False, "procs": []}
    procs: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        cells = [c.strip() for c in line.split(",")]
        if len(cells) < 3:
            continue
        base = cells[1].replace("\\", "/").split("/")[-1]
        if not any(hint in base.lower() for hint in _AI_PROC_HINTS):
            continue
        try:
            pid = int(cells[0])
        except ValueError:
            continue
        if exclude_pid is not None and pid == exclude_pid:
            continue  # the monitor itself (pythonw) renders on the GPU -> don't list it
        entry = {"pid": pid, "name": base, "vram_mb": _num(cells[2]), "kind": _proc_kind(base)}
        created = _creation_stamp(pid, base)
        if created is not None:
            entry["created"] = created
        procs.append(entry)
    # Enrich with real per-process usage the WDDM driver denies nvidia-smi (only when there IS an AI
    # process to annotate, typeperf costs ~1.7s, so the common idle case stays fast).
    if procs:
        usage = gpu_per_process()
        for p in procs:
            stat = usage.get(p["pid"])
            if stat:
                p["gpu_mem_mb"] = stat["gpu_mem_mb"]      # committed dedicated VRAM (Task Manager's column)
                p["gpu_util_pct"] = stat["gpu_util_pct"]  # peak engine utilization %
    return {"available": True, "procs": procs}


def _proc_kind(base: str) -> str:
    """Map an executable basename to a display kind (ollama/comfyui/torch-python/gpu)."""
    low = base.lower()
    if "llama" in low or "ollama" in low:
        return "ollama"
    if "comfy" in low:
        return "comfyui"
    if "python" in low:
        return "torch/python"
    return "gpu"


def _image_name(path: Any) -> str:
    """The casefolded file name of an executable path, for comparing two reports of one process."""
    return process_identity.casefold_path(str(path or "").replace("\\", "/").split("/")[-1])


def _linux() -> bool:
    """True on Linux, whose pidfd lets a stop act on one process instance the way a Windows handle does."""
    return sys.platform.startswith("linux")


def _linux_start_ticks(pid: int) -> int | None:
    """A Linux process's start time in clock ticks since boot, field 22 of /proc/<pid>/stat, or None when
    unreadable. The fields are counted after the last parenthesis, since the command name may hold spaces."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as handle:
            text = handle.read().decode("ascii", "replace")
        return int(text[text.rindex(")") + 2:].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _creation_stamp(pid: int, name: str) -> int | None:
    """The operating system's creation stamp of a listed process, or None when it cannot be read.

    Windows: the creation time in 100 ns units, kept only when the image name read through the same query
    handle is still the listed executable. Linux: the start time in clock ticks since boot. A stamp is only
    ever compared with one read the same way on the same machine, so the two units never meet."""
    if process_identity.windows():
        captured = process_identity.capture_identity(pid, query_only=True)
        if captured.get("state") == "ok" and _image_name(captured.get("image_path")) == _image_name(name):
            return int(captured["creation_time_100ns"])
        return None
    if _linux():
        return _linux_start_ticks(pid)
    return None


_PID_RE = re.compile(r"pid_(\d+)_")


def gpu_per_process(timeout: float = 8.0) -> dict[int, dict[str, float]]:
    """Windows/WDDM per-process GPU stats via PDH (typeperf), keyed by PID: ``{pid: {gpu_mem_mb,
    gpu_util_pct}}``. ``gpu_mem_mb`` sums ``\\GPU Process Memory\\Dedicated Usage`` across adapters
    (Task Manager's per-process 'Dedicated GPU memory', COMMITTED, can exceed resident); ``gpu_util_pct``
    is the max ``\\GPU Engine\\Utilization Percentage`` across that PID's engines. This is the per-process
    data nvidia-smi returns as ``[N/A]`` under WDDM. Never raises; ``{}`` on any failure (typeperf absent
    -> non-Windows, timeout, localized/absent counters, empty GPU, parse error). Verified non-elevated,
    ~1.7s, on an RTX 5080 (WDDM)."""
    try:
        proc = subprocess.run(
            ["typeperf", r"\GPU Process Memory(*)\Dedicated Usage",
             r"\GPU Engine(*)\Utilization Percentage", "-sc", "1"],
            capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    out = proc.stdout or ""
    if "PDH-CSV" not in out:
        return {}
    try:
        rows = list(csv.reader(io.StringIO(out)))
    except csv.Error:
        return {}
    header = data = None
    for row in rows:
        if row and row[0] == "(PDH-CSV 4.0)":
            header = row
        elif header and row and re.match(r"\d\d/\d\d/\d{4}", row[0]):
            data = row
            break
    if not header or not data:
        return {}
    mem: dict[int, float] = {}
    util: dict[int, float] = {}
    for name, val in zip(header[1:], data[1:]):
        match = _PID_RE.search(name)
        if not match:
            continue
        pid = int(match.group(1))
        low = name.lower()
        if "dedicated usage" in low:            # bytes; sum across LUID/adapters (skip PDH's -1 sentinel)
            value = _num(val)
            if isinstance(value, (int, float)) and value > 0:
                mem[pid] = mem.get(pid, 0.0) + value
        elif "utilization percentage" in low:   # percent; max across engines
            value = _num(val)
            if isinstance(value, (int, float)) and value > util.get(pid, 0.0):
                util[pid] = value
    result: dict[int, dict[str, float]] = {}
    for pid in set(mem) | set(util):
        mb = mem.get(pid, 0.0) / (1024.0 * 1024.0)
        pct = util.get(pid, 0.0)
        if mb > 0.0 or pct > 0.0:
            result[pid] = {"gpu_mem_mb": round(mb, 1), "gpu_util_pct": round(pct, 2)}
    return result


# ------------------------------------------------------------------------- Ollama (/api/ps)

def _ollama_root(base_url: str) -> str:
    """Native API root from an OpenAI-compat base (strip a trailing ``/v1``)."""
    return re.sub(r"/v1/?$", "", base_url.rstrip("/")) or base_url


def _keep_alive(expires_at: str | None) -> str | None:
    """Format an ISO `expires_at` into `Xm Ys` remaining / `expired` / None (fractional seconds ≥7 digits truncate to µs on 3.11+; no parse failure)."""
    if not expires_at:
        return None
    try:
        expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    remaining = int((expiry - datetime.now(timezone.utc)).total_seconds())
    if remaining <= 0:
        return "expired"
    minutes, seconds = divmod(remaining, 60)
    return f"{minutes}m{seconds}s" if minutes else f"{seconds}s"


def ollama_loaded() -> dict[str, Any]:
    """GET {root}/api/ps -> resident models + keep-alive. ``reachable: False`` on any error."""
    base = os.environ.get("KAIZEN_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    root = _ollama_root(base)
    url = f"{root}/api/ps"
    try:
        with urllib.request.urlopen(url, timeout=_OLLAMA_TIMEOUT) as resp:  # noqa: S310 (fixed local scheme)
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as error:
        return {"reachable": False, "endpoint": root, "reason": type(error).__name__, "loaded": []}
    loaded: list[dict[str, Any]] = []
    for model in data.get("models", []) if isinstance(data, dict) else []:
        vram = model.get("size_vram")
        loaded.append({
            "model": model.get("name") or model.get("model"),
            "size_vram_mb": round(vram / (1024 * 1024)) if isinstance(vram, (int, float)) else None,
            "expires_at": model.get("expires_at"),
            "keep_alive": _keep_alive(model.get("expires_at")),
        })
    return {"reachable": True, "endpoint": root, "loaded": loaded}


# ---------------------------------------------------------------------------- emergency stop

def _ollama_unload(root: str, model: str) -> None:
    """Ask Ollama to evict a model from VRAM immediately (keep_alive=0)."""
    payload = json_text({"model": model, "keep_alive": 0}).encode("utf-8")
    req = urllib.request.Request(
        f"{root}/api/generate", data=payload, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=_OLLAMA_TIMEOUT) as resp:  # noqa: S310 (fixed local scheme)
        resp.read()


def _ollama_set_keepalive(root: str, model: str, seconds: int) -> None:
    """Bound a model's residency to ``seconds`` (Ollama evicts it after that). So even a hard
    window-close mid-hold auto-frees VRAM shortly after, without relying on our process cleanup."""
    payload = json_text({"model": model, "keep_alive": f"{int(seconds)}s"}).encode("utf-8")
    req = urllib.request.Request(
        f"{root}/api/generate", data=payload, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=_OLLAMA_TIMEOUT) as resp:  # noqa: S310 (fixed local scheme)
        resp.read()


REASON_UNVERIFIED = "unverified"
REASON_DIFFERENT_PROCESS = "different_process"


def _terminate_listed(proc: dict[str, Any]) -> str | None:
    """Terminate one listed GPU process, or return why it was left running.

    Operating systems reuse pids, so the listing's pid alone names no process. The stop takes a handle on
    the pid, confirms through it that the process still has the listed creation stamp, and ends it through
    that same handle; a fresh open for the kill would reopen the reuse window."""
    created = proc.get("created")
    if not isinstance(created, int):
        return REASON_UNVERIFIED
    if _linux():
        return _terminate_linux(proc["pid"], created)
    return _terminate_windows(proc, created)


def _terminate_linux(pid: int, created: int) -> str | None:
    """Linux: a pidfd keeps naming the process it was opened on, even once its pid is reused. The start time
    is read from /proc after the pidfd is open, and a null signal through the pidfd then proves that process
    is still alive, so the read described it and not a successor; the kill goes through the same pidfd."""
    # Linux-only names, read when called: only a Linux caller reaches this function.
    pidfd_open, pidfd_send_signal = getattr(os, "pidfd_open"), getattr(signal, "pidfd_send_signal")
    try:
        pidfd = pidfd_open(pid)
    except ProcessLookupError:
        return process_identity.REASON_EXITED
    except OSError:
        return process_identity.REASON_CAPTURE_FAILED
    try:
        started = _linux_start_ticks(pid)
        pidfd_send_signal(pidfd, 0)
        if started is None:
            return process_identity.REASON_CAPTURE_FAILED
        if started != created:
            return REASON_DIFFERENT_PROCESS
        pidfd_send_signal(pidfd, getattr(signal, "SIGKILL"))
        return None
    except ProcessLookupError:
        return process_identity.REASON_EXITED
    except PermissionError:
        return process_identity.REASON_ACCESS_DENIED
    except OSError:
        return process_identity.REASON_CAPTURE_FAILED
    finally:
        os.close(pidfd)


def _terminate_windows(proc: dict[str, Any], created: int) -> str | None:
    """Windows: read the creation time and executable name through one process handle, then terminate
    through that handle only when both still match the listing."""
    opened = process_identity.open_process(proc["pid"])
    if opened.get("state") != "ok":
        return str(opened.get("reason") or process_identity.REASON_CAPTURE_FAILED)
    handle = opened["handle"]
    try:
        current = process_identity.identity_from_handle(handle, proc["pid"])
        if current.get("state") != "ok":
            return str(current.get("reason") or process_identity.REASON_CAPTURE_FAILED)
        if (current.get("creation_time_100ns") != created
                or _image_name(current.get("image_path")) != _image_name(proc.get("name"))):
            return REASON_DIFFERENT_PROCESS
        ended = process_identity.terminate_handle(handle)
        return None if ended.get("state") == "ok" else str(ended.get("reason") or process_identity.REASON_CAPTURE_FAILED)
    finally:
        process_identity.close_handle(handle)


def stop_gpu_models(procs: list[dict[str, Any]]) -> dict[str, Any]:
    """EMERGENCY: free the GPU now. Unload every Ollama-resident model (keep_alive=0), then terminate
    exactly the GPU AI processes given, the ones the monitor listed and the owner confirmed, each only
    through a handle that proves it is still the listed process (a Windows process handle, a Linux pidfd).
    A process that exited, was replaced under a reused pid, or was listed without a creation stamp is
    reported as skipped with its reason.
    Returns what was stopped; never raises (collects per-target errors). The monitor's own pid is
    never stopped."""
    result: dict[str, Any] = {"status": "OK", "ollama_unloaded": [], "processes_killed": [],
                              "processes_skipped": [], "errors": []}
    ol = ollama_loaded()
    root = ol.get("endpoint")
    if ol.get("reachable") and root:
        for model in ol.get("loaded", []):
            name = model.get("model")
            if not name:
                continue
            try:
                _ollama_unload(root, name)
                result["ollama_unloaded"].append(name)
            except Exception as error:  # noqa: BLE001 (best-effort emergency stop)
                result["errors"].append(f"ollama {name}: {type(error).__name__}")
    for proc in procs:
        pid = proc.get("pid")
        if not isinstance(pid, int) or pid == os.getpid():
            continue
        try:
            reason = _terminate_listed(proc)
        except Exception as error:  # noqa: BLE001 (best-effort emergency stop)
            result["errors"].append(f"stop {pid}: {type(error).__name__}")
            continue
        if reason is None:
            result["processes_killed"].append({"pid": pid, "name": proc.get("name")})
        else:
            result["processes_skipped"].append({"pid": pid, "name": proc.get("name"), "reason": reason})
    result["total"] = len(result["ollama_unloaded"]) + len(result["processes_killed"])
    return result


# ---------------------------------------------------------------------------- recent activity

def recent_activity(limit: int) -> list[dict[str, Any]]:
    """Last N operation receipts, time-ordered (the cross-cutting operation_receipt chronology).

    Returns [] on any DB error (monitor stays alive)."""
    try:
        from .db import fetch_all

        rows = fetch_all(
            "SELECT request_id, created_at, operation, action, state, result_id "
            "FROM operation_receipt "
            "ORDER BY created_at DESC, request_id DESC LIMIT ?",
            (int(limit),),
        )
    except Exception:  # noqa: BLE001 (a monitor never fails on a read)
        return []
    return [
        {"request_id": r[0], "created_at": r[1], "operation": r[2], "action": r[3],
         "state": r[4], "result_id": r[5]}
        for r in rows
    ]


# ---------------------------------------------------------------------------- optional probe

def _backend_factories() -> dict[str, Any]:
    """Resolve backend factories at call time so tests and runtime configuration can patch them."""
    return {
        "embed": get_embedding_backend,
        "text": get_text_backend,
        "rerank": get_rerank_backend,
        "pii": get_pii_backend,
    }


def _probe_lanes(lanes: list[dict[str, Any]]) -> None:
    """One-shot: instantiate each configured backend and merge its real probe() into the lane.

    LOADS MODEL WEIGHTS (VRAM), opt-in via --probe, never on the --watch loop.
    """
    factories = _backend_factories()
    for lane in lanes:
        if not lane.get("configured"):
            continue
        factory = factories.get(lane["lane"])
        if factory is None:
            continue
        try:
            backend = factory()
            if backend is None:
                continue
            lane["probe"] = backend.probe()
            lane["reachable"] = True
        except KaizenDenied as denied:
            lane["reachable"] = False
            lane["probe_reason"] = denied.payload().get("reason")
        except Exception as error:  # noqa: BLE001 (probing is best-effort)
            lane["reachable"] = False
            lane["probe_reason"] = shown_error(error)[:200]


def _probe_hold(args: Any, hold: int, interval: float, *, as_json: bool) -> dict[str, Any]:
    """``--probe --hold SEC``: load every configured backend and KEEP the instances referenced so their
    weights stay resident in VRAM for ``hold`` seconds, a sustained, observable load (the per-op test
    loads are too brief for a poll to catch). Re-renders the live GPU/Ollama panels each ``interval``
    (it does NOT reload, the held refs hold the weights). ``Ctrl-C`` releases early. Loads weights,
    reached only via the opt-in ``--probe``."""
    factories = _backend_factories()
    raw_limit = getattr(args, "limit", None)
    limit = int(_DEFAULT_RECENT if raw_limit is None else raw_limit)
    held: list[Any] = []  # references keep the in-process torch weights from being freed during the hold
    ollama_targets: list[tuple[str, str]] = []  # (root, model) of Ollama models the probe loaded
    lanes = describe_backends()
    for lane in lanes:
        if not lane.get("configured"):
            continue
        factory = factories.get(lane["lane"])
        if factory is None:
            continue
        try:
            backend = factory()
            if backend is None:
                continue
            lane["probe"] = backend.probe()  # loads weights into VRAM (torch) or the Ollama server
            lane["reachable"] = True
            held.append(backend)
            if lane.get("backend") == "ollama" and lane.get("model"):
                root = _ollama_root(lane.get("transport") or os.environ.get("KAIZEN_LLM_BASE_URL", ""))
                ollama_targets.append((root, lane["model"]))
                try:  # bound residency to the hold so a hard window-close still auto-frees VRAM
                    _ollama_set_keepalive(root, lane["model"], max(1, hold) + 15)
                except Exception:  # noqa: BLE001 (keep-alive tuning is best-effort)
                    pass
        except KaizenDenied as denied:
            lane["reachable"] = False
            lane["probe_reason"] = denied.payload().get("reason")
        except Exception as error:  # noqa: BLE001 (one lane failing must not abort the hold)
            lane["reachable"] = False
            lane["probe_reason"] = shown_error(error)[:200]

    def snap() -> dict[str, Any]:
        return {
            "status": "OK",
            "gpu": gpu_snapshot(),
            "gpu_processes": gpu_processes(exclude_pid=os.getpid()),
            "ollama": ollama_loaded(),
            "backends": lanes,
            "recent": recent_activity(limit),
        }

    held_count = len(held)
    try:
        if as_json:
            time.sleep(max(0, hold))  # hold resident, then emit one snapshot
            result = snap()
            result["held"] = held_count
            return result

        monitor_display._enable_vt()
        end = time.monotonic() + max(0, hold)
        try:
            while True:
                remaining = max(0, int(round(end - time.monotonic())))
                frame = monitor_display.render(snap(), interval=None)
                footer = f"\nHOLDING {held_count} backend(s) resident, {remaining}s left (Ctrl-C to release)"
                sys.stdout.write("\x1b[H\x1b[2J" + frame + footer + "\n")
                sys.stdout.flush()
                if time.monotonic() >= end:
                    break
                time.sleep(min(interval, max(0.0, end - time.monotonic())))
        except KeyboardInterrupt:
            sys.stdout.write("\n")
            sys.stdout.flush()
        return {"status": "OK", "message": word('runtime.core.answer.probe_hold_complete_released', held_count=held_count)}
    finally:
        _release_held(held, ollama_targets)  # ALWAYS free VRAM on the way out (end / Ctrl-C / error)


def _release_held(held: list[Any], ollama_targets: list[tuple[str, str]]) -> None:
    """Free everything a ``--hold`` probe loaded: evict the Ollama models it touched (keep_alive=0) and
    drop the in-process torch backends, then empty the CUDA cache. Best-effort; never raises."""
    for root, model in ollama_targets:
        try:
            _ollama_unload(root, model)
        except Exception:  # noqa: BLE001 (eviction is best-effort, keep-alive is the backstop)
            pass
    held.clear()
    torch = sys.modules.get("torch")  # only if a torch backend was actually loaded (don't import it here)
    if torch is not None:
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------- aggregate + render

def collect(args: Any) -> dict[str, Any]:
    """Aggregate the four read-only signals into a snapshot dict; runs `_probe_lanes` only when `args.probe`."""
    raw_limit = getattr(args, "limit", None)
    limit = int(_DEFAULT_RECENT if raw_limit is None else raw_limit)
    lanes = describe_backends()
    if getattr(args, "probe", False):
        _probe_lanes(lanes)
    return {
        "status": "OK",
        "gpu": gpu_snapshot(),
        "gpu_processes": gpu_processes(exclude_pid=os.getpid()),
        "ollama": ollama_loaded(),
        "backends": lanes,
        "recent": recent_activity(limit),
    }


# ---------------------------------------------------------------------------- entry point

def model_monitor(args: Any) -> dict[str, Any]:
    """Run probe-hold when requested, otherwise TTY-watch, JSON snapshot, or one-shot rendered snapshot in that precedence; ordinary collection is read-only and runs no inference."""
    as_json = bool(getattr(args, "json", False))
    watch = bool(getattr(args, "watch", False))
    hold = int(getattr(args, "hold", 0) or 0)
    interval = max(_MIN_INTERVAL, float(getattr(args, "interval", None) or _DEFAULT_INTERVAL))

    # --probe --hold: sustained, observable load (loads weights, then holds them resident).
    if getattr(args, "probe", False) and hold > 0:
        return _probe_hold(args, hold, interval, as_json=as_json)

    # --watch needs a TTY to clear/redraw; piped/redirected (and every test) falls back to one-shot.
    if watch and not as_json and sys.stdout.isatty():
        return monitor_display._watch(args, interval, collect)

    snapshot = collect(args)
    if as_json:
        return snapshot
    snapshot["message"] = monitor_display.render(snapshot, interval=None, human=bool(getattr(args, "human", False)))
    return snapshot
