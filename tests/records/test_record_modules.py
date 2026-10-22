"""Focused catalog, blocker, and help checks for extracted records responsibilities."""

import importlib
import importlib.util
import sys
import unittest
from dataclasses import replace
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db, plan_aggregate_records as plans, model_catalog_records as models
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.adapt import blocker_records as blockers
from kaizen_components import blocker_support
from kaizen_components import schemas
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import contract, leaf_inputs, parser
import kaizen_components.savmi.input_types as savmi_input_types


class RecordModuleChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           models,
                           blockers,
                           blocker_support,
                       )
        self.addCleanup(self.fixture.close)

    def test_catalog_round_trips_hosts_and_models(self):
        payload = {"host_kind": "runtime", "access_type": "external", "name": "fixture"}
        host = models.create_model_host(payload)
        self.assertEqual(models.inspect_model_host(host["id"])["record"]["name"], "fixture")
        payload = {"model_host_id": host["id"], "name": "fixture"}
        model = models.create_model(payload)
        self.assertEqual(models.inspect_model(model["id"])["record"]["model_host_id"], host["id"])

    def test_blocker_helpers_retain_event_links(self):
        plan = scope_plan_authoring.create_plan(plan_payload())
        task = plans.inspect_plan(plan["id"])["record"]["tasks"][0]
        payload = {"task_revision_id": task["task_revision_id"], "category": "dependency",
                   "title": "Fixture blocker", "summary": "Fixture dependency is absent."}
        opened = blockers.open_blocker(payload)
        read = blockers.read_blocker(opened["id"])
        self.assertEqual(read["status"], "OK")
        self.assertFalse(blocker_support.classify_automatic_blocker("future_dependency")["qualified"])

    def test_declared_input_contracts_name_real_leaves(self):
        for key in leaf_inputs.LEAF_INPUTS:
            self.assertIn(key, contract.LEAVES)

    def test_payload_flags_follow_the_declared_fields(self):
        """A payload flag and a declared field are one fact, asserted in both directions.

        A leaf carrying a payload flag while naming no field offers a payload the help cannot
        describe and the handler does not read. A leaf naming fields while carrying no flag
        describes a payload no caller can pass. Active leaf declarations are checked against
        their fields during assembly; this independently verifies the resulting surface.
        Disabled nouns publish only globals while their future declarations are staged.
        """

        payload_flags = ("--input_json", "--set")
        for key, leaf in contract.LEAVES.items():
            if key[:2] in contract.UNDER_DEVELOPMENT_NOUNS:
                self.assertEqual(leaf.flags, contract.GLOBAL_BOOL_FLAGS)
                continue
            declared = leaf_inputs.LEAF_INPUTS.get(key)
            fields = () if declared is None else (*declared.required, *(declared.optional or ()))
            carries = any(flag in leaf.flags for flag in payload_flags)
            self.assertEqual(bool(fields), carries, f"{' '.join(key)} declares {len(fields)} "
                                                    f"payload fields and carries={carries}")

    def test_declared_record_types_agree_with_their_schemas(self):
        """A leaf naming a record type declares every field that record type requires.

        One direction only. Leaves carry fields no schema knows, such as the retry key and the
        expected revision, so asserting the reverse would fail everywhere for no reason.
        """

        annotated = {key: declared for key, declared in leaf_inputs.LEAF_INPUTS.items()
                     if declared.record_type}
        self.assertTrue(annotated, "no leaf names the record type its write path validates")
        for key, declared in sorted(annotated.items()):
            leaf = " ".join(key)
            self.assertTrue(schemas.has_schema(declared.record_type),
                            f"{leaf} names {declared.record_type}, which is not a registered schema")
            required = {name for name, _ in declared.required}
            missing = sorted(set(schemas.get_schema(declared.record_type)["required"]) - required)
            self.assertEqual(missing, [], f"{leaf} writes {declared.record_type}, which requires "
                                          f"{missing} that the leaf does not require")

    def test_every_leaf_resolves_to_a_handler(self):
        """Every declared leaf reaches a handler, so no invocation answers an unexpected error.

        An area under development answers a typed denial before the dispatch is read, so it needs
        no handler and is excluded by the same declaration the dispatch itself reads.
        """

        for family in sorted({key[0] for key in contract.LEAVES}):
            module = importlib.import_module(f"kaizen_components.{family}.service")
            handlers = getattr(module, "AREA_HANDLERS", None)
            self.assertIsNotNone(handlers, f"{family}_service declares no dispatch map, so every "
                                           f"leaf in the family raises")
            for area, verb in sorted((k[1], k[2]) for k in contract.LEAVES if k[0] == family):
                if (family, area) in contract.UNDER_DEVELOPMENT_NOUNS:
                    continue
                self.assertIn(area, handlers, f"{family} {area} {verb} reaches no handler")


