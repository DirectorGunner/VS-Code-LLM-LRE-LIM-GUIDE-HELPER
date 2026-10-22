"""Only matching published machine revisions enter the local model context."""

from types import SimpleNamespace
from unittest.mock import patch
import unittest

from records_fixture import RecordsFixture
from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_drafts, machine_rule_runtime
from kaizen_components.doctrine.machine_rule_sources import MACHINE_RULE_NAMESPACE, MachineSources
from kaizen_components.orchestration.adapters.local_llm import LocalLLMAdapter
from kaizen_components.orchestration.policy import PolicyEngine
from kaizen_components.orchestration.policy_snapshots.paths_and_snapshots import build_policy_snapshot
from kaizen_components.orchestration.supervision.adapter_lifecycle import SupervisorAdapterLifecyclePart
from tests.test_portable_metadata import metadata


class MachineRuntimeChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(item_drafts, machine_rule_runtime)
        self.addCleanup(self.fixture.close)
        self.body = "Private **machine** instruction.\r\n\r\n- Preserve this exact block.\r\n"
        self.record = item_drafts.save_draft({"request_id": "machine", "body": self.body,
            "metadata": {"categories": ["all"], "protection": {"kind": "protected-path", "prefixes": ["D:/Protected"]}},
            "placement": {"document_id": "machine", "display_id": "M-1", "order": 1}},
            kind="rule", namespace_id=MACHINE_RULE_NAMESPACE, audience="machine")["revision"]
        self.fixture.execute("UPDATE doctrine_entity SET published_revision_id=? WHERE id=?",
                             (self.record["id"], self.record["entity_id"]))
        self.fixture.db.commit()
        packet = SimpleNamespace(entity_id=self.record["entity_id"], revision_id=self.record["id"], body=self.body,
                                  fields={"revision_sha256": self.record["revision_sha256"]})
        document = SimpleNamespace(path="user/files/machine_rules/machine_rules.md", packets=(packet,),
            metadata=metadata(document_id="machine", scope="machine", machine_id="a" * 64))
        self.sources = MachineSources("matched", (document,))
        self.enterContext(patch.object(machine_rule_runtime, "read_machine_sources", return_value=self.sources))

    def test_local_prompt_keeps_exact_published_body_and_installation_navigation_in_the_shown_form(self):
        installation = paths.TOOL_ROOT / "work" / "installed-agent-kaizen"
        selected = machine_rule_runtime.machine_context_for_session(installation_root=installation)
        self.assertIn(self.body, selected)
        self.assertIn(f"(<{paths.shown_path(installation / 'user/files/machine_rules/machine_rules.md')}>)", selected)
        self.assertIn("(<work/installed-agent-kaizen/user/files/machine_rules/machine_rules.md>)", selected)
        adapter = LocalLLMAdapter(PolicyEngine(protected_paths=[], rules=[]), machine_rules_context=selected)
        prompt = adapter._system_prompt()
        self.assertIn(self.body, prompt)
        self.assertNotIn("a" * 64, prompt)
        self.assertEqual(adapter._system_prompt(), prompt)

    def test_unpublished_draft_is_not_substituted_and_missing_publication_refuses(self):
        item_drafts.save_draft({"request_id": "later", "entity_id": self.record["entity_id"],
            "expected_revision_id": self.record["id"], "body": "Unapproved different text",
            "metadata": self.record["metadata"], "placement": self.record["placement"]},
            kind="rule", namespace_id=MACHINE_RULE_NAMESPACE, audience="machine")
        self.assertIn(self.body, machine_rule_runtime.machine_context_for_session())
        self.fixture.execute("UPDATE doctrine_entity SET published_revision_id=NULL")
        self.fixture.db.commit()
        with self.assertRaises(KaizenDenied):
            machine_rule_runtime.machine_context_for_session()

    def test_typed_prefix_reader_uses_the_same_published_selection(self):
        self.assertEqual(machine_rule_runtime.load_machine_protected_paths(), ["d:\\protected"])

    def test_machine_reads_use_the_installation_database(self):
        reader = machine_rule_runtime.read_retry
        with patch.object(machine_rule_runtime, "read_retry", wraps=reader) as wrapped:
            machine_rule_runtime.machine_context_for_session()
            machine_rule_runtime.load_machine_protected_paths()
        for call in wrapped.call_args_list:
            self.assertEqual(call.kwargs["database_path"], machine_rule_runtime.DB_ROOT / "kaizen.db")

    def test_pending_restrictions_remain_effective_until_retirement(self):
        with patch.object(machine_rule_runtime, "pending_protected_prefixes", return_value=["d:\\retained"]):
            with patch.object(machine_rule_runtime, "read_machine_sources") as sources:
                self.assertEqual(machine_rule_runtime.load_machine_protected_paths(), ["d:\\retained"])
        sources.assert_not_called()

    def test_supervisor_passes_frozen_context_only_to_production_local_adapter(self):
        class Harness(SupervisorAdapterLifecyclePart):
            workspace_root = None
            repo_root = "fixture_root"
            _adapter_factory = None
            policy = PolicyEngine(protected_paths=[], rules=[])
            log = staticmethod(lambda value: None)

            def _make_recorder(self, identity):
                return lambda event: None

        with patch("kaizen_components.orchestration.adapters.create_adapter") as factory:
            Harness()._build_driven_adapter("fixture_run", {"engine_name": "local_llm"})
        self.assertEqual(factory.call_args.args[0], "local_llm")
        self.assertIn(self.body, factory.call_args.kwargs["machine_rules_context"])

    def test_vendor_adapters_never_request_machine_context(self):
        class Harness(SupervisorAdapterLifecyclePart):
            workspace_root = None
            repo_root = "fixture_root"
            _adapter_factory = None
            log = staticmethod(lambda value: None)

            def _make_recorder(self, identity):
                return lambda event: None

            def _new_vendor_runtime(self, engine):
                return None, {"CODEX_HOME": "fixture_vendor_state"}

        snapshot = build_policy_snapshot("codex", "ask", None, [], [], protected_paths=[], vendor_config_paths=[])
        with patch.object(machine_rule_runtime, "machine_context_for_session", side_effect=AssertionError("private context read")):
            for engine in ("codex", "claude"):
                with self.subTest(engine=engine), patch("kaizen_components.orchestration.adapters.create_adapter") as factory:
                    Harness()._build_driven_adapter("fixture_run", {"engine_name": engine}, snapshot=snapshot)
                    self.assertNotIn("machine_rules_context", factory.call_args.kwargs)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.machine_rule_runtime",
                 "kaizen_components.orchestration.adapters.local_llm_runtime.session",
                 "kaizen_components.orchestration.supervision.adapter_lifecycle"],
}
