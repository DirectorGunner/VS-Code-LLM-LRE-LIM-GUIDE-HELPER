"""Independent golden bytes across draft, return, publication, disclosure and sync."""

import hashlib
import json
import unittest

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from tests.doctrine_manifest_fixture import read_published
from tests.records.test_rules_surface import RulesSurfaceChecks
from tests.test_portable_metadata import metadata

BODIES = (
    "No final newline", "One LF\n", "Two LF\n\n", "CRLF\r\nSecond\r\n",
    "  Leading and trailing \t ", "Café and Cafe\u0301 🧭", "Mixed\rline\nendings\r\n",
    "**Strong** *emphasis* `inline code` [target](https://example.invalid/a?b=1#c)",
    "First paragraph.\n\nSecond paragraph.\n\n- One\n- Two\n\n1. Ordered\n2. Entries\n",
    "> Quoted text.\n> Next line.\n\n    indented code\n",
    "```python\nif True:\n    print('exact')\n```\n\n| A | B |\n| - | - |\n| 1 | 2 |",
    "```markdown\n<!-- kaizen-rule\n{}\n-->\n```",
)


def independent_bodies(raw, kind, entries):
    """Read documented byte lengths without any production parser or serializer."""
    marker = b"<!-- kaizen-" + kind.encode("ascii") + b" "
    offset, found = 0, []
    while (start := raw.find(marker, offset)) >= 0:
        header_end = raw.index(b" -->\n", start)
        fields = json.loads(raw[start + len(marker):header_end])
        entry = entries[fields["entity_id"]]
        body_start = header_end + len(b" -->\n")
        body_end = body_start + entry["bytes"]
        body = raw[body_start:body_end]
        found.append((fields | {"term": entry.get("term", "")}, body))
        offset = body_end
    return found


