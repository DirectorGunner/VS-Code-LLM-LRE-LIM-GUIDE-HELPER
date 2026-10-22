"""Typed edits preserve exact authored fields and reject stale or conflicting writes."""

from pathlib import Path
import tempfile
import unittest

from records_fixture import RecordsFixture
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import item_authoring, item_drafts
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from tests.test_portable_metadata import metadata, marker


class ItemAuthoringChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(item_authoring, item_drafts)
        self.addCleanup(self.fixture.close)
        temporary = tempfile.TemporaryDirectory(prefix="item-authoring-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "docs").mkdir()
        self.config = SourceConfiguration("fixture", ("docs",))

    def context(self, kind="rule", **overrides):
        return {"kind": kind, "root": self.root, "path": "docs/items.md", "config": self.config,
                "document": metadata(kind="rules" if kind == "rule" else "definitions"), **overrides}

    def values(self, request="create", order=1, **overrides):
        return {"request_id": request, "body": "  **Exact é** e\u0301\r\n\r\n[link](https://example.invalid/a)\r\n ",
                "metadata": {"categories": ["docs"]},
                "placement": {"document_id": "widget_guidance", "display_id": f"R-{order}", "order": order}, **overrides}

    def create(self, payload=None, **context):
        return item_authoring.create_item(self.values() if payload is None else payload, **self.context(**context))

    def edit(self, first, request="edit", **fields):
        return item_authoring.edit_item({"request_id": request, "entity_id": first["entity_id"],
                                         "expected_revision_id": first["id"], **fields}, **self.context())

    def test_rule_and_definition_fields_round_trip_without_publication(self):
        values = self.values()
        first = self.create(values)["revision"]
        self.assertEqual(first["body"].encode(), values["body"].encode())
        definition = self.values("definition", 2, term="  Café e\u0301  ",
                                 metadata={"semantic_key": "widget", "category": "technical"})
        saved = self.create(definition, kind="definition")["revision"]
        self.assertEqual(saved["term"], definition["term"])
        self.assertEqual(saved["metadata"], definition["metadata"])
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_entity WHERE published_revision_id IS NOT NULL")
                         .fetchone()[0], 0)
        self.assertEqual(list((self.root / "docs").iterdir()), [])

    def test_a_critical_list_beyond_its_document_targets_refuses_on_create_and_edit(self):
        from kaizen_components.doctrine.item_metadata import validate_item_metadata

        document = metadata(kind="rules", targets=["claude"])
        made = self.create(self.values("claude-critical", metadata={"categories": ["all"], "critical": ["claude"]}),
                           document=document)["revision"]
        self.assertEqual(made["metadata"]["critical"], ["claude"])
        before = self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0]
        refused = {"categories": ["all"], "critical": ["all"]}
        for operation in ("create", "edit"):
            with self.subTest(operation=operation), self.assertRaises(KaizenDenied) as denied:
                if operation == "create":
                    self.create(self.values("all-critical-create", 2, metadata=refused), document=document)
                else:
                    item_authoring.edit_item({"request_id": "all-critical-edit", "entity_id": made["entity_id"],
                                              "expected_revision_id": made["id"], "metadata": refused},
                                             **self.context(document=document))
            self.assertEqual(denied.exception.code, "DENIED_RULE_ITEM_CRITICAL_TARGETS")
            self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], before)
        with self.assertRaises(KaizenDenied):
            validate_item_metadata("rule", refused, scope="machine")

    def test_metadata_edit_preserves_body_and_changes_envelope_only(self):
        first = self.create()["revision"]
        saved = self.edit(first, metadata={"categories": ["testing"]})["revision"]
        self.assertEqual(saved["body"].encode(), first["body"].encode())
        self.assertEqual(saved["body_sha256"], first["body_sha256"])
        self.assertNotEqual(saved["revision_sha256"], first["revision_sha256"])
        self.assertEqual(saved["placement"], first["placement"])
        self.assertEqual(saved["entity_id"], first["entity_id"])
        self.assertTrue(self.edit(first, metadata={"categories": ["testing"]})["replayed"])

    def test_critical_metadata_round_trips_for_both_kinds_without_changing_authored_fields(self):
        for order, kind in enumerate(("rule", "definition"), 1):
            item_metadata = {"categories": ["docs"]} if kind == "rule" else {
                "semantic_key": "critical_term", "category": "technical"}
            values = self.values(kind + "-ordinary", order, metadata=item_metadata,
                                 term="  Café e\u0301  " if kind == "definition" else "")
            context = self.context(kind=kind, path="docs/arbitrary-source.md")
            first = item_authoring.create_item(values, **context)["revision"]
            self.assertEqual(first["metadata"], item_metadata)
            current = first
            for critical in (["all"], ["claude"]):
                with self.subTest(kind=kind, critical=critical):
                    supplied = {"request_id": f"{kind}-critical-{critical}", "entity_id": first["entity_id"],
                                "expected_revision_id": current["id"], "metadata": item_metadata | {"critical": critical}}
                    saved = item_authoring.edit_item(supplied, **context)["revision"]
                    self.assertEqual(saved["metadata"], supplied["metadata"])
                    for field in ("body", "term", "body_sha256", "placement", "entity_id"):
                        self.assertEqual(saved[field], first[field], field)
                    self.assertEqual(saved["body"].encode("utf-8"), values["body"].encode("utf-8"))
                    self.assertEqual(saved["term"].encode("utf-8"), values["term"].encode("utf-8"))
                    self.assertNotEqual(saved["revision_sha256"], current["revision_sha256"])
                    current = saved
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_entity WHERE published_revision_id IS NOT NULL")
                         .fetchone()[0], 0)
        self.assertEqual(list((self.root / "docs").iterdir()), [])

    def test_create_accepts_critical_lists_and_omission_without_inserting_defaults(self):
        order = 0
        for kind in ("rule", "definition"):
            for critical in (None, ["all"], ["agents"], ["claude", "agents"]):
                order += 1
                item_metadata = {"categories": ["docs"]} if kind == "rule" else {
                    "semantic_key": f"term_{order}", "category": "technical"}
                if critical is not None:
                    item_metadata["critical"] = critical
                values = self.values(f"create-critical-{order}", order, metadata=item_metadata,
                                     term=f"Term {order}" if kind == "definition" else "")
                with self.subTest(kind=kind, critical=critical):
                    saved = self.create(values, kind=kind)["revision"]
                    self.assertEqual(saved["metadata"], item_metadata)
                    self.assertEqual(saved["body"], values["body"])
                    self.assertEqual(saved["term"], values["term"])

    def test_invalid_critical_lists_refuse_on_create_and_edit_without_partial_rows(self):
        for order, kind in enumerate(("rule", "definition"), 1):
            item_metadata = {"categories": ["docs"]} if kind == "rule" else {
                "semantic_key": "validated_term", "category": "technical"}
            first = self.create(self.values(kind + "-base", order, metadata=item_metadata,
                                            term="Validated term" if kind == "definition" else ""), kind=kind)["revision"]
            before = self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0]
            for index, invalid in enumerate((None, True, False, "all", [], {}, ["gemini"], ["all", "claude"],
                                             ["claude", "claude"])):
                for operation in ("create", "edit"):
                    with self.subTest(kind=kind, invalid=invalid, operation=operation), self.assertRaises(KaizenDenied) as denied:
                        supplied = item_metadata | {"critical": invalid}
                        if operation == "create":
                            self.create(self.values(f"{kind}-invalid-create-{index}", order + 10, metadata=supplied,
                                                    term="Invalid term" if kind == "definition" else ""), kind=kind)
                        else:
                            item_authoring.edit_item({"request_id": f"{kind}-invalid-edit-{index}",
                                                      "entity_id": first["entity_id"], "expected_revision_id": first["id"],
                                                      "metadata": supplied}, **self.context(kind=kind))
                    self.assertEqual(denied.exception.code, "DENIED_RULE_ITEM_METADATA")
                    self.assertEqual(denied.exception.fields["field"], "critical")
                    self.assertTrue(denied.exception.fields["required_action"])
                    self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], before)

    def test_a_draft_status_round_trips_for_both_kinds_and_a_critical_item_in_draft_names_no_output_file(self):
        from kaizen_components.doctrine.item_metadata import critical_outputs, in_force

        for order, kind in enumerate(("rule", "definition"), 1):
            item_metadata = {"categories": ["docs"], "critical": ["all"]} if kind == "rule" else {
                "semantic_key": "draft_term", "category": "technical", "critical": ["claude"]}
            drafted = item_metadata | {"status": "draft"}
            term = "Draft term" if kind == "definition" else ""
            context = self.context(kind=kind)
            made = self.create(self.values(f"{kind}-draft-create", order, metadata=drafted, term=term), kind=kind)["revision"]
            self.assertEqual(made["metadata"], drafted)
            self.assertFalse(in_force(made["metadata"]))
            self.assertEqual(critical_outputs(made["metadata"]), ())
            first = self.create(self.values(f"{kind}-draft-base", order + 10, metadata=item_metadata, term=term),
                                kind=kind)["revision"]
            self.assertEqual(critical_outputs(first["metadata"]), tuple(item_metadata["critical"]))
            saved = item_authoring.edit_item({"request_id": f"{kind}-draft-edit", "entity_id": first["entity_id"],
                                              "expected_revision_id": first["id"], "metadata": drafted}, **context)["revision"]
            self.assertEqual(saved["metadata"], drafted)
            for field in ("body", "term", "body_sha256", "placement", "entity_id"):
                self.assertEqual(saved[field], first[field], field)
            self.assertEqual(critical_outputs(saved["metadata"]), ())
            restored = item_authoring.edit_item({"request_id": f"{kind}-draft-remove", "entity_id": first["entity_id"],
                                                 "expected_revision_id": saved["id"], "metadata": item_metadata},
                                                **context)["revision"]
            self.assertEqual(restored["metadata"], item_metadata)
            self.assertTrue(in_force(restored["metadata"]))
            before = self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0]
            for index, invalid in enumerate((None, "", "Draft", "in-review", "published", True, ["draft"])):
                for operation in ("create", "edit"):
                    with self.subTest(kind=kind, invalid=invalid, operation=operation), self.assertRaises(KaizenDenied) as denied:
                        supplied = item_metadata | {"status": invalid}
                        if operation == "create":
                            self.create(self.values(f"{kind}-status-create-{index}", order + 20, metadata=supplied,
                                                    term=term), kind=kind)
                        else:
                            item_authoring.edit_item({"request_id": f"{kind}-status-edit-{index}",
                                                      "entity_id": first["entity_id"], "expected_revision_id": restored["id"],
                                                      "metadata": supplied}, **context)
                    self.assertEqual(denied.exception.code, "DENIED_RULE_ITEM_METADATA")
                    self.assertEqual(denied.exception.fields["field"], "status")
                    self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], before)

    def test_link_destination_edit_and_stale_head(self):
        first = self.create()["revision"]
        changed = first["body"].replace("invalid/a", "invalid/b")
        saved = self.edit(first, body=changed)["revision"]
        self.assertEqual(saved["body"], changed)
        self.assertNotEqual(first["body_sha256"], saved["body_sha256"])
        with self.assertRaises(KaizenDenied) as refused:
            self.edit(first, "stale", body="Stale body")
        self.assertEqual(refused.exception.code, "DENIED_RULE_DRAFT_STALE")
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 2)

    def test_collisions_rollback_but_equal_wording_is_advisory(self):
        first = self.create()["revision"]
        with self.assertRaises(KaizenDenied):
            self.create(self.values("collision"))
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 1)
        saved = self.create(self.values("duplicate", 2))
        self.assertNotEqual(saved["revision"]["entity_id"], first["entity_id"])
        self.assertEqual(saved["findings"][0]["kinds"], ["exact_body"])
        self.assertTrue(saved["findings"][0]["advisory"])

    def test_definition_collisions_are_findings_not_identity_merges(self):
        supplied = self.values(term="  Widget  ", metadata={"semantic_key": "widget", "category": "technical"})
        first = self.create(supplied, kind="definition")["revision"]
        second = self.create(supplied | {"request_id": "another", "term": "widget", "body": "Another meaning",
                                        "placement": self.values(order=2)["placement"]}, kind="definition")
        self.assertNotEqual(first["entity_id"], second["revision"]["entity_id"])
        self.assertEqual(second["findings"][0]["kinds"], ["definition_term", "definition_key"])

    def test_malformed_fields_have_typed_denials_and_no_partial_rows(self):
        for changes in ({"metadata": {}}, {"metadata": {"categories": []}}, {"placement": []},
                        {"body": "<script>unsafe</script>"}, {"metadata": {"categories": ["docs"], "status": "approved"}}):
            with self.subTest(changes=changes), self.assertRaises(KaizenDenied):
                self.create(self.values(**changes))
        for malformed in (None, [], "body"):
            with self.subTest(malformed=malformed), self.assertRaises(KaizenDenied):
                item_authoring.create_item(malformed, **self.context())
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 0)

    def test_an_item_bootstrap_key_is_refused_alone_and_beside_a_critical_list(self):
        for metadata in ({"categories": ["docs"], "bootstrap": "all"},
                         {"categories": ["docs"], "critical": ["all"], "bootstrap": "claude"}):
            with self.subTest(metadata=metadata), self.assertRaises(KaizenDenied) as denied:
                self.create(self.values(metadata=metadata))
            self.assertEqual(denied.exception.code, "DENIED_RULE_ITEM_METADATA")
        self.assertEqual(self.fixture.execute("SELECT count(*) FROM doctrine_revision").fetchone()[0], 0)

    def test_current_human_ownership_cannot_be_demoted_by_inputs(self):
        original = marker(metadata(edit_ownership="human")).encode() + b"Owner text"
        (self.root / "docs/items.md").write_bytes(original)
        with self.assertRaises(KaizenDenied):
            self.create()
        self.assertEqual((self.root / "docs/items.md").read_bytes(), original)

    def test_wrong_noun_escaping_path_and_project_protection_refuse(self):
        for context in ({"path": "../outside.md"}, {"kind": "document"},
                        {"document": metadata(kind="definitions")}):
            with self.subTest(context=context), self.assertRaises(KaizenDenied):
                self.create(**context)
        with self.assertRaises(KaizenDenied):
            self.create(self.values(metadata={"categories": ["docs"],
                                              "protection": {"kind": "protected-path", "prefixes": ["D:/private"]}}))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": ["kaizen_components.doctrine.item_authoring", "kaizen_components.doctrine.authoring_context",
                 "kaizen_components.doctrine.item_metadata", "kaizen_components.doctrine.item_overlap"],
}
