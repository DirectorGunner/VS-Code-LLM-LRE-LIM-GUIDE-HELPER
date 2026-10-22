"""Conformance code language: a fence that names no language takes the one a reader would take it to be in, from a
shell session's prompts, a command-line tool's commands or the shell's environment lines, the one language or file
name the text right before it names where the name labels the code, a whole JSON, XML or TOML document, the page's one
labelled language or the language the documentation is about, the strongest evidence whose parser reads the code
winning and a page or subject default holding only as a reader's does; and the engine's label repair that writes it."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure", "subjects": [
    "kaizen_components.reprose_engine.conformance.code_language",
    "kaizen_components.reprose_engine.conformance.code_shape",
    "kaizen_components.reprose_engine.conformance.defects"]}

import importlib.util
import unittest

from kaizen_components.reprose_engine.conformance import code_language, markdown, units
from kaizen_components.reprose_engine.conformance.contracts import encode
from kaizen_components.reprose_engine.conformance.inventory import _code

PATH = "references/notes.md"
LEXER = importlib.util.find_spec("pygments") is not None


def source(text, path=PATH):
    """One Markdown source as the inventory holds it, its code items classified by their labels."""

    raw = text.encode("utf-8")
    blocks = markdown.blocks(raw)
    found = units.units(raw, blocks, 100)
    for number, unit in enumerate(found, start=1):
        unit["id"] = f"u{number}"
        unit["code"] = [_code(raw, item) for item in unit["code"]]
    return {"path": path, "role": "markdown", "bytes": encode(raw), "blocks": blocks, "units": found}


def inferred(text, skill="docs", roots=(), others=(), path=PATH):
    """The (rule, language) inferred for each code item of ``text``, or None, beside ``others``, each (path, text)."""

    sources = [*(source(body, other) for other, body in others), source(text, path)]
    code_language.infer(sources, skill, list(roots))
    return [item["inferred"] and (item["inferred"]["rule"], item["inferred"]["language"])
            for unit in sources[-1]["units"] for item in unit["code"]]


class Evidence(unittest.TestCase):
    def test_a_shell_or_python_session_shows_its_own_form(self):
        self.assertEqual(inferred("```\n$ cargo build\n   Compiling demo\n```\n"), [("session", "console")])
        self.assertEqual(inferred("```\n>>> total = 1 + 1\n>>> total\n2\n```\n"), [("session", "pycon")])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_lines_that_each_run_a_command_line_tool_are_shell(self):
        self.assertEqual(inferred("```\nnpm install\n# then\nnpm run dev\n```\n"), [("command", "bash")])
        self.assertEqual(inferred("```\ncurl https://example.test/items \\\n  --header 'Accept: json'\n```\n"),
                         [("command", "bash")])
        # A word a tool shares with code is no command when an assignment or a call follows it.
        self.assertEqual(inferred("```\nuv = vec2(1.0, 0.5)\n```\n"), [None])

    def test_the_one_language_the_text_before_it_names(self):
        self.assertEqual(inferred("The following Python code adds the totals:\n\n```\ntotal = sum(values)\n```\n"),
                         [("cited", "python")])
        self.assertEqual(inferred("Add this to `Cargo.toml`:\n\n```\n[dependencies]\nserde = \"1\"\n```\n"),
                         [("cited", "toml")])

    def test_a_later_block_of_a_run_takes_nothing_from_the_text_before_the_run(self):
        # A run of blocks is often tabs in different languages, so the text cites the first block alone.
        self.assertEqual(inferred("Write the settings as YAML:\n\n```\na: 1\n```\n\n```\nb: 2\n```\n"),
                         [("cited", "yaml"), None])

    def test_a_passing_mention_names_no_language(self):
        # A mention of another language leaves a text that labels one naming none.
        for text in ("If it crashes, the Rust compiler reports where, and you can run it like this:",
                     "Set these in your shell; otherwise set them in `main()`:",
                     "The arguments go in a JSON object whose keys are camelCase:",
                     "Next comes the Rust side, which must match the annotations in Swift:"):
            with self.subTest(text=text):
                self.assertEqual(inferred(f"{text}\n\n```\nfirst second\n```\n"), [None])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_a_caption_or_a_phrase_that_labels_the_code_names_its_language(self):
        for text, language in (("Using Rust:", "rust"), ("Window of the terminal", "bash"),
                               ("In JavaScript, call it like this:", "javascript"),
                               ("From an administrator PowerShell prompt, add the certificate by running:",
                                "powershell")):
            with self.subTest(text=text):
                self.assertEqual(inferred(f"{text}\n\n```\nfirst second\n```\n"), [("cited", language)])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_a_header_file_names_cpp_where_the_page_or_subject_does_and_c_elsewhere(self):
        header = "In `Counter.h`:\n\n```\nint Count = 0;\n```\n"
        self.assertEqual(inferred(header), [("cited", "c")])
        self.assertEqual(inferred(header + "\nThen `Counter.cpp` defines it.\n"), [("cited", "cpp")])
        self.assertEqual(inferred(header, skill="engine-cpp-api"), [("cited", "cpp")])

    def test_link_destinations_abbreviations_and_versions_name_nothing(self):
        for text in ("See [the guide](guide.md) for this, e.g. in release 1.0.7:\n\n```\nalpha beta\n```\n",
                     "Read https://example.test/setup.py first:\n\n```\nalpha beta\n```\n"):
            with self.subTest(text=text):
                self.assertEqual(inferred(text), [None])

    def test_an_asset_or_domain_name_a_listed_character_or_a_single_word_names_nothing(self):
        # Pygments gives .max, .x and .io languages whose lexers read anything.
        for text in ("Open `Scene.max` and `mesh.x` first:\n\n```\nfirst second\n```\n",
                     "Publish it to crates.io:\n\n```\nfirst second\n```\n",
                     "Allowed characters:\n\n```\n$ & - _ , +\n```\n",
                     "Use other Ruby versions\n\n```\nRVM\n```\n"):
            with self.subTest(text=text):
                self.assertEqual(inferred(text), [None])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_a_toml_document_and_shell_environment_lines_show_their_own_forms(self):
        self.assertEqual(inferred("Then:\n\n```\n[build]\ntarget = [\"riscv64\"]\n```\n", skill="rust"),
                         [("document", "toml")])
        self.assertEqual(inferred("Then:\n\n```\n[/Script/Engine.RendererSettings]\nr.Shadows=1\n```\n"), [None])
        for code in ("export PATH=/opt/tool/bin:$PATH", "RUST_BACKTRACE=1 tauri dev"):
            with self.subTest(code=code):
                self.assertEqual(inferred(f"Then:\n\n```\n{code}\n```\n", skill="rust"), [("command", "bash")])
        self.assertEqual(inferred("Then:\n\n```\nx=1; y=2\n```\n"), [None])
        self.assertEqual(inferred("Then:\n\n```\nA=1 B=2 ./run.sh\n```\n"), [("command", "bash")])

    def test_a_comparison_or_a_setting_is_no_shell_line(self):
        for code in ("BlendMode==Translucent AND ShadingModel==DefaultLit", "sql_mode=STRICT_ALL_TABLES Default"):
            with self.subTest(code=code):
                self.assertEqual(inferred(f"Then:\n\n```\n{code}\n```\n"), [None])

    def test_a_whole_json_or_xml_document_shows_its_own_form(self):
        self.assertEqual(inferred("The reply:\n\n```\n{\"items\": [1, 2]}\n```\n"), [("document", "json")])
        self.assertEqual(inferred("The file:\n\n```\n<config><item id=\"1\"/></config>\n```\n"),
                         [("document", "xml")])
        self.assertEqual(inferred("The markup:\n\n```\n<div class=\"note\"><p>Hi</p></div>\n```\n"),
                         [("document", "html")])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_the_one_language_the_page_labels(self):
        text = "```csharp\npublic int Count;\n```\n\nThen:\n\n```\npublic int Total { get; set; }\n```\n"
        self.assertEqual(inferred(text), [None, ("page", "csharp")])
        # Shell labels sit beside any language's code, so they are no evidence of the page's language.
        self.assertEqual(inferred("```bash\nls\n```\n\nThen:\n\n```\nlet total = 1;\n```\n"), [None, None])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_the_language_the_documentation_is_about(self):
        text = "Example:\n\n```\nfn main() { let total = 1; }\n```\n"
        self.assertEqual(inferred(text), [None])
        self.assertEqual(inferred(text, skill="rust"), [("subject", "rust")])
        # A product root's name names its own subject, and one that names none takes the skill's.
        python = "Example:\n\n```\ntotal = sum(values)\n```\n"
        self.assertEqual(inferred(python, skill="toolkit", roots=["python"], path="python/references/a.md"),
                         [("subject", "python")])
        self.assertEqual(inferred(text, skill="rust", roots=["cargo"], path="cargo/references/a.md"),
                         [("subject", "rust")])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_nine_in_ten_of_twenty_labelled_blocks_name_the_subject(self):
        text = "Example:\n\n```\nfn main() { let total = 1; }\n```\n"
        labelled = [(f"references/other-{index}.md", "```rust\nlet x = 1;\n```\n") for index in range(20)]
        self.assertEqual(inferred(text, others=labelled), [("subject", "rust")])
        self.assertEqual(inferred(text, others=labelled[:19]), [None])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_stronger_evidence_wins(self):
        # The text names TOML, but each line runs a tool.
        self.assertEqual(inferred("Build it with the TOML settings:\n\n```\ncargo build --release\n```\n"),
                         [("command", "bash")])
        # Two named languages name none, so the subject settles it.
        text = "The Rust code returns JSON:\n\n```\nfn main() { let total = 1; }\n```\n"
        self.assertEqual(inferred(text), [None])
        self.assertEqual(inferred(text, skill="rust"), [("subject", "rust")])


class ParserCheck(unittest.TestCase):
    def test_a_language_whose_parser_refuses_the_code_is_passed_over(self):
        text = "The following Python code:\n\n```\n<config><item id=\"1\"/></config>\n```\n"
        self.assertEqual(inferred(text), [("document", "xml")])

    def test_a_refusal_that_the_blocks_own_findings_explain_keeps_the_language(self):
        text = "The Python function:\n\n```\ndef total(values):\nreturn sum(values)\n```\n"
        sources = [source(text)]
        code_language.infer(sources, "docs", [])
        item = sources[0]["units"][-1]["code"][0]
        self.assertEqual((item["inferred"]["rule"], item["language"], item["class"]), ("cited", "python", "unparsed"))
        self.assertEqual(item["label"], "")

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_output_a_lenient_lexer_reads_takes_no_default(self):
        # Rust's lexer reads output, errors and grammars too, so a default needs code that shows Rust.
        output = "You get the following error:\n\n```\nerror: what is that?!\n```\n"
        self.assertEqual(inferred(output, skill="rust"), [None])
        page = "```rust\nlet x = 1;\n```\n\nThen:\n\n```\nRunning!\nDropping HasDrop!\n```\n"
        self.assertEqual(inferred(page), [None, None])
        self.assertEqual(inferred(page.replace("Running!\nDropping HasDrop!", "struct Holder;")),
                         [None, ("page", "rust")])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_a_word_or_an_indented_block_takes_no_default(self):
        self.assertEqual(inferred("Authentication required:\n\n```\nYes\n```\n", skill="rust"), [None])
        self.assertEqual(inferred("Example:\n\n    fn main() { let total = 1; }\n", skill="rust"), [None])


class Defaults(unittest.TestCase):
    """A page's or the subject's language holds for a block as a reader's default does."""

    def rust(self, citing, code):
        return inferred(f"{citing}\n\n```\n{code}\n```\n", skill="rust")

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_text_labelling_another_language_leaves_the_default_out(self):
        self.assertEqual(self.rust("The following Python code:", "fn main() { let total = 1; }"), [None])
        self.assertEqual(self.rust("In Python or Ruby:", "puts value"), [None])
        # Text that labels the default's language too keeps it.
        self.assertEqual(self.rust("In Python or Rust:", "let value = 1;"), [("subject", "rust")])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_a_plain_text_or_markdown_file_name_labels_nothing_and_leaves_the_default_out(self):
        for name in ("proguard.txt", "README.md"):
            with self.subTest(name=name):
                text = f"Save it as `{name}`:\n\n```\n-keep class com.example.** {{ *; }}\n```\n"
                self.assertEqual(inferred(text), [None])
                self.assertEqual(inferred(text, skill="rust"), [None])
        # A link's destination is no name the text holds.
        self.assertEqual(self.rust("See [the notes](notes.txt).", "fn main() { let x = 1; }"), [("subject", "rust")])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_text_announcing_output_leaves_the_default_out(self):
        for citing in ("It prints:", "This produces:", "You should see something like this:", "The output is:"):
            with self.subTest(citing=citing):
                self.assertEqual(self.rust(citing, "struct Holder;"), [None])
        self.assertEqual(self.rust("Then:", "struct Holder;"), [("subject", "rust")])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_output_a_diagram_a_grammar_or_prose_takes_no_default(self):
        for code in ("error[E0308]: mismatched types\n --> src/main.rs:2:5", "   Compiling demo v0.1.0",
                     "main --> worker --> done", "Item ::= Visibility Function", "## Using the value",
                     "the value is moved into the closure here"):
            with self.subTest(code=code):
                self.assertEqual(self.rust("Then:", code), [None])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_another_languages_whole_document_takes_no_default(self):
        for code in ("import os\n\ndef main():\n    pass", "name = \"demo\"\nversion = \"1.0\"",
                     "name: demo\nversion: 1"):
            with self.subTest(code=code):
                self.assertEqual(self.rust("Then:", code), [None])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_braces_alone_show_no_statement(self):
        for code in ('{\n    // The name of the package.\n    "name": "foo",\n    "vers": "0.1.0"\n}',
                     '# Before\n[dependencies]\nrand = { version = "0.7.3" }\n\n# After\n[dependencies]\n'
                     'rand = { version = "0.8.0" }',
                     'config("everybody_loops") {\n    rustflags = [ "-Zeverybody-loops" ]\n}',
                     "VLQHex = { VHItem | VHBackref }"):
            with self.subTest(code=code):
                self.assertEqual(self.rust("Then:", code), [None])

    @unittest.skipUnless(LEXER, "Pygments is not installed")
    def test_real_rust_and_cpp_keep_their_default(self):
        for code in ("fn main() {\n    let x = 1;\n}", "pub struct Holder;", "impl<T> Holder<T> {}",
                     "extern crate std as core; // the words in this comment are no prose", "unsafe {}",
                     "if false {\n    #[*]\n}", "extern \"stdcall\" fn stdcall() {}", "panic!(\"{}\", 1);"):
            with self.subTest(code=code):
                self.assertEqual(self.rust("Then:", code), [("subject", "rust")])
        self.assertEqual(inferred("Then:\n\n```\nvoid Tick(float DeltaTime);\n```\n", skill="unreal-engine-cpp-api"),
                         [("subject", "cpp")])


