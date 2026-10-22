"""Conformance naming: a path says what its file holds, so hash tokens and counters are refused, one stem may name
different things in different folders, a folder name may recur in sibling branches but never in its own ancestor
chain, not even as an ancestor's singular or plural by the content templates' English inflections, flattening a tree
must not collide by case or by a file standing where a folder goes, names under
``references/`` are lowercase kebab case, and names, paths and depth keep to the owner's limits: 64 characters a name,
160 a path, and 4 folders in a single skill or 6 in a nested one."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "pure",
                            "subjects": ["kaizen_components.reprose_engine.conformance.naming"]}

import unittest

from kaizen_components.reprose_engine.conformance import naming


def codes(entries, topics=()):
    """Each finding as (code, path), sorted; entries are paths with role markdown unless given as (path, role)."""

    files = [entry if isinstance(entry, tuple) else (entry, "markdown") for entry in entries]
    return sorted((item["code"], item["path"]) for item in naming.findings(files, topics))


class HashFreeNames(unittest.TestCase):
    def test_hash_tokens_and_opaque_numbers_are_refused(self):
        self.assertEqual(codes(["references/api-3f9a2b7c.md", "references/build-12345678.md"]),
                         [("hash_name", "references/api-3f9a2b7c.md"), ("hash_name", "references/build-12345678.md")])
        self.assertEqual(codes(["references/a1b2c3d4e5/notes.md"]), [("hash_name", "references/a1b2c3d4e5")])

    def test_dates_words_and_short_model_numbers_stay(self):
        self.assertEqual(codes(["references/changes-20240115.md", "references/deadbeef-notes.md",
                                "references/meter-e36312a.md", "references/port-8080.md"]), [])

    def test_which_tokens_count_as_hashes(self):
        for token, hashed in (("a1b2c3d4", True), ("12345678", True), ("19991231", False), ("20240230", True),
                              ("deadbeef", False), ("1234567", False), ("abc1234", False)):
            with self.subTest(token=token):
                self.assertEqual(naming.hashed(token), hashed)


class DuplicateStems(unittest.TestCase):
    def test_one_stem_in_different_folders_names_different_things(self):
        self.assertEqual(codes(["references/audio/overview.md", "references/video/overview.md"]), [])

    def test_a_number_that_names_something_stays(self):
        self.assertEqual(codes(["references/peek.md", "references/peek-16.md", "references/us-east-1.md",
                                "references/us-east-2.md", "references/removal-in-version-3-14.md"]), [])

    def test_numbered_copies_beside_the_bare_name_are_counters(self):
        self.assertEqual(codes(["references/using-transitions.md", "references/using-transitions-2.md",
                                "references/using-transitions-3.md"]),
                         [("counter_name", "references/using-transitions-2.md"),
                          ("counter_name", "references/using-transitions-3.md")])

    def test_part_names_hash_siblings_and_part_topics_are_counters(self):
        self.assertEqual(codes(["references/calling-functions-part-2.md"]),
                         [("counter_name", "references/calling-functions-part-2.md")])
        found = codes(["references/setup-a1b2c3d4.md", "references/setup-e5f6a7b8.md"])
        self.assertEqual([item for item in found if item[0] == "counter_name"],
                         [("counter_name", "references/setup-a1b2c3d4.md"),
                          ("counter_name", "references/setup-e5f6a7b8.md")])
        self.assertEqual(codes([], [("references/calls", "Calling functions (part 2)")]),
                         [("counter_name", "references/calls")])


class Ancestors(unittest.TestCase):
    def test_sibling_branches_may_reuse_a_folder_name(self):
        self.assertEqual(codes(["references/api/setup/install.md", "references/guide/setup/install.md"]), [])

    def test_a_name_repeated_in_its_own_ancestor_chain_is_refused(self):
        self.assertEqual(codes(["references/setup/setup/install.md"]),
                         [("repeated_ancestor", "references/setup/setup")])
        self.assertEqual(codes(["references/setup/steps/setup/install.md"]),
                         [("repeated_ancestor", "references/setup/steps/setup")])
        self.assertEqual(codes(["references/references/install.md"]),
                         [("repeated_ancestor", "references/references")])

    def test_the_comparison_ignores_case(self):
        self.assertIn(("repeated_ancestor", "references/guide/Guide"), codes(["references/guide/Guide/install.md"]))

    def test_an_ancestors_singular_or_plural_is_a_repeat(self):
        for folder in ("references/plugins/plugin", "references/plugin/api/plugins", "references/reference",
                       "references/category/categories", "references/boxes/box", "references/matrix/matrices",
                       "references/indexes/index", "references/index/indices", "references/id/ids",
                       "references/plugin-guides/plugins-guide"):
            with self.subTest(folder=folder):
                self.assertEqual(codes([f"{folder}/install.md"]), [("repeated_ancestor", folder)])

    def test_words_no_regular_ending_makes_plural_are_no_repeat(self):
        for folder in ("references/new/news", "references/guide/guides-setup", "references/ui/uis",
                       "references/analysis/analysises", "references/v1/v1s", "references/plugin/plug-ins"):
            with self.subTest(folder=folder):
                self.assertEqual(codes([f"{folder}/install.md"]), [])


class Collisions(unittest.TestCase):
    def test_flattened_paths_that_differ_only_by_case_collide(self):
        self.assertEqual(codes(["references/setup-install.md", "references/Setup-Install.md"]),
                         [("case_collision", "references/setup-install.md"),
                          ("kebab_case", "references/Setup-Install.md")])

    def test_a_file_standing_where_a_folder_goes_collides(self):
        self.assertEqual(codes([("references/guide", "resource"), "references/guide/intro.md"]),
                         [("prefix_collision", "references/guide/intro.md")])


class KebabCase(unittest.TestCase):
    def test_reference_folders_and_markdown_names_are_lowercase_kebab_case(self):
        self.assertEqual(codes(["references/Getting_Started.md", "references/Guides/intro.md"]),
                         [("kebab_case", "references/Getting_Started.md"), ("kebab_case", "references/Guides")])

    def test_a_dot_may_separate_digits(self):
        self.assertEqual(codes(["references/release-0.1.0/notes.md", "references/v1.2-notes.md"]), [])
        self.assertEqual(codes(["references/notes.v2.md"]), [("kebab_case", "references/notes.v2.md")])

    def test_files_outside_references_and_other_kinds_keep_their_names(self):
        self.assertEqual(codes([("scripts/my_module.py", "template"), ("references/data/Table.csv", "resource"),
                                ("assets/Logo.png", "template")]), [])


class ConventionalNames(unittest.TestCase):
    def test_each_conventional_name_belongs_to_its_role_and_spelling(self):
        self.assertEqual(codes([("SKILL.md", "entrypoint"), ("README.md", "readme"), ("LICENSE", "license"),
                                ("references/guides/INDEX.md", "router"), ("assets/README.md", "template")]), [])
        self.assertEqual(codes([("references/SKILL.md", "markdown"), ("references/guides/index.md", "router"),
                                ("skill.md", "entrypoint"), ("references/readme.md", "markdown")]),
                         [("conventional_name", "references/SKILL.md"),
                          ("conventional_name", "references/guides/index.md"),
                          ("conventional_name", "references/readme.md"), ("conventional_name", "skill.md")])

    def test_windows_reserved_names_are_refused(self):
        self.assertEqual(codes(["references/con.md", "references/aux/notes.md"]),
                         [("reserved_name", "references/aux"), ("reserved_name", "references/con.md")])


class PathLimits(unittest.TestCase):
    def test_names_paths_and_depth_at_the_owner_limits_stay(self):
        folder = "f" * 64
        long_path = "references/" + "/".join(letter * 30 for letter in "abc") + "/" + "n" * 53 + ".md"
        self.assertEqual(len(long_path), 160)
        self.assertEqual(codes([f"references/{folder}/{'n' * 61}.md", long_path, "references/a/b/c/d.md"]), [])

    def test_a_name_or_a_path_over_its_limit_is_found(self):
        folder = "f" * 65
        self.assertEqual(codes([f"references/{folder}/{'n' * 62}.md"]), [
            ("name_limit", f"references/{folder}"), ("name_limit", f"references/{folder}/{'n' * 62}.md")])
        long_path = "references/" + "/".join(letter * 30 for letter in "abc") + "/" + "n" * 54 + ".md"
        self.assertEqual(codes([long_path]), [("path_limit", long_path)])

    def test_depth_is_four_folders_in_a_single_skill_and_six_in_a_nested_one(self):
        five, seven = "references/a/b/c/d/e.md", "references/a/b/c/d/e/f/g.md"
        self.assertEqual(codes([five]), [("depth_limit", five)])
        nested = naming.findings([(five, "markdown"), (seven, "markdown")], nested=True)
        self.assertEqual([(item["code"], item["path"], item["detail"]) for item in nested],
                         [("depth_limit", seven, "the path is 7 folders deep, over 6 in a nested skill")])


if __name__ == "__main__":
    unittest.main()
