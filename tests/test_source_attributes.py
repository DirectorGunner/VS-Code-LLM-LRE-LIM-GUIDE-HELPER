"""Authored bytes survive isolated Git index checkouts under differing newline settings."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from kaizen_components.doctrine.source_attributes import render_attributes


class SourceAttributeChecks(unittest.TestCase):
    def test_only_exact_paths_are_managed_and_refresh_is_idempotent(self):
        original = b"* text=auto eol=lf\r\n*.png binary\r\n"
        result = render_attributes(original, ["guides/one.md", "rules.md"])
        self.assertTrue(result.startswith(original))
        self.assertEqual(render_attributes(result, ["rules.md", "guides/one.md"]), result)
        moved = render_attributes(result, ["moved.md"])
        self.assertNotIn(b"guides/one.md", moved)
        self.assertTrue(moved.startswith(original))
        self.assertNotIn(b"user/files", moved)

    def test_real_checkouts_keep_exact_bytes_and_unrelated_text_behavior(self):
        executable = shutil.which("git")
        if executable is None:
            self.skipTest("Git is unavailable for checkout verification")
        temporary = tempfile.TemporaryDirectory(prefix="authored-checkout-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        tracked = "guides/é rules [one].md"
        raw = "  Café Cafe\u0301 $Id$ \t\r\nNext\nFinal without newline".encode()
        protected = root / tracked
        protected.parent.mkdir()
        protected.write_bytes(raw)
        (root / "ordinary.md").write_bytes(b"ordinary\r\ntext\r\n")
        attributes = render_attributes(b"* text=auto eol=lf\n*.md ident\n", [tracked])
        (root / ".gitattributes").write_bytes(attributes)
        environment = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
            environment.pop(key, None)

        def git(*args):
            result = subprocess.run([executable, "-C", str(root), *args], capture_output=True, env=environment)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            return result.stdout

        git("init", "--quiet")
        git("-c", "core.autocrlf=true", "add", "--", ".gitattributes", tracked, "ordinary.md")
        self.assertEqual(git("show", ":" + tracked), raw)
        self.assertEqual(git("show", ":ordinary.md"), b"ordinary\ntext\n")
        attributes = git("check-attr", "-z", "text", "eol", "filter", "ident", "working-tree-encoding", "--", tracked)
        self.assertEqual(attributes.split(b"\x00")[2::3], [b"unset"] * 5)
        for mode, ending in (("true", "crlf"), ("false", "lf"), ("input", "crlf")):
            with self.subTest(autocrlf=mode, eol=ending):
                destination = root / ("checkout-" + mode)
                destination.mkdir()
                git("-c", "core.autocrlf=" + mode, "-c", "core.eol=" + ending,
                    "checkout-index", "--all", "--prefix=" + destination.as_posix() + "/")
                self.assertEqual((destination / tracked).read_bytes(), raw)
                self.assertEqual((destination / "ordinary.md").read_bytes(), b"ordinary\ntext\n")
        self.assertEqual(git("for-each-ref", "--format=%(refname)"), b"")


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "subprocess",
    "subjects": ["kaizen_components.doctrine.source_attributes", "kaizen_components.doctrine.publication_engine",
                 "kaizen_components.doctrine.publication_maintenance"]}
