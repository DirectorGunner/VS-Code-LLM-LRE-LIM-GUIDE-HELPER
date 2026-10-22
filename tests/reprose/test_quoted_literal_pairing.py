"""Quoted literals pair left to right in the user-defined-literal scan, so a closing quote never opens the next."""

import unittest

from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.markdown.table_lexer import _cpp_literal_udl_ranges, _mask_plain_literals

SENTENCE = ('Examples: "aT.*" < Letters \'a\' and \'T\', dot and underscore. "a-zT.*" < All letters from \'a\' to '
            '\'z\', letter \'T\', dot and underscore. "a-zA-Z0-9.*" < All lowercase and uppercase letters, all '
            'digits, dot and underscore.')


class QuotedLiteralPairingTests(unittest.TestCase):
    def test_a_closing_quote_never_opens_the_next_literal(self):
        self.assertEqual(_cpp_literal_udl_ranges(SENTENCE), [])
        self.assertEqual(_mask_plain_literals('say "aT.*" < "a-zT.*" now').split(), ["say", "<", "now"])

    def test_suffixed_literals_stay_user_defined_and_apostrophes_open_nothing(self):
        text = "Use \"abc\"_s before \"plain\" and 12_km after 'c'_w and the writer's note."
        self.assertEqual([text[a:b] for a, b in _cpp_literal_udl_ranges(text)], ['"abc"_s', "'c'_w", "12_km"])
        self.assertIn("writer's note", _mask_plain_literals(text))

    def test_the_sentence_keeps_its_prose_editable_and_its_tokens_immutable(self):
        document = parse_document((SENTENCE + "\n").encode("utf-8"), "fixture/example.md")
        immutable = [span.text for span in document.immutable_spans]
        self.assertEqual(sorted(set(immutable)), ["\n", " 'T'", " 'a' ", " 'z'", "*"])
        editable = " ".join(span.text for span in document.editable_spans)
        for words in ("Letters", "dot and underscore", "All lowercase and uppercase letters, all digits"):
            self.assertIn(words, editable)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.markdown.table_lexer",
    ],
}


if __name__ == "__main__":
    unittest.main()
