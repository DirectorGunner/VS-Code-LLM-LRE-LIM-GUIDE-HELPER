"""Parenthetical declarators and embedded C++ source stay protected while the prose around them stays editable: nested
calls, expression arguments, nested declarators, formula-only series, the prepare-source gates, strict protection of
complete declarations, unfinished heads, closed parentheses and historical syntax."""

from __future__ import annotations

import sys
import unittest
import json
import os
import tempfile
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.reprose.parenthetical_prose_support import DECLARATIONS, DESCRIPTIONS, REWRITES, ParentheticalProseFixture
from kaizen_components.reprose_engine.markdown.code_detection import _is_formula
from kaizen_components.reprose_engine.markdown.declaration_syntax import (
    embedded_declaration_ranges,
    is_function_head_fragment,
    is_standalone_function_declaration,
)
from kaizen_components.reprose_engine.markdown.document_api import parse_document
from kaizen_components.reprose_engine.verification.candidate_verification import verify_candidate
from kaizen_components.reprose_engine.verification.text_signatures import (
    _embedded_functional_statement_signature,
    _is_flattened_functional_code,
)
from kaizen_components.reprose_engine.verification.prelint import lint_submission
from kaizen_components.reprose_engine.campaign.configuration import Campaign
from kaizen_components.reprose_engine.campaign.submission import _prepare_source


