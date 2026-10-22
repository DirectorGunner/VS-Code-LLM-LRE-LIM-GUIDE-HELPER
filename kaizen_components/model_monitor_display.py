"""Model monitor rendering: the one-shot lane view and the terminal watch loop over a supplied collector."""

from __future__ import annotations

from kaizen_components.language_text import word
from kaizen_components import message_display as display
from kaizen_components.payload_display import render_payload

import os
import sys
import time
from datetime import datetime
from typing import Any, Callable


def _lane_state(lane: dict[str, Any], loaded_names: set[str], *, human: bool = False) -> str:
    """Derive a lane display state (off/ready/unreachable/loaded/idle/armed) from config + probe + Ollama residency."""
    if not lane.get("configured"):
        return _render_text(display.text('core.manage.monitor_messages.state.off'), human)
    if "reachable" in lane:  # --probe ran
        return _render_text(display.text('core.manage.monitor_messages.state.ready'), human) if lane["reachable"] else _render_text(display.text('core.manage.monitor_messages.state.unreachable'), human)
    if lane.get("backend") == "ollama":
        model = lane.get("model") or ""
        normalized = {name.removesuffix(":latest") for name in loaded_names}
        return _render_text(display.text('core.manage.monitor_messages.state.loaded'), human) if model.removesuffix(":latest") in normalized else _render_text(display.text('core.manage.monitor_messages.state.idle'), human)
    return _render_text(display.text('core.manage.monitor_messages.state.armed'), human)  # in-process torch lane: loads per op, not resident


def _render_text(message: display.Message, human: bool) -> str:
    """Select terminal wording only when the public caller opts in."""
    return display.render(message) if human else message.canonical


