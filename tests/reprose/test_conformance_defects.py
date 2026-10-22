"""Conformance source defects and code classes: a long line of several statements and a comment that swallowed code,
in C-family code or code with no language, digit members and split identifiers inside code, lost Python and YAML
indentation, fences, runs of headings, table cells, HTML tables holding code, code merged into prose, broken links and
retrieval corpora, and the class of each example, where a fragment, a transcript and pseudocode stand as what they are
rather than failing a compile rule."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure", "subjects": [
    "kaizen_components.reprose_engine.conformance.code_syntax",
    "kaizen_components.reprose_engine.conformance.defects",
    "kaizen_components.reprose_engine.conformance.reprose"]}

import importlib.util
import sys
import unittest
from unittest import mock

from kaizen_components.reprose_engine.conformance import code_syntax, defects, markdown, reprose, units
from kaizen_components.reprose_engine.conformance.inventory import _code

PATH = "references/notes.md"
# Neutral forms of retained cases: flattened Rust and JavaScript examples, and a shader-like function that follows a
# sentence on one paragraph line, with identifiers split beside their underscores.
RUST = ("fn total(items: &[u32]) -> u32 { let mut sum = 0; for item in items { sum += item; } let count = items.len(); "
        "let mean = sum / count as u32; println!(\"{} {}\", sum, mean); sum }")
SCRIPT = ("function total(items) { let sum = 0; for (let i = 0; i < items.length; i++) { sum += items[i]; } "
          "const count = items.length; const mean = sum / count; console.log(sum, mean); return sum; }")
LOOP = "for (let i = 0; i < 10; i++) { total = total + values[i] * weights[i] + offsets[i] - corrections[i]; }"
KERNEL = ("The following code mirrors the image by reading pixels by position. // Mirror by position __KERNEL__ "
          "float3 mirror(int p_Width, int p_Height, int p_X, int p_Y, __ SAMPLER__ p_Source) { const bool left = "
          "(p_X < (p_Width / 2)); const float r = left ? sample(p_Source, p_X, p_Y) : sample(p_Source, p_ Width - 1 "
          "- p_X, p_Y); return make_color(r, r, r); }")
YAML = importlib.util.find_spec("yaml") is not None
LEXER = importlib.util.find_spec("pygments") is not None


def found(text):
    """Each finding of one Markdown text as (code, line, detail), read the way the inventory reads a file: its code
    blocks with their classes, and the code the Reprose parser finds in its prose."""

    raw = text.encode("utf-8")
    blocks = markdown.blocks(raw)
    items = [dict(item, content=code_syntax.content(raw[item["start"]:item["end"]], item["fenced"], item["closed"]),
                  language_name=item["language"])
             for item in (_code(raw, code) for unit in units.units(raw, blocks, 100) for code in unit["code"])]
    reported = defects.markdown(PATH, raw, blocks, items, reprose.prose_code(raw, PATH, blocks))
    return [(item["code"], item["line"], item["detail"]) for item in reported]


class FlattenedCode(unittest.TestCase):
    def test_a_long_line_of_several_statements(self):
        for label, line in (("rust", RUST), ("javascript", SCRIPT)):
            with self.subTest(label=label):
                self.assertEqual(found(f"```{label}\n{line}\n```\n"),
                                 [("flattened_code", 2, "several statements on one line")])

    def test_short_lines_and_loop_headers_stay(self):
        self.assertEqual(found("```javascript\nfunction f(a) { let b = a; let c = b; return c; }\n```\n"), [])
        # A loop header's semicolons end no statement.
        self.assertEqual(found(f"```javascript\n{LOOP * 2}\n```\n"), [])

    def test_a_comment_that_swallowed_code(self):
        text = ("```cpp\n// apply the gain float apply(float x) { return x * gain; }\n// plain comment\n"
                "// first; then the rest\n// size; return size;\n// helper __KERNEL__ float f(float x)\n"
                "// note {x = 1;}\nconst char* u = \"https://example.com/a; return x\";\n```\n")
        self.assertEqual(found(text), [("flattened_code", line, "code after a // comment") for line in (2, 5, 6, 7)])

    def test_code_with_no_language_is_read_as_c_family_code(self):
        # A retained case: the example lost its line breaks, so each comment ran into the declaration after it.
        # A commented-out statement, with a space before it, stays.
        text = ("```\n// Wrong: unlisten is called before the listener is registeredconst unlisten = listen('done', "
                "(event) => {});\n// unlisten outside of the event handler scope:let event_id = app.listen(\"done\", "
                "|event| {});\n// keep the handle for later\n// let handle = app.handle();\n```\n")
        self.assertEqual(found(text), [("missing_language", 1, "a fence with no language"),
                                       ("flattened_code", 2, "code after a // comment"),
                                       ("flattened_code", 3, "code after a // comment")])
        self.assertEqual(found(f"```\n{SCRIPT}\n```\n"), [("missing_language", 1, "a fence with no language"),
                                                          ("flattened_code", 2, "several statements on one line")])

    def test_code_behind_the_indentation_a_lost_line_break_left(self):
        # Retained cases: a Rust example and a JSON-with-comments list and map lost their line breaks, so each comment
        # ran on into the next line's code behind that line's indentation. A commented-out statement after the opener,
        # a declaration word with no assignment and strings one space apart stay.
        text = ("```\nfn main() {    // runs before the app starts    let tools = tools::init();    run(tools);}\n"
                "{  \"resources\": [      // placed below the resource folder      \"./path/to/file.txt\",\n"
                "      // copied to the folder root      \"docs/a.md\": \"a.md\",\n//    let kept = 1;\n"
                "// let the reader decide  let alone the writer\n// the values \"a\", then \"b\" follow\n```\n")
        self.assertEqual(found(text), [("missing_language", 1, "a fence with no language"),
                                       ("flattened_code", 2, "code after a // comment"),
                                       ("flattened_code", 3, "code after a // comment"),
                                       ("flattened_code", 4, "code after a // comment")])

    def test_a_hash_comment_holds_prose(self):
        self.assertEqual(found("```python\n# apply the gain float apply(float x) { return x * gain; }\n```\n"), [])


class Identifiers(unittest.TestCase):
    def test_a_one_letter_member_after_an_operator(self):
        # (y.5) is (y-.5) with its minus lost; a version such as q.1.2 stays.
        self.assertEqual(found("```c\nx = (y.5) + z.25 * w.75 - (q.1.2);\n```\n\nRead `(y.5)` as `(y-.5)`.\n"),
                         [("digit_member", 2, "w.75"), ("digit_member", 2, "y.5"), ("digit_member", 2, "z.25"),
                          ("digit_member", 5, "y.5")])

    def test_names_strings_and_comments_stay(self):
        text = ("```bash\nencode --codec h.264 --cert x.509\n```\n\n```c\nconst char *codec = \"(y.5)\"; // (y.5)\n"
                "```\n\n```python\nvalue = 1  # (y.5) and m_ Width\n```\n")
        self.assertEqual(found(text), [])

    def test_identifiers_split_beside_an_underscore(self):
        text = "```python\nm_ Width = 1\np _B = 2\n__ SAMPLER__ = 3\n```\n\nUse `m_ Value` and `p _B` here.\n"
        self.assertEqual(found(text), [("split_identifier", 2, "m_ W"), ("split_identifier", 3, "p _B"),
                                       ("split_identifier", 4, "__ SAMPLER__"), ("split_identifier", 7, "m_ V"),
                                       ("split_identifier", 7, "p _B")])


class CodeInProse(unittest.TestCase):
    def test_a_function_after_a_sentence(self):
        self.assertEqual(found(KERNEL + "\n"), [("code_in_prose", 1, KERNEL[:80]),
                                                ("split_identifier", 1, "__ SAMPLER__"),
                                                ("split_identifier", 1, "p_ W")])

    def test_a_line_with_no_prose(self):
        line = "__KERNEL__ float3 mirror(int p_Width, int p_ Height) { return make_color(0, 0, 0); }"
        self.assertEqual(found(line + "\n"), [("code_in_prose", 1, line[:80]), ("split_identifier", 1, "p_ H")])

    def test_a_statement_the_parser_left_partly_in_prose(self):
        line = "See the rule f(x) { y = 1; } before drawing."
        self.assertEqual(found(line + "\n"), [("code_in_prose", 1, line)])

    def test_code_spans_links_and_urls_are_set_aside(self):
        # The code span's split identifier is found once, by the code span check, and the URL holds no member.
        line = "Use `m_ Value` here: void f(int a) { g(a); }"
        self.assertEqual(found(line + "\n"), [("code_in_prose", 1, line), ("split_identifier", 1, "m_ V")])
        line = "See https://example.com/?ver=v.2 then void f(int a) { g(a + (b.5)); }"
        self.assertEqual(found(line + "\n"), [("code_in_prose", 1, line), ("digit_member", 1, "b.5")])

    def test_underscore_emphasis_is_no_split_identifier(self):
        line = "Use the _plugin_ entry: void f(int a) { g(a); }"
        self.assertEqual(found(line + "\n"), [("code_in_prose", 1, line)])

    def test_sentences_that_name_code_stay(self):
        for line in ("Call mirror(p_Source) before drawing; it returns a copy.",
                     "Write `if (ready) { draw(); }` first; placeholders such as {name} and { key: value } stay."):
            with self.subTest(line=line):
                self.assertEqual(found(line + "\n"), [])

    def test_ranges_are_byte_offsets_without_the_surrounding_space(self):
        raw = ("\ufeffLe code répète l’image. // miroir __KERNEL__ float3 mirror(int p_X) "
               "{ return p_ X; }\r\n  void g(int a) { h(a); }  \r\n").encode("utf-8")
        first = raw.index(b"\r\n")
        second = raw.index(b"void")
        self.assertEqual(reprose.prose_code(raw, PATH, markdown.blocks(raw)),
                         [[3, first], [second, second + len(b"void g(int a) { h(a); }")]])


class Indentation(unittest.TestCase):
    def test_python_whose_bodies_lost_their_indentation(self):
        self.assertEqual(found("```python\nclass Queue:\ndef put(self, item):\nself.items.append(item)\n```\n"),
                         [("lost_indentation", 1,
                           "line 2: expected an indented block after class definition on line 1")])

    def test_a_comment_an_elision_or_a_session_stands_in_for_a_body(self):
        # Python refuses each, so each is refused code for its repair to judge, and none lost its indentation.
        for body in ("def f():\n    # body\nx = 1", "def f():\n...", ">>> def f():\n... return 1"):
            with self.subTest(body=body):
                self.assertEqual([code for code, _line, _detail in found(f"```python\n{body}\n```\n")],
                                 ["refused_code"])

    def test_yaml_whose_nesting_was_flattened(self):
        self.assertEqual(found("```yaml\nouter:\ninner:\nkey: 1\n```\n"),
                         [("lost_indentation", 1, "keys with no value above sibling keys")])
        for body in ("outer:\n  inner: 1", "outer:\ninner: 1", "outer:\n  # holds the inner keys\ninner:\nkey: 1"):
            with self.subTest(body=body):
                self.assertEqual(found(f"```yaml\n{body}\n```\n"), [])


class Fences(unittest.TestCase):
    def test_a_fence_with_no_language(self):
        for text in ("```\nplain words\n```\n", "~~~\nplain words\n~~~\n"):
            with self.subTest(text=text):
                self.assertEqual(found(text), [("missing_language", 1, "a fence with no language")])

    def test_a_fence_that_never_closes(self):
        self.assertEqual(found("Text.\n\n```python\nvalue = 1\n"), [("unclosed_fence", 3, "the fence never closes")])

    def test_a_fence_line_read_as_text(self):
        # A backtick in its info string makes the line text, so the closing line opens a fence of its own.
        self.assertEqual(found("```js`\nvalue = 1\n```\n"),
                         [("malformed_fence", 1, "a fence line read as text"),
                          ("missing_language", 3, "a fence with no language"),
                          ("unclosed_fence", 3, "the fence never closes")])


class RefusedCode(unittest.TestCase):
    def test_a_labelled_block_its_parser_refuses(self):
        self.assertEqual(found("Text.\n\n```json\nnot json\n```\n"), [("refused_code", 3, "json: not JSON")])
        self.assertEqual(found("```toml\na = \n```\n")[0][:2], ("refused_code", 1))

    @unittest.skipUnless(LEXER, "Pygments is optional")
    def test_a_glyph_an_export_left_in_lexed_code(self):
        self.assertEqual(found("```rust\npub fn escape_default(c: u8) -> EscapeDefault ⓘ\n```\n"),
                         [("refused_code", 1, "pygments: unexpected 'ⓘ'")])

    def test_a_finding_that_names_the_damage_answers_for_the_refusal(self):
        self.assertEqual(found("```json\n{\"a\": (y.5)}\n```\n"), [("digit_member", 2, "y.5")])

    def test_unlabelled_and_parsed_code_is_no_refused_code(self):
        self.assertEqual(found("```\nnot json\n```\n"), [("missing_language", 1, "a fence with no language")])
        self.assertEqual(found("```json\n{\"a\": 1}\n```\n"), [])


class Headings(unittest.TestCase):
    def test_a_table_read_as_headings(self):
        self.assertEqual(found("Keys:\n\n## Copy\n## Ctrl+C\n## Paste\n## Ctrl+V\n\nUse them anywhere.\n"),
                         [("heading_run", 3, "4 headings with nothing between them")])

    def test_nested_levels_and_a_pair_stay(self):
        for text in ("# A\n## B\n### C\nText.\n", "## One\n## Two\nText.\n"):
            with self.subTest(text=text):
                self.assertEqual(found(text), [])

    def test_a_file_that_ends_in_a_heading(self):
        self.assertEqual(found("Text.\n\n## Next steps\n"), [("detached_heading", 3, "the file ends in a heading")])


class Tables(unittest.TestCase):
    def test_a_row_whose_cells_differ_from_its_header(self):
        # Escaped pipes and pipes inside code spans divide no cells.
        self.assertEqual(found("| a | b |\n| --- | --- |\n| 1 | 2 | 3 |\n| `x|y` | a \\| b |\n"),
                         [("table_cells", 3, "3 cells under 2 headers")])
        self.assertEqual(found("| a | b | c |\n| --- | --- | --- |\n| 1 | 2 |\n"),
                         [("table_cells", 3, "2 cells under 3 headers")])

    def test_an_html_table_holding_code(self):
        self.assertEqual(found("<TABLE>\n<tr><td><pre>x = 1</pre></td></tr>\n</TABLE>\n"),
                         [("html_table_code", 1, "an HTML table holds code")])
        for text in ("<table><tr><td>plain</td></tr></table>\n", "<div><code>x</code></div>\n"):
            with self.subTest(text=text):
                self.assertEqual(found(text), [])


class Classes(unittest.TestCase):
    def assert_class(self, code, label, expected):
        result = code_syntax.classify(code, label)
        self.assertEqual((result["class"], result["parser"], result["detail"]), expected)

    def test_complete_fragment_and_transcript_examples(self):
        for code, label, expected in (
                ("x = 1\n", "python", ("complete", "python", "")),
                ("return x\n", "python", ("fragment", "python", "")),
                (">>> x = 1\n>>> x\n1\n", "pycon", ("transcript", "python", "")),
                (">>> def f():\n...     return 1\n", "python", ("transcript", "python", "")),
                ("$ ls\nnotes.md\n", "console", ("transcript", None, "")),
                ('{"a": 1}\n', "json", ("complete", "json", "")),
                ('"a": 1\n', "json", ("fragment", "json", "")),
                ('{"a": 1, // note\n}\n', "jsonc", ("complete", "json", "comments or trailing commas")),
                ("<a/><b/>\n", "xml", ("fragment", "xml", "")),
                ("a = 1\n", "toml", ("complete", "tomllib", ""))):
            with self.subTest(code=code, label=label):
                self.assert_class(code, label, expected)

    def test_pseudocode_and_illustrations_are_never_compiled(self):
        for code, label, expected in (("for each item in queue:\nreturn item\n", "pseudocode", "pseudocode"),
                                       ("for each item:\n", "algorithm", "pseudocode"),
                                       ("Traceback (most recent call last):\n", "pytb", "illustration"),
                                       ("output\n", "text", "illustration")):
            with self.subTest(label=label):
                self.assert_class(code, label, (expected, None, ""))
        self.assertEqual(found("```pseudocode\nfor each item in queue:\nreturn item\n```\n"), [])

    def test_refused_code_and_unknown_languages_are_unparsed(self):
        for code, label, parser in ((">>> def f(:\n", "python", "python"), ("def f(:\n    pass\n", "python", "python"),
                                    ("not json\n", "json", "json"), ("<a>\n", "xml", "xml"),
                                    ("a = \n", "toml", "tomllib")):
            with self.subTest(code=code, label=label):
                result = code_syntax.classify(code, label)
                self.assertEqual((result["class"], result["parser"]), ("unparsed", parser))
                self.assertTrue(result["detail"].startswith("line 1: ") if parser == "python" else result["detail"])
        self.assert_class("not json\n", "json", ("unparsed", "json", "not JSON"))
        self.assert_class("x\n", "", ("unparsed", None, "no language"))

    @unittest.skipUnless(LEXER, "Pygments is optional")
    def test_lexical_languages_balance_their_delimiters(self):
        for code, label, expected in (
                ("f(a, b);\n", "javascript", ("complete", "pygments", "")),
                ("f(a, b;\n", "javascript", ("fragment", "pygments", "delimiters do not balance")),
                ("echo hi\n", "bash", ("complete", "pygments", "")),
                ("x\n", "nosuchlanguage", ("unparsed", None, "no parser for nosuchlanguage"))):
            with self.subTest(code=code, label=label):
                self.assert_class(code, label, expected)

    @unittest.skipUnless(YAML, "PyYAML is optional")
    def test_yaml_parses_with_pyyaml(self):
        self.assert_class("a: 1\n", "yaml", ("complete", "yaml", ""))
        result = code_syntax.classify("a: [\n", "yaml")
        self.assertEqual((result["class"], result["parser"]), ("unparsed", "yaml"))

    def test_without_the_optional_parsers_code_stays_unparsed(self):
        with mock.patch.dict(sys.modules, {"yaml": None}):
            self.assert_class("a: 1\n", "yaml", ("unparsed", None, "no YAML parser installed"))
        with mock.patch.dict(sys.modules, {"pygments.lexers": None}):
            self.assert_class("f(a, b);\n", "javascript", ("unparsed", None, "no lexer installed"))


class Contents(unittest.TestCase):
    def test_a_code_block_keeps_its_lines_less_their_indentation(self):
        self.assertEqual(code_syntax.content(b"  ```py\n  x = 1\n    y = 2\n  ```\n", True, True), "x = 1\n  y = 2\n")
        self.assertEqual(code_syntax.content(b"```\nopen\n\n\n", True, False), "open\n")
        self.assertEqual(code_syntax.content(b"    a\n      b\n\n", False, True), "a\n  b\n")

    def test_labels_name_their_language(self):
        for label, name in (("py", "python"), ("Python3", "python"), ("sh", "bash"), ("c++", "cpp"), ("yml", "yaml"),
                            ("Pseudo", "pseudocode"), ("{.python}", "python"), ("", ""), ("output", "text"),
                            ("js title=x", "javascript"), ("shell-session", "console"),
                            ("rust,editable,ignore", "rust"), ("{.rust .numberLines}", "rust"), ("svelte", "html")):
            with self.subTest(label=label):
                self.assertEqual(code_syntax.language(label), name)


class LinksAndCorpora(unittest.TestCase):
    def test_a_broken_link_names_its_line_and_reason(self):
        raw = b"Intro.\n\nSee [setup](setup.md).\n"
        self.assertEqual(defects.links(PATH, raw, [(2, "no file")]),
                         [{"code": "broken_link", "path": PATH, "offset": 8, "line": 3, "detail": "no file"}])

    def test_a_retrieval_corpus_in_a_reference_tree(self):
        for path, role, reported in (("references/corpus.jsonl", "artifact", True),
                                     ("tool/references/data/corpus.ndjson", "artifact", True),
                                     ("corpus.jsonl", "artifact", False), ("references/notes.md", "markdown", False)):
            with self.subTest(path=path):
                expected = [{"code": "retrieval_artifact", "path": path, "offset": 0, "line": 1,
                             "detail": "a retrieval corpus in the reference tree"}]
                self.assertEqual(defects.artifact(path, role), expected if reported else [])


if __name__ == "__main__":
    unittest.main()
