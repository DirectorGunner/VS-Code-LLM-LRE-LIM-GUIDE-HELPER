"""Conformance navigation: the fragments a Markdown file answers to as GitHub derives them, where each destination
points from its file, which local links a rewrite changes and which it never touches, where links point after their
files move, split or lose a title, reference definitions rewritten and copied into an output that uses them, the links
a source already breaks, and the candidate check: every link, image and definition resolves, a fragment names an
anchor of its target, a catalog routes only below its owner, the skill root for a catalog directly in references and
its area for a focused catalog, and every reference is reachable from its root's SKILL.md."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.navigation",
    "kaizen_components.reprose_engine.conformance.render"]}

import json
import unittest

from kaizen_components.reprose_engine.conformance import navigation
from kaizen_components.reprose_engine.conformance.contracts import Failure
from kaizen_components.reprose_engine.conformance.deployment import STAGED
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
MOVED = {("references/old/setup.md", ""): ("references/setup/setup.md", ""),
         ("references/old/setup.md", "install"): ("references/setup/setup.md", "install")}


def marks(raw):
    return [(mark["kind"], mark["name"], mark["line"]) for mark in navigation.anchors(raw)]


def checked(files, roots=("",), kept=None, before=None):
    found, metrics = navigation.check(files, list(roots), kept, before)
    return [(item["code"], item["path"], item["detail"]) for item in found], metrics


def catalog(*routes):
    return json.dumps({"schema_version": 1, "topics": [
        {"topic": "Items", "file": route, "summary": "Open when you need items."} for route in routes]}).encode()


class Anchors(unittest.TestCase):
    def test_headings_take_github_slugs_numbered_from_the_second(self):
        raw = b"# Install Steps!\n\n## Install steps\n\n### `run()` options\n\n## Install Steps\n"
        self.assertEqual(marks(raw), [("heading", "install-steps", 0), ("heading", "install-steps-1", 2),
                                      ("heading", "run-options", 4), ("heading", "install-steps-2", 6)])

    def test_explicit_ids_answer_and_front_matter_is_no_heading(self):
        raw = (b"---\ntitle: Queue\n# not a heading\n---\n# Queue\n\n<a id=\"setup\"></a>\n\n"
               b"Text with <span name=\"inline\">a mark</span>.\n")
        self.assertEqual(marks(raw), [("heading", "queue", 4), ("id", "setup", 6), ("id", "inline", 8)])


class Destinations(unittest.TestCase):
    def test_where_each_destination_points(self):
        origin = "references/guides/reading.md"
        for url, expected in (
                ("writing.md#steps", ("local", ("references/guides/writing.md", "steps"))),
                ("../setup/install%20notes.md", ("local", ("references/setup/install notes.md", ""))),
                ("#steps", ("local", (origin, "steps"))),
                ("https://example.com/docs", ("external", None)),
                ("//example.com/docs", ("external", None)),
                ("mailto:team@example.com", ("external", None)),
                ("/etc/notes.md", ("absolute", "/etc/notes.md")),
                ("C:/notes.md", ("absolute", "C:/notes.md")),
                ("..\\notes.md", ("absolute", "..\\notes.md")),
                ("../../../notes.md", ("escape", "../../../notes.md"))):
            with self.subTest(url=url):
                self.assertEqual(navigation.resolve(origin, url), expected)

    def test_a_rewrite_changes_only_local_destinations_whose_place_changed(self):
        text = ("[a](setup.md#install) [b](/abs.md) [c](../../../x.md) [d](https://example.com) [e](guide.md) "
                "`[f](setup.md)`\n\n    [g](setup.md)\n\n<div><a href=\"setup.md\">h</a></div>\n\n[x]: <setup.md>\n")
        value, rewrites = navigation.rewrite(text, "references/old/guide.md", "references/guides/guide.md", MOVED)
        self.assertEqual(value, text.replace("[a](setup.md#install)", "[a](../setup/setup.md#install)").replace(
            "[e](guide.md)", "[e](../old/guide.md)").replace("[x]: <setup.md>", "[x]: <../setup/setup.md>"))
        self.assertEqual([(old, new) for _start, _end, old, new in rewrites], [
            ("setup.md#install", "../setup/setup.md#install"), ("guide.md", "../old/guide.md"),
            ("setup.md", "../setup/setup.md")])
        self.assertTrue(all(value[start:end] == new for start, end, _old, new in rewrites))
        self.assertEqual(navigation.rewrite(text, "references/old/guide.md", "references/old/guide.md", {}),
                         (text, []))

    def test_a_text_holding_the_placeholder_is_refused(self):
        with self.assertRaises(Failure) as caught:
            navigation.rewrite("[a](setup.md) navigation-probe-0\n", "references/old/guide.md",
                               "references/guides/guide.md", MOVED)
        self.assertEqual(caught.exception.code, "link_rewrite")

    def test_the_audit_reads_the_links_a_source_already_breaks(self):
        files = {"references/a.md": b"## Steps\n\n[b](b.md#missing) [steps](#steps)\n\n[c](c.md)\n",
                 "references/b.md": b"## Other\n"}
        self.assertEqual(navigation.broken("references/a.md", files), [
            (2, "b.md#missing names no anchor of references/b.md"), (4, "c.md names no file")])


class Check(unittest.TestCase):
    def test_every_link_image_and_definition_resolves(self):
        files = {"SKILL.md": b"Read [the guide](references/guide.md).\n", "references/data.csv": b"a,b\n",
                 "references/guide.md": (b"## Guide\n\n[missing](nothing.md) [anchor](#none) [here](#guide) "
                                         b"[abs](/etc/x.md) [escape](../../x.md) ![image](missing.png) "
                                         b"[data](data.csv#row)\n\n[def]: gone.md\n")}
        found, metrics = checked(files)
        guide = "references/guide.md"
        self.assertEqual(found, [
            ("anchor_missing", guide, f"#none names no anchor of {guide}"),
            ("link_absolute", guide, "/etc/x.md leaves the skill"),
            ("link_escape", guide, "../../x.md leaves the skill"),
            ("link_missing", guide, "gone.md names no file"),
            ("link_missing", guide, "missing.png names no file"),
            ("link_missing", guide, "nothing.md names no file")])
        self.assertEqual(metrics, {"links": 7, "edges": 3, "reachable": 3})

    def test_a_catalog_routes_only_below_its_owner(self):
        files = {"SKILL.md": b"[topics](references/topics.json) [product](product/SKILL.md)\n",
                 "references/topics.json": catalog("references/a.md", "product/references/b.md"),
                 "references/a.md": b"A.\n",
                 "product/SKILL.md": b"[topics](references/topics.json)\n",
                 "product/references/topics.json": catalog("references/b.md", "../references/a.md"),
                 "product/references/b.md": b"B.\n",
                 "product/references/topics-extra.json": b'{"topics": "none"}'}
        found, _metrics = checked(files, roots=("", "product"))
        self.assertEqual(found, [
            ("catalog_route", "product/references/topics-extra.json", "a catalog holds a topics list of records"),
            ("catalog_route", "product/references/topics.json",
             "'../references/a.md' names no file below the catalog's owner")])

    def test_a_focused_catalog_names_its_files_from_its_area(self):
        files = {"SKILL.md": b"[topics](references/topics.json)\n",
                 "references/topics.json": catalog("references/area/topics.json", "references/languages.md"),
                 "references/languages.md": b"Rules.\n", "references/a.md": b"A.\n",
                 "references/area/topics.json": catalog("x.md", "languages.md", "../a.md", "references/area/x.md"),
                 "references/area/x.md": b"X.\n", "references/area/languages.md": b"Rules.\n"}
        found, metrics = checked(files)
        self.assertEqual(found, [
            ("unreachable", "references/a.md", "no link or catalog reaches it from its SKILL.md"),
            ("catalog_route", "references/area/topics.json", "'../a.md' names no file below the catalog's owner"),
            ("catalog_route", "references/area/topics.json",
             "'references/area/x.md' names no file below the catalog's owner")])
        self.assertEqual(metrics["reachable"], 6)

    def test_every_reference_is_reachable_from_its_skill_root(self):
        kept = b"[gone](gone.md) [a](a.md) [moved](moved.md)\n"
        files = {"SKILL.md": b"[index](references/INDEX.md)\n", "references/INDEX.md": b"[a](a.md)\n",
                 "references/a.md": b"A.\n", "references/b.md": b"B.\n", "references/kept.md": kept}
        found, metrics = checked(files, kept={"references/kept.md": "references/kept.md"},
                                 before={"references/kept.md": kept, "references/moved.md": b"M.\n"})
        self.assertEqual(found, [
            ("unreachable", "references/b.md", "no link or catalog reaches it from its SKILL.md"),
            ("link_missing", "references/kept.md", "moved.md names no file")])
        self.assertEqual(metrics, {"links": 5, "edges": 3, "reachable": 3})


class Moves(unittest.TestCase):
    def staged(self, files, decompose):
        """The staged text of each output of a campaign over ``files`` whose candidate verified and passed review."""

        campaign = fx.Campaign(self, files)
        campaign.start()
        campaign.drive(fx.Scripted(decompose=decompose))
        verification = campaign.read("verification.json")
        self.assertEqual((verification["condition"], verification["findings"]), ("review_required", []))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        return lambda path: (campaign.folder / STAGED / path).read_bytes().decode("utf-8")

    def test_links_follow_moved_files_to_their_headings_and_anchors(self):
        setup = ("## Install\n\nRun the installer.\n\n## Install\n\nRun it again to repair.\n\n"
                 "<a id=\"kept\"></a>\n\nKept anchor text.\n")
        guide = ("Read [install](setup.md#install), [repair](setup.md#install-1), [kept](setup.md#kept), "
                 "[query](setup.md?plain=1#install), [site](https://example.com/x), [code `setup.md`](setup.md) "
                 "and `[not a link](setup.md)`.\n\n```text\n[fenced](setup.md)\n```\n")
        text = self.staged({"SKILL.md": ENTRY, "references/old/setup.md": setup, "references/old/guide.md": guide},
                           fx.place(moves={"references/old/setup.md": "references/setup/setup.md",
                                           "references/old/guide.md": "references/guides/guide.md"}))
        self.assertEqual(text("references/setup/setup.md"), setup)
        self.assertEqual(text("references/guides/guide.md"), (
            "Read [install](../setup/setup.md#install), [repair](../setup/setup.md#install-1), "
            "[kept](../setup/setup.md#kept), [query](../setup/setup.md?plain=1#install), "
            "[site](https://example.com/x), [code `setup.md`](../setup/setup.md) and `[not a link](setup.md)`.\n\n"
            "```text\n[fenced](setup.md)\n```\n"))

    def test_links_follow_a_split_file_to_the_output_holding_each_heading(self):
        setup = "## Install\n\nRun the installer.\n\n## Repair\n\nRun it again.\n"
        guide = "Read [setup](setup.md), [install](setup.md#install) and [repair](setup.md#repair).\n"

        def split(request):
            value = fx.place()(request)
            source = next(item for item in request["sources"] if item["path"] == "references/setup/setup.md")
            first, second = [unit["id"] for unit in source["units"]]
            outputs = [item for item in value["outputs"] if item["path"] != "references/setup/setup.md"]
            # Named apart from their headings' words, so each file keeps its heading and the anchor it gives.
            outputs += [{"path": f"references/setup/{name}.md", "units": [uid], "summary": fx.summary(name)}
                        for name, uid in (("installing", first), ("repairing", second))]
            return dict(value, outputs=outputs)

        text = self.staged({"SKILL.md": ENTRY, "references/setup/setup.md": setup,
                            "references/setup/guide.md": guide}, split)
        self.assertEqual(text("references/setup/guide.md"), "Read [setup](installing.md), "
                         "[install](installing.md#install) and [repair](repairing.md#repair).\n")
        self.assertEqual((text("references/setup/installing.md"), text("references/setup/repairing.md")),
                         ("## Install\n\nRun the installer.\n", "## Repair\n\nRun it again.\n"))

    def test_a_link_to_a_removed_title_points_at_its_file(self):
        reading = "# Reading items\n\n## Steps\n\nThe worker reads each item.\n"
        writing = "See [reading](reading-items.md#reading-items) and [steps](reading-items.md#steps).\n"

        # The level-one title leaves through the engine's own title removal.
        text = self.staged({"SKILL.md": ENTRY, "references/guides/reading-items.md": reading,
                            "references/guides/writing-items.md": writing}, fx.place())
        self.assertEqual(text("references/guides/reading-items.md"), "## Steps\n\nThe worker reads each item.\n")
        self.assertEqual(text("references/guides/writing-items.md"),
                         "See [reading](reading-items.md) and [steps](reading-items.md#steps).\n")

    def test_reference_definitions_are_rewritten_and_copied_where_used(self):
        guide = ("Read [the setup][setup] first.\n\n## Later\n\nMore about [the setup][setup].\n\n"
                 "[setup]: setup.md#install\n")

        def split(request):
            value = fx.place(moves={"references/old/setup.md": "references/setup/setup.md",
                                    "references/old/guide.md": "references/guides/guide.md"})(request)
            source = next(item for item in request["sources"] if item["path"] == "references/old/guide.md")
            units = [unit["id"] for unit in source["units"]]
            outputs = [item for item in value["outputs"] if item["path"] != "references/guides/guide.md"]
            outputs += [{"path": "references/guides/guide.md", "units": units[:1], "summary": fx.summary("guide")},
                        {"path": "references/guides/more.md", "units": units[1:], "summary": fx.summary("more")}]
            return dict(value, outputs=outputs)

        text = self.staged({"SKILL.md": ENTRY, "references/old/guide.md": guide,
                            "references/old/setup.md": "## Install\n\nRun the installer.\n"}, split)
        self.assertEqual(text("references/guides/guide.md"),
                         "Read [the setup][setup] first.\n\n[setup]: ../setup/setup.md#install\n")
        self.assertEqual(text("references/guides/more.md"),
                         "## Later\n\nMore about [the setup][setup].\n\n[setup]: ../setup/setup.md#install\n")


if __name__ == "__main__":
    unittest.main()
