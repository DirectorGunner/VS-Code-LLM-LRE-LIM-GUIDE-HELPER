"""Classification follows document syntax across publishers, paths, and library symbols."""
import re
import unittest

from kaizen_components.reprose_engine.classification import catalog
from kaizen_components.reprose_engine.markdown.document_api import parse_document, render_document
from kaizen_components.reprose_engine.campaign.span_selection import _required_narrative_spans

# The rule files for statements, markup, structured values, comment tails and names, each with the syntax its IDs name.
NEW_RULE_FILES = {"common/python_statements.toml": "python", "common/shell_command_lines.toml": "shell",
                  "common/javascript_statements.toml": "javascript", "common/rust_statements.toml": "rust",
                  "common/lua_statements.toml": "lua", "common/markup_elements.toml": "markup",
                  "common/structured_values.toml": "structured", "common/comment_tails.toml": "comments",
                  "common/inline_names.toml": "names"}
# Every word with a capital letter that those rules carry: syntax and format names, a language's own standard names,
# English words and neutral identifiers. A word joins only once it is shown to name no product or library.
REVIEWED_WORDS = frozenset("""
A ALL APP Account An Ask BUILD BaseProps Build Button C CDATA CPU Call ChildItem Circle Click Clone Close Comments
Component Config Create Creating DOCTYPE Debug Define Display Documentation Each Edit Enabled English Error Event
FINISHED Force FromStr Functions Get HOME HTML Handler Hello ITEMS If Implement Import Initialize Install Installing
Item ItemProperty JSON Keys Let List Local Location Lowercase MAX MODE Main Manager Map Mark Mention Meters Mixin Mode
Module Name New Note Now Object Open Opening Option PATH PS Panel Parse PartialEq Path Paths Pipe Point Pool PowerShell
Preserve Print Process Project Promise Props Pure PurePath Queue Read Record Recurse Register Restart Result Return Run
See Server Session Set Settings Shape Size Some Sort Square Start Started T T07 TOML Table Temp Texture That The
ToolPanel Total True Type Use Value Vec Widget Worker Wow Wrap Write XML YAML Z loadSettings
""".split())


