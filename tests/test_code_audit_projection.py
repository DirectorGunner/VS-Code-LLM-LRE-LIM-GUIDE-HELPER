"""Q11 deterministic source projection tests."""

from __future__ import annotations

import ast
import io
import tokenize
import unittest
from pathlib import Path

from kaizen_components.code_audit.source_projection import strip_comments


class SourceProjectionTest(unittest.TestCase):
    def test_python_removes_comments_and_all_owned_docstrings(self) -> None:
        source = (
            '"""module prose"""\n'
            "value = '# string marker remains'  # inline prose\n"
            "# line prose\n"
            "class Worker:\n"
            '    """class prose"""\n'
            "    def run(self):\n"
            '        """function prose"""\n'
            "        return '/* string marker remains */'\n"
        )
        projected = strip_comments(source, Path("worker.py"))
        self.assertNotIn("module prose", projected)
        self.assertNotIn("class prose", projected)
        self.assertNotIn("function prose", projected)
        self.assertNotIn("inline prose", projected)
        self.assertNotIn("line prose", projected)
        self.assertIn("# string marker remains", projected)
        self.assertIn("/* string marker remains */", projected)
        self.assertFalse(any(
            token.type == tokenize.COMMENT
            for token in tokenize.generate_tokens(io.StringIO(projected).readline)
        ))
        tree = ast.parse(projected)
        self.assertIsNone(ast.get_docstring(tree))
        worker = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        self.assertIsNone(ast.get_docstring(worker))
        method = next(node for node in worker.body if isinstance(node, ast.FunctionDef))
        self.assertIsNone(ast.get_docstring(method))

    def test_c_family_preserves_markers_inside_strings(self) -> None:
        source = (
            'const char *url = "https://example.test/*keep*/"; // line prose\n'
            "int value = 1; /* block prose\n"
            "continued prose */ int other = 2;\n"
        )
        projected = strip_comments(source, Path("source.cpp"))
        self.assertEqual(len(projected), len(source))
        self.assertEqual(projected.count("\n"), source.count("\n"))
        self.assertIn("https://example.test/*keep*/", projected)
        self.assertNotIn("line prose", projected)
        self.assertNotIn("block prose", projected)
        self.assertNotIn("continued prose", projected)
        self.assertIn("int other = 2;", projected)

    def test_hash_and_powershell_block_comments_preserve_strings(self) -> None:
        source = (
            '$value = "# string marker remains" # line prose\n'
            "<# block prose\ncontinued prose #>\n"
            "$next = 2\n"
        )
        projected = strip_comments(source, Path("script.ps1"))
        self.assertEqual(len(projected), len(source))
        self.assertIn("# string marker remains", projected)
        self.assertNotIn("line prose", projected)
        self.assertNotIn("block prose", projected)
        self.assertNotIn("continued prose", projected)
        self.assertIn("$next = 2", projected)

    def test_markup_config_and_batch_comment_forms(self) -> None:
        html = '<div title="<!--keep-->">value</div><!-- remove -->\n'
        self.assertIn("<!--keep-->", strip_comments(html, Path("view.html")))
        self.assertNotIn("remove", strip_comments(html, Path("view.html")))

        ini = 'value = "x;keep" ; remove\n# remove too\nnext = 2\n'
        projected_ini = strip_comments(ini, Path("settings.ini"))
        self.assertIn("x;keep", projected_ini)
        self.assertNotIn("remove", projected_ini)
        self.assertIn("next = 2", projected_ini)

        batch = "REM remove\n:: remove too\nset VALUE=1\n"
        projected_batch = strip_comments(batch, Path("build.cmd"))
        self.assertNotIn("remove", projected_batch)
        self.assertIn("set VALUE=1", projected_batch)

    def test_additional_classified_language_comment_forms(self) -> None:
        fsharp = 'let value = "(* keep *)" // remove\n(* remove block *)\n'
        projected_fsharp = strip_comments(fsharp, Path("module.fs"))
        self.assertIn("(* keep *)", projected_fsharp)
        self.assertNotIn("remove", projected_fsharp)

        php = '<?php $value = "# keep"; # remove\n$next = 2; // remove too\n'
        projected_php = strip_comments(php, Path("module.php"))
        self.assertIn("# keep", projected_php)
        self.assertNotIn("remove", projected_php)

        elixir = 'value = "# keep" # remove\n'
        projected_elixir = strip_comments(elixir, Path("module.ex"))
        self.assertIn("# keep", projected_elixir)
        self.assertNotIn("remove", projected_elixir)

        sconstruct = '"""remove docs"""\nvalue = "# keep"  # remove\n'
        projected_sconstruct = strip_comments(sconstruct, Path("SConstruct"))
        self.assertNotIn("remove", projected_sconstruct)
        self.assertIn("# keep", projected_sconstruct)

    def test_unterminated_block_comment_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "unterminated block comment"):
            strip_comments("value(); /* unfinished", Path("source.cpp"))


if __name__ == "__main__":
    unittest.main()
