KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure",
                            "subjects": ["kaizen_components.reprose_engine.conformance.templates",
                                         "kaizen_components.reprose_engine.conformance.naming",
                                         "kaizen_components.reprose_engine.conformance.skill_profile"]}

import ast
import copy
import unittest
from pathlib import Path
from unittest import mock

from kaizen_components.reprose_engine.conformance import naming, skill_profile, templates

PACKAGE = Path(naming.__file__).parent
# How each templates read names its kind in the catalog.
KINDS = {"pattern": "patterns", "words": "words", "word_set": "words", "mapping": "maps", "number": "numbers"}
# The content template files that hold conformance's rules, by name prefix.
PREFIXES = ("common.code_evidence.", "common.code_shapes.", "common.code_labels.", "common.code_defects.",
            "common.document_clutter.", "common.file_names.", "common.prose_code.", "common.example_order.",
            "common.skill_metadata.")


def reads():
    """Every templates read the conformance sources make with a literal name, as (kind, name, file)."""

    found = []
    for path in sorted(PACKAGE.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "templates"
                    and node.func.attr in KINDS):
                argument = node.args[0] if node.args else None
                if not (isinstance(argument, ast.Constant) and isinstance(argument.value, str)):
                    found.append((KINDS[node.func.attr], None, path.name))
                    continue
                found.append((KINDS[node.func.attr], argument.value, path.name))
    return found


class TemplateNames(unittest.TestCase):
    def test_every_name_read_exists_as_its_kind(self):
        catalog = templates.catalog()
        found = reads()
        self.assertGreater(len(found), 50)
        for kind, name, path in found:
            if name is None:
                # A name read from a table must be that table's key, which the next test checks.
                self.assertIn(path, ("code_language.py", "defects.py", "naming.py"))
                continue
            with self.subTest(name=name, path=path):
                self.assertIn(name, getattr(catalog, kind))

    def test_tables_naming_patterns_name_existing_patterns(self):
        catalog = templates.catalog()
        for name in {name for kind, name, _path in reads() if kind == "maps"}:
            for key in catalog.maps[name]["values"]:
                if key.startswith(PREFIXES):
                    with self.subTest(table=name, key=key):
                        self.assertIn(key, catalog.patterns)

    def test_every_conformance_definition_is_read(self):
        catalog = templates.catalog()
        read = {name for _kind, name, _path in reads()}
        named = {key for name in read if name in catalog.maps for key in catalog.maps[name]["values"]}
        defined = {name for kind in ("patterns", "words", "maps", "numbers") for name in getattr(catalog, kind)
                   if name.startswith(PREFIXES)}
        self.assertEqual(sorted(defined - read - named), [])

    def test_a_missing_name_is_refused_by_its_name(self):
        for read, name in ((templates.pattern, "common.absent.pattern"), (templates.words, "common.absent.words"),
                           (templates.mapping, "common.absent.map"), (templates.number, "common.absent.number")):
            with self.subTest(name=name), self.assertRaisesRegex(Exception, name.replace(".", r"\.")):
                read(name)

    def test_the_identity_changes_with_the_catalog(self):
        from kaizen_components.reprose_engine.conformance import identity

        identity.current.cache_clear()
        before = identity.current()
        try:
            with mock.patch.object(templates, "catalog", return_value=mock.Mock(digest="0" * 64)):
                identity.current.cache_clear()
                self.assertNotEqual(identity.current(), before)
        finally:
            identity.current.cache_clear()
        self.assertEqual(identity.current(), before)


class ProfileLimits(unittest.TestCase):
    def codes(self, paths, nested=False):
        return sorted(item["code"] for item in naming.limits(paths, nested))

    def test_the_profile_limits_are_the_owners(self):
        value = skill_profile.data()["paths"]
        self.assertEqual((value["name_limit"], value["path_limit"], value["depth"], value["nested_depth"]),
                         (64, 160, 4, 6))

    def test_names_paths_and_depths_at_and_over_the_profile_limits(self):
        value = skill_profile.data()["paths"]
        name, over = "n" * (value["name_limit"] - 3) + ".md", "n" * (value["name_limit"] - 2) + ".md"
        self.assertEqual(self.codes([f"references/{name}"]), [])
        self.assertEqual(self.codes([f"references/{over}"]), ["name_limit"])
        folders = "references/" + "a" * 60 + "/" + "b" * 60 + "/"
        at = folders + "c" * (value["path_limit"] - len(folders) - 3) + ".md"
        self.assertEqual(len(at), value["path_limit"])
        self.assertEqual(self.codes([at]), [])
        self.assertEqual(self.codes([at[:-3] + "c.md"]), ["path_limit"])
        for nested, depth in ((False, value["depth"]), (True, value["nested_depth"])):
            with self.subTest(nested=nested):
                self.assertEqual(self.codes(["/".join(["a"] * depth) + "/x.md"], nested), [])
                self.assertEqual(self.codes(["/".join(["a"] * (depth + 1)) + "/x.md"], nested), ["depth_limit"])

    def test_naming_reads_the_profile_it_is_given(self):
        changed = copy.deepcopy(skill_profile.data())
        changed["paths"].update(name_limit=10, path_limit=40, depth=1)
        with mock.patch.object(skill_profile, "data", return_value=changed):
            self.assertEqual(self.codes(["references/eleven-char.md"]), ["name_limit"])
            self.assertEqual(self.codes(["references/a/b.md"]), ["depth_limit"])
            self.assertIn("path_limit", self.codes(["references/" + "x" * 30 + ".md"]))
        self.assertEqual(self.codes(["references/eleven-char.md"]), [])

    def test_the_name_form_is_the_profiles(self):
        for name, kebab in (("release-0.1.0", True), ("setup", True), ("Setup", False), ("a_b", False),
                            ("a--b", False)):
            with self.subTest(name=name):
                self.assertEqual(naming.kebab(name), kebab)


if __name__ == "__main__":
    unittest.main()
