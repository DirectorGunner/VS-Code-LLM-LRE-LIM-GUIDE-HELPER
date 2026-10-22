"""Prose eligibility: only prose reaches the author. Every template fixture of both content profiles, placed in each
place its rule's containers name, a block rule's as a part of the document, keeps its protected text out of the author's
spans. Front matter, fenced and indented code, table delimiter rows and columns other than a narrative one, list and
quote markers, HTML blocks and reference definitions never become spans, and a rewrite of every span renders the source
with only those spans changed. The publication marker an earlier staging step left is optional: a reference without one
authors, a present one in either staging sentence, naming its area alone or after a qualifier, stays out of the spans
and leaves the published bytes, a split part line stays out of the spans and is published for conformance to remove, and
an altered, repeated, nested or unbindable one refuses the file, at the packet build before any author call. The staging
lines are content templates every profile holds, read from the engine's current catalog when a campaign's retained
catalog predates them."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.campaign.span_selection",
    "kaizen_components.reprose_engine.campaign.submission",
    "kaizen_components.reprose_engine.classification.authoring_units",
    "kaizen_components.reprose_engine.markdown.document_api",
    "kaizen_components.reprose_engine.markdown.table_analysis",
    "kaizen_components.reprose_engine.verification.publication_render"]}

import dataclasses
import hashlib
import re
import unittest

from kaizen_components.reprose_engine import authoring
from kaizen_components.reprose_engine.campaign import configuration, submission
from kaizen_components.reprose_engine.classification.catalog import load_catalog
from kaizen_components.reprose_engine.verification import publication_render
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
PROFILES = ("common", "cpp-api")
# Where a fixture of each rule container stands: a line's text as a paragraph line, a list item and a quote line, a
# table cell's in the narrative column of a table, and a block's as a part of the document as it is written.
PLACES = {"line": ("paragraph", "list", "quote"), "inline": ("paragraph", "list", "quote"),
          "paragraph": ("paragraph",), "table_cell": ("cell",), "block": ("document",)}
OPEN = {"paragraph": "", "list": "- ", "quote": "> ", "cell": "| Name | Description |\n| --- | --- |\n| entry | ",
        "document": ""}
CLOSE = {"paragraph": "", "list": "", "quote": "", "cell": " |", "document": ""}
CLAIM = "Original prose; identifiers preserved verbatim."
MARKER = f"> Fixture reference. {CLAIM}"
# The other sentence a staging step wrote, and the line it wrote at the top of each part of a page it split.
SENTENCES = (CLAIM, "Verbatim docs; identifiers preserved verbatim.")
VERBATIM = f"> Fixture reference. {SENTENCES[1]}"
# A marker naming its area after a qualifier, as a staging step that names the product first writes it.
QUALIFIED = f"> Product Fixture reference. {CLAIM}"
PART = f"> Split part 2 of 3 from `queue-guide.md`. {SENTENCES[1]}"
WORD = re.compile(r"\w+")
STRUCTURE = (
    "---\ntitle: Queue structure\nsummary: |\n  The worker reads each item from the queue.\n\n"
    "  The writer adds each item to the queue.\n\n---\n\n"
    "The worker reads each item from the queue before noon.\n\n"
    "```python\n# The worker reads each item from the queue.\nfor item in queue:\n    read(item)\n```\n\n"
    "    The worker reads each item in this indented block.\n\n"
    "| Field | Description |\n| --- | --- |\n| item name | The worker reads the name of each item. |\n"
    "| item size | The worker counts the bytes of each item. |\n\n"
    "- The worker reads the first item.\n- The worker reads the second item.\n"
    "  1. The nested step checks the item.\n  2. The nested step stores the item.\n\n"
    "> The quoted note says the queue holds every item.\n\n"
    "<div>The worker reads each item in this block of markup.</div>\n\n"
    "See the [queue guide][guide] for the full list of fields.\n\n"
    "[guide]: https://example.com/queue \"The queue guide explains every field\"\n")
PROSE = ["The worker reads each item from the queue before noon.", "The worker reads the name of each item.",
         "The worker counts the bytes of each item.", "The worker reads the first item.",
         "The worker reads the second item.", "The nested step checks the item.", "The nested step stores the item.",
         "The quoted note says the queue holds every item.", "See the", "for the full list of fields."]
BODY = "The worker reads each item from the queue.\n\nThe writer adds each item to the queue.\n"


def prepare(case, files, catalog=None):
    """A new campaign over ``files`` beside the entrypoint, with ``catalog`` in place of its own content catalog when
    given, and the authoring packet's prepared source of each file."""

    base = fx.Campaign(case, {"SKILL.md": ENTRY, **files})
    campaign = configuration.load_campaign(base.pair.work_folder)
    if catalog is not None:
        campaign = dataclasses.replace(campaign, content_catalog=catalog)
    return campaign, {rel: submission._prepare_source(campaign, f"{fx.SKILL}/{rel}") for rel in files}


