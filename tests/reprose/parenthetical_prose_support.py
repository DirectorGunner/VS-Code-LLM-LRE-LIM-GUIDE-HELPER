"""Shared setup of the parenthetical prose tests: the description, rewrite and declaration fixtures, and the base
class whose rewrite check parses a document, patches its editable spans, renders the patched document and verifies
the candidate, and whose protection check verifies that an immutable span refuses a patch."""

from __future__ import annotations

import unittest

from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate


DESCRIPTIONS = (
    "How often (in seconds) we will warn about the number of queries "
    "(allows us to catch multiple occurrences in a session)",
    "Average run (sum of all runs, divide by TotalAvgCount to get values)",
    "Enables dispatching multiple I/O dispatcher request(s) as a single request.",
    "Contact mass (for non-friction)",
    "Parallel arrays (for ISPC SOA)",
)
REWRITES = (
    ((DESCRIPTIONS[0], "Sets the warning frequency in seconds so repeated "
      "query-count warnings can be caught during one session."),),
    (("sum of all runs, divide by", "sum every run, then divide by"),
     ("to get values", "to obtain values")),
    (("Enables dispatching multiple", "Permits dispatching multiple"),
     ("as a single request", "in one request")),
    (("for non-friction", "non-friction case"),),
    (("Parallel arrays (for ISPC SOA)", "Parallel arrays used for ISPC SOA."),),
)
DECLARATIONS = (
    "void Run(int Count);",
    "Result run(Value value)",
    "result_type run(value_type value)",
    "result run(value item)",
    "const FThing& GetValue() const",
    "void Run(unsigned long long int Count, const FVector& Value)",
    "Result run(void (*callback)(int, float), const Value& value)",
    "Result run(std::function<void(int, float)> callback)",
    "Result run(Value value = MakeValue(1, 2), int count = 0)",
    'Result run(const char* value = ")", int count = 0)',
    "Result run(VALUE_API value_type value)",
    "Result run(int (&values)[3])",
    "template<> void AddItemData ( FVector ItemValue )",
    "result run(For value)",
    "result run(foreign value)",
    "result run(for_value item)",
    'result run(const char* value = "for data")',
)


class ParentheticalProseFixture(unittest.TestCase):
    def assert_rewrite_passes(self, source, replacements):
        document = parse_document(source.encode(), "fixture.md")
        patches = []
        for span in document.editable_spans:
            candidate = span.text
            for old, new in replacements:
                candidate = candidate.replace(old, new)
            if candidate != span.text:
                patches.append({"span_id": span.span_id, "replacement_text": candidate})
        expected = source
        for old, new in replacements:
            expected = expected.replace(old, new)
        self.assertTrue(patches)
        self.assertEqual(
            render_document(document, {item["span_id"]: item["replacement_text"] for item in patches}),
            expected.encode(),
        )
        verdict = verify_candidate(
            document.raw, document.rel, patches,
            source_sha256=document.source_sha256,
            required_span_ids=[item["span_id"] for item in patches],
        )
        self.assertTrue(verdict.deterministic_ok, verdict.to_dict())

    def assert_protected(self, source):
        document = parse_document((source + "\n").encode(), "fixture.md")
        self.assertFalse(document.editable_spans)
        span = document.immutable_spans[0]
        verdict = verify_candidate(
            document.raw, document.rel,
            [{"span_id": span.span_id, "replacement_text": "Changed " + span.text}],
            source_sha256=document.source_sha256,
        )
        self.assertFalse(verdict.deterministic_ok)
        self.assertIn("FID_IMMUTABLE_SPAN_PATCH", verdict.blocking_codes)