class TemplateGeneralityTests(unittest.TestCase):
    def prose(self, text, rel="handbook/topic.md", profile="cpp-api"):
        document = parse_document(text.encode(), rel, catalog=catalog.load_catalog(profile=profile))
        self.assertEqual(render_document(document, {}), text.encode())
        return document, [span.text for span in _required_narrative_spans(document)]

    def test_packs_are_named_for_shared_syntax(self):
        selected = catalog.load_catalog()
        self.assertIn("common", selected.profiles)
        self.assertTrue({"common", "cpp"}.issubset(selected.profiles["cpp-api"]))
        declared = {pack for packs in selected.profiles.values() for pack in packs}
        self.assertTrue({name.split('/')[0] for name in selected.files if '/' in name}.issubset(declared))

    def test_new_rules_name_their_syntax_and_no_product(self):
        rules = [rule for rule in catalog.load_catalog().rules if rule["file"] in NEW_RULE_FILES]
        self.assertEqual({rule["file"] for rule in rules}, set(NEW_RULE_FILES))
        found = set()
        for rule in rules:
            with self.subTest(rule=rule["id"]):
                self.assertEqual(rule["id"].split(".")[:2], ["common", NEW_RULE_FILES[rule["file"]]])
            texts = [rule["id"], rule["description"], rule.get("rationale", ""), rule["effect"]["reason"],
                     rule["effect"]["content_kind"]]
            for fixture in rule["fixtures"]:
                texts += [fixture["name"], fixture["input"], *fixture["protected"], *fixture.get("rewrite", ())]
            found.update(word for text in texts for word in re.findall(r"[A-Za-z][A-Za-z0-9]*", text)
                         if not word.islower())
        self.assertEqual(sorted(found - REVIEWED_WORDS), [])

    def test_copyright_holders_and_notice_forms_do_not_select_the_document(self):
        for notice in ("Copyright 2026 Example Contributors.", "Copyright (c) 2020-2026 A. Author.",
                       "Copyright Research Group. All Rights Reserved.", "© 2026 Documentation Collective"):
            for rel in ("manual/guide.md", "reference/legal.md"):
                with self.subTest(notice=notice, rel=rel):
                    _, prose = self.prose(notice + "\n\nRead the detailed instructions.\n", rel, profile="common")
                    self.assertEqual(prose, ["Read the detailed instructions."])
        _, prose = self.prose("Copyright policy varies across jurisdictions.")
        self.assertEqual(prose, ["Copyright policy varies across jurisdictions."])

    def test_linked_cpp_declarations_accept_any_destination(self):
        for destination in ("https://reference.example.net/types/vector", "../types/vector.md", "#vector"):
            declaration = f"const [Vector]({destination})<[Value](../value.md)>* result = make_vector();"
            with self.subTest(destination=destination):
                _, prose = self.prose(declaration + "\n\nRead the result before continuing.")
                self.assertEqual(prose, ["Read the result before continuing."])

    def test_lookup_records_preserve_names_and_numeric_arguments_under_arbitrary_paths(self):
        for macro in ("MAP_RANGE", "MESSAGE_CODE", "TOKEN_ENTRY"):
            text = ("# Lookup reference\n\nThese records map labels to values.\n\n"
                    "| Entry | Description |\n| --- | --- |\n"
                    f"| Basic letters {macro}(0x0080) | Describes the supported range. |\n")
            for rel in ("encoding/reference.md", "network/status.md"):
                with self.subTest(macro=macro, rel=rel):
                    document, prose = self.prose(text, rel)
                    self.assertIn("These records map labels to values.", prose)
                    self.assertIn("Describes the supported range.", prose)
                    self.assertFalse(any("Basic letters" in part or macro in part for part in prose))
                    self.assertTrue(any("Basic letters" in span.text for span in document.immutable_spans))

    def test_whole_document_exclusion_does_not_follow_its_filename(self):
        text = "Read these ordinary instructions before continuing."
        for rel in ("references/register-character-range.md", "book/chapter.md", "api/reference.md"):
            _, prose = self.prose(text, rel)
            self.assertEqual(prose, [text])

    def test_flattened_lookup_records_keep_adjacent_paragraphs_editable(self):
        for record in ("Basic Letters Extended Letters MAP_RANGE ( 0x0080 )", "Network Timeout MESSAGE_CODE(42)"):
            _, prose = self.prose(record + "\n\nRead the label before looking up the value.")
            self.assertEqual(prose, ["Read the label before looking up the value."])
        _, prose = self.prose("Please use MESSAGE_CODE(42)")
        self.assertEqual(prose, ["Please use"])

    def test_macro_names_and_calls_are_structural(self):
        for call in ("ASSERT_VALID(value);", "META_FIELD(Category)", "assert_valid(value);", "validate(value)"):
            with self.subTest(call=call):
                _, prose = self.prose(call + "\n\nThe value must satisfy the documented conditions.")
                self.assertEqual(prose, ["The value must satisfy the documented conditions."])
        _, prose = self.prose("Please validate the value before reading it.")
        self.assertEqual(prose, ["Please validate the value before reading it."])

    def test_terminated_calls_protect_arbitrary_functions_inside_narrative(self):
        for call in ("geometry::distance(a, b);", "transmit(make_packet(value));", "ComputeDistance(a, b);"):
            with self.subTest(call=call):
                document, prose = self.prose("Run " + call + " before reading the result.")
                self.assertIn("before reading the result.", prose)
                self.assertFalse(any(call in part for part in prose))
                self.assertTrue(any(call in span.text for span in document.immutable_spans))

    def test_directory_and_type_prefixes_are_not_project_specific(self):
        for path in ("/lib/include/vector.hpp", "./src/reader.cpp", r"source\library\include\format.h"):
            with self.subTest(path=path):
                _, prose = self.prose("Read " + path + " before editing the implementation.")
                self.assertIn("before editing the implementation.", prose)
                self.assertFalse(any(path in part for part in prose))
        for typename in ("ZVector", "QPointer", "BHandle"):
            _, prose = self.prose(f"Read {typename}* before changing the allocation.")
            self.assertFalse(any(typename in part for part in prose))

    def test_navigation_breadcrumbs_use_link_hierarchy_without_a_publisher(self):
        from kaizen_components.reprose_engine.verification.text_signature_spans import _is_exact_api_navigation_breadcrumb
        for origin in ("https://docs.example.net", "https://reference.example.org/manual"):
            value = f"[reference]({origin}/reference) > [reference/types]({origin}/reference/types)"
            self.assertTrue(_is_exact_api_navigation_breadcrumb(value))
            self.assertFalse(_is_exact_api_navigation_breadcrumb(value.replace('/reference/types)', '/unrelated)')))
        self.assertFalse(_is_exact_api_navigation_breadcrumb("[Read the guide](https://docs.example.net/reference)"))

    def test_acronyms_with_explanations_do_not_become_macro_calls(self):
        for source in ("Calculate SVD (singular value decomposition) for the matrix.",
                       "Use MPI (to allow access to layer parameters).",
                       "DEPRECATED, use GetRaw() with one argument or GetRawImage()",
                       "DEPRECATED , use GetRaw() with one argument or GetRawImage()",
                       "CPU evaluation of every vertex (returned in component space)",
                       "RAII helper for cached values (as they are stored on the stack)",
                       "Assignment operator for other (usually derived) types",
                       "RAII-style scope locking of a primitive (with optional timeout)"):
            with self.subTest(source=source):
                _, prose = self.prose(source)
                self.assertEqual(prose, [source])

    def test_directives_inside_explanations_remain_exact(self):
        from kaizen_components.reprose_engine.markdown.document_model import PatchError
        source = "The header uses #define MAP_RECORD(KEY, VALUE) before declaring entries."
        document, prose = self.prose(source)
        self.assertIn("The header uses", prose)
        self.assertIn("before declaring entries.", prose)
        protected = next(span for span in document.immutable_spans if '#define' in span.text)
        with self.assertRaises(PatchError):
            render_document(document, {protected.span_id: protected.text.replace('#define', '#undef')})

    def test_operator_declarations_keep_any_mixed_case_type_prefix(self):
        for typename in ("QArchive", "ZArchive", "ArchiveStream"):
            declaration = f"virtual {typename}& operator<< ({typename}& archive, const RecordData& value)"
            with self.subTest(typename=typename):
                _, prose = self.prose(declaration)
                self.assertEqual(prose, [])

    def test_linked_signature_types_use_the_same_language_grammar(self):
        for origin in ('https://docs.example.net', '../reference'):
            source = f"virtual [QArchive]({origin}/archive)& operator<< (const [QRecord]({origin}/record)& record)"
            _, prose = self.prose(source)
            self.assertEqual(prose, [])

    def test_linked_type_mentions_do_not_freeze_following_prose(self):
        source = "[QWidget](../widget) describes the state used by callbacks (including deferred work)"
        _, prose = self.prose(source)
        self.assertEqual(prose, ["describes the state used by callbacks (including deferred work)"])

    def test_linked_calls_and_parenthetical_numbers_keep_surrounding_prose_editable(self):
        for source, expected in (
            ("[Interface(s)](../interface) for platform feature modules and streaming services",
             "for platform feature modules and streaming services"),
            ("[Init()](../init) must be done inside Begin/End on the owning object",
             "must be done inside Begin/End on the owning object"),
            ("[Registry::Find()](../find) can be used to look up a registered [ServiceType](../service), if available",
             "can be used to look up a registered"),
            ("Fills the OutPaddingSize with CVar overrides (Sets padding to 0 for values that are not set).",
             "CVar overrides (Sets padding to 0 for values that are not set)."),
        ):
            with self.subTest(source=source):
                _, prose = self.prose(source)
                self.assertTrue(any(expected in fragment for fragment in prose), prose)

    def test_linked_initializer_retains_flattened_code_and_comments(self):
        source = ('RecordCollection* [records(CreateCollection())](../create); '
                  'records->Add(10, "Group"); // Create a group and add 10 elements. '
                  'RecordArray& values = records->Get("Group"); '
                  '// Read values for (int i = 0; i < values.Size(); i++) { values[i] = i; }')
        _, prose = self.prose(source)
        self.assertEqual(prose, [])

    def test_typed_initializers_and_terminated_declarators_preserve_their_examples(self):
        for source in ("QRecord value = MakeRecord(); value.Read();",
                       "RecordBag value; if (value.Read()) { Process(value); }",
                       "const VectorPoint start = GetPosition() - GetOffset();"):
            with self.subTest(source=source):
                _, prose = self.prose(source)
                self.assertEqual(prose, [])

    def test_operator_arrays_and_single_letter_type_parameters_are_source_syntax(self):
        for source in ("void operator delete[] (void* pointer, size_t size)",
                       "void* operator new[] (size_t size)",
                       "const X* operator->() const", "X operator= (X value)"):
            with self.subTest(source=source):
                _, prose = self.prose(source)
                self.assertEqual(prose, [])

    def test_inheritance_chains_accept_linked_nodes_and_nested_types(self):
        for source in ("BaseType → [DerivedType](../types/derived) → **ConcreteType**",
                       "node::Base<Item, Allocator> → [node::Derived](https://docs.example.net/derived)",
                       "Wrapper< Nested<Item>, Mode::Shared > → [Derived](../derived)"):
            with self.subTest(source=source):
                _, prose = self.prose(source)
                self.assertEqual(prose, [])
        _, prose = self.prose("Read BaseType → DerivedType before choosing an implementation.")
        self.assertTrue(any("before choosing an implementation." in part for part in prose))

    def test_exported_signatures_do_not_require_complete_cpp_parameter_syntax(self):
        for source in ("void ForEachValue ( Callback < void, const ValueChannel &)> callback ) const",
                       "virtual void Enumerate ( const CompiledFilter & filter, FunctionRef < bool &&)> callback )",
                       "ZBOX operator+ ( const PointType& point ) const",
                       "VectorRegister( a.x*b.x, a.y*b.y, a.z*b.z )"):
            with self.subTest(source=source):
                _, prose = self.prose(source)
                self.assertEqual(prose, [])
        _, prose = self.prose("ParticleCollisions array (which contains all collisions for this frame)")
        self.assertEqual(prose, ["ParticleCollisions array (which contains all collisions for this frame)"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": [
        "kaizen_components.reprose_engine.campaign.span_selection",
        "kaizen_components.reprose_engine.classification.catalog",
        "kaizen_components.reprose_engine.markdown.document_api",
        "kaizen_components.reprose_engine.markdown.document_model",
        "kaizen_components.reprose_engine.verification.text_signatures",
        "kaizen_components.reprose_engine.verification.text_signature_spans",
    ],
}


if __name__ == "__main__":
    unittest.main()
