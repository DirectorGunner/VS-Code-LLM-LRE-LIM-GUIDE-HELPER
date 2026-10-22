"""Fresh daemon remedies localize without changing request or storage contracts."""

from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration.supervision import dispatch, session_requests
from kaizen_components.savmi import catalogue
from kaizen_components.session_protocol import SessionProtocolError


OPAQUE = "owner --ayuda ñ /upstream/value"


class DaemonRequestMessagesTest(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))
        self.requests = session_requests.SupervisorSessionRequestsPart()
        self.dispatch = dispatch.SupervisorDispatchPart()
        self.dispatch._fleet = None
        self.dispatch._my_node_id = Mock(return_value=None)
        self.dispatch._poll_dispatches = Mock(side_effect=AssertionError("unexpected dispatch effect"))

    def _cases(self):
        attach = self.dispatch._handle_attach
        poll = self.dispatch._handle_dispatch_poll
        orchestrate = self.dispatch._handle_orchestrate
        validate = self.requests
        return (
            (lambda: attach({}), "DENIED_FLEET_NOT_ACTIVE",
             "attach needs distribution on (a fleet node id)",
             "conectar requiere que la distribución esté activada (un ID de nodo de flota)"),
            (self._attach_missing, "DENIED_ATTACH_FIELDS_REQUIRED",
             "attach needs session_id, expected_owning_node, expected_node_epoch",
             "conectar requiere session_id, expected_owning_node, expected_node_epoch"),
            (lambda: poll({}), "DENIED_FLEET_NOT_ACTIVE",
             "distribution is off or fleet.db failed to open on this daemon",
             "la distribución está desactivada o no se pudo abrir fleet.db en este demonio"),
            (lambda: orchestrate({}), "DENIED_FLEET_NOT_ACTIVE",
             "distribution is off or fleet.db failed to open on this daemon",
             "la distribución está desactivada o no se pudo abrir fleet.db en este demonio"),
            (self._orchestrate_missing, "DENIED_ORCHESTRATE_FIELDS_REQUIRED",
             "orchestrate needs --scope and --task", "orquestar requiere --alcance y --tarea"),
            (lambda: validate._validate_artifact_refs({}), "OPAQUE_PROTOCOL_CODE",
             "correct or remove the invalid reference before retrying",
             "corrija o quite la referencia inválida antes de reintentar"),
            (lambda: validate._safe_session_title("Owner prompt", "Different title")[1],
             "DENIED_TITLE_INVALID", "omit title or send the daemon-canonical first-prompt title",
             "omita title o envíe el título canónico de la primera consigna calculado por el demonio"),
            (lambda: validate.validate_turn_request({}), "DENIED_AGENT_RUN_REQUIRED",
             "session/turn needs an agent_run_id", "session/turn requiere un agent_run_id"),
            (lambda: validate.validate_turn_request({"agent_run_id": "R", "prompt": " "}),
             "DENIED_PROMPT_INVALID", "session/turn needs a non-empty prompt",
             "session/turn requiere una consigna no vacía"),
            (lambda: validate._validate_client_request_id(" "), "DENIED_CLIENT_REQUEST_ID_INVALID",
             "client_request_id must be 1..128 ASCII id characters",
             "client_request_id debe contener entre 1 y 128 caracteres ASCII válidos para un ID"),
            (lambda: validate.validate_close_request({}), "DENIED_AGENT_RUN_REQUIRED",
             "session/close needs an agent_run_id", "session/close requiere un agent_run_id"),
            (lambda: validate.validate_list_request({"controller": OPAQUE}),
             "DENIED_LIST_CONTROLLER_INVALID",
             "controller must be kaizen_controlled or externally_controlled when present",
             "controller debe ser controlado_por_kaizen o controlado_externamente cuando se especifica"),
            (lambda: validate.validate_list_request({"limit": True}), "DENIED_LIST_LIMIT_INVALID",
             "limit must be an integer 1..1000 when present",
             "limit debe ser un entero entre 1 y 1000 cuando se especifica"),
        )

    def _attach_missing(self):
        self.dispatch._my_node_id.return_value = "N"
        return self.dispatch._handle_attach({})

    def _orchestrate_missing(self):
        self.dispatch._fleet = SimpleNamespace(node_id="N")
        return self.dispatch._handle_orchestrate({})

    def test_thirteen_producers_preserve_envelopes_and_switch_language(self):
        cases = self._cases()
        self.assertEqual(len(cases), 13)
        for producer, code, english, spanish in cases:
            observed = []
            for language, wording in (("english", english), ("spanish", spanish), ("english", english)):
                self.dispatch._fleet = None
                self.dispatch._my_node_id.return_value = None
                with self.subTest(code=code, language=language, english=english), \
                        catalogue.using_language(language), \
                        patch.object(session_requests, "validate_image_refs",
                                     side_effect=SessionProtocolError("OPAQUE_PROTOCOL_CODE", OPAQUE)):
                    result = producer()
                    self.assertEqual(result["status"], "DENIED")
                    self.assertEqual(result["code"], code)
                    self.assertEqual(result["required_action"], wording)
                    observed.append({key: value for key, value in result.items() if key != "required_action"})
            self.assertEqual(observed[0], observed[1])
            self.assertEqual(observed[0], observed[2])
        self.dispatch._poll_dispatches.assert_not_called()

    def test_invalid_reference_keeps_opaque_field_and_stops_validation(self):
        args = {"attachments": [OPAQUE], "context_refs": [OPAQUE]}
        before = deepcopy(args)
        with catalogue.using_language("spanish"), \
                patch.object(session_requests, "validate_image_refs",
                             side_effect=SessionProtocolError("SOURCE_CODE", OPAQUE)), \
                patch.object(session_requests, "validate_context_refs") as context:
            result = self.requests._validate_artifact_refs(args)
        self.assertEqual(result["field"], OPAQUE)
        self.assertEqual(result["code"], "SOURCE_CODE")
        self.assertEqual(args, before)
        context.assert_not_called()

    def test_valid_requests_and_canonical_choices_remain_unchanged(self):
        args = {"agent_run_id": OPAQUE, "prompt": "  owner text ñ  ", "client_request_id": "ID._:-09"}
        before = deepcopy(args)
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                self.assertIsNone(self.requests.validate_turn_request(args))
                self.assertIsNone(self.requests.validate_close_request(args))
                for controller in (None, "kaizen_controlled", "externally_controlled"):
                    for limit in (None, 1, 1000):
                        self.assertIsNone(self.requests.validate_list_request({"controller": controller, "limit": limit}))
                self.assertIsNone(self.requests._validate_client_request_id(None))
                self.assertIsNone(self.requests._validate_client_request_id("a" * 128))
                self.assertEqual(self.requests._safe_session_title(" Owner  text ", None), ("Owner text", None))
        self.assertEqual(args, before)

    def test_request_guards_still_reject_invalid_values(self):
        with catalogue.using_language("spanish"):
            for limit in (False, True, 0, 1001, 1.0, "1"):
                self.assertEqual(self.requests.validate_list_request({"limit": limit})["code"], "DENIED_LIST_LIMIT_INVALID")
            for value in ("", "a" * 129, "ñ", "has space", 1):
                self.assertEqual(self.requests._validate_client_request_id(value)["code"], "DENIED_CLIENT_REQUEST_ID_INVALID")
            denied = self.requests.validate_list_request({"controller": "controlado_por_kaizen"})
            self.assertEqual(denied["controller"], "controlado_por_kaizen")
            with patch.object(self.requests, "_validate_artifact_refs") as refs:
                denied = self.requests.validate_turn_request({"agent_run_id": "R", "prompt": "P", "client_request_id": "ñ"})
                self.assertEqual(denied["code"], "DENIED_CLIENT_REQUEST_ID_INVALID")
                refs.assert_not_called()

    def test_title_redaction_and_stored_placeholders_remain_canonical(self):
        with catalogue.using_language("spanish"), \
                patch.object(session_requests, "assert_redacted", side_effect=KaizenDenied("REDACT", {})):
            self.assertEqual(self.requests._safe_session_title("Owner text", None), (None, None))
            title, denied = self.requests._safe_session_title("Owner text", "Owner text")
            self.assertIsNone(title)
            self.assertEqual(denied["code"], "DENIED_TITLE_INVALID")
        self.assertEqual(self.requests._CHAT_PLACEHOLDERS, {
            "DENIED_CHAT_MESSAGE_REDACTED": "[message omitted: redaction policy]",
            "DENIED_CHAT_MESSAGE_OVERSIZE": "[message omitted: exceeds 1 MiB limit]",
        })

    def test_attach_forwards_denials_and_errors_unchanged(self):
        args = {"session_id": OPAQUE, "expected_owning_node": "N", "expected_node_epoch": "4"}
        self.dispatch._my_node_id.return_value = "HERE"
        denied = KaizenDenied("UPSTREAM_CODE", {"message": OPAQUE, "required_action": OPAQUE})
        target = "kaizen_components.session_record_store.records_and_timeline.attach_session"
        with catalogue.using_language("spanish"), patch(target, side_effect=denied) as attach:
            self.assertEqual(self.dispatch._handle_attach(args), denied.payload())
        attach.assert_called_once_with(OPAQUE, new_owning_node="HERE", expected_owning_node="N", expected_node_epoch=4)
        with catalogue.using_language("spanish"), patch(target, side_effect=ValueError(OPAQUE)):
            self.assertEqual(self.dispatch._handle_attach(args),
                             {"status": "ERROR", "code": "ERROR_ATTACH", "message": paths.shown_error(ValueError(OPAQUE))})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.orchestration.supervision.dispatch",
                 "kaizen_components.orchestration.supervision.session_requests"],
}


if __name__ == "__main__":
    unittest.main()
