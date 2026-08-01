"""Static test mixins for session_drive."""

from __future__ import annotations

from tests._session_drive_support import (
    _DEAD_OLLAMA,
    _NO_VENDOR_BINARIES,
    mock,
    os,
)
class LocalPlatformProfileValidationTestPart1:
    @staticmethod
    def supervisor() -> Supervisor:
        from kaizen_components.orchestration.supervisor import Supervisor

        sup = object.__new__(Supervisor)
        sup._capability_for_engine = lambda _engine: {
            "default_platform": "ollama",
            "platforms": [
                {"id": "ollama", "availability": {"state": "available"},
                 "models": [{"id": "ollama-model", "reasoning_efforts": ["none", "low", "medium", "high"],
                             "capabilities": ["completion", "thinking", "tools", "vision"]}],
                 "_endpoint_config_hash": "a" * 64},
                {"id": "openai_compatible", "availability": {"state": "available"},
                 "models": [{"id": "generic-model", "reasoning_efforts": [],
                             "capabilities": ["completion"]}],
                 "_endpoint_config_hash": "b" * 64},
            ],
            "permission_modes": ["plan", "ask", "agent", "full"],
        }
        return sup

    def test_legacy_absence_defaults_ollama_and_generic_requires_its_exact_model(self) -> None:
        supervisor = self.supervisor()
        legacy = supervisor._validate_profile("local_llm", "ollama-model", None, False)
        generic = supervisor._validate_profile(
            "local_llm", None, {"platform": "openai_compatible", "model": "generic-model"}, False,
        )
        crossed = supervisor._validate_profile(
            "local_llm", None, {"platform": "openai_compatible", "model": "ollama-model"}, False,
        )
        unknown = supervisor._validate_profile(
            "local_llm", None, {"platform": "named-product", "model": "generic-model"}, False,
        )

        self.assertEqual(legacy["platform"], "ollama")
        self.assertEqual(generic["platform"], "openai_compatible")
        self.assertEqual(generic["model"], "generic-model")
        self.assertEqual(legacy["backend_flags"], {
            "completion": True, "thinking": True, "tools": True, "vision": True,
        })
        self.assertEqual(crossed["code"], "DENIED_MODEL_UNAVAILABLE")
        self.assertEqual(unknown["code"], "DENIED_PLATFORM_UNKNOWN")

    def test_qwen_thinking_effort_is_accepted_only_from_its_advertised_list(self) -> None:
        accepted = self.supervisor()._validate_profile(
            "local_llm", None,
            {"platform": "ollama", "model": "ollama-model", "reasoning_effort": "high"},
            False,
        )
        denied = self.supervisor()._validate_profile(
            "local_llm", None,
            {"platform": "ollama", "model": "ollama-model", "reasoning_effort": "extreme"},
            False,
        )
        self.assertEqual(accepted["reasoning_effort"], "high")
        self.assertEqual(denied["code"], "DENIED_EFFORT_UNSUPPORTED")

    def test_legacy_model_environment_never_selects_a_generic_model(self) -> None:
        with mock.patch.dict(os.environ, {"KAIZEN_LLM_MODEL": "ollama-model"}, clear=False):
            result = self.supervisor()._validate_profile(
                "local_llm", None, {"platform": "openai_compatible"}, False,
            )
        self.assertEqual(result["code"], "DENIED_MODEL_REQUIRED")

class LocalPlatformSessionListProjectionTestPart1:
    def test_generic_platform_survives_reload_projection_without_private_hash(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('done')]), generic_models=['generic-model'])\n"
            "start = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'hi',\n"
            "    'profile': {'platform': 'openai_compatible', 'model': 'generic-model'}}})\n"
            "rid = start['agent_run_id']\n"
            "wait_terminal(sup, rid)\n"
            "listed = sup._handle_control({'op': 'session/list', 'args': {'controller': 'driven'}})\n"
            "sup.shutdown()\n"
            "session = listed['sessions'][0]\n"
            "run = session['runs'][-1]\n"
            "out = {'status': start['status'], 'session_profile': session['profile'],\n"
            "       'run_profile': run['profile'], 'serialized': json.dumps(listed)}\n",
            env={
                **_DEAD_OLLAMA,
                "KAIZEN_OPENAI_COMPAT_BASE_URL": "http://127.0.0.1:2/v1",
                "KAIZEN_OPENAI_COMPAT_API_KEY": "fixture-secret",
            },
        )
        self.assertEqual(out["status"], "OK")
        self.assertEqual(out["session_profile"]["platform"], "openai_compatible")
        self.assertEqual(out["run_profile"]["platform"], "openai_compatible")
        self.assertNotIn("endpoint_config_hash", out["serialized"])
        self.assertNotIn("fixture-secret", out["serialized"])

