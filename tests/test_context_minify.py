"""Tests for support_scripts/context_minify.py (core lane)."""

import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location(
    "context_minify",
    REPO_ROOT / "support_scripts" / "context_minify.py")
cm = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cm)

HTML = """<!DOCTYPE html><html><head><title>Skip me</title><style>.x{color:red}</style></head>
<body><nav><a href="#s1">Nav link</a></nav>
<section id="s1"><h2>Rules</h2>
<ul><li id="ARC-001">ARC-001 first rule</li><li id="ARC-002">ARC-002 second rule</li></ul>
<table><tr><th>K</th><th>V</th></tr><tr><td>alpha</td><td>beta</td></tr></table>
<dl><dt>term</dt><dd>meaning</dd></dl>
<pre><code>&lt;div class="a"&gt; &amp;&amp; x</code></pre>
<p>See <a href="#ARC-001">ARC-001</a> and <a href="https://example.com/d">docs</a>.</p></section>
<section class="demo"><p>ARC-999 presentational</p></section>
<footer>footer text</footer></body></html>"""

MD = """# Title

Some **bold** and *italic* prose with `inline <code>` kept.

## List
- item one
- item two

| K | V |
| --- | --- |
| alpha | beta |

```python
def f():
    return 1
```

A [self link](#anchor) and an [external](https://example.com/p) link.
"""

# Fenced-code corpus. Whitespace inside a fence is semantic (Python, YAML) and every byte of
# it must survive; the ASCII tree also puts backticks INSIDE the fence, which is what breaks a
# naive "wrap the code in single backticks" approach.
FENCED = """\
Intro paragraph.

```python
def f(x):
    if x:
        return 1
    return 0
```

Config:

```yaml
jobs:
  build:
    steps:
      - run: echo hi
```

Tree:

```text
root/
|-- a/
`-- b/
```

Outro.
"""

# Every markdown construct the tool must survive without losing or corrupting content.
TORTURE = """\
---
title: Torture
tags: [a, b]
---

# Heading One

Hard-wrapped prose with a **bold span that crosses
the line break** and _emphasis_ plus *stars*, `code`, and ``a ` b`` spans.

<!-- an html comment that carries no rendered content -->

Setext Heading
--------------

> quoted line
> more quote

- item one
  - nested item
- [ ] task item

1. first
2. second

| K | V |
| --- | --- |
| alpha | beta |
|  | empty first cell |

Paths like Kaizen_System_minified.md, run_tests.py, *.md, and src/**/*.py stay intact.

Use ``` to open a fence, and --- to rule a line.

---

```python
def g(n):
    while n:
        n -= 1
    return n
```

~~~yaml
root:
  child: value
~~~

````md
```py
nested = True
```
````

A [self link](#heading-one), an [external](https://example.com/p) link, and
![an image](https://example.com/i.png).

Trailing paragraph with a stray backtick ` and &amp; entity.
"""


def prose_lines(text):
    """Return the output lines that lie OUTSIDE any fenced code block."""
    lines, fence = [], None
    for line in text.split("\n"):
        stripped = line.strip()
        if fence is None:
            opener = re.match(r"^[ \t]*(`{3,}|~{3,})", line)
            if opener:
                fence = opener.group(1)
                continue
            lines.append(line)
        elif stripped and set(stripped) == {fence[0]} and len(stripped) >= len(fence):
            fence = None
    return lines


class TestHtml(unittest.TestCase):
    def setUp(self):
        self.out = cm.minify_html(HTML, drops=[".demo", "footer", "nav"])

    def test_structure_flattened(self):
        self.assertIn("Rules:", self.out)
        self.assertIn("K | V ;", self.out)
        self.assertIn("alpha | beta ;", self.out)
        self.assertIn("term = meaning ;", self.out)
        self.assertIn("ARC-001 first rule ;", self.out)
        self.assertEqual(self.out.count("\n"), 0)

    def test_pre_unescaped_in_backticks(self):
        self.assertIn('`<div class="a"> && x`', self.out)

    def test_default_and_selector_drops(self):
        for absent in ("Skip me", "color:red", "Nav link", "ARC-999", "footer text"):
            self.assertNotIn(absent, self.out)

    def test_links(self):
        self.assertIn("docs (https://example.com/d)", self.out)
        self.assertNotIn("#ARC-001", self.out)


