"""A decomposition reply owns only its request's sources and must provide the requested profile."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.model_contract",
    "kaizen_components.reprose_engine.conformance.provider",
    "kaizen_components.reprose_engine.conformance.model_requests"]}

import copy
import json
from types import SimpleNamespace
import unittest
from unittest import mock

from kaizen_components.reprose_engine.conformance import model_contract, provider
from kaizen_components.reprose_engine.conformance.contracts import Failure
from kaizen_components.reprose_engine.database import records
from tests.reprose import conformance_fixture as fx
from tests.reprose.test_conformance_provider import EMPTY, PROFILE

REQUEST = {"sources": [{"path": "references/owned.md", "units": [{"id": "u1"}, {"id": "u2"}]}],
           "profile": None}


class DecomposeScope(unittest.TestCase):
    def test_native_schema_limits_retirements_without_mutating_static_schema(self):
        before = copy.deepcopy(model_contract.SCHEMAS)
        schema = model_contract.response_schema("decompose", REQUEST)
        targets = schema["properties"]["retirements"]["items"]["properties"]["target"]["enum"]
        self.assertEqual(set(targets), {"references/owned.md", "u1", "u2"})
        self.assertEqual(schema["properties"]["profile"], {"type": "null"})
        self.assertEqual(model_contract.SCHEMAS, before)

    def test_profile_shape_follows_the_request(self):
        asked = {**REQUEST, "profile": {"today": "2026-10-21"}}
        with self.assertRaises(Failure):
            model_contract.answer("decompose", EMPTY, request=asked)
        value = {**EMPTY, "profile": copy.deepcopy(PROFILE)}
        self.assertEqual(model_contract.answer("decompose", value, request=asked)["profile"]["metadata"],
                         {"author": "Fixture"})
        with self.assertRaises(Failure):
            model_contract.answer("decompose", value, request=REQUEST)

    def test_foreign_target_is_refused_and_accounted_even_if_a_transport_returns_it(self):
        campaign = fx.Campaign(self, {"references/owned.md": "Retained source guidance.\n"})
        selected = SimpleNamespace(runner_model="fixture", runner_effort="medium", controller_model="fixture",
                                   controller_effort="medium")
        settings = SimpleNamespace(require_provider=mock.Mock(return_value=selected), call_timeout_seconds=2)
        seen = []

        def invoke(service, _text, saved):
            seen.append(json.loads(service.response_schema))
            saved.capture(b"{}", b"", 0)
            return ({**EMPTY, "retirements": [{"target": "references/foreign.md", "kind": "navigation",
                                               "reason": "Foreign batch navigation."}]},
                    {"input_tokens": 10, "output_tokens": 5})

        caller = provider.ModelCaller(campaign.pair.work_folder, campaign_id=campaign.campaign_id,
                                      controller_id="scope-test", provider="codex", settings=settings,
                                      database=campaign.database, invoke=invoke)
        caller.executable = "fixture"
        with self.assertRaises(Failure):
            caller.call("decompose", REQUEST)
        self.assertEqual(len(seen), 1)
        rows = records.calls(campaign.campaign_id, path=campaign.database)
        self.assertEqual([(row["outcome"], row["input_tokens"]) for row in rows], [("failed", 10)])
        local = {**EMPTY, "retirements": [{"target": "u1", "kind": "navigation", "reason": "Local navigation."}]}
        self.assertEqual(model_contract.answer("decompose", local, request=REQUEST), local)

    def test_every_batch_gets_product_root_membership(self):
        files = {"SKILL.md": "---\nname: fixture\ndescription: Use when reading the collection.\n---\n",
                 "product/SKILL.md": "---\nname: product\ndescription: Use when reading the product.\n---\n",
                 "product/references/guides/usage.md": "Read the product settings before using it.\n"}
        campaign = fx.Campaign(self, files)
        campaign.start()
        caller = fx.Scripted()
        campaign.drive(caller)
        requests = caller.requests("decompose")
        self.assertTrue(requests)
        for request in requests:
            self.assertEqual(request["product_roots"], ["product"])
            for source in request["sources"]:
                expected = "product" if source["path"].startswith("product/") else ""
                self.assertEqual(source["product_root"], expected)


if __name__ == "__main__":
    unittest.main()