class AuthoredWorkflowChecks(RulesSurfaceChecks):
    def exercise(self, noun):
        kind = "rule" if noun == "rules" else "definition"
        document_id = "golden_" + noun
        path = "docs/" + document_id + ".md"
        declared = metadata(document_id=document_id, kind=noun)
        revisions = []
        for order, body in enumerate(BODIES, 1):
            term = "  Term " + str(order) + " Café Cafe\u0301  " if kind == "definition" else ""
            item_metadata = {"categories": ["all"], "critical": ["all"]} if kind == "rule" else {
                "category": "general", "semantic_key": "golden_" + str(order)}
            payload = {"target": "item", "request_id": f"golden/{noun}/{order}", "path": path, "document": declared,
                "item": {"body": body, "term": term, "metadata": item_metadata,
                         "placement": {"document_id": document_id, "display_id": f"G-{order}", "order": order}}}
            saved = self.invoke(noun, "create", payload=payload)["revision"]
            returned = self.invoke(noun, "return", "--id", saved["id"], "--state", "draft")["revision"]
            self.assertEqual(returned["body"].encode(), body.encode())
            self.assertEqual(returned["term"].encode(), term.encode())
            self.assertEqual(returned["body_sha256"], hashlib.sha256(body.encode()).hexdigest())
            revisions.append(returned)
        members = [{"entity_id": row["entity_id"], "revision_id": row["id"],
                    "revision_sha256": row["revision_sha256"]} for row in revisions]
        framing = [{"document_metadata": True}, {"text": "\n# Authored content\n\n"}]
        framing += [{"entity_id": row["entity_id"]} for row in revisions]
        wrapper = {"operation": {"path": path, "metadata": declared, "members": members, "framing": framing},
                   "expected_revision_id": None, "expected_file_sha256": None}
        if kind == "rule":
            shared = self.template.replace(b"## Agents\n", b"{{critical:rules}}\n\n## Agents\n")
            (self.root / "docs/BOOTSTRAP.md").write_bytes(shared)
            self.sync_template("fixture")
        answer = self.authorize(items=members, documents=[{
            "document_id": document_id, "operation_sha256": envelope_sha256(wrapper)}])
        application = {"items": members, "documents": [wrapper],
            "expected_heads": {row["entity_id"]: None for row in revisions},
            "authorization": [{"qa_id": answer["id"], "content_hash": answer["content_hash"]}]}
        result = self.invoke(noun, "edit", "--apply", payload={"request_id": "publish-golden", "application": application})
        self.assertEqual(result["state"], "completed")
        raw = (self.root / path).read_bytes()
        manifest = json.loads((self.root / "docs/doctrine_manifest.json").read_bytes())
        independently_extracted = independent_bodies(raw, kind, manifest["documents"][document_id])
        self.assertEqual([body for _, body in independently_extracted], [body.encode() for body in BODIES])
        self.assertEqual([hashlib.sha256(body).hexdigest() for _, body in independently_extracted],
                         [row["body_sha256"] for row in revisions])
        parsed = read_published(self.root, self.config, raw, path)
        self.assertEqual([row.body.encode() for row in parsed], [body.encode() for body in BODIES])
        self.assertEqual(self.invoke(noun, "hash")["integrity"], "passed")
        if kind == "rule":
            for name in ("AGENTS.md", "CLAUDE.md"):
                self.assertIn(b"\n\n".join(body.encode() for body in BODIES) + b"\n", (self.root / name).read_bytes())
        else:
            self.assertEqual([fields["term"] for fields, _ in independently_extracted], [row["term"] for row in revisions])
        heads = list(self.fixture.execute("SELECT id,published_revision_id FROM doctrine_entity ORDER BY id"))
        supplied = self.root / "supplied.md"
        supplied.write_bytes(raw)
        synced = self.invoke(noun, "sync", payload={"request_id": "golden-sync", "source_path": str(supplied),
                                                     "path": path, "document": declared})
        self.assertEqual(len(synced["items"]), len(BODIES))
        for expected, entry in zip(BODIES, synced["items"], strict=True):
            self.assertIsNotNone(entry["revision_id"], entry["findings"])
            returned = self.invoke(noun, "return", "--id", entry["revision_id"], "--state", "draft")["revision"]
            self.assertEqual(returned["body"].encode(), expected.encode())
        archived = self.fixture.execute("SELECT source_bytes FROM doctrine_sync_source WHERE request_id=?", ("golden-sync",)).fetchone()[0]
        self.assertEqual(archived, raw)
        self.assertEqual(heads, list(self.fixture.execute("SELECT id,published_revision_id FROM doctrine_entity ORDER BY id")))
        mutated = raw.replace(b"example.invalid/a", b"example.invalid/z")
        self.assertNotEqual(mutated, raw)
        (self.root / path).write_bytes(mutated)
        self.assertEqual(self.invoke(noun, "hash")["integrity"], "failed")
        self.assertEqual((self.root / path).read_bytes(), mutated)

    def test_rules_preserve_all_golden_forms(self):
        self.exercise("rules")

    def test_definitions_preserve_all_golden_forms_and_authored_terms(self):
        self.exercise("definitions")

    def test_unsupported_syntax_does_not_create_or_normalize_an_item(self):
        before = list(self.fixture.db.iterdump())
        for body in ("### Heading", "<div>HTML</div>", "![image](a.png)",
                     "[label][ref]\n\n[ref]: https://example.invalid", "```python\nopen fence"):
            with self.subTest(body=body), self.assertRaises(KaizenDenied):
                self.invoke("rules", "create", payload={"target": "item", "request_id": "invalid", "path": "docs/invalid.md",
                    "document": metadata(document_id="invalid"), "item": {"body": body, "metadata": {"categories": ["docs"]},
                    "placement": {"document_id": "invalid", "display_id": "G-1", "order": 1}}})
        self.assertEqual(list(self.fixture.db.iterdump()), before)
        self.assertFalse((self.root / "docs/invalid.md").exists())


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(AuthoredWorkflowChecks(name) for name in AuthoredWorkflowChecks.__dict__ if name.startswith("test_"))


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "database",
    "subjects": ["kaizen_components.manage.rules_service", "kaizen_components.doctrine.exact_packets",
                 "kaizen_components.doctrine.disclosure_render", "kaizen_components.doctrine.item_sync"]}
