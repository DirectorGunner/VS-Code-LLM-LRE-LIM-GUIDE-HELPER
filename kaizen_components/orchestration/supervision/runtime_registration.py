"""SupervisorRuntimeRegistrationPart implementation fragment."""

from __future__ import annotations

from typing import Any, Callable, TYPE_CHECKING

from kaizen_components.language_text import word
from ..supervisor_core import (
    KaizenDenied,
    Mapping,
    OWNER_EXTENSION_SILENT,
    OWNER_VISIBLE_TERMINAL,
    Path,
    _EXTENSION_PACKAGE_MAX_BYTES,
    _EXTENSION_RUNTIME_ALLOWLIST,
    _EXTENSION_RUNTIME_FIELDS,
    _ExtensionRuntimeRegistration,
    json,
    validate_window_id,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.supervisor_shared import SupervisorShared
else:
    SupervisorShared = object


class SupervisorRuntimeRegistrationPart(SupervisorShared):
    def _validate_extension_runtime_registration(
        self,
        value: Mapping[str, Any],
    ) -> tuple[_ExtensionRuntimeRegistration | None, str | None]:
        """Validate one allowlisted physical extension executable without executing it."""

        transport_id = value.get("transport_id")
        allowed = _EXTENSION_RUNTIME_ALLOWLIST.get(transport_id) if isinstance(transport_id, str) else None
        if allowed is None:
            return None, "DENIED_EXTENSION_RUNTIME_UNSUPPORTED"
        expected_provider, expected_extension, expected_relative, protocol = allowed
        if value.get("provider_id") != expected_provider \
                or value.get("extension_id") != expected_extension \
                or str(value.get("executable_relative_path") or "").replace("\\", "/") != expected_relative:
            return None, "DENIED_EXTENSION_RUNTIME_IDENTITY"
        version = value.get("extension_version")
        supplied_hash = value.get("executable_sha256")
        root_text = value.get("extension_root")
        if not isinstance(version, str) or not version or len(version) > 128 or "\x00" in version \
                or not isinstance(supplied_hash, str) or len(supplied_hash) != 64 \
                or any(character not in "0123456789abcdef" for character in supplied_hash) \
                or not isinstance(root_text, str) or not root_text or "\x00" in root_text:
            return None, "DENIED_EXTENSION_RUNTIME_FIELDS"
        try:
            root = Path(root_text)
            if not root.is_absolute() or root.is_symlink() or not root.is_dir():
                raise ValueError("root")
            physical_root = root.resolve(strict=True)
            package_path = root / "package.json"
            if package_path.is_symlink() or not package_path.is_file() \
                    or package_path.stat().st_size > _EXTENSION_PACKAGE_MAX_BYTES \
                    or package_path.resolve(strict=True).parent != physical_root:
                raise ValueError("package")
            package = json.loads(package_path.read_text(encoding="utf-8"))
            if not isinstance(package, Mapping):
                raise ValueError("package")
            package_id = f"{package.get('publisher')}.{package.get('name')}"
            if package_id.lower() != expected_extension or package.get("version") != version:
                return None, "DENIED_EXTENSION_RUNTIME_PACKAGE"
            executable = root.joinpath(*expected_relative.split("/"))
            if executable.is_symlink() or not executable.is_file():
                raise ValueError("executable")
            physical_executable = executable.resolve(strict=True)
            physical_executable.relative_to(physical_root)
            if self._hash_file(physical_executable) != supplied_hash:
                return None, "DENIED_EXTENSION_RUNTIME_HASH"
        except (OSError, ValueError, json.JSONDecodeError):
            return None, "DENIED_EXTENSION_RUNTIME_PATH"
        return _ExtensionRuntimeRegistration(
            provider_id=expected_provider,
            transport_id=str(transport_id),
            extension_id=expected_extension,
            extension_version=version,
            extension_root=physical_root,
            executable_relative_path=expected_relative,
            executable_sha256=supplied_hash,
            protocol=protocol,
        ), None

    def _revalidate_runtime_registration(
        self,
        entry: _ExtensionRuntimeRegistration,
    ) -> _ExtensionRuntimeRegistration | None:
        """Re-read package/containment/hash/protocol identity immediately before each use."""

        if _EXTENSION_RUNTIME_ALLOWLIST.get(entry.transport_id, (None, None, None, None))[3] != entry.protocol:
            return None
        value = {
            "provider_id": entry.provider_id,
            "transport_id": entry.transport_id,
            "extension_id": entry.extension_id,
            "extension_version": entry.extension_version,
            "extension_root": str(entry.extension_root),
            "executable_relative_path": entry.executable_relative_path,
            "executable_sha256": entry.executable_sha256,
        }
        validated, _code = self._validate_extension_runtime_registration(value)
        return validated

    def _handle_engine_keepalive(self, args: dict[str, Any]) -> dict[str, Any]:
        """Validate one ``engine/keepalive`` request and reply with the daemon owner provenance (CONTRACT).

        Contract: args contain ``window_id`` and optionally bounded ``runtime_registrations``. Authentication is the
        loopback token, already enforced by the transport before this handler runs. This method only shapes
        the reply; the loopback serve loop registers the window and holds the connection open until EOF via
        the ``keepalive_register``/``keepalive_deregister`` callbacks. Returns the OK reply, or a fields
        denial (which the serve loop treats as a normal one-shot response, not a parked connection).
        """
        if set(args) not in ({"window_id"}, {"window_id", "runtime_registrations"}) \
                or validate_window_id(args.get("window_id")) is None:
            return {
                "status": "DENIED",
                "code": "DENIED_ENGINE_KEEPALIVE_FIELDS_REQUIRED",
                "required_action": word('runtime.orchestration.supervision.required_action.provide_window_id_optional'),
            }
        raw_entries = args.get("runtime_registrations", [])
        if not isinstance(raw_entries, list) or len(raw_entries) > 4 \
                or any(not isinstance(item, Mapping) or set(item) != _EXTENSION_RUNTIME_FIELDS for item in raw_entries):
            return {
                "status": "DENIED", "code": "DENIED_EXTENSION_RUNTIME_FIELDS",
                "required_action": word('runtime.orchestration.supervision.required_action.runtime_registrations_contain_most'),
            }
        transport_ids = [item.get("transport_id") for item in raw_entries]
        if len(set(transport_ids)) != len(transport_ids):
            return {
                "status": "DENIED", "code": "DENIED_EXTENSION_RUNTIME_DUPLICATE",
                "required_action": word('runtime.orchestration.supervision.required_action.register_each_extension_transport'),
            }
        accepted: list[_ExtensionRuntimeRegistration] = []
        rejected: list[dict[str, Any]] = []
        for raw in raw_entries:
            entry, code = self._validate_extension_runtime_registration(raw)
            if entry is not None:
                accepted.append(entry)
            else:
                rejected.append({
                    "transport_id": raw.get("transport_id") if isinstance(raw.get("transport_id"), str) else None,
                    "code": code or "DENIED_EXTENSION_RUNTIME_FIELDS",
                })
        window_id = str(args["window_id"])
        with self._runtime_registrations_lock:
            self._pending_runtime_registrations[window_id] = tuple(accepted)
        return {
            "status": "OK",
            "op": self._keepalive_op,
            "window_id": window_id,
            "owner": OWNER_EXTENSION_SILENT if self._parent_watch else OWNER_VISIBLE_TERMINAL,
            "accepted_runtime_registrations": [{
                "provider_id": entry.provider_id,
                "transport_id": entry.transport_id,
                "extension_id": entry.extension_id,
                "extension_version": entry.extension_version,
                "executable_sha256": entry.executable_sha256,
            } for entry in accepted],
            "rejected_runtime_registrations": rejected,
        }

    def _keepalive_register(self, request: dict[str, Any], closer: Callable[[], None]) -> bool:
        """Register a parked keepalive connection, closing any older same-``window_id`` socket (CONTRACT).

        Returns True once the window owns its connection; the serve loop then replies and parks reading
        until EOF. The displaced closer (a same-window replacement) runs here, outside the registry lock, to
        unblock the old parked read. Returns False only when the request lacks a valid window_id, which the
        auth+handler path has already rejected, so this is a defensive guard.
        """
        window_id = validate_window_id((request.get("args") or {}).get("window_id"))
        if window_id is None:
            return False
        displaced = self._keepalive.register(window_id, closer)
        with self._runtime_registrations_lock:
            entries = self._pending_runtime_registrations.pop(window_id, ())
            self._runtime_registrations[window_id] = (closer, entries)
        if displaced is not None:
            displaced()
        return True

    def _keepalive_deregister(self, request: dict[str, Any], closer: Callable[[], None]) -> None:
        """Deregister a parked keepalive connection on EOF/replacement without unregistering its successor."""
        window_id = validate_window_id((request.get("args") or {}).get("window_id"))
        if window_id is not None:
            self._keepalive.deregister(window_id, closer)
            with self._runtime_registrations_lock:
                current = self._runtime_registrations.get(window_id)
                if current is not None and current[0] is closer:
                    self._runtime_registrations.pop(window_id, None)

    def _model_io_gate_evidence(self) -> dict[str, Any]:
        """What the write gate measured, and what a client may do about it.

        ``domain`` and ``invariants`` are the boot gate's own verdict, forwarded rather than re-derived:
        the gate already named the plane it closed and the checks that closed it, and a bare code left a
        caller unable to tell a dark provider plane from any other refusal. Names and counts only, this
        envelope travels the same way the boot report and the daemon status payload do, and a scanner
        ``sample`` carries row content.

        ``fallback_eligible`` publishes engine-side the classification a zero-process history
        read needs: a gate denial answers the PLANE, so
        a read of already-committed history may be retried through a path that does not consult this gate,
        while a per-request read fault may not. The extension's read client keyed that decision on a
        hand-maintained list of gate codes, which a gate code added later would silently fall out of.

        Copied per call: a caller editing the envelope it was handed must not reach the published status.
        """

        return {
            "domain": None,
            "invariants": [],
            "fallback_eligible": True,
        }

    def _provider_io_unavailable(self) -> dict[str, Any]:
        """The exact provider-capture plane is retired outright."""

        return {
            "status": "DENIED",
            "code": "DENIED_LEGACY_EXECUTION_STREAM_RETIRED",
            **self._model_io_gate_evidence(),
            "required_action": word('runtime.orchestration.supervision.required_action.use_normalized_session_import'),
        }