def rewrite(text):
    return "In short, " + text[0].lower() + text[1:]


def verified(campaign, prepared):
    """Verify a rewrite of every span, as an author's submission is."""

    patches = [{"span_id": span.span_id, "replacement_text": rewrite(span.text)} for span in prepared.required_spans]
    return submission._verify_prepared_submission(campaign, prepared, patches)


class Templates(unittest.TestCase):
    def placements(self, catalog):
        """Each fixture in each place its rule's containers name, as (rule, fixture, place, block). A table cell holds
        no unescaped pipe, and the publication marker is a top-level line: nested, its file is refused (Marker)."""

        found = []
        for rule in catalog.rules:
            places = dict.fromkeys(place for container in rule["scope"]["containers"] for place in PLACES[container])
            for fixture in rule["fixtures"]:
                text, heading = fixture["input"], (fixture.get("context") or {}).get("heading")
                for place in places:
                    if (place == "cell" and "|" in text) or (
                            place in ("list", "quote") and any(sentence in text for sentence in SENTENCES)):
                        continue
                    block = OPEN[place] + text + CLOSE[place]
                    found.append((rule["id"], fixture, place, f"## {heading}\n\n{block}" if heading else block))
        return found

    def test_protected_text_never_reaches_the_author(self):
        rel = "references/examples.md"
        for profile in PROFILES:
            with self.subTest(profile=profile):
                catalog = load_catalog(profile=profile)
                items = self.placements(catalog)
                self.assertEqual({(rule_id, fixture["name"]) for rule_id, fixture, _, _ in items},
                                 {(rule["id"], fixture["name"]) for rule in catalog.rules
                                  for fixture in rule["fixtures"]})
                document = "The guide explains each example below.\n\n" + "\n\n".join(item[3] for item in items) + "\n"
                _, prepared = prepare(self, {rel: document}, catalog)
                document_view = prepared[rel].document
                self.assertEqual((document_view.content_profile, document_view.text), (profile, document))
                spans = prepared[rel].required_spans
                position, checked, overlaps, reached = 0, 0, [], dict.fromkeys(OPEN, 0)
                for rule_id, fixture, place, block in items:
                    position = document.index(block, position) + len(block)
                    text = fixture["input"]
                    offset = position - len(CLOSE[place]) - len(text)
                    owned = set()
                    for protected in fixture["protected"]:
                        at = text.find(protected)
                        self.assertGreaterEqual(at, 0, (rule_id, fixture["name"], protected))
                        while at >= 0:
                            checked += 1
                            owned.update(range(at, at + len(protected)))
                            low, high = offset + at, offset + at + len(protected)
                            overlaps += [(rule_id, fixture["name"], place, protected, span.text) for span in spans
                                         if span.start < high and span.end > low]
                            at = text.find(protected, at + 1)
                    for prose in fixture.get("rewrite", ()):
                        at = text.index(prose)
                        reached[place] += sum(1 for word in WORD.finditer(prose) if any(
                            span.start <= offset + at + word.start() and offset + at + word.end() <= span.end
                            for span in spans))
                self.assertEqual(overlaps, [])
                self.assertGreaterEqual(checked, sum(len(fixture["protected"]) for _, fixture, _, _ in items))
                # Fixture prose reaches the author in every kind of place.
                self.assertTrue(all(reached.values()), reached)