class LabelRepairs(unittest.TestCase):
    def repairs(self, text):
        found = source(text)
        code_language.infer([found], "docs", [])
        items = [item for unit in found["units"] for item in unit["code"]]
        findings = [{"id": f"f{index}", "code": "missing_language", "path": PATH, "offset": item["start"]}
                    for index, item in enumerate(items, start=1) if not item["label"]]
        return code_language.repairs({"sources": [found]}, findings)

    def test_each_inferred_fence_takes_a_label_repair_citing_its_finding(self):
        text = "Add this to `Cargo.toml`:\n\n```  \n[dependencies]\nserde = \"1\"\n```\n\nAnd:\n\n```\nalpha\n```\n"
        found = self.repairs(text)
        self.assertEqual([(item["kind"], item["before"], item["after"], item["evidence"]) for item in found],
                         [("label", "```  ", "```toml", ["f1"])])
        self.assertIn("The text before it names \"Cargo.toml\".", found[0]["reason"])
        self.assertIn("its parser reads the code", found[0]["reason"])

    def test_the_label_repair_stands_at_its_fences_position_in_its_unit(self):
        text = "Run:\n\n```\nnpm install\n```\n"
        found = self.repairs(text)
        unit = source(text)["units"][-1]
        body = text.encode("utf-8")[unit["start"]:unit["end"]].decode("utf-8")
        self.assertEqual(body[found[0]["at"]:found[0]["at"] + len(found[0]["before"])], "```")


if __name__ == "__main__":
    unittest.main()