class TestMd(unittest.TestCase):
    def setUp(self):
        self.out = cm.minify_md(MD)

    def test_structure_flattened(self):
        self.assertIn("Title:", self.out)
        self.assertIn("item one ;", self.out)
        self.assertIn("| alpha | beta | ;", self.out)
        self.assertNotIn("**", self.out)
        # Prose collapses to one line per run of prose; only the fenced block keeps its lines.
        self.assertEqual(len(prose_lines(self.out)), 2)

    def test_code_shielded(self):
        self.assertIn("`inline <code>`", self.out)
        self.assertIn("```python\ndef f():\n    return 1\n```", self.out)

    def test_links(self):
        self.assertIn("self link", self.out)
        self.assertNotIn("#anchor", self.out)
        self.assertIn("external (https://example.com/p)", self.out)

    def test_idempotent(self):
        self.assertEqual(cm.minify_md(self.out), self.out)


class TestMdFencedCode(unittest.TestCase):
    """Fenced code is verbatim: whitespace inside a fence is semantic, so it is never touched."""

    def setUp(self):
        self.out = cm.minify_md(FENCED)

    def test_python_indentation_survives(self):
        self.assertIn("```python\ndef f(x):\n    if x:\n        return 1\n    return 0\n```",
                      self.out)

    def test_yaml_indentation_survives(self):
        self.assertIn("```yaml\njobs:\n  build:\n    steps:\n      - run: echo hi\n```", self.out)

    def test_backticks_inside_a_fence_survive(self):
        self.assertIn("```text\nroot/\n|-- a/\n`-- b/\n```", self.out)

    def test_prose_around_fences_still_flattens(self):
        self.assertEqual(prose_lines(self.out), ["Intro paragraph.", "Config:", "Tree:", "Outro."])

    def test_tilde_fence_preserved(self):
        out = cm.minify_md("~~~js\nlet a = 1;\nlet b = 2;\n~~~\n")
        self.assertIn("~~~js\nlet a = 1;\nlet b = 2;\n~~~", out)

    def test_nested_fence_preserved(self):
        out = cm.minify_md("````md\n```py\nx = 1\n```\n````\n")
        self.assertIn("````md\n```py\nx = 1\n```\n````", out)

    def test_indented_fence_is_recognised(self):
        out = cm.minify_md("- run:\n\n  ```sh\n  echo hi\n  ```\n")
        self.assertIn("```sh\necho hi\n```", out)

    def test_fence_marker_inside_prose_swallows_nothing(self):
        out = cm.minify_md("Use ``` to open a fence.\n\n```sh\nls -la\n```\n")
        self.assertIn("Use ``` to open a fence.", out)
        self.assertIn("```sh\nls -la\n```", out)

    def test_unclosed_fence_is_closed_not_leaked(self):
        out = cm.minify_md("Intro.\n\n```sh\necho hi\n")
        self.assertEqual(out, "Intro.\n```sh\necho hi\n```")

    def test_html_comment_inside_a_fence_survives(self):
        self.assertIn("<!-- keep -->", cm.minify_md("```html\n<!-- keep -->\n```\n"))