class Structure(unittest.TestCase):
    def test_only_prose_becomes_spans_and_a_rewrite_changes_only_them(self):
        rel = "references/structure.md"
        expected = STRUCTURE
        for text in PROSE:
            self.assertEqual(STRUCTURE.count(text), 1, text)
            expected = expected.replace(text, rewrite(text))
        for profile in PROFILES:
            with self.subTest(profile=profile):
                campaign, prepared = prepare(self, {rel: STRUCTURE}, load_catalog(profile=profile))
                spans = prepared[rel].required_spans
                self.assertEqual([span.text for span in spans], PROSE)
                self.assertEqual([STRUCTURE[span.start:span.end] for span in spans], PROSE)
                # Only the narrative column's cells.
                self.assertEqual([span.cell_index for span in spans], [None, 1, 1] + [None] * 7)
                result = verified(campaign, prepared[rel])
                self.assertEqual((result.deterministic_ok, result.blocking_codes), (True, ()))
                self.assertEqual(result.rendered_bytes, expected.encode())


class Marker(unittest.TestCase):
    CASES = {
        "references/plain.md": (BODY, ()),
        "references/marked.md": (f"{MARKER}\n\n{BODY}", ()),
        "references/verbatim.md": (f"{VERBATIM}\n\n{BODY}", ()),
        "references/qualified.md": (f"{QUALIFIED}\n\n{BODY}", ()),
        "references/split.md": (f"{MARKER}\n\n{PART}\n\n{BODY}", ()),
        "references/titled.md": (f"# Titled\n\n{MARKER}\n\n{BODY}", ()),
        "references/altered.md": (f"> Fixture reference. Original prose, identifiers preserved.\n\n{BODY}",
                                  ("SRC_PUBLICATION_MARKER_ALTERED",)),
        "references/repeated.md": (f"{MARKER}\n\n{BODY}\n{MARKER}\n", ("SRC_PUBLICATION_MARKER_DUPLICATE",)),
        "references/other-area.md": (f"> Other reference. {CLAIM}\n\n{BODY}", ("SRC_PUBLICATION_MARKER_ALTERED",)),
        "references/other-qualified.md": (f"> Fixture Other reference. {CLAIM}\n\n{BODY}",
                                          ("SRC_PUBLICATION_MARKER_ALTERED",)),
        "references/listed.md": (f"- {MARKER}\n\n{BODY}", ("SRC_PUBLICATION_MARKER_ALTERED",)),
        "references/quoted.md": (f"> {MARKER}\n\n{BODY}", ("SRC_PUBLICATION_MARKER_ALTERED",)),
        "references/nested/references/plain.md": (BODY, ()),
        "references/nested/references/marked.md": (f"{MARKER}\n\n{BODY}", ("SRC_PUBLICATION_MARKER_PATH",)),
    }
    # A marker in a list item or quote is no marker line: its text is prose, and the file is refused.
    NESTED = ("references/listed.md", "references/quoted.md")

    def test_the_marker_is_optional_kept_out_of_spans_and_dropped_when_published(self):
        campaign, prepared = prepare(self, {rel: text for rel, (text, _codes) in self.CASES.items()})
        found = set()
        for rel, (text, codes) in self.CASES.items():
            with self.subTest(rel=rel):
                spans = [span.text for span in prepared[rel].required_spans]
                self.assertEqual([span for span in spans if any(sentence in span for sentence in SENTENCES)],
                                 [MARKER.removeprefix("> ")] if rel in self.NESTED else [])
                self.assertIn("The worker reads each item from the queue.", spans)
                result = verified(campaign, prepared[rel])
                marker_codes = tuple(code for code in result.blocking_codes if code.startswith("SRC_PUBLICATION"))
                self.assertEqual((result.deterministic_ok, marker_codes), (not codes, codes))
                found.update(codes)
                if not codes:
                    # The marker leaves the published bytes; a split part line stays for conformance.
                    published = text
                    for marker in (MARKER, VERBATIM, QUALIFIED):
                        published = published.replace(f"{marker}\n\n", "")
                    for sentence in BODY.split("\n\n"):
                        published = published.replace(sentence.strip(), rewrite(sentence.strip()))
                    self.assertEqual(result.rendered_bytes, published.encode())
        # The source codes the renderer reports are exactly the declared ones.
        declared = {code for family in authoring.finding_codes()["families"] for code in family["codes"]
                    if code.startswith("SRC_PUBLICATION")}
        self.assertEqual(declared, found)

    def test_the_packet_build_refuses_a_refused_source_before_any_author_call(self):
        campaign, _prepared = prepare(self, {rel: text for rel, (text, _codes) in self.CASES.items()})
        for rel, (_text, codes) in self.CASES.items():
            with self.subTest(rel=rel):
                canonical = f"{fx.SKILL}/{rel}"
                packet = campaign.report_root / "packets" / f"{hashlib.sha256(canonical.encode()).hexdigest()}.json"
                if not codes:
                    spans = [span["text"] for span in submission.prepare_packet(campaign, canonical)["spans"]]
                    self.assertTrue(packet.is_file())
                    self.assertEqual([span for span in spans if any(sentence in span for sentence in SENTENCES)],
                                     [MARKER.removeprefix("> ")] if rel in self.NESTED else [])
                    continue
                with self.assertRaises(configuration.PipelineError) as refused:
                    submission.prepare_packet(campaign, canonical)
                self.assertIn(canonical, str(refused.exception))
                for code in codes:
                    self.assertIn(code, str(refused.exception))
                self.assertFalse(packet.exists())

    def test_the_staging_lines_are_templates_read_from_the_current_catalog_when_a_retained_one_predates_them(self):
        names = set(publication_render.STAGING_PATTERNS.values())
        for profile in PROFILES:
            with self.subTest(profile=profile):
                catalog = load_catalog(profile=profile)
                self.assertLessEqual(names, set(catalog.patterns))
                self.assertIn(publication_render.MARKER_WORDS, catalog.words)
                self.assertIn("area", catalog.patterns[publication_render.STAGING_PATTERNS["marker"]]["expression"])
                # Every staging definition is one the engine reads.
                self.assertEqual({name for kind in ("patterns", "words") for name in getattr(catalog, kind)
                                  if name.startswith("common.staging_lines.")},
                                 names | {publication_render.MARKER_WORDS})
        # A retained catalog without them or the split part rule, as a campaign made before them holds, still finds
        # either marker.
        current = load_catalog()
        retained = dataclasses.replace(
            current, patterns={key: value for key, value in current.patterns.items() if key not in names},
            words={key: value for key, value in current.words.items() if key != publication_render.MARKER_WORDS},
            rules=tuple(rule for rule in current.rules if rule["id"] != "common.document.staging_part"))
        files = {"references/marked.md": f"{MARKER}\n\n{BODY}", "references/verbatim.md": f"{VERBATIM}\n\n{BODY}"}
        campaign, prepared = prepare(self, files, retained)
        for rel, text in files.items():
            with self.subTest(rel=rel):
                result = verified(campaign, prepared[rel])
                self.assertEqual((result.deterministic_ok, result.blocking_codes), (True, ()))
                assert result.rendered_bytes is not None
                self.assertNotIn(text.split("\n", 1)[0].encode(), result.rendered_bytes)


if __name__ == "__main__":
    unittest.main()
