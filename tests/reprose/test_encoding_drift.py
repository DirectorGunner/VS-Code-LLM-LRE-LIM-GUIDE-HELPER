"""Encoding checks compare what a source holds by count, not by index: a rewording that moves a replacement character,
a U+FEFF or a no-break space its source holds passes, while a patch that adds, drops or replaces one is refused, and
a rendered document that loses its leading byte order mark or moves one to its start is refused. A source that shows
a character both precomposed and decomposed passes unchanged and reworded, while a form the source never uses is
refused."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure", "subjects": [
    "kaizen_components.reprose_engine.verification.encoding_checks",
    "kaizen_components.reprose_engine.verification.candidate_verification"]}

import unittest
from hashlib import sha256

from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.encoding_checks import _whole_document_encoding_findings
from kaizen_components.reprose_engine.verification.verdicts import VerificationPolicy

NBSP, FIGURE_SPACE, BOM, REPLACEMENT = chr(0xA0), chr(0x2007), chr(0xFEFF), chr(0xFFFD)
PRECOMPOSED, DECOMPOSED = chr(0xE9), "e" + chr(0x301)
SOURCE = (
    "The service reads each record from the queue before it writes the summary report.\n\n"
    "```\nprint('lossy " + REPLACEMENT + " text')\n```\n\n"
    "The export wrote it" + REPLACEMENT + "s better to check the log before the restart.\n\n"
    "Open the" + NBSP + "Details panel and pick the option you need for the queue.\n\n"
    "Use QStat" + BOM + " to read the statistics of every online server in the list.\n"
)


def encoding_codes(edits, source=SOURCE):
    """The encoding findings the verifier gives a candidate whose prose span holding each key has it replaced."""

    raw = source.encode()
    document = parse_document(raw, "fixture.md")
    patches = []
    for old, new in edits.items():
        span = next(span for span in document.spans if span.kind == "prose" and old in span.text)
        patches.append({"span_id": span.span_id, "replacement_text": span.text.replace(old, new)})
    verdict = verify_candidate(raw, "fixture.md", patches, source_sha256=sha256(raw).hexdigest(),
                               required_span_ids=[patch["span_id"] for patch in patches])
    return {finding.code for finding in verdict.blocking if finding.code.startswith("ENC")}


class MovedCharacters(unittest.TestCase):
    def test_a_rewording_that_moves_what_its_source_holds_passes(self):
        # Every guarded character moves: the first paragraph grows, and each span's text before its character grows.
        self.assertEqual(encoding_codes({
            "The service reads": "Here the service first reads", "The export wrote it": "As the export wrote, it",
            "Open the": "First open the", "Use QStat": "Then run QStat"}), set())

    def test_adding_dropping_or_replacing_one_is_refused(self):
        for edits, code in (
                ({"Open the" + NBSP: "Open the "}, "ENC_UNICODE_WHITESPACE_DRIFT"),
                ({"Open the" + NBSP: "Open the" + FIGURE_SPACE}, "ENC_UNICODE_WHITESPACE_DRIFT"),
                ({"QStat" + BOM: "QStat"}, "ENC_BOM_DRIFT"),
                ({"The service reads": "The service " + REPLACEMENT + " reads"}, "ENC_REPLACEMENT_INTRODUCED"),
                ({"it" + REPLACEMENT + "s better": "it is better"}, "ENC_CONFIGURED_LITERAL_DRIFT")):
            with self.subTest(edits=ascii(edits)):
                self.assertIn(code, encoding_codes(edits))


class CanonicalForms(unittest.TestCase):
    def test_a_source_showing_both_forms_passes_and_a_form_it_never_uses_is_refused(self):
        both = ("Despite looking alike, the " + PRECOMPOSED + " character is one code point while the " + DECOMPOSED
                + " character is two.\n\nThe second paragraph stays as the source wrote it for the reader.\n")
        self.assertEqual(encoding_codes({"The second paragraph stays": "The second paragraph remains"}, both), set())
        self.assertEqual(encoding_codes({"Despite looking alike": "Though they look the same"}, both), set())
        one = "The caf" + PRECOMPOSED + " menu lists every drink the kitchen serves on a weekday.\n"
        self.assertIn("ENC_CANONICAL_EQUIVALENCE_DRIFT",
                      encoding_codes({"The caf" + PRECOMPOSED: "This caf" + DECOMPOSED}, one))


class LeadingByteOrderMark(unittest.TestCase):
    def test_a_leading_byte_order_mark_keeps_its_place(self):
        policy = VerificationPolicy()

        def codes(source, candidate):
            return {finding.code for finding in _whole_document_encoding_findings(source, candidate, policy)}

        self.assertEqual(codes(BOM + "a" + BOM + "b", BOM + "a b" + BOM), set())
        self.assertEqual(codes(BOM + "text", "text"), {"ENC_BOM_DRIFT"})
        self.assertEqual(codes("text" + BOM, BOM + "text"), {"ENC_BOM_DRIFT"})


if __name__ == "__main__":
    unittest.main()