def render(snapshot: dict[str, Any], *, interval: float | None, human: bool = False) -> str:
    """Render once; default callers retain canonical text and public human output opts in."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    mode = f"watch {interval:g}s" if interval else _render_text(display.text('core.manage.monitor_messages.mode.once'), human)
    lines = [_render_text(display.text('core.manage.monitor_messages.heading', now=display.capture(now), mode=display.capture(mode)), human)]

    gpu = snapshot["gpu"]
    if not gpu.get("available"):
        reason = gpu.get('reason', _render_text(display.text('core.manage.monitor_messages.gpu.missing'), human))
        if human:
            reason = render_payload(gpu).get('reason', reason)
        lines.append(_render_text(display.text('core.manage.monitor_messages.gpu.unavailable', reason=display.capture(reason)), human))
    else:
        for dev in gpu["devices"]:
            used, total = dev.get("mem_used_mb"), dev.get("mem_total_mb")
            fan = dev.get("fan_pct")
            lines.append(_render_text(display.text('core.manage.monitor_messages.gpu.device',
                index=display.capture(dev.get('index', 0)), name=display.capture(dev.get('name', '?')),
                temperature=display.capture(_fmt(dev.get('temp_c'), 'C')), fan=display.capture(_fmt(fan, '%')),
                util=display.capture(_fmt(dev.get('util_pct'), '%')), used=display.capture(used), total=display.capture(total),
                power=display.capture(_fmt(dev.get('power_w'), 'W')), limit=display.capture(_fmt(dev.get('power_limit_w'), 'W')),
            ), human))

    ol = snapshot["ollama"]
    loaded_names = {m["model"] for m in ol.get("loaded", []) if m.get("model")}

    # --- What is actually running on the GPU right now (system-wide, any project, no config) ---
    lines.append("")
    lines.append(_render_text(display.text('core.manage.monitor_messages.process.heading'), human))
    procs = snapshot.get("gpu_processes", {})
    ai = procs.get("procs", []) if procs.get("available") else []
    if not procs.get("available"):
        lines.append(_render_text(display.text('core.manage.monitor_messages.process.unavailable'), human))
    elif not ai:
        lines.append(_render_text(display.text('core.manage.monitor_messages.process.none'), human))
    else:
        for p in ai:
            lines.append(_render_text(display.text('core.manage.monitor_messages.process.row',
                kind=display.capture(p.get('kind', 'gpu'), specification='<12'),
                pid=display.capture(str(p.get('pid', '?')), specification='<7'),
                name=display.capture(p.get('name', '?'), specification='<22'),
                memory=display.capture(_proc_mem(p, human=human), specification='>10'),
                util=display.capture(_fmt(p.get('gpu_util_pct'), '%')),
            ), human))

    lines.append("")
    if not ol.get("reachable"):
        lines.append(_render_text(display.text('core.manage.monitor_messages.ollama.unreachable', endpoint=display.capture(ol.get('endpoint', '?'))), human))
    elif not ol.get("loaded"):
        lines.append(_render_text(display.text('core.manage.monitor_messages.ollama.none'), human))
    else:
        lines.append(_render_text(display.text('core.manage.monitor_messages.ollama.heading'), human))
        for m in ol["loaded"]:
            vram = f"{m['size_vram_mb']} MB" if m.get("size_vram_mb") is not None else "?"
            ka = (_render_text(display.text('core.manage.monitor_messages.ollama.expires', remaining=display.capture(m['keep_alive'])), human)
                  if m.get("keep_alive") else _render_text(display.text('core.manage.monitor_messages.ollama.keepalive'), human))
            lines.append(f"  {m.get('model', '?'):<38} {vram:<9} {ka}")

    lines.append("")
    recent = snapshot["recent"]
    if not recent:
        lines.append(_render_text(display.text('core.manage.monitor_messages.recent.none'), human))
    else:
        lines.append(_render_text(display.text('core.manage.monitor_messages.recent.heading'), human))
        for r in recent:
            ts = (r.get("created_at") or "")[11:19] or (r.get("created_at") or "")
            lat = f"{r['latency_ms']}ms" if r.get("latency_ms") is not None else "-"
            lane = r.get("lane") or r.get("kind", "?")
            lines.append(f"  {ts}  {str(lane):<11} {str(r.get('model', '?')):<28} {lat}")

    # Local project backend config (what THIS repo would run), a footer, not the live signal.
    lines.append("")
    if not any(lane.get("configured") for lane in snapshot["backends"]):
        lines.append(_render_text(display.text('core.manage.monitor_messages.config.none'), human))
    else:
        summary = "  ".join(f"{lane['lane']}={_lane_state(lane, loaded_names, human=human)}" for lane in snapshot["backends"])
        lines.append(_render_text(display.text('core.manage.monitor_messages.config.summary', summary=display.capture(summary)), human))

    return "\n".join(lines)


def _fmt(value: Any, unit: str) -> str:
    """Value+unit`, or `?unit` when value is None."""
    return f"{value}{unit}" if value is not None else f"?{unit}"


def _proc_mem(p: dict[str, Any], *, human: bool = False) -> str:
    """Per-process GPU memory label: perf-counter committed MB, else nvidia-smi's value, else n/a."""
    mb = p.get("gpu_mem_mb")
    if mb is None:
        mb = p.get("vram_mb")
    return f"{mb} MB" if mb is not None else _render_text(display.text('core.manage.monitor_messages.process.memory'), human)


# ---------------------------------------------------------------------------- watch loop

def _enable_vt() -> None:
    """Enable ANSI/VT processing on a Windows console so the clear-screen codes render."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:  # noqa: BLE001 (best-effort; fall back to no clear)
        pass


def _watch(args: Any, interval: float, collect: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
    """Blocking watch loop: re-render `collect(args)` every `interval`, clear-screen each frame, exit on Ctrl-C.

    The caller supplies the collector, so this module never imports the collection layer."""
    _enable_vt()
    try:
        while True:
            frame = render(collect(args), interval=interval)
            sys.stdout.write("\x1b[H\x1b[2J" + frame + "\n")
            sys.stdout.flush()
            time.sleep(interval)
    except KeyboardInterrupt:
        sys.stdout.write("\n")
        sys.stdout.flush()
    return {"status": "OK", "message": word('runtime.core.answer.backend_monitor_stopped')}
