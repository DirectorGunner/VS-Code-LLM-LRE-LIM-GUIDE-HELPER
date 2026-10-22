"""The model sees each span by a short alias, s<ordinal>, in the units, the response contract and the repair
evidence, and its answer is decoded back to the span ids before validation, so a cheaper model that cannot copy a
64-hex digest is no longer refused whole; an unknown alias and a corrupt digest are still refused, and a full id
copied right is still accepted. Proved on the unit runners' fixture campaign with a stand-in transport."""

from copy import deepcopy
import re
import unittest
from unittest.mock import Mock

from kaizen_components.reprose_engine.runners import claude_runner, codex_runner
from kaizen_components.reprose_engine.runners.authoring_contract import prompt_text, repair_text
from kaizen_components.reprose_engine.runners.unit_requests import (
    alias_map, alias_of, aliased, decode_response, expand_defects, validate_response)
from tests.reprose import test_unit_runners as units

DIGEST = re.compile(r"span-\d+-[0-9a-f]{64}")


def fixture():
    """The unit runners' fixture campaign: a packet of four editable spans, their good patches and a runner maker."""

    case = units.UnitRunnerTests("test_both_adapters_file_and_span_modes_use_identical_unit_contract")
    case.setUp()
    return case


class SpanAliasTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture()
        self.addCleanup(self.fixture.doCleanups)
        self.packet = self.fixture.packet
        self.good = self.fixture.good
        self.aliases = alias_map(self.packet)

    def answered(self, patches):
        """Patches as the model writes them, by alias."""

        return [{"span_id": self.aliases[patch["span_id"]], "replacement_text": patch["replacement_text"]}
                for patch in patches]

    def test_an_engine_id_gets_its_ordinal_and_another_form_stays_itself(self):
        span_id = self.packet["spans"][0]["span_id"]
        self.assertRegex(span_id, DIGEST)
        self.assertEqual(alias_of(span_id), "s" + str(int(span_id.split("-")[1])))
        self.assertEqual(alias_of("editable"), "editable")
        self.assertEqual(sorted(self.aliases), sorted(span["span_id"] for span in self.packet["spans"]))
        self.assertEqual(len(set(self.aliases.values())), len(self.aliases))
        self.assertTrue(all(DIGEST.search(alias) is None for alias in self.aliases.values()))
        first, second = "span-000001-" + "a" * 64, "span-000001-" + "b" * 64
        shared = {"spans": [{"span_id": first}, {"span_id": second}]}
        self.assertEqual(alias_map(shared), {first: first, second: second})
        self.assertEqual(aliased({"a": [first, "x " + first + " y", 7]}, {first: "s1"}), {"a": ["s1", "x s1 y", 7]})

    def test_the_request_and_the_repair_request_show_aliases_and_no_digest(self):
        request = prompt_text(self.packet)
        self.assertIsNone(DIGEST.search(request))
        for alias in self.aliases.values():
            self.assertIn('"span_id": "' + alias + '"', request)
        contract = request[request.index('"ordered_span_ids"'):]
        positions = [contract.index('"' + self.aliases[span["span_id"]] + '"') for span in self.packet["spans"]]
        self.assertEqual(positions, sorted(positions))
        target = self.packet["spans"][1]["span_id"]
        defect = {"span": self.packet["spans"][1], "reasons": ["test"], "guidance": [],
                  "findings": [{"span_id": target, "code": "X", "message": "see " + target}],
                  "previous_replacement": "prior"}
        repair = repair_text(self.packet, expand_defects(self.packet, [defect]))
        self.assertIsNone(DIGEST.search(repair))
        self.assertIn("see " + self.aliases[target], repair)
        self.assertIn('"span_id": "' + self.aliases[target] + '"', repair)

    def test_decode_maps_aliases_to_ids_keeps_a_full_id_and_leaves_the_unknown_to_be_refused(self):
        self.assertEqual(decode_response(self.answered(self.good), self.packet), self.good)
        self.assertEqual(decode_response(self.good, self.packet), self.good)
        corrupt = deepcopy(self.good)
        corrupt[0]["span_id"] = corrupt[0]["span_id"][:-3]
        decoded = decode_response(corrupt, self.packet)
        self.assertEqual(decoded[0]["span_id"], corrupt[0]["span_id"])
        with self.assertRaisesRegex(ValueError, "unexpected"):
            validate_response(decoded, self.packet["spans"], complete=True)
        unknown = [{"span_id": "s999", "replacement_text": "x"}]
        self.assertEqual(decode_response(unknown, self.packet), unknown)
        with self.assertRaisesRegex(ValueError, "unexpected"):
            validate_response(decode_response(self.answered(self.good) + unknown, self.packet),
                              self.packet["spans"])
        self.assertEqual(decode_response("not a list", self.packet), "not a list")
        self.assertEqual(decode_response([7, {"replacement_text": "x"}], self.packet), [7, {"replacement_text": "x"}])

    def test_a_runner_accepts_an_answer_written_with_aliases_in_both_modes(self):
        answered = self.answered(self.good)
        for provider in (claude_runner.ClaudeRunner, codex_runner.CodexRunner):
            for mode in ("file", "span"):
                with self.subTest(provider=provider.__name__, mode=mode):
                    runner = self.fixture.runner(provider, mode)
                    responses = [(answered, {})] if mode == "file" else [(answered[:2], {}), (answered[2:], {})]
                    runner._call.side_effect = responses
                    patches, totals = runner._solve(self.packet, "fixture", Mock())
                    self.assertEqual(patches, self.good)
                    self.assertEqual(totals["unresolved_spans"], 0)
                    for call in runner._call.call_args_list:
                        self.assertIsNone(DIGEST.search(call.args[0]))

    def test_a_repair_answer_written_with_aliases_is_kept(self):
        bad = deepcopy(self.good)
        bad[1]["replacement_text"] = self.packet["spans"][1]["text"]
        runner = self.fixture.runner(claude_runner.ClaudeRunner, "file")
        runner._call.side_effect = [(bad, {}), (self.answered(self.good[:2]), {})]
        patches, totals = runner._solve(self.packet, "fixture", Mock())
        self.assertEqual((patches, totals["repair_rounds"]), (self.good, 1))
        repair = runner._call.call_args_list[1].args[0]
        self.assertIsNone(DIGEST.search(repair))

    def test_a_corrupt_digest_in_a_runner_answer_is_still_refused(self):
        corrupt = deepcopy(self.good)
        corrupt[2]["span_id"] = corrupt[2]["span_id"][:-5] + "zzzzz"
        runner = self.fixture.runner(claude_runner.ClaudeRunner, "file")
        runner._call.return_value = (corrupt, {})
        with self.assertRaisesRegex(ValueError, "unexpected"):
            runner._solve(self.packet, "fixture", Mock())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.runners.unit_requests",
        "kaizen_components.reprose_engine.runners.claude_runner",
        "kaizen_components.reprose_engine.runners.unit_authoring",
        "kaizen_components.reprose_engine.runners.span_authoring",
    ],
}


if __name__ == "__main__":
    unittest.main()