class FullOptInTestPart1:
    def test_full_without_opt_in_denied_zero_rows(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components import db\n"
            "def counts():\n"
            "    return (db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0])\n"
            "before = counts()\n"
            "resp = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x',\n"
            "    'profile': {'permission_mode': 'full'}}})\n"
            "after = counts()\n"
            "sup.shutdown()\n"
            "out = {'code': resp['code'], 'before': before, 'after': after}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["code"], "DENIED_FULL_CONFIRMATION_REQUIRED")
        self.assertEqual(out["before"], out["after"])  # zero rows on denial

class ProfileUnsupportedTestPart1:
    def test_unadvertised_reasoning_effort_on_local_llm_denied_zero_rows(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components import db\n"
            "def counts():\n"
            "    return (db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0])\n"
            "before = counts()\n"
            "resp = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x',\n"
            "    'profile': {'reasoning_effort': 'high'}}})\n"
            "after = counts()\n"
            "sup.shutdown()\n"
            "out = {'code': resp['code'], 'before': before, 'after': after}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["code"], "DENIED_EFFORT_UNSUPPORTED")
        self.assertEqual(out["before"], out["after"])

class ProfileUnknownFieldTestPart1:
    def test_unknown_profile_field_denied_zero_rows(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "from kaizen_components import db\n"
            "def counts():\n"
            "    return (db.fetch_one('SELECT COUNT(*) FROM agent_sessions')[0], db.fetch_one('SELECT COUNT(*) FROM agent_runs')[0])\n"
            "before = counts()\n"
            "resp = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x',\n"
            "    'profile': {'temperature': 0.5}}})\n"
            "after = counts()\n"
            "sup.shutdown()\n"
            "out = {'code': resp['code'], 'unknown': resp.get('unknown'), 'before': before, 'after': after}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["code"], "DENIED_PROFILE_FIELD_UNKNOWN")
        self.assertEqual(out["unknown"], ["temperature"])
        self.assertEqual(out["before"], out["after"])

class ModelConflictTestPart1:
    def test_legacy_model_vs_profile_model_conflict_denied(self) -> None:
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x',\n"
            "    'model': 'legacy-m', 'profile': {'model': 'profile-m'}}})\n"
            "# Matching legacy + profile model is NOT a conflict (same value).\n"
            "install_factory(sup, scripted_provider([final_reply('done')]), catalog_models=['same-m'])\n"
            "same = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x',\n"
            "    'model': 'same-m', 'profile': {'model': 'same-m'}}})\n"
            "wait_terminal(sup, same['agent_run_id'])\n"
            "sup.shutdown()\n"
            "out = {'code': resp['code'], 'same_status': same['status'], 'same_model': same['profile']['model']}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertEqual(out["code"], "DENIED_MODEL_CONFLICT")
        self.assertEqual(out["same_status"], "OK")
        self.assertEqual(out["same_model"], "same-m")

class EngineAliasTestPart1:
    def test_claude_cli_alias_normalizes_on_the_wire(self) -> None:
        # claude_cli is accepted as an INPUT alias (normalized to claude). The alias never appears as a
        # duplicate wire engine. Hermetic (_NO_VENDOR_BINARIES): the probe reports unavailable, so the
        # denial code is the exact missing-binary gate code and no vendor child can spawn.
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "resp = sup._handle_control({'op': 'session/start', 'args': {'engine': 'claude_cli', 'prompt': 'x'}})\n"
            "caps = sup._handle_control({'op': 'session/capabilities', 'args': {}})\n"
            "sup.shutdown()\n"
            "out = {'status': resp['status'], 'code': resp.get('code'), 'engine': resp.get('engine'), 'ids': [e['id'] for e in caps['engines']]}\n",
            env={**_DEAD_OLLAMA, **_NO_VENDOR_BINARIES},
        )
        self.assertEqual(out["status"], "DENIED")
        self.assertEqual(out["code"], "CAPABILITY_DISCOVERY_PENDING")
        self.assertEqual(out["engine"], "claude")  # normalized on the wire, never claude_cli
        self.assertNotIn("claude_cli", out["ids"])

class ProfileHashDiffersTestPart1:
    def test_profile_hash_differs_plan_vs_ask(self) -> None:
        # Two starts differing only in permission_mode (plan vs ask) produce distinct snapshot inputs, so
        # distinct profile_hashes (plan seeds designated roots + a different mode).
        out = self.drive(
            "sup = Supervisor(); sup.boot()\n"
            "install_factory(sup, scripted_provider([final_reply('a'), final_reply('b')]))\n"
            "plan = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x',\n"
            "    'profile': {'permission_mode': 'plan'}}})\n"
            "wait_terminal(sup, plan['agent_run_id'])\n"
            "ask = sup._handle_control({'op': 'session/start', 'args': {'engine': 'local_llm', 'prompt': 'x',\n"
            "    'profile': {'permission_mode': 'ask'}}})\n"
            "wait_terminal(sup, ask['agent_run_id'])\n"
            "sup.shutdown()\n"
            "out = {'plan': plan['profile_hash'], 'ask': ask['profile_hash']}\n",
            env=_DEAD_OLLAMA,
        )
        self.assertTrue(out["plan"])
        self.assertTrue(out["ask"])
        self.assertNotEqual(out["plan"], out["ask"])
