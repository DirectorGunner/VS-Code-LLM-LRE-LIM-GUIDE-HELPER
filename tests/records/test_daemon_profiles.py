"""Profile remedies localize while canonical capabilities and safety gates remain intact."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.orchestration.supervision import session_profile
from kaizen_components.savmi import catalogue
from kaizen_components.language_pack_data import read_topic
ENGLISH = read_topic('kaizen_components.orchestration', 'english', 'english_supervision_help')
SPANISH = read_topic('kaizen_components.orchestration', 'spanish', 'spanish_supervision_help')


MODEL = "opaque/model --ayuda ñ"
OPAQUE = "opaque provider detail --ayuda ñ"
CHOICES = {
    "english": {"plan": "plan", "ask": "ask", "agent": "agent", "full": "full",
                "none": "none", "subscription": "subscription", "api_key": "api-key"},
    "spanish": {"plan": "planificar", "ask": "preguntar", "agent": "agente", "full": "completo",
                "none": "ninguna", "subscription": "suscripción", "api_key": "clave-api"},
}
FORMATTED = {"permission_invalid", "local_auth_invalid", "vendor_auth_invalid", "full_confirmation"}


def capability(engine="codex"):
    model = {"id": MODEL, "reasoning_efforts": ["opaque_effort"], "availability": {"state": "available"},
             "capabilities": ["completion"], "compatibility": "chat"}
    result = {"id": engine, "drivable": True, "default_model": MODEL, "models": [model],
              "permission_modes": ["plan", "ask", "agent", "full"], "auth_modes": ["subscription", "api-key"]}
    if engine == "local_llm":
        result.update(default_platform="ollama", auth_modes=["none"], platforms=[{
            "id": "ollama", "availability": {"state": "available"}, "models": [deepcopy(model)],
            "_endpoint_config_hash": "H",
        }])
    return result


class DaemonProfileMessagesTest(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))
        self.enterContext(patch.dict(session_profile.os.environ, {"KAIZEN_LLM_MODEL": ""}))
        self.subject = session_profile.SupervisorSessionProfilePart()
        self.subject._capability_for_engine = Mock(return_value=capability())

    def check(self, call, key, code, *, field="required_action"):
        observed = []
        for language, pack in (("english", ENGLISH), ("spanish", SPANISH), ("english", ENGLISH)):
            expected = pack["daemon.profile." + key]
            if key in FORMATTED:
                values = dict(CHOICES[language])
                if key == "full_confirmation":
                    values["full"] = values["full"].capitalize()
                expected = expected.format(**values)
            with self.subTest(key=key, language=language), catalogue.using_language(language):
                value = call()
                self.assertEqual(value["status"], "DENIED")
                self.assertEqual(value["code"], code)
                self.assertEqual(value[field], expected)
                observed.append({name: item for name, item in value.items() if name not in {"message", "required_action"}})
        self.assertEqual(observed[0], observed[1])
        self.assertEqual(observed[0], observed[2])

    def test_all_five_engine_gate_wording_sites(self):
        gate = self.subject._gate_driven_engine
        with patch.object(session_profile, "_registered_engines", return_value=["codex", "claude", "local_llm"]):
            self.check(lambda: gate(OPAQUE), "engine_registered", "DENIED_UNKNOWN_ENGINE")
            self.check(lambda: gate("claude"), "claude_target", "DENIED_PROVIDER_TARGET_REQUIRED")
            self.subject._capability_for_engine.return_value = None
            self.check(lambda: gate("codex"), "engine_refresh", "DENIED_ENGINE_UNAVAILABLE")
            self.subject._capability_for_engine.return_value = {"drivable": False, "availability": {}}
            self.check(lambda: gate("codex"), "engine_unsafe", "DENIED_ENGINE_UNAVAILABLE", field="message")
            self.check(lambda: gate("codex"), "engine_availability", "DENIED_ENGINE_UNAVAILABLE")
            self.subject._capability_for_engine.return_value = {
                "drivable": False, "availability": {"code": "UPSTREAM_CODE", "message": OPAQUE}}
            with catalogue.using_language("spanish"):
                self.assertEqual(gate("codex")["message"], OPAQUE)
                self.assertEqual(gate("codex")["code"], "UPSTREAM_CODE")
                self.assertIsNone(gate("local_llm"))
                self.assertIsNone(gate("claude", provider_target={"drivable": True}))
            self.subject._capability_for_engine.return_value = {"drivable": True}
            self.assertIsNone(gate("codex"))

    def test_all_five_argument_remedies_and_numeric_guards(self):
        validate = self.subject._validate_driven_args
        cases = (
            ((" ", MODEL, 1, 1), "prompt_invalid", "DENIED_PROMPT_INVALID"),
            (("P", " model ", 1, 1), "model_invalid", "DENIED_MODEL_INVALID"),
            (("P", MODEL, True, 1), "turns_invalid", "DENIED_MAX_TURNS_INVALID"),
            (("P", MODEL, 1, True), "timeout_invalid", "DENIED_APPROVAL_TIMEOUT_INVALID"),
            (("P", MODEL, 1, float("nan")), "timeout_invalid", "DENIED_APPROVAL_TIMEOUT_INVALID"),
        )
        for args, key, code in cases:
            self.check(lambda: validate(*args), key, code)
        with catalogue.using_language("spanish"):
            for timeout in (float("inf"), -1, 0, "1", False):
                self.assertEqual(validate("P", MODEL, 1, timeout)["code"], "DENIED_APPROVAL_TIMEOUT_INVALID")
            for turns in (False, 0, 1.5, "1"):
                self.assertEqual(validate("P", MODEL, turns, 1)["code"], "DENIED_MAX_TURNS_INVALID")
            self.assertIsNone(validate("P", MODEL, None, None))
            self.assertIsNone(validate("P", MODEL, 1, 0.1))

    def test_all_five_workspace_remedies_without_filesystem_effects(self):
        self.subject.workspace_root = "WORKSPACE"
        self.subject.repo_root = "REPOSITORY"
        validate = self.subject._validate_session_workspace_root
        with patch.object(session_profile, "shown_path", return_value="$WORKSPACE"), \
                patch.object(session_profile, "Path") as path:
            self.check(lambda: validate(None), "workspace_required", "DENIED_WORKSPACE_ROOT_REQUIRED")
            self.check(lambda: validate(" invalid "), "workspace_invalid", "DENIED_WORKSPACE_ROOT_INVALID")
            path.return_value.is_absolute.return_value = False
            self.check(lambda: validate("relative"), "workspace_invalid", "DENIED_WORKSPACE_ROOT_INVALID")
            path.return_value.is_absolute.return_value = True
            path.return_value.resolve.side_effect = OSError(OPAQUE)
            self.check(lambda: validate("absolute"), "workspace_invalid", "DENIED_WORKSPACE_ROOT_INVALID")
            path.return_value.resolve.side_effect = None
            requested = path.return_value.resolve.return_value
            requested.is_dir.return_value = False
            self.check(lambda: validate("absolute"), "workspace_mismatch", "DENIED_WORKSPACE_ROOT_MISMATCH")
            requested.is_dir.return_value = True
            requested.__str__.return_value = "WORKSPACE"
            self.assertIsNone(validate("absolute"))
            self.subject.repo_root = self.subject.workspace_root
            self.assertIsNone(validate(None))

    def _profile_cases(self):
        local = capability("local_llm")
        unavailable_platform = deepcopy(local)
        unavailable_platform["platforms"][0]["availability"]["state"] = "unavailable"
        unavailable_model = deepcopy(local)
        unavailable_model["platforms"][0]["models"][0]["availability"] = {"state": "unavailable", "code": "DENIED_SOURCE_MODEL"}
        no_completion = deepcopy(local)
        no_completion["platforms"][0]["models"][0]["capabilities"] = []
        no_permission = capability()
        no_permission["permission_modes"] = []
        no_auth = capability("claude")
        no_auth["auth_modes"] = []
        return (
            ("profile_object", "DENIED_PROFILE_INVALID", "codex", 1, None, None, True),
            ("profile_fields", "DENIED_PROFILE_FIELD_UNKNOWN", "codex", {OPAQUE: True}, None, None, True),
            ("profile_model_invalid", "DENIED_MODEL_INVALID", "codex", {"model": " model "}, None, None, True),
            ("model_invalid", "DENIED_MODEL_INVALID", "codex", {}, " model ", None, True),
            ("model_conflict", "DENIED_MODEL_CONFLICT", "codex", {"model": MODEL}, "other", None, True),
            ("platform_unsupported", "DENIED_PROFILE_UNSUPPORTED", "codex", {"platform": "ollama"}, None, None, True),
            ("platform_exact", "DENIED_PLATFORM_UNKNOWN", "local_llm", {"platform": " "}, None, local, True),
            ("platform_refresh", "DENIED_PLATFORM_UNKNOWN", "local_llm", {"platform": "unknown"}, None, local, True),
            ("platform_repair_refresh", "DENIED_PLATFORM_UNAVAILABLE", "local_llm", {}, None, unavailable_platform, True),
            ("local_model_required", "DENIED_MODEL_REQUIRED", "local_llm", {}, None, local, True),
            ("vendor_model_required", "DENIED_MODEL_REQUIRED", "claude", {}, None, None, True),
            ("permission_invalid", "DENIED_PERMISSION_MODE_INVALID", "codex", {"permission_mode": "invalid"}, None, None, True),
            ("permission_advertised", "DENIED_PROFILE_UNSUPPORTED", "codex", {}, None, no_permission, True),
            ("effort_string", "DENIED_PROFILE_UNSUPPORTED", "codex", {"reasoning_effort": 1}, None, None, True),
            ("local_model_refresh", "DENIED_MODEL_UNAVAILABLE", "local_llm", {"model": "unknown"}, None, local, True),
            ("model_location", "DENIED_SOURCE_MODEL", "local_llm", {"model": MODEL}, None, unavailable_model, True),
            ("vendor_model_refresh", "DENIED_MODEL_UNAVAILABLE", "codex", {"model": "unknown"}, None, None, True),
            ("effort_advertised", "DENIED_EFFORT_UNSUPPORTED", "codex", {"reasoning_effort": "unknown"}, None, None, True),
            ("completion_required", "DENIED_MODEL_CAPABILITY_UNAVAILABLE", "local_llm", {"model": MODEL}, None, no_completion, True),
            ("local_auth_invalid", "DENIED_AUTH_MODE_INVALID", "local_llm", {"model": MODEL, "auth_mode": "api-key"}, None, local, True),
            ("claude_auth_identity", "DENIED_AUTH_MODE_MISMATCH", "claude", {"model": MODEL, "auth_mode": "api-key"}, None, None, True),
            ("claude_auth_required", "DENIED_AUTH_UNAVAILABLE", "claude", {"model": MODEL}, None, no_auth, True),
            ("vendor_auth_invalid", "DENIED_PROFILE_UNSUPPORTED", "codex", {"auth_mode": "none"}, None, None, True),
            ("full_confirmation", "DENIED_FULL_CONFIRMATION_REQUIRED", "codex", {"permission_mode": "full"}, None, None, False),
        )

    def test_all_twenty_four_profile_remedies_and_unchanged_inputs(self):
        cases = self._profile_cases()
        self.assertEqual(len(cases), 24)
        for key, code, engine, profile, legacy, supplied_capability, full in cases:
            before = deepcopy((profile, supplied_capability))
            current = supplied_capability if supplied_capability is not None else capability(engine)
            self.check(lambda: self.subject._validate_profile(engine, legacy, profile, full, capability_override=current), key, code)
            self.assertEqual((profile, supplied_capability), before)

    def _local_call(self, case):
        profile = {"platform": "ollama", "model": MODEL, "endpoint_config_hash": "H"}
        options = {"refresh_catalog": False}
        binding = SimpleNamespace(endpoint_config_hash="H", base_url=OPAQUE, api_key=OPAQUE)
        descriptor = {"_endpoint_config_hash": "H", "availability": {"state": "available"}, "models": [{"id": MODEL}]}
        self.subject._adapter_factory = object()
        self.subject._local_platform_binding = Mock(return_value=binding)
        self.subject._local_platform_descriptor = Mock(return_value=descriptor)
        self.subject._capability_for_engine.return_value = {"platforms": [{"id": "ollama", **descriptor}]}
        if case == "platform":
            profile["platform"] = "unknown"
        elif case == "model":
            profile["model"] = None
        elif case == "hash":
            profile["endpoint_config_hash"] = None
            options["require_persisted_hash"] = True
        elif case.startswith("transformers"):
            profile["platform"] = "transformers"
        elif case == "binding":
            self.subject._local_platform_binding.return_value = None
        elif case == "binding_hash":
            profile["endpoint_config_hash"] = "OTHER"
        elif case == "refresh_hash":
            options["refresh_catalog"] = True
            descriptor["_endpoint_config_hash"] = "OTHER"
        elif case == "refresh_model":
            options["refresh_catalog"] = True
            descriptor["models"] = []
        elif case == "persisted_model":
            options["require_persisted_hash"] = True
            self.subject._capability_for_engine.return_value = {"platforms": []}
        elif case == "provider":
            self.subject._adapter_factory = None
        transformer = {"provenance": {"catalog_root_hash": "H"}, "models": [{"id": MODEL}]}
        if case == "transformers_missing":
            transformer = {}
        elif case == "transformers_hash":
            profile["endpoint_config_hash"] = "OTHER"
        elif case == "transformers_provider":
            self.subject._adapter_factory = None
        with patch("kaizen_components.model_catalog.discover_target_descriptors", return_value={"transformers": transformer}), \
                patch("kaizen_components.model_catalog.model_is_available", return_value=True), \
                patch("kaizen_components.model_catalog.primary_model_location", return_value=OPAQUE), \
                patch("kaizen_components.orchestration.adapters.local_llm.default_chat_provider", side_effect=ValueError(OPAQUE)):
            return self.subject._prepare_local_provider(profile, **options)

    def test_all_twelve_local_binding_remedies(self):
        cases = (
            ("platform", "local_platform_restart", "DENIED_PLATFORM_UNKNOWN"),
            ("model", "local_model_restart", "DENIED_MODEL_UNAVAILABLE"),
            ("hash", "binding_restart", "DENIED_ENDPOINT_CHANGED"),
            ("transformers_missing", "model_location", "DENIED_MODEL_UNAVAILABLE"),
            ("transformers_hash", "catalog_reconcile", "DENIED_ENDPOINT_CHANGED"),
            ("transformers_provider", "transformers_repair", "DENIED_PLATFORM_UNAVAILABLE"),
            ("binding", "endpoint_restore", "DENIED_ENDPOINT_CHANGED"),
            ("binding_hash", "endpoint_restore", "DENIED_ENDPOINT_CHANGED"),
            ("refresh_hash", "endpoint_restore", "DENIED_ENDPOINT_CHANGED"),
            ("refresh_model", "model_restore", "DENIED_MODEL_UNAVAILABLE"),
            ("persisted_model", "model_restore", "DENIED_MODEL_UNAVAILABLE"),
            ("provider", "platform_repair", "DENIED_PLATFORM_UNAVAILABLE"),
        )
        self.assertEqual(len(cases), 12)
        for case, key, code in cases:
            self.check(lambda: self._local_call(case), key, code)

    def test_success_profiles_defaults_and_fresh_full_confirmation_remain_canonical(self):
        expected = None
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                result = self.subject._validate_profile("codex", None, {}, False, capability_override=capability())
                self.assertEqual(result["model"], MODEL)
                self.assertEqual(result["permission_mode"], "plan")
                self.assertEqual(result["auth_mode"], "subscription")
                self.assertIsNone(result["reasoning_effort"])
                if expected is not None:
                    self.assertEqual(result, expected)
                expected = result
                for full_opt_in in (False, 1, "true", None):
                    denied = self.subject._validate_profile("codex", None, {"permission_mode": "full"}, full_opt_in,
                                                            capability_override=capability())
                    self.assertEqual(denied["code"], "DENIED_FULL_CONFIRMATION_REQUIRED")
                full = self.subject._validate_profile("codex", None, {"permission_mode": "full"}, True,
                                                      capability_override=capability())
                self.assertEqual(full["permission_mode"], "full")
                local = self.subject._validate_profile("local_llm", None, {"model": MODEL}, False,
                                                       capability_override=capability("local_llm"))
                self.assertEqual(local["auth_mode"], "none")
                self.assertEqual(local["endpoint_config_hash"], "H")
                self.assertTrue(local["backend_flags"]["completion"])
                self.assertNotIn("endpoint_config_hash", self.subject._public_effective_profile(local))
                denied = self.subject._validate_profile("codex", None, {"permission_mode": "completo"}, True,
                                                        capability_override=capability())
                self.assertEqual(denied["permission_mode"], "completo")
        self.assertEqual(self.subject._PROFILE_FIELDS, ("model", "platform", "reasoning_effort", "permission_mode", "auth_mode"))

    def test_valid_binding_preserves_identity_and_never_constructs_provider_when_injected(self):
        binding = SimpleNamespace(endpoint_config_hash="H", base_url=OPAQUE, api_key=OPAQUE)
        self.subject._adapter_factory = object()
        self.subject._local_platform_binding = Mock(return_value=binding)
        profile = {"platform": "ollama", "model": MODEL, "endpoint_config_hash": "H"}
        before = deepcopy(profile)
        with catalogue.using_language("spanish"), \
                patch("kaizen_components.orchestration.adapters.local_llm.default_chat_provider") as provider:
            result = self.subject._prepare_local_provider(profile, refresh_catalog=False)
        self.assertEqual(result, {"status": "OK", "platform": "ollama", "model": MODEL,
                                  "endpoint_config_hash": "H", "provider": None})
        self.assertEqual(profile, before)
        provider.assert_not_called()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.orchestration.supervision.session_profile"],
}


if __name__ == "__main__":
    unittest.main()