class ParentheticalDeclaratorTests(ParentheticalProseFixture):


    def test_nested_calls_do_not_exempt_adjacent_parameter_prose(self):
        pairs = (
            ("Maximum EQS Query FinishDelegate duration (in seconds) before a warning is reported.",
             "Warning threshold for maximum EQS Query FinishDelegate duration (in seconds)."),
            ("Store runtime properties in the NodeMemory block (allocation size determined by GetInstanceMemorySize() )",
             "Store runtime properties in the NodeMemory block; GetInstanceMemorySize() determines its allocation size."),
            ("ParticleCollisions array (which is O(N) and unnecessary when the particles are being destroyed)",
             "ParticleCollisions array (an O(N) operation that is unnecessary while the particles are being destroyed)"),
            ("static friction enabled (NumPositionFrictionIterations > 0)",
             "static friction is enabled (NumPositionFrictionIterations > 0)"),
            ("Specialization for FVector2D Translation (does nothing).",
             "FVector2D Translation specialization, which does nothing."),
            ("Specialization for UE::Math::TVector Translation (does nothing).",
             "UE::Math::TVector Translation specialization, which does nothing."),
            ("different types (int*int, vs. int*vector), hence this array.",
             "different types (int*int, versus int*vector); this array stores those functions."),
        )
        for source, candidate in pairs:
            with self.subTest(source=source):
                self.assertEqual(embedded_declaration_ranges(source), [])
                self.assertEqual(embedded_declaration_ranges(candidate), [])
                self.assertEqual(_embedded_functional_statement_signature(source), ())
                self.assertEqual(_embedded_functional_statement_signature(candidate), ())
                replacements = ((source, candidate),) if "vs." not in source else (
                    ("vs.", "versus"), (", hence this array.", "; this array stores those functions."))
                self.assert_rewrite_passes(source + "\n", replacements)

    def test_expression_arguments_do_not_capture_a_prose_return_type(self):
        call = "GJKDistance(TGJKShape(ConvexA), TGJKShapeTransformed(ConvexB, BToATransform), ...);"
        for word in ("objects", "padding"):
            with self.subTest(word=word):
                source = f"Apply GJK to two Convex implicit {word} {call}\n"
                self.assertEqual(embedded_declaration_ranges(source), [])
                self.assertEqual(_embedded_functional_statement_signature(source), (call,))
                self.assert_rewrite_passes(source, ((word, word + ":"),))
                document = parse_document(source.encode(), "fixture.md")
                self.assertTrue(any(call in span.text and span.kind != "prose" for span in document.spans))

    def test_nested_declarators_and_default_comparisons_remain_protected(self):
        declarations = (
            "void Run(in seconds);", "FVector2D Translate(does nothing);",
            "Result run(value item);", "Result run(int* value);",
            "Result run(void (*callback)(int, float), const Value& value);",
            "Result run(decltype(GetInstanceMemorySize()) size);",
            "Result run(TEnableIf<(N > 0), int> value);",
            "Result run(bool enabled = NumPositionFrictionIterations > 0);",
            "Result run(bool enabled = N <= 1, int count = 0);",
            "Result run(_In_ const FVector& value);",
            "Result run(Value(Value));",
            "FThing Run(in seconds) { return seconds; }",
            "result run(Value(Value)) { return {}; }",
            "int Run(TGJKShape(ConvexA), TGJKShapeTransformed(ConvexB), ...);",
            "void DetachParticle(FGeometryParticleHandle* Particle)",
            "const UE::Math::TVector2<T>& TransformVector(const UE::Math::TVector2<T>& Transform)",
        )
        for declaration in declarations:
            with self.subTest(declaration=declaration):
                self.assert_protected(declaration + "\n")
                self.assertEqual(embedded_declaration_ranges(declaration), [(0, len(declaration))])

    def test_formula_only_series_has_no_required_prose_tail(self):
        for series in ("= X + (1/6)X^3 + ...", "= X + (1/6)X^3 + (3/40)X^5 + ...",
                       "= X + (1/6)X^3 + (3/40)X^5 + (15/336)X^7 + ..."):
            with self.subTest(series=series):
                self.assertTrue(_is_formula(series))
                text = "Approximate Asin(X) to 3rd order ~" + series + "\n"
                document = parse_document(text.encode(), "fixture.md")
                self.assertTrue(any(series in span.text for span in document.immutable_spans))
                self.assertFalse(any(series in span.text for span in document.editable_spans))
                mixed = text.rstrip() + " Returns an approximation for all valid input range.\n"
                self.assertFalse(_is_formula(series + " Returns an approximation"))
                self.assertTrue(any("Returns an approximation" in span.text
                                    for span in parse_document(mixed.encode(), "fixture.md").editable_spans))
        for prose in ("= X + incorrect words", "= X + (1/6)X^3 + ... explain", "= X + (1/6X^3"):
            self.assertFalse(_is_formula(prose))

    def test_prepare_source_required_spans_and_both_gates_accept_parenthetical_rewrites(self):
        work = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "reprose_parenthetical_fixtures"
        work.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(prefix="parentheticals-", dir=work) as directory:
                root = Path(directory)
                source_root = root / "source"
                source_root.mkdir()
                rows = []
                cases = []
                for index, (description, replacements) in enumerate(zip(DESCRIPTIONS, REWRITES, strict=True)):
                    for shape in ("paragraph", "table"):
                        rel = f"fixture/{shape}-{index}.md"
                        source = description + "\n" if shape == "paragraph" else (
                            "| Name | Description |\n| --- | --- |\n| Entry | " + description + " |\n"
                        )
                        (source_root / rel.split("/", 1)[1]).write_bytes(source.encode())
                        rows.append({"skill": "fixture", "file": rel})
                        cases.append((rel, replacements))
                manifest = root / "manifest.json"
                manifest.write_text(json.dumps({"entries": rows}), encoding="utf-8", newline="\n")
                (root / "policy.json").write_bytes((ROOT / "kaizen_components/reprose_engine/default_policy.json").read_bytes())
                campaign = Campaign(
                    root=root, config_path=root / "campaign.json",
                    raw={"source_manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
                         "policy_sha256": sha256((root / "policy.json").read_bytes()).hexdigest()},
                    skill="fixture", source_root=source_root, source_manifest=manifest,
                    policy_path=root / "policy.json", report_root=root / "reports",
                    working_root=root / "working", tool_hashes={},
                )
                for rel, replacements in cases:
                    with self.subTest(rel=rel):
                        prepared = _prepare_source(campaign, rel)
                        self.assertTrue(prepared.required_spans)
                        patches = []
                        for span in prepared.required_spans:
                            candidate = span.text
                            for old, new in replacements:
                                candidate = candidate.replace(old, new)
                            patches.append({"span_id": span.span_id, "replacement_text": candidate})
                        prelint = lint_submission(prepared, patches)
                        self.assertFalse(prelint["warnings"], prelint)
                        verdict = verify_candidate(
                            prepared.source_raw, rel, patches,
                            source_sha256=prepared.source_sha256,
                            required_span_ids=[span.span_id for span in prepared.required_spans],
                            document=prepared.document,
                        )
                        self.assertTrue(verdict.deterministic_ok, verdict.to_dict())
        finally:
            work.rmdir()

    def test_complete_declarations_share_strict_protection(self):
        for declaration in DECLARATIONS:
            with self.subTest(declaration=declaration):
                self.assertTrue(is_standalone_function_declaration(declaration))
                self.assertTrue(_is_flattened_functional_code(declaration))
                self.assertFalse(is_function_head_fragment(declaration))
                self.assert_protected(declaration)

    def test_unfinished_heads_preserve_nested_parentheses_and_quoted_closers(self):
        fragments = (
            "void Run(", "Result run(const Value& value,",
            "Result run(int count = sizeof(Value),",
            "Result run(void (*callback)(int, float),",
            'Result run(const char* value = ")",',
            "Result run(std::function<void(int, float)> callback,",
        )
        for fragment in fragments:
            with self.subTest(fragment=fragment):
                self.assertTrue(is_function_head_fragment(fragment))
                self.assert_protected(fragment)

    def test_closed_parentheses_do_not_masquerade_as_unfinished_heads(self):
        for source in (
            "How often (in seconds) we will warn about the number of queries",
            "dispatcher request(s) as a single request.",
            "Result run(Value value) with some trailing explanation",
        ):
            with self.subTest(source=source):
                self.assertFalse(is_function_head_fragment(source))

    def test_protected_historical_syntax_and_notice_edits_still_block(self):
        sources = (
            "template<> struct InternalLinkType< __COUNTER__ - CounterBase >",
            "template<> void AddItemData ( FVector ItemValue )",
            "namespace UE { namespace CADKernel { enum ECriterion { Size = 0, "
            "MaxSize = 1, MinSize = 2, Angle = 3, Sag = 4, CADCurvature = 5, None = 255, } } }",
            "template<int32 Valence, std::enable_if_t<(Valence >=2 &&Valence<=4), int >> "
            "FPBDSpringConstraintsBase ( const FSolverParticlesRange & Particles, "
            "const TArray < TVector < int32, Valence > > & InConstraints, "
            "const TConstArrayView< FRealSingle > & StiffnessMultipliers, "
            "const FSolverVec2 & InStiffness, bool bTrimKinematicConstraints, "
            "FSolverReal MaxStiffness )",
            "Copyright Epic Games, Inc. All Rights Reserved.",
            "FThing(const Value& Value)", "~FThing()", "operator bool()",
        )
        for source in sources:
            with self.subTest(source=source):
                self.assert_protected(source)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.configuration",
        "kaizen_components.reprose_engine.campaign.submission",
        "kaizen_components.reprose_engine.markdown.code_detection",
        "kaizen_components.reprose_engine.markdown.declaration_syntax",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.verification.candidate_verification",
        "kaizen_components.reprose_engine.verification.prelint",
        "kaizen_components.reprose_engine.verification.text_signatures",
    ],
}


if __name__ == "__main__":
    unittest.main()
