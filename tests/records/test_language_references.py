"""Language-owned CLI references preserve sibling trees and refuse unsafe output paths."""

from __future__ import annotations

from contextlib import ExitStack
import os
from pathlib import Path
import posixpath
import re
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import unquote

from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import command_doc
from kaizen_components.savmi import catalogue


def _link_targets(page):
    """Ignore generated inline-code cells while retaining surrounding Markdown link targets."""
    without_code = re.sub(r"`[^`\n]*`", "", page)
    return re.findall(r"(?<!\\)\]\(([^)]+)\)", without_code)


class LanguageReferenceChecks(unittest.TestCase):
    def test_translated_pages_declare_language_and_role(self):
        from kaizen_components.language_metadata import inspect
        self._use('spanish')
        for path, page in command_doc.render_tree().items():
            metadata, _ = inspect(page.encode('utf-8'), Path(path), 'spanish')
            self.assertEqual(metadata['role'], 'documentation')
        self._use('english')
        self.assertTrue(all(not page.startswith('<!-- kaizen-language-pack') for page in command_doc.render_tree().values()))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(
            prefix="language_references_", dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.packs = {
            "spanish": {
                "scope": {"family.scope": "alcance", "area.plan": "planificación", "verb.search": "buscar"},
                "manage": {"doc.title": "Referencia de comandos", "flag.check": "--comprobar"},
            },
            "portuguese": {"scope": {"family.scope": "escopo", "area.plan": "plano"}},
        }
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.setting = self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))
        self.importer = Mock(side_effect=self._import_language)
        self.enterContext(patch.object(catalogue, "load_parts", self.importer))

    def _import_language(self, owner, selected_language):
        requested = f"{owner}.languages.{selected_language}"
        for language, components in self.packs.items():
            for component, words in components.items():
                if requested == f"kaizen_components.{component}.languages.{language}":
                    return (words,)
        raise ModuleNotFoundError(f"No module named {requested!r}", name=requested)

    def _use(self, language):
        self.setting.return_value = language
        catalogue.forget()

    def _inject_rendering_pack(self, language):
        """Inject malformed renderer inputs beyond the separately tested catalogue admission gate."""
        self._use(language)
        pack = dict(catalogue.ENGLISH_PACK)
        for words in self.packs[language].values():
            pack.update(words)
        catalogue._ACTIVE.update(name=language, pack=pack)

    def _put(self, relative, data=b"preserve fixture bytes\r\n"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def _snapshot(self, root=None):
        root = self.root if root is None else root
        if not root.exists():
            return None
        return {path.relative_to(root).as_posix(): None if path.is_dir() else path.read_bytes()
                for path in root.rglob("*")}

    def _refuses_without_changes(self, operation, code=None):
        before = self._snapshot()
        with ExitStack() as stack:
            mutations = [stack.enter_context(patch.object(
                Path, method, side_effect=AssertionError(f"mutation before refusal: {method}")))
                for method in ("write_bytes", "write_text", "mkdir", "unlink", "rmdir")]
            with self.assertRaises(KaizenDenied) as caught:
                operation()
            for mutation in mutations:
                mutation.assert_not_called()
        denied = caught.exception
        if code is not None:
            self.assertEqual(denied.code, code)
        self.assertEqual(denied.exit_code, 2)
        self.assertTrue(denied.fields.get("required_action"))
        self.assertTrue(denied.fields.get("path") or "language" in denied.fields)
        self.assertEqual(self._snapshot(), before)
        return denied

    def test_partial_packs_render_independent_trees_and_resolving_relative_links(self):
        for language, directory, title in (
                ("english", "docs/CLI", catalogue.ENGLISH_PACK["doc.title"]),
                ("spanish", "docs/CLI/languages/spanish", "Referencia de comandos"),
                ("portuguese", "docs/CLI/languages/portuguese", catalogue.ENGLISH_PACK["doc.title"])):
            with self.subTest(language=language):
                self._use(language)
                catalogue.active_language()
                before = self._snapshot()
                with patch.object(Path, "open", side_effect=AssertionError("render opened a file")), \
                        patch.object(Path, "iterdir", side_effect=AssertionError("render listed a directory")):
                    pages = command_doc.render_tree()
                self.assertEqual(self._snapshot(), before)
                self.assertIn(f"# {title}\n", pages[f"{directory}/CLI_KAIZEN.md"])
                self.assertTrue(all(path.startswith(directory + "/") for path in pages))
                for path, page in pages.items():
                    for target in _link_targets(page):
                        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(target)))
                        self.assertTrue(resolved in pages, (path, target, resolved))
                state = command_doc.report(self.root)
                self.assertEqual(state["directory"], directory)
                self.assertEqual(set(state["missing"]), set(pages))
                self.assertTrue(state["drift"])
                self.assertEqual(self._snapshot(), before)
                if language == "spanish":
                    self.assertIn(directory + "/ALCANCE/planificación/CLI_ALCANCE_planificación_buscar.md", pages)
                    self.assertIn("--comprobar", "\n".join(pages.values()))
        self.assertGreater(self.importer.call_count, 0)

    def test_generating_each_language_preserves_other_trees_and_empty_directories(self):
        for language in ("english", "spanish", "portuguese"):
            self._use(language)
            saved = command_doc.write(self.root)
            self.assertFalse(saved["drift"])
            self.assertGreater(saved["written"], 0)
        empty = self.root / "docs/CLI/languages/untranslated/empty/nested"
        empty.mkdir(parents=True)
        self._put("docs/CLI/languages/spanish/owner_notes.md")
        self._put("docs/CLI/languages/portuguese/owner_notes.md")
        (self.root / "docs/CLI/languages/portuguese/empty").mkdir()
        translations = self._snapshot(self.root / "docs/CLI/languages")
        self._use("english")
        self.assertFalse(command_doc.report(self.root)["drift"])
        self.assertEqual(command_doc.write(self.root)["changed"], 0)
        self.assertEqual(self._snapshot(self.root / "docs/CLI/languages"), translations)
        english_empty = self.root / "docs/CLI/empty"
        english_empty.mkdir()
        english = {path: data for path, data in self._snapshot(self.root / "docs/CLI").items()
                   if path != "languages" and not path.startswith("languages/")}
        sibling = self._snapshot(self.root / "docs/CLI/languages/portuguese")
        self._use("spanish")
        self.assertEqual(command_doc.write(self.root)["removed"], 1)
        english_after = {path: data for path, data in self._snapshot(self.root / "docs/CLI").items()
                         if path != "languages" and not path.startswith("languages/")}
        self.assertEqual(english_after, english)
        self.assertEqual(self._snapshot(self.root / "docs/CLI/languages/portuguese"), sibling)
        self.assertTrue(empty.is_dir())

    def test_selected_locale_cleans_strays_repairs_drift_and_is_idempotent(self):
        self._use("spanish")
        pages = command_doc.render_tree()
        saved = command_doc.write(self.root)
        self.assertEqual(saved["directory"], "docs/CLI/languages/spanish")
        self.assertEqual(saved["changed"], len(pages))
        first = self.root / "docs/CLI/languages/spanish/CLI_KAIZEN.md"
        first.write_bytes(b"modified page")
        stray = self._put("docs/CLI/languages/spanish/obsolete/nested/extra.md")
        other = self._put("docs/unrelated.md")
        before = self._snapshot()
        checked = command_doc.report(self.root)
        self.assertEqual(checked["drifted"], [first.relative_to(self.root).as_posix()])
        self.assertEqual(checked["stray"], [stray.relative_to(self.root).as_posix()])
        self.assertEqual(self._snapshot(), before)
        repaired = command_doc.write(self.root)
        self.assertEqual((repaired["changed"], repaired["removed"], repaired["drift"]), (1, 1, False))
        self.assertFalse(stray.parent.parent.exists())
        self.assertEqual(other.read_bytes(), b"preserve fixture bytes\r\n")
        for path, text in pages.items():
            self.assertEqual((self.root / path).read_bytes(), text.encode("utf-8"))
        complete = self._snapshot()
        repeated = command_doc.write(self.root)
        self.assertEqual((repeated["changed"], repeated["removed"], repeated["drift"]), (0, 0, False))
        self.assertEqual(self._snapshot(), complete)

    def test_english_cleans_owned_strays_without_pruning_empty_language_folders(self):
        empty = self.root / "docs/CLI/languages/spanish/empty"
        empty.mkdir(parents=True)
        sibling = self._put("docs/CLI/languages/portuguese/keep.md")
        stray = self._put("docs/CLI/obsolete/nested/extra.md")
        result = command_doc.write(self.root)
        self.assertEqual(result["removed"], 1)
        self.assertFalse(stray.parent.parent.exists())
        self.assertTrue(empty.is_dir())
        self.assertEqual(sibling.read_bytes(), b"preserve fixture bytes\r\n")

    def test_cached_pack_identity_controls_the_destination_until_forget(self):
        self._use("spanish")
        self.assertEqual(catalogue.word("family.scope"), "alcance")
        self.setting.return_value = "portuguese"
        pages = command_doc.render_tree()
        self.assertTrue(all(path.startswith("docs/CLI/languages/spanish/") for path in pages))
        self.assertEqual(command_doc.report(self.root)["directory"], "docs/CLI/languages/spanish")
        catalogue.forget()
        pages = command_doc.render_tree()
        self.assertTrue(all(path.startswith("docs/CLI/languages/portuguese/") for path in pages))
        self.assertEqual(catalogue.word("family.scope"), "escopo")

    def test_invalid_language_names_refuse_before_creating_or_changing_files(self):
        self._put("docs/CLI/CLI_KAIZEN.md")
        for name in ("", ".", "..", "../spanish", "/spanish", "D:spanish", "spanish/other",
                     "spanish\\other", "Spanish", "español", "spanish.", "spanish ", "con", "nul", "com1"):
            with self.subTest(language=name):
                self.packs[name] = {"scope": {"family.scope": "alcance"}}
                self._inject_rendering_pack(name)
                for operation in (command_doc.render_tree, lambda: command_doc.report(self.root),
                                  lambda: command_doc.write(self.root)):
                    self._refuses_without_changes(operation, "DENIED_CLI_REFERENCE_LANGUAGE")

    def test_unsafe_selector_components_refuse_before_any_mutation(self):
        self._put("docs/CLI/languages/spanish/CLI_KAIZEN.md")
        unsafe = ("", ".", "..", "../escape", "/escape", "D:escape", "a/b", "a\\b", "NUL",
                  "con.txt", "COM1", "LPT9", "trailing.", "trailing ", "a:b", "a|b", "a?b", "a*b", "a\n", "a\x00")
        for key in ("family.scope", "area.plan", "verb.search"):
            original = self.packs["spanish"]["scope"][key]
            for value in unsafe:
                with self.subTest(key=key, value=value):
                    self.packs["spanish"]["scope"][key] = value
                    self._inject_rendering_pack("spanish")
                    self._refuses_without_changes(lambda: command_doc.write(self.root), "DENIED_CLI_REFERENCE_PATH")
            self.packs["spanish"]["scope"][key] = original

    def test_path_denial_message_and_recovery_use_the_selected_language_pack(self):
        self.packs["spanish"]["scope"]["area.plan"] = "../escape"
        self.packs["spanish"]["manage"].update({
            "reference.error.path": "Ruta rechazada para {language}: {path}; {reason}",
            "reference.action.path": "Corregí el componente de ruta y volvé a generar.",
        })
        self._inject_rendering_pack("spanish")
        denied = self._refuses_without_changes(
            lambda: command_doc.write(self.root), "DENIED_CLI_REFERENCE_PATH")
        self.assertEqual(denied.fields["language"], "spanish")
        self.assertEqual(denied.fields["message"],
                         f"Ruta rechazada para spanish: {denied.fields['path']}; {denied.fields['reason']}")
        self.assertEqual(denied.fields["required_action"], "Corregí el componente de ruta y volvé a generar.")

    def test_case_and_unicode_equivalent_output_collisions_refuse(self):
        self._put("docs/CLI/languages/spanish/CLI_KAIZEN.md")
        examples = (
            {"family.scope": "adapt"},
            {"family.scope": "ADAPT"},
            {"area.plan": "PROGRAM"},
            {"verb.search": "RETURN"},
            {"area.plan": "café", "area.program": "cafe\u0301"},
            {"family.scope": "café", "family.adapt": "cafe\u0301"},
            {"verb.search": "café", "verb.return": "cafe\u0301"},
        )
        for words in examples:
            with self.subTest(words=words):
                self.packs["spanish"] = {"scope": words}
                self._inject_rendering_pack("spanish")
                denied = self._refuses_without_changes(
                    lambda: command_doc.write(self.root), "DENIED_CLI_REFERENCE_COLLISION")
                self.assertTrue(denied.fields.get("other_path"))

    def test_existing_case_and_unicode_aliases_refuse_before_overwrite(self):
        self._use("spanish")
        aliases = ("cli_kaizen.md", "ALCANCE/planificacio\u0301n/extra.md")
        for index, alias in enumerate(aliases):
            with self.subTest(alias=alias):
                root = self.root / f"alias_{index}"
                self._put(f"alias_{index}/docs/CLI/languages/spanish/{alias}")
                self._refuses_without_changes(
                    lambda: command_doc.write(root), "DENIED_CLI_REFERENCE_COLLISION")

    def test_existing_file_directory_conflicts_refuse_before_mutation(self):
        self._use("spanish")
        root_file = self.root / "docs/CLI/languages/spanish/CLI_KAIZEN.md"
        root_file.mkdir(parents=True)
        self._refuses_without_changes(lambda: command_doc.write(self.root), "DENIED_CLI_REFERENCE_PATH")
        root_file.rmdir()
        self._put("docs/CLI/languages/spanish/ALCANCE")
        self._refuses_without_changes(lambda: command_doc.write(self.root), "DENIED_CLI_REFERENCE_PATH")

    def test_unique_decomposed_accent_spelling_is_preserved_in_output_paths(self):
        self.packs["spanish"]["scope"]["area.plan"] = "cafe\u0301"
        self._use("spanish")
        pages = command_doc.render_tree()
        expected = "docs/CLI/languages/spanish/ALCANCE/cafe\u0301/CLI_ALCANCE_cafe\u0301_buscar.md"
        self.assertIn(expected, pages)
        self.assertNotIn(expected.replace("cafe\u0301", "café"), pages)

    def test_markdown_links_escape_valid_selector_url_syntax(self):
        self.packs["spanish"]["scope"]["area.plan"] = "plan#[detalle](uno)%"
        self._inject_rendering_pack("spanish")
        pages = command_doc.render_tree()
        self.assertTrue(any("/plan#[detalle](uno)%/" in path for path in pages))
        self.assertTrue(any("plan%23%5Bdetalle%5D%28uno%29%25" in page for page in pages.values()))
        self.assertIn(r"- [plan#\[detalle\](uno)%](", pages["docs/CLI/languages/spanish/CLI_KAIZEN.md"])
        folder = "plan%23%5Bdetalle%5D%28uno%29%25"
        family_page = pages["docs/CLI/languages/spanish/ALCANCE/CLI_ALCANCE.md"]
        self.assertIn(f"{folder}/CLI_ALCANCE_{folder}_buscar.md", _link_targets(family_page))
        for path, page in pages.items():
            for target in _link_targets(page):
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(target)))
                self.assertTrue(resolved in pages, (path, target, resolved))

    def test_linked_owned_components_and_deletion_candidates_refuse_before_writes(self):
        self._use("spanish")
        page = self._put("docs/CLI/languages/spanish/CLI_KAIZEN.md", b"drift")
        stray = self._put("docs/CLI/languages/spanish/obsolete/extra.md")
        original = Path.is_symlink
        candidates = [self.root / name for name in ("docs", "docs/CLI", "docs/CLI/languages",
                                                   "docs/CLI/languages/spanish")]
        for candidate in candidates + [page, stray.parent, stray]:
            with self.subTest(path=str(candidate)):
                def linked(path, target=candidate):
                    return path == target or original(path)
                with patch.object(Path, "is_symlink", new=linked):
                    self._refuses_without_changes(lambda: command_doc.write(self.root), "DENIED_CLI_REFERENCE_PATH")

    def test_resolved_owned_path_redirect_refuses_even_inside_fixture_root(self):
        self._use("spanish")
        selected = self.root / "docs/CLI/languages/spanish"
        self._put("docs/CLI/languages/spanish/CLI_KAIZEN.md")
        redirected = self.root / "unrelated"
        redirected.mkdir()
        original = Path.resolve

        def resolve(path, *args, **kwargs):
            return redirected if path == selected else original(path, *args, **kwargs)

        with patch.object(Path, "resolve", new=resolve):
            self._refuses_without_changes(lambda: command_doc.write(self.root), "DENIED_CLI_REFERENCE_PATH")

    def test_excluded_language_trees_are_never_traversed(self):
        excluded = self.root / "docs/CLI/languages/portuguese"
        self._put("docs/CLI/languages/portuguese/keep.md")
        (excluded / "empty").mkdir()
        original = Path.iterdir
        for language in ("english", "spanish"):
            with self.subTest(language=language):
                self._use(language)
                before = self._snapshot(excluded)

                def iterdir(path):
                    if path == excluded or excluded in path.parents:
                        raise AssertionError("entered an excluded language tree")
                    return original(path)

                with patch.object(Path, "iterdir", new=iterdir):
                    self.assertFalse(command_doc.write(self.root)["drift"])
                self.assertEqual(self._snapshot(excluded), before)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "effect": "filesystem",
    "subjects": ["kaizen_components.manage.command_doc", "kaizen_components.savmi.catalogue"],
}
