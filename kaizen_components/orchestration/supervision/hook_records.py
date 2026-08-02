"""SupervisorHookRecordsPart implementation fragment."""

from __future__ import annotations

from . import readiness
from ..supervisor_core import (
    CODEX_OBSERVE_HOOK_EVENTS,
    KaizenDenied,
    Mapping,
    hashlib,
    json,
    validate_inline_payload,
)


class SupervisorHookRecordsPart:
    def _hooks_record(self, args: dict[str, Any]) -> dict[str, Any]:
        """Ingest observed Claude lifecycle hooks; exact-byte callers require commit before ACK."""
        from .. import hooked

        payload = args.get("payload")
        if not isinstance(payload, dict):
            return {"status": "OK", "recorded": False, "code": "OBSERVED_PAYLOAD_INVALID"}
        hook_event_name = str(args.get("hook_event_name") or payload.get("hook_event_name") or "")
        if hook_event_name not in hooked.RECORD_ONLY_EVENTS:
            return {"status": "OK", "recorded": False, "code": "OBSERVED_EVENT_INVALID"}
        try:
            attested = self._attest_precommitted_hook(
                args,
                payload,
                provider="claude",
                transport_id="claude-hook",
                capture_kinds=hooked.OBSERVE_CAPTURE_KINDS,
                gap_reason="claude_hook_partial_shared_unattributed",
            )
            hook_exact = None if attested is not None else self._hook_exact_payload(args, payload)
        except KaizenDenied as denied:
            if args.get("provider_payload") is not None or args.get("ingress_event_id") is not None \
                    or args.get("capture_attestation") is not None:
                return denied.payload()
            return {
                "status": "OK", "recorded": False, "code": denied.code,
                "required_action": denied.fields.get("required_action"),
            }
        if attested is not None:
            capture, ack = attested
            event = {
                "transport_id": "claude-hook",
                "provider": "claude",
                "vendor_session_root_id": capture["vendor_session_root_id"],
                "capture_kind": hooked.OBSERVE_CAPTURE_KINDS[hook_event_name],
            }
            try:
                self._settle_provider_capture(event, ack, hook_attested=True)
            except Exception as error:  # noqa: BLE001 -- no success before lifecycle settlement
                self.log(f"observed hook settlement failed: {type(error).__name__}")
                return {
                    "status": "ERROR",
                    "code": "ERROR_PROVIDER_IO_CAPTURE",
                    "capture_recorded": True,
                    "required_action": "repair provider lifecycle settlement and retry the committed hook attestation",
                }
            return {
                "status": "OK",
                "recorded": True,
                "capture_recorded": True,
                "session_id": ack["session_id"],
                "agent_run_id": ack["agent_run_id"],
                "partial": True,
                "surface_attribution": "unavailable",
            }
        normalized = dict(payload)
        normalized["hook_event_name"] = hook_event_name
        try:
            result = {
                "status": "OK",
                **self._record_observed_payload(normalized, hook_exact=hook_exact),
            }
            if hook_exact is not None and result.get("recorded") is not True:
                return {
                    "status": "DENIED", "code": "DENIED_PROVIDER_IO_PERSISTENCE",
                    "required_action": "retry the exact hook delivery after provider capture is available",
                }
            return result
        except Exception as error:  # noqa: BLE001 -- exact capture fails closed without payload logging
            self.log(f"observed hook record failed: {type(error).__name__}")
            if hook_exact is not None:
                return {
                    "status": "ERROR", "code": "ERROR_PROVIDER_IO_CAPTURE",
                    "required_action": "retry the exact hook delivery after provider capture is available",
                }
            return {"status": "OK", "recorded": False, "code": "OBSERVED_RECORD_FAILED"}

    def _codex_hooks_record(self, args: dict[str, Any]) -> dict[str, Any]:
        """Attest one already-committed exact Codex occurrence and deterministic gap."""

        if not readiness.domain_ready(self, "model_provider_writes"):
            return self._provider_io_unavailable()
        payload = args.get("payload")
        if not isinstance(payload, dict) or set(payload) != {"hook_event_name", "session_id"}:
            return {
                "status": "DENIED", "code": "DENIED_PROVIDER_EVENT_INVALID",
                "required_action": "Codex hooks/record accepts only the bounded capture identity projection",
            }
        if args.get("provider_payload") is not None or args.get("ingress_event_id") is not None:
            return {
                "status": "DENIED", "code": "DENIED_PROVIDER_EVENT_INVALID",
                "required_action": "commit exact Codex bytes through capture/record before attestation",
            }
        from ..codex_hook_shim import OBSERVE_CAPTURE_KINDS

        hook_event = str(args.get("hook_event_name") or payload.get("hook_event_name") or "")
        if hook_event not in CODEX_OBSERVE_HOOK_EVENTS \
                or hook_event not in OBSERVE_CAPTURE_KINDS \
                or payload.get("hook_event_name") != hook_event:
            return {
                "status": "DENIED", "code": "DENIED_HOOK_EVENT_INVALID",
                "hook_event_name": hook_event,
                "required_action": "attest one documented Codex lifecycle hook event",
            }
        try:
            attested = self._attest_precommitted_hook(
                args,
                payload,
                provider="codex",
                transport_id="codex-hook",
                capture_kinds=OBSERVE_CAPTURE_KINDS,
                gap_reason="codex_hook_lifecycle_visibility_boundary",
            )
            if attested is None:
                raise KaizenDenied(
                    "DENIED_PROVIDER_CAPTURE_ATTESTATION",
                    {
                        "required_action": "commit exact Codex bytes and its visibility gap before hooks/record",
                    },
                    exit_code=2,
                )
            capture, ack = attested
            self._settle_provider_capture({
                "provider": "codex",
                "transport_id": "codex-hook",
                "vendor_session_root_id": capture["vendor_session_root_id"],
                "capture_kind": OBSERVE_CAPTURE_KINDS[hook_event],
            }, ack, hook_attested=True)
            return {
                **ack,
                "status": "OK",
                "recorded": True,
                "capture_recorded": True,
                "partial": True,
                "surface_attribution": "unavailable",
                "trust_attested": False,
                "gap_provider_io_id": capture["gap_provider_io_id"],
            }
        except KaizenDenied as denied:
            return denied.payload()
        except Exception as error:  # noqa: BLE001 -- attestation never logs provider payloads
            self.log(f"Codex hook attestation failed: {type(error).__name__}")
            return {
                "status": "ERROR", "code": "ERROR_PROVIDER_IO_CAPTURE",
                "required_action": "repair provider lifecycle settlement and retry the committed attestation",
            }

    def _attest_precommitted_hook(
        self,
        args: Mapping[str, Any],
        payload: Mapping[str, Any],
        *,
        provider: str,
        transport_id: str,
        capture_kinds: Mapping[str, str],
        gap_reason: str,
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """Resolve a small hook request to its already-committed exact occurrence and gap rows."""

        value = args.get("capture_attestation")
        if value is None:
            return None
        required = {
            "type", "provider", "transport_id", "hook_event_name", "vendor_session_root_id",
            "occurrence_ingress_event_id", "occurrence_provider_io_id", "gap_ingress_event_id",
            "gap_provider_io_id", "session_id", "agent_run_id",
        }
        if not isinstance(value, Mapping) or set(value) != required:
            raise KaizenDenied(
                "DENIED_PROVIDER_CAPTURE_ATTESTATION",
                {"required_action": "provide the exact committed hook occurrence and gap attestation"},
                exit_code=2,
            )
        attestation = dict(value)
        for field in required:
            item = attestation.get(field)
            if not isinstance(item, str) or not item or "\x00" in item \
                    or len(item.encode("utf-8")) > 512:
                raise KaizenDenied(
                    "DENIED_PROVIDER_CAPTURE_ATTESTATION",
                    {
                        "field": field,
                        "required_action": "hook capture attestation identifiers must be bounded text",
                    },
                    exit_code=2,
                )
        hook_event = str(args.get("hook_event_name") or payload.get("hook_event_name") or "")
        if attestation["type"] != "provider_hook_capture_attestation_v1" \
                or attestation["provider"] != provider \
                or attestation["transport_id"] != transport_id \
                or attestation["hook_event_name"] != hook_event \
                or hook_event not in capture_kinds \
                or payload.get("session_id") != attestation["vendor_session_root_id"] \
                or attestation["gap_ingress_event_id"] != f"{attestation['occurrence_ingress_event_id']}:gap-after":
            raise KaizenDenied(
                "DENIED_PROVIDER_CAPTURE_ATTESTATION",
                {"required_action": "attestation identity must match the committed hook delivery"},
                exit_code=2,
            )
        from ... import db

        fields = (
            "id,session_id,agent_run_id,ingress_event_id,transport_id,provider,"
            "vendor_session_root_id,capture_kind,visibility,payload,payload_sha256,payload_bytes"
        )
        rows = db.fetch_all(
            f"SELECT {fields} FROM provider_io_entries WHERE id IN (?,?) "
            "AND EXISTS (SELECT 1 FROM agent_runs r "
            "WHERE r.id = provider_io_entries.agent_run_id AND r.is_test = 0)",
            (attestation["occurrence_provider_io_id"], attestation["gap_provider_io_id"]),
        )
        columns = fields.split(",")
        by_id = {str(row[0]): dict(zip(columns, row, strict=True)) for row in rows}
        occurrence = by_id.get(attestation["occurrence_provider_io_id"])
        gap = by_id.get(attestation["gap_provider_io_id"])
        common = {
            "session_id": attestation["session_id"],
            "agent_run_id": attestation["agent_run_id"],
            "transport_id": transport_id,
            "provider": provider,
            "vendor_session_root_id": attestation["vendor_session_root_id"],
        }
        if occurrence is None or gap is None or any(
            occurrence[field] != expected or gap[field] != expected
            for field, expected in common.items()
        ) or occurrence["ingress_event_id"] != attestation["occurrence_ingress_event_id"] \
                or gap["ingress_event_id"] != attestation["gap_ingress_event_id"] \
                or occurrence["capture_kind"] != capture_kinds[hook_event] \
                or occurrence["visibility"] != "displayed_to_user" \
                or gap["capture_kind"] != "gap" \
                or gap["visibility"] != "capture_gap":
            raise KaizenDenied(
                "DENIED_PROVIDER_CAPTURE_ATTESTATION",
                {"required_action": "capture attestation must resolve to one linked occurrence-gap pair"},
                exit_code=2,
            )
        expected_gap = json.dumps(
            {
                "type": "capture_gap",
                "after_ingress_event_id": attestation["occurrence_ingress_event_id"],
                "reason": gap_reason,
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        stored_gap = bytes(gap["payload"])
        stored_occurrence = bytes(occurrence["payload"])
        if occurrence["payload_bytes"] != len(stored_occurrence) \
                or occurrence["payload_sha256"] != hashlib.sha256(stored_occurrence).hexdigest() \
                or stored_gap != expected_gap \
                or gap["payload_bytes"] != len(expected_gap) \
                or gap["payload_sha256"] != hashlib.sha256(expected_gap).hexdigest():
            raise KaizenDenied(
                "DENIED_PROVIDER_CAPTURE_ATTESTATION",
                {"required_action": "visibility gap bytes must match the committed hook occurrence"},
                exit_code=2,
            )
        return attestation, {
            "status": "OK",
            "type": "provider_io_ack",
            "provider_io_id": occurrence["id"],
            "session_id": occurrence["session_id"],
            "agent_run_id": occurrence["agent_run_id"],
            "payload_sha256": occurrence["payload_sha256"],
            "payload_bytes": occurrence["payload_bytes"],
        }

    @staticmethod
    def _hook_exact_payload(
        args: Mapping[str, Any], payload: Mapping[str, Any],
    ) -> tuple[str, bytes] | None:
        """Validate optional exact hook bytes while retaining legacy in-process hook callers."""

        ingress = args.get("ingress_event_id")
        envelope = args.get("provider_payload")
        if ingress is None and envelope is None:
            return None
        if not isinstance(ingress, str) or not ingress or ingress != ingress.strip():
            raise KaizenDenied(
                "DENIED_PROVIDER_EVENT_INVALID",
                {
                    "field": "ingress_event_id",
                    "required_action": "exact hook capture requires one nonempty ingress_event_id",
                },
                exit_code=2,
            )
        raw = validate_inline_payload(envelope)
        try:
            decoded = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise KaizenDenied(
                "DENIED_PROVIDER_EVENT_INVALID",
                {
                    "field": "provider_payload",
                    "required_action": "exact hook bytes must encode the supplied JSON payload",
                },
                exit_code=2,
            ) from error
        if decoded != payload:
            raise KaizenDenied(
                "DENIED_PROVIDER_EVENT_INVALID",
                {
                    "field": "provider_payload",
                    "required_action": "exact hook bytes must decode to the supplied payload object",
                },
                exit_code=2,
            )
        return ingress, raw

    def _record_hook_decision(
        self,
        payload: dict[str, Any],
        response: dict[str, Any],
        *,
        hook_exact: tuple[str, bytes] | None = None,
    ) -> dict[str, Any]:
        """Record decision delivery; exact-byte callers require durable capture before response."""
        try:
            normalized = dict(payload)
            normalized["hook_event_name"] = str(
                response.get("hook_event_name") or payload.get("hook_event_name") or ""
            )
            result = self._record_observed_payload(
                normalized, response=response, hook_exact=hook_exact,
            )
            if hook_exact is not None and result.get("recorded") is not True:
                raise KaizenDenied(
                    "DENIED_PROVIDER_IO_PERSISTENCE",
                    {
                        "required_action": "retry the exact hook delivery after provider capture is available",
                    },
                    exit_code=2,
                )
            return result
        except Exception as error:  # noqa: BLE001 -- legacy callers remain best-effort
            self.log(f"hook decision record failed: {type(error).__name__}")
            if hook_exact is not None:
                raise
            return {"recorded": False, "code": "OBSERVED_RECORD_FAILED"}