class TestMdRobustness(unittest.TestCase):
    """Mechanical transforms must never lose or rewrite a word."""

    def test_html_comment_is_dropped(self):
        out = cm.minify_md("Visible.\n\n<!-- hidden note -->\n\nMore.\n")
        self.assertEqual(out, "Visible. More.")

    def test_single_delimiter_emphasis_is_unwrapped(self):
        self.assertEqual(cm.minify_md("The _shape_ of a *skill* here.\n"),
                         "The shape of a skill here.")

    def test_identifier_underscores_survive(self):
        out = cm.minify_md("Load Kaizen_System_minified.md then run tests/run_tests.py.\n")
        self.assertIn("Kaizen_System_minified.md", out)
        self.assertIn("tests/run_tests.py", out)

    def test_glob_stars_survive(self):
        out = cm.minify_md("Check *.md and *.txt plus src/**/*.py files.\n")
        self.assertIn("*.md", out)
        self.assertIn("*.txt", out)
        self.assertIn("src/**/*.py", out)

    def test_hard_wrapped_bold_is_unwrapped(self):
        out = cm.minify_md("turning docs into a **gold-standard agent\nskill**: a package.\n")
        self.assertNotIn("**", out)
        self.assertIn("gold-standard agent skill", out)

    def test_inline_code_span_containing_a_backtick(self):
        self.assertEqual(cm.minify_md("Use ``a ` b`` literally.\n"), "Use ``a ` b`` literally.")

    def test_front_matter_is_not_read_as_a_heading(self):
        out = cm.minify_md("---\ntitle: Doc\ntags: [a, b]\n---\n\nBody.\n")
        self.assertIn("tags: [a, b]", out)
        self.assertNotIn("[a, b]:", out)

    def test_numbered_heading_keeps_its_number(self):
        out = cm.minify_md("## 10. Local Harness Example\n\nBody text.\n")
        self.assertEqual(out, "10. Local Harness Example: Body text.")

    def test_ordered_list_numbers_survive(self):
        self.assertEqual(cm.minify_md("1. first\n2. second\n"), "1. first 2. second")

    def test_entity_escapes_are_not_unescaped_into_markup(self):
        self.assertIn("&amp;", cm.minify_md("A &amp; B &lt;tag&gt; C.\n"))

    def test_no_word_is_lost_from_the_torture_document(self):
        out = cm.minify_md(TORTURE)
        words = re.compile(r"[A-Za-z0-9]{2,}")
        # Anchor slugs and HTML comments are the only deliberate drops; remove both first.
        source = re.sub(r"\]\(#[^)]*\)", "]()", TORTURE)
        source = re.sub(r"<!--.*?-->", "", source, flags=re.S)
        for word in sorted(set(words.findall(source))):
            self.assertIn(word, out, "lost %r" % word)

    def test_idempotent_on_the_torture_document(self):
        once = cm.minify_md(TORTURE)
        self.assertEqual(cm.minify_md(once), once)

    def test_idempotent_on_repository_markdown(self):
        for name in ("README.md", "CONTRIBUTING.md", "Kaizen_System.md", "setup/SETUP.md"):
            with self.subTest(name):
                once = cm.minify_md((REPO_ROOT / name).read_text(encoding="utf-8"))
                self.assertEqual(cm.minify_md(once), once)

    def test_output_is_deterministic_across_processes(self):
        """Same input, same bytes out - under a different dict/set hash seed and a new process."""
        runner = (
            "import hashlib, importlib.util, sys\n"
            "spec = importlib.util.spec_from_file_location('cm', sys.argv[1])\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            "src = open(sys.argv[2], encoding='utf-8').read()\n"
            "print(hashlib.sha256(mod.minify_md(src).encode('utf-8')).hexdigest())\n")
        module = str(REPO_ROOT / "support_scripts" / "context_minify.py")
        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "run.py"
            script.write_text(runner, encoding="utf-8")
            doc = Path(td) / "doc.md"
            doc.write_text(TORTURE, encoding="utf-8")
            digests = set()
            for seed in ("0", "4242"):
                env = dict(os.environ, PYTHONHASHSEED=seed)
                proc = subprocess.run([sys.executable, str(script), module, str(doc)],
                                      capture_output=True, text=True, env=env, check=True)
                digests.add(proc.stdout.strip())
            self.assertEqual(len(digests), 1, digests)


class TestCli(unittest.TestCase):
    def test_require_pattern_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "doc.html"
            src.write_text(HTML, encoding="utf-8")
            out = Path(td) / "doc_minified.md"
            with self.assertRaises(SystemExit) as ctx:
                cm.main([str(src), "--out", str(out), "--drop", ".demo",
                         "--require-pattern", r"ARC-\d+"])
            self.assertEqual(ctx.exception.code, 2)
            self.assertFalse(out.exists())

    def test_write_and_verify(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "doc.html"
            src.write_text(HTML.replace("ARC-999 presentational", "presentational"),
                           encoding="utf-8")
            out = Path(td) / "doc_minified.md"
            cm.main([str(src), "--out", str(out), "--drop", ".demo",
                     "--require-pattern", r"ARC-\d+"])
            text = out.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("Nav link"))
            self.assertIn("ARC-001", text)
            self.assertEqual(text.count("\n"), 1)

    def test_mirror_output_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "doc.md"
            src.write_text(MD, encoding="utf-8")
            out = Path(td) / "primary.md"
            mirror = Path(td) / "mirror.md"
            cm.main([
                str(src),
                "--out",
                str(out),
                "--mirror-out",
                str(mirror),
            ])
            self.assertEqual(out.read_bytes(), mirror.read_bytes())

    def test_root_agent_docs_are_generated_from_readable_source(self):
        source = (REPO_ROOT / "AGENTS_unminified.md").read_text(encoding="utf-8")
        expected = (cm.minify_md(source) + "\n").encode("utf-8")
        self.assertEqual((REPO_ROOT / "AGENTS.md").read_bytes(), expected)
        self.assertEqual((REPO_ROOT / "CLAUDE.md").read_bytes(), expected)

    def test_drop_rejected_for_md(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "doc.md"
            src.write_text(MD, encoding="utf-8")
            with self.assertRaises(SystemExit) as ctx:
                cm.main([str(src), "--drop", ".demo"])
            self.assertNotEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
