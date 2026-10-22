"""Source-selected labels must not expose nested Markdown as authorable text, and prose that holds a structure token an
export left in it, such as an arrow written `-->`, keeps that token when reworded while no answer adds one."""

import unittest

from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.markdown.document_model import PatchError


INNER = "[FRigidClustering](API/Runtime/Chaos/FRigidClustering)"
SOURCE = (
    "Access Visitor Walk all the decendents of the current cluster and execute FVisitorFunction. "
    "FVisitorFunction = [" + INNER + "& Clustering, FRigidHandle RigidHandle]"
    "(https://dev.epicgames.com/documentation/unreal-engine/" + INNER
    + "&%20Clustering,%20FRigidHandle%20RigidHandle){}\n"
)


class NestedLinkSpanTests(unittest.TestCase):
    def document(self, source=SOURCE):
        return parse_document(source.encode(), "fixture.md")

    def test_witnessed_source_identity_patches_render(self):
        document = self.document()
        patches = {span.span_id: span.text for span in document.spans if span.kind == "prose"}
        self.assertTrue(patches)
        self.assertEqual(render_document(document, patches), SOURCE.encode())
        self.assertFalse(any("](" in text for text in patches.values()))

    def test_inner_label_and_destination_are_immutable(self):
        document = self.document()
        start = SOURCE.index(INNER)
        end = start + len(INNER)
        spans = [span for span in document.spans if span.start < end and span.end > start]
        self.assertTrue(spans)
        self.assertTrue(all(span.kind == "immutable" for span in spans))
        for span in spans:
            with self.subTest(span=span.span_id), self.assertRaises(PatchError):
                render_document(document, {span.span_id: span.text.replace("FRigidClustering", "OtherType")})

    def test_outer_prose_can_change_without_inner_structure_changes(self):
        source = (
            "[Consult the detailed information about " + INNER
            + " when determining which operations the active reader can perform.](outer-target)\n"
        )
        document = self.document(source)
        span = next(span for span in document.spans
                    if span.kind == "prose" and "Consult the detailed information" in span.text)
        rendered = render_document(document, {span.span_id: span.text.replace("Consult", "Read", 1)})
        self.assertEqual(rendered, source.replace("Consult", "Read", 1).encode())

    def test_new_link_markup_in_prose_still_rejected(self):
        document = self.document()
        span = next(span for span in document.spans if span.kind == "prose")
        with self.assertRaises(PatchError):
            render_document(document, {span.span_id: span.text + " [new](destination)"})

    def test_deep_child_structure_and_code_stay_protected(self):
        child = "[Nested " + INNER + " and `Read()`](middle-target)"
        source = "[Consult the detailed information about " + child + " for every available operation.](outer-target)\n"
        document = self.document(source)
        patches = {span.span_id: span.text for span in document.spans if span.kind == "prose"}
        self.assertEqual(render_document(document, patches), source.encode())
        for text in patches.values():
            self.assertNotIn("](", text)
            self.assertNotIn("Read()", text)

    def test_a_token_its_source_holds_may_be_kept_and_never_added(self):
        # An arrow, a broken link's residue and a zero-width no-break space an export left in prose reach the author,
        # while bracketed text stays the parser's.
        source = ("Launch a separate server so the team can test offline --> server workflows from the game.\n\n"
                  "The export left the diagram ](diagram-list.png) below this paragraph about every option.\n\n"
                  "Pass the [optional] flag when the reader wants the extra detail in the report.\n\n"
                  "Use QStat\ufeff to gather statistics from each online game server in the list.\n")
        document = self.document(source)
        prose = [span for span in document.spans if span.kind == "prose"]
        self.assertEqual(render_document(document, {span.span_id: span.text for span in prose}), source.encode())
        self.assertTrue(any(span.kind == "immutable" and "[optional]" in span.text for span in document.spans))
        arrow = next(span for span in prose if "-->" in span.text)
        reworded = "Start a separate server so the team can try offline --> server workflows inside the game."
        self.assertEqual(render_document(document, {arrow.span_id: reworded}),
                         source.replace(arrow.text, reworded).encode())
        for token in ("-->", "](", "\ufeff"):
            span = next(span for span in prose if token in span.text)
            with self.subTest(token=ascii(token)), self.assertRaises(PatchError):
                render_document(document, {span.span_id: span.text + " and " + token + " again"})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.markdown.document_model",
    ],
}


if __name__ == "__main__":
    unittest.main()
