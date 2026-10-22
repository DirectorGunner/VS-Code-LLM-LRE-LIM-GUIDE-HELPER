"""The model runtimes configuration.toml can select, and one resolver per runtime answering whether a configured model is available."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components import message_display as display
from kaizen_components.paths import shown_error

import json
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .model_roots import resolve_model_asset
from . import llama_cpp_availability


# Every runtime id a lane's runtime key admits. The three served runtimes answer over loopback
# HTTP, and transformers runs a model in the interpreter's own process.
RUNTIME_IDS = ("llama_cpp", "ollama", "transformers", "vllm")
SERVED_RUNTIME_IDS = ("llama_cpp", "ollama", "vllm")
IN_PROCESS_RUNTIME_ID = "transformers"
# Where each served runtime listens unless a lane declares a base_url. llama_cpp has no default:
# its address is the active profile's.
DEFAULT_BASE_URLS = {"ollama": "http://127.0.0.1:11434", "vllm": "http://127.0.0.1:8000"}
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def loopback_base_url(value: object) -> str | None:
    """The normalized loopback HTTP base URL a text declares, or None when it declares none."""

    if not isinstance(value, str):
        return None
    base_url = value.strip().rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme != "http" or parsed.hostname not in _LOOPBACK_HOSTS or not parsed.netloc:
        return None
    return base_url


def request_json(
    url: str, *, payload: dict[str, object] | None, timeout: float,
    maximum_bytes: int | None = None,
) -> Any:
    """GET a JSON answer, or POST a JSON payload for one, over plain urllib with no retry."""

    body = None if payload is None else json_text(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        method="GET" if payload is None else "POST",
    )
    if maximum_bytes is None:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            raise RuntimeError("the verified runtime endpoint must not redirect")

    # A loopback observation cannot delegate endpoint selection to a proxy or redirect.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(maximum_bytes + 1)
    if len(raw) > maximum_bytes:
        raise RuntimeError("the runtime catalog exceeds its response byte limit")
    return json.loads(raw.decode("utf-8"))


def _listed(payload: Any, *, key: str, field: str, runtime: str, route: str) -> frozenset[str]:
    rows = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError(f"the {runtime} server's {route} answer is not a {key} list")
    return frozenset(
        str(row[field])
        for row in rows
        if isinstance(row, dict) and isinstance(row.get(field), str)
    )


def llama_cpp_profile(devroot: Path) -> tuple[str, dict[str, Any]]:
    """The active llama.cpp profile under devroot and the loopback base URL it serves at."""

    selected = llama_cpp_availability.selection(devroot)
    return selected.base_url, selected.profile


def llama_cpp_models(devroot: Path) -> tuple[str, frozenset[str]]:
    """The active profile's chat base URL and the model ids the llama_cpp server lists at /models."""

    available = llama_cpp_availability.require_running(devroot)
    base_url = available.request_base_url
    try:
        payload = request_json(base_url + "/models", payload=None, timeout=2.0, maximum_bytes=1024 * 1024)
    except Exception as error:
        raise llama_cpp_availability.RuntimeUnavailable("not_ready", f"server at {base_url} did not answer: {shown_error(error)}") from error
    llama_cpp_availability.verify(available)
    return base_url, _listed(payload, key="data", field="id", runtime="llama_cpp", route="/models")


def ollama_models(base_url: str) -> tuple[str, frozenset[str]]:
    """The OpenAI-compatible chat base URL of an ollama server and the model names its tag list holds."""

    payload = request_json(base_url + "/api/tags", payload=None, timeout=2.0)
    return base_url + "/v1", _listed(payload, key="models", field="name", runtime="ollama", route="/api/tags")


def vllm_models(base_url: str) -> tuple[str, frozenset[str]]:
    """The OpenAI-compatible chat base URL of a vllm server and the model ids its model list holds."""

    payload = request_json(base_url + "/v1/models", payload=None, timeout=2.0)
    return base_url + "/v1", _listed(payload, key="data", field="id", runtime="vllm", route="/v1/models")


def served_models(runtime: str, *, devroot: Path, base_url: str | None) -> tuple[str, frozenset[str]]:
    """The chat base URL of one served runtime and the model ids it advertises.

    llama_cpp answers through the active profile under devroot, ollama and vllm through the given
    base URL or their default one. A profile or server that cannot answer raises RuntimeError naming
    the runtime and its address, which a caller reports as the runtime being unavailable.
    """

    if runtime == "llama_cpp":
        return llama_cpp_models(devroot)
    if runtime not in SERVED_RUNTIME_IDS:
        raise RuntimeError(f"{runtime} is not a served runtime")
    resolver = ollama_models if runtime == "ollama" else vllm_models
    address = base_url or DEFAULT_BASE_URLS[runtime]
    try:
        return resolver(address)
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError(f"the {runtime} server at {address} did not answer: {shown_error(error)}") from error


def transformers_snapshot(model: str, revision: str) -> Path:
    """The snapshot directory of an in-process model under whichever declared model root holds it.

    The directory is the resolver's answer: it exists when the model is available at that revision,
    and RuntimeError names the runtime when it does not.
    """

    path = resolve_model_asset(model).path / "snapshots" / revision
    if not path.is_dir():
        raise display.exception(RuntimeError, 'runtime.manage.vector_selection.missing_snapshot', model=display.capture(model), revision=display.capture(revision))
    return path


__all__ = [
    "DEFAULT_BASE_URLS",
    "IN_PROCESS_RUNTIME_ID",
    "RUNTIME_IDS",
    "SERVED_RUNTIME_IDS",
    "llama_cpp_models",
    "llama_cpp_profile",
    "loopback_base_url",
    "ollama_models",
    "request_json",
    "served_models",
    "transformers_snapshot",
    "vllm_models",
]