class SurfaceDeclarationChecks(unittest.TestCase):
    def test_identifier_flags_preserve_values_and_reject_invalid_arguments(self):
        for key, leaf in contract.LEAVES.items():
            if "--id" not in leaf.flags:
                continue
            with self.subTest(leaf=key):
                value = "records/content_store/cs_selected"
                self.assertEqual(parser.parse([*key, "--id", value]).options["--id"], value)
                for arguments, code in ((("--id",), "DENIED_FLAG_VALUE_REQUIRED"),
                                        (("--id", value, "--id", value), "DENIED_DUPLICATE_FLAG"),
                                        (("--undeclared", value), "DENIED_UNDECLARED_FLAG")):
                    with self.assertRaises(KaizenDenied) as denied:
                        parser.parse([*key, *arguments])
                    self.assertEqual(denied.exception.code, code)

    def test_active_payload_disagreement_is_rejected_in_both_directions(self):
        key = ("scope", "goal", "create")
        with patch.dict(leaf_inputs.LEAF_INPUTS, {key: savmi_input_types.LeafInputs()}):
            with self.assertRaisesRegex(ValueError, "Payload declaration mismatch: scope goal create"):
                contract._build_leaves()
        command = contract.SCOPE["goal"]["create"]
        with patch.dict(contract.SCOPE["goal"], {"create": replace(command, flags=())}):
            with self.assertRaisesRegex(ValueError, "Payload declaration mismatch: scope goal create"):
                contract._build_leaves()

    def test_disabled_partial_payload_declarations_do_not_change_published_leaves(self):
        fields = savmi_input_types.LeafInputs(optional=(("pending", "field.pending"),))
        cases = (("scope", "skill", "search"), ("improve", "irl", "search"))
        for key in cases:
            family, area, verb = key
            noun = contract._SURFACE[family][area]
            command = noun[verb]
            for flags, schema in (((), fields), (("--input_json",), fields),
                                  (("--input_json",), savmi_input_types.LeafInputs())):
                with self.subTest(key=key, flags=flags, fields=bool(schema.optional)):
                    with patch.dict(noun, {verb: replace(command, flags=flags)}), \
                            patch.dict(leaf_inputs.LEAF_INPUTS, {key: schema}):
                        self.assertEqual(contract._build_leaves(), contract.LEAVES)

    def test_explicit_skill_arguments_remain_hidden_until_the_noun_is_enabled(self):
        self.assertEqual(contract.SCOPE["skill"]["search"].flags,
                         ("--query", "--plan", "--limit"))
        self.assertEqual(contract.SCOPE["skill"]["return"].flags, ("--id",))
        for verb in ("search", "return"):
            leaf = contract.LEAVES[("scope", "skill", verb)]
            self.assertEqual((leaf.flags, leaf.effect, leaf.example),
                             (contract.GLOBAL_BOOL_FLAGS, "effect.none", "example.bare"))

    def test_set_membership_is_derived_when_a_family_declaration_changes(self):
        key = ("adapt", "plan", "complete")
        command = contract.ADAPT["plan"]["complete"]
        flags = tuple(flag for flag in command.flags if flag != "--set")
        name = "kaizen_components.savmi._contract_declaration_check"
        spec = importlib.util.spec_from_file_location(name, contract.__file__)
        rebuilt = importlib.util.module_from_spec(spec)
        with patch.dict(contract.ADAPT["plan"], {"complete": replace(command, flags=flags)}), \
                patch.dict(sys.modules, {name: rebuilt}):
            spec.loader.exec_module(rebuilt)
        self.assertEqual(rebuilt.SET_ADMITTED_LEAVES, contract.SET_ADMITTED_LEAVES - {key})
        self.assertNotIn("--set", rebuilt.LEAVES[key].flags)
        self.assertIn("--set", contract.LEAVES[key].flags)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.adapt.blocker_records",
        "kaizen_components.blocker_support",
        "kaizen_components.db",
        "kaizen_components.model_catalog_records",
        'kaizen_components.adapt.completion_authority', 'kaizen_components.adapt.plan_lifecycle', 'kaizen_components.plan_aggregate_records', 'kaizen_components.scope.plan_authoring',
        "kaizen_components.savmi.contract",
        "kaizen_components.savmi.leaf_inputs",
        "kaizen_components.schemas",
    ],
    "effect": "database",
}
