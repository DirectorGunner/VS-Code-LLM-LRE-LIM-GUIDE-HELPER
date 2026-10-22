"""Conformance skill profile: the files the profile writes for a skill and its checks on them. The entrypoint is exact:
front matter with the supported fields, the license, compatibility and allowed tools its source held, and metadata
with, at the main root of a skill with product roots alone, the collection value first, then the quoted last-updated
date, then exactly three headings holding the area routes and the catalog route, the language selector line and the
footer naming the official documentation. A proposal gives neither metadata value. A route is one line, its "Open
when" summary and a link labelled with its target's topic. A product root gets an entrypoint of its own. Routers and
catalogs carry no title, follow the proposal's order and end with the language entry; a catalog declares its owner,
and its records carry keywords and name their files from that owner; a catalog past the line limit splits by area,
each focused catalog ending with its area's own selector, which the area's router links; the selector begins with
the heading of its topic, the mark the owner's skill-drafting verifier reads, and says what is translated and when
nothing is, the template folders hold a placeholder while empty, a tree with no entrypoint becomes a skill, and a
folder holds at most the line limit minus seven entries, a correction for one over it reaching every batch with a
file there. The profile's data loads only when the modules sharing it agree."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.catalog",
    "kaizen_components.reprose_engine.conformance.pipeline",
    "kaizen_components.reprose_engine.conformance.skill_profile"]}

import json
import posixpath
import unittest
from unittest import mock

from kaizen_components.reprose_engine.conformance import skill_profile
from kaizen_components.reprose_engine.conformance.contracts import Failure
from kaizen_components.reprose_engine.conformance.deployment import STAGED
from tests.reprose import conformance_fixture as fx

SOURCE = ("---\nname: fixture\ndescription: Use when working with the fixture queue.\nlicense: MIT\n"
          "compatibility: Requires Python 3.12\nallowed-tools: Read Grep\ntriggers: [queue]\nmetadata:\n  owner: team\n"
          "---\n\nRead the guides.\n")
ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
READING, WRITING = "references/guides/reading-items.md", "references/guides/writing-items.md"
GUIDES = {READING: "The worker reads each item.\n", WRITING: "The writer adds each item.\n"}
LANGUAGE = ("- Open when you need a language version of references other than English. "
            "[Reference Language Selection]({}).\n")
CATALOG_ROUTE = "- Open when selecting a reference by its trigger summary. [Topic catalog](references/topics.json).\n"
FOOTER = ("Skill reference documentation is interpreted content for use in open source projects. Check against "
          "[official documentation sources]({}) when dealing with defects or issues that may come up from "
          "interpreting this skill's references.\n")
PRODUCT = {"path": "product", "topic": "Product", "summary": "Open when you work with the product.",
           "description": "Use when working with the product.", "metadata": [],
           "documentation_url": "https://example.com/product"}
NAMES = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet"]


def entrypoint(today, routes, url=fx.URL, front="", collection=False):
    """The exact entrypoint of a skill root: its front matter, then the three sections; ``collection`` is whether
    it is the main root of a skill with product roots."""

    kind = '  skill-type: "collection"\n' if collection else ""
    return (f"---\nname: fixture\ndescription: \"Use when reading or writing items of the fixture queue.\"\n{front}"
            f"metadata:\n{kind}  last-updated: \"{today}\"\n---\n\n# Context Router\n\n{routes}{CATALOG_ROUTE}\n"
            "# Language Translations\n\n[Reference Language Selection](references/languages.md)\n\n"
            f"# Context For Open Source\n\n{FOOTER.format(url)}")


def record(topic, file, summary):
    """One file's catalog record."""

    return f'    {{"topic": "{topic}", "file": "{file}", "summary": "{summary}", "keywords": []}}'


def selector_record(file):
    """The language selector's catalog record, its file named from the catalog's owner."""

    return ('    {"topic": "Reference Language Selection", "file": "' + file + '", "summary": "Open when you need a '
            'language version of references other than English.", "keywords": ["reference language", "translated '
            'references"]}')


def catalog_text(lines, owner="."):
    """A catalog's text: its declared owner, ``.`` for the main root, and its record lines."""

    return ('{\n  "schema_version": 1,\n  "owner": "' + owner + '",\n  "topics": [\n' + ",\n".join(lines)
            + "\n  ]\n}\n")


def selector(body):
    """A selector's text: the heading the owner's skill-drafting verifier reads it by, the rules, then ``body``."""

    return f"# Reference Language Selection\n\n{skill_profile.data()['language']['rules']}\n\n{body}\n"


def items(count, lines=1):
    """``count`` reference files in one area, each of ``lines`` lines, named for no counter."""

    body = "".join(f"Line {number} of this item.\n" for number in range(1, lines + 1))
    return {f"references/items/{NAMES[index // 10]}-{NAMES[index % 10]}.md": body for index in range(count)}


class Profile(unittest.TestCase):
    def run_campaign(self, files, decompose=None):
        """A campaign over ``files`` with ``SKILL.md`` when they hold none of their own, its conformance driven to
        the end, and the staged bytes of every candidate file."""

        campaign = fx.Campaign(self, files)
        campaign.start()
        self.outcomes = campaign.drive(fx.Scripted(decompose=decompose))
        candidate = campaign.read("candidate.json")
        self.staged = {record["path"]: (campaign.folder / STAGED / record["path"]).read_bytes()
                       for record in candidate["outputs"]}
        return campaign

    def findings(self, campaign):
        verification = campaign.read("verification.json")
        return verification["condition"], [(item["code"], item["path"], item["detail"])
                                           for item in verification["findings"]]

    def text(self, path):
        return self.staged[path].decode("utf-8")


class Entrypoint(Profile):
    def setUp(self):
        self.campaign = self.run_campaign({"SKILL.md": SOURCE, **GUIDES}, fx.place(
            profile={"metadata": [{"key": "owner", "value": "team"}]}))
        self.inventory, self.value = self.campaign.read("inventory.json"), self.campaign.read("proposal.json")
        self.today = self.value["profile"]["last_updated"]

    def rules(self, entry=None, **profile):
        """The profile's findings when the staged entrypoint is ``entry`` and the proposed values change."""

        files = dict(self.staged, **({"SKILL.md": entry.encode()} if entry is not None else {}))
        value = dict(self.value, profile=dict(self.value["profile"], **profile))
        return [(item["code"], item["path"], item["detail"])
                for item in skill_profile.findings(self.inventory, value, files)]

    def test_the_entrypoint_is_exact(self):
        self.assertEqual(self.findings(self.campaign), ("review_required", []))
        self.assertEqual(self.text("SKILL.md"), entrypoint(
            self.today, "- Open when you work with guides. [Guides](references/guides/INDEX.md).\n",
            front='license: "MIT"\ncompatibility: "Requires Python 3.12"\nallowed-tools: "Read Grep"\n').replace(
            "metadata:\n  last-updated: \"" + self.today + "\"\n",
            "metadata:\n  last-updated: \"" + self.today + "\"\n  owner: \"team\"\n"))
        self.assertEqual(self.rules(), [])

    def test_front_matter_breaking_a_rule_is_found(self):
        entry, date = self.text("SKILL.md"), f'last-updated: "{self.today}"'
        problem = "front_matter"
        for changed, detail in (
                (entry.replace('license: "MIT"\n', 'license: "MIT"\ncovers: queue\n'), "retired fields: covers"),
                (entry.replace('license: "MIT"\n', 'license: "MIT"\nversion: "1"\n'), "unsupported fields: version"),
                (entry.replace("name: fixture", "name: other"),
                 "the name is 'fixture': lowercase letters, digits and single hyphens, at most 64"),
                (entry.replace('description: "Use when', 'description: "Two lines.\\nUse when'),
                 "the description is one line of text under 1024 characters"),
                (entry.replace('license: "MIT"', "license: [MIT]"), "license, compatibility, allowed-tools are text"),
                (entry.replace('owner: "team"', "owner: 3"), "metadata maps text to text"),
                (entry.replace(date, f"last-updated: {self.today}"),
                 "metadata last-updated is a quoted YYYY-MM-DD date"),
                (entry.replace(date, 'last-updated: "2026-02-30"'),
                 "metadata last-updated is a quoted YYYY-MM-DD date"),
                (entry.replace(date, f'skill-type: "collection"\n  {date}'),
                 "metadata skill-type is collection exactly at the main root of a skill with product roots"),
                (entry.replace("name: fixture\n", "name: fixture\nname: fixture\n"), "repeated keys: name"),
                (entry.split("---\n", 2)[2], "the entrypoint starts with front matter")):
            with self.subTest(detail=detail):
                self.assertEqual(self.rules(changed), [(problem, "SKILL.md", detail)])
        broken = self.rules(entry.replace('description: "Use when', 'description: [Use when'))
        self.assertEqual([(code, path) for code, path, _detail in broken], [(problem, "SKILL.md")])
        self.assertTrue(broken[0][2].startswith("the front matter is no YAML: "), broken)

    def test_a_body_breaking_a_rule_is_found(self):
        entry = self.text("SKILL.md")
        shape = "entrypoint_shape"
        for changed, profile, found in (
                (entry.replace("# Language Translations", "# Notes\n\n# Language Translations"), {}, [
                    (shape, "SKILL.md", "the body holds exactly # Context Router, # Language Translations, # Context "
                                        "For Open Source, in order, immediately under the front matter")]),
                (entry.replace("(references/languages.md)\n", "(references/languages.md)\n\nRead the guides.\n"), {},
                 [(shape, "SKILL.md", "# Language Translations holds only the language selector line")]),
                (entry.replace("Skill reference documentation is", "Skill references are"), {},
                 [(shape, "SKILL.md", "# Context For Open Source holds exactly the footer")]),
                ("".join(line for line in entry.splitlines(True) if "[Guides]" not in line), {},
                 [(shape, "SKILL.md", "# Context Router routes to at least one area or product root")]),
                (None, {"documentation_url": None}, [
                    ("documentation_url", "SKILL.md",
                     "the footer names the official documentation by its http or https URL")]),
                (None, {"last_updated": "2026-13-01"},
                 [("front_matter", "SKILL.md", "last_updated is a YYYY-MM-DD date")]),
                (None, {"metadata": {"last-updated": self.today}},
                 [("front_matter", "SKILL.md", "the profile's last_updated is the metadata last-updated")]),
                (None, {"metadata": {"skill-type": "collection"}},
                 [("front_matter", "SKILL.md", "the profile writes the metadata skill-type of a skill with product "
                                               "roots, so a proposal gives none")])):
            with self.subTest(found=found):
                self.assertEqual(self.rules(changed, **profile), found)

    def test_a_template_folder_holds_its_placeholder_while_empty(self):
        self.assertEqual([path for path, raw in self.staged.items() if posixpath.basename(path) == ".gitkeep"],
                         ["assets/.gitkeep", "evals/.gitkeep", "scripts/.gitkeep"])
        self.assertEqual({self.staged[path] for path in ("assets/.gitkeep", "evals/.gitkeep")}, {b""})
        del self.staged["assets/.gitkeep"]
        self.assertEqual(self.rules(), [
            ("template_missing", "assets", "a skill root's template folder holds a file or its placeholder")])


class SourceEntrypoint(unittest.TestCase):
    def test_a_source_front_matter_that_cannot_carry_over_is_found(self):
        values = {"description": "Use when working with the fixture queue.", "metadata": {}, "last_updated":
                  "2026-10-15", "documentation_url": fx.URL, "translations": [], "product_roots": []}
        for front, detail in (("license: [MIT]\n", "license must be text to carry over"),
                              ("license: [MIT\n", "the front matter is no YAML: ")):
            with self.subTest(front=front):
                campaign = fx.Campaign(self, {"SKILL.md": f"---\nname: fixture\n{front}---\n\nRead.\n", **GUIDES})
                found = [item for item in skill_profile.findings(campaign.inventory(), {"profile": values}, {})
                         if item["code"] == "front_matter_source"]
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0]["path"], "SKILL.md")
                self.assertTrue(found[0]["detail"].startswith(f"the source entrypoint's front matter: {detail}"))

    def test_an_unreadable_source_front_matter_naming_no_kept_field_loses_nothing(self):
        values = {"description": "Use when working with the fixture queue.", "metadata": {}, "last_updated":
                  "2026-10-15", "documentation_url": fx.URL, "translations": [], "product_roots": []}
        front = "description: Use when working with the queue: reading and writing items\n"
        campaign = fx.Campaign(self, {"SKILL.md": f"---\nname: fixture\n{front}---\n\nRead.\n", **GUIDES})
        self.assertEqual([item for item in skill_profile.findings(campaign.inventory(), {"profile": values}, {})
                          if item["code"] == "front_matter_source"], [])


class Navigation(Profile):
    def test_routers_and_catalogs_carry_no_title_and_end_with_the_language_entry(self):
        files = {"SKILL.md": ENTRY, "references/overview.md": "The queue holds items.\n", **GUIDES,
                 "references/guides/tuning/limits.md": "Tune the limits.\n"}
        campaign = self.run_campaign(files)
        self.assertEqual(self.text("references/INDEX.md"), (
            "- Open when you need overview. [overview.md](overview.md).\n"
            "- Open when you work with guides. [Guides](guides/INDEX.md).\n" + LANGUAGE.format("languages.md")))
        self.assertEqual(self.text("references/guides/INDEX.md"), (
            "- Open when you need reading items. [reading-items.md](reading-items.md).\n"
            "- Open when you need writing items. [writing-items.md](writing-items.md).\n"
            "- Open when you work with tuning. [Tuning](tuning/INDEX.md).\n" + LANGUAGE.format("../languages.md")))
        self.assertEqual(self.text("references/guides/tuning/INDEX.md"), (
            "- Open when you need limits. [limits.md](limits.md).\n" + LANGUAGE.format("../../languages.md")))
        # The catalog follows the proposal's order and names each file from the skill root.
        topics = {"references/overview.md": ("References", "Open when you need overview."),
                  READING: ("Guides", "Open when you need reading items."),
                  WRITING: ("Guides", "Open when you need writing items."),
                  "references/guides/tuning/limits.md": ("Tuning", "Open when you need limits.")}
        order = [item["path"] for item in campaign.read("proposal.json")["outputs"] if item["path"] in topics]
        self.assertEqual(sorted(order), sorted(topics))
        self.assertEqual(self.text("references/topics.json"), catalog_text(
            [record(topics[path][0], path, topics[path][1]) for path in order]
            + [selector_record("references/languages.md")]))
        self.assertEqual(self.text("references/languages.md"), selector(skill_profile.data()["language"]["none"]))

    def test_routes_and_catalogs_follow_the_proposal_order(self):
        def reversed_order(request):
            value = fx.place()(request)
            return dict(value, outputs=value["outputs"][::-1])

        self.run_campaign({"SKILL.md": ENTRY, **GUIDES}, reversed_order)
        self.assertEqual(self.text("references/guides/INDEX.md"), (
            "- Open when you need writing items. [writing-items.md](writing-items.md).\n"
            "- Open when you need reading items. [reading-items.md](reading-items.md).\n"
            + LANGUAGE.format("../languages.md")))
        self.assertEqual([item["file"] for item in json.loads(self.text("references/topics.json"))["topics"]],
                         [WRITING, READING, "references/languages.md"])

    def test_a_catalog_past_the_limit_splits_by_area(self):
        files = {"SKILL.md": ENTRY, **{path.replace("items/", "first/"): body for path, body in items(60).items()},
                 **{path.replace("items/", "second/"): body for path, body in items(40).items()}}
        campaign = self.run_campaign(files)
        self.assertEqual(self.findings(campaign), ("review_required", []))
        self.assertEqual(json.loads(self.text("references/topics.json"))["owner"], ".")
        root = json.loads(self.text("references/topics.json"))["topics"]
        self.assertEqual(root, [
            {"topic": "First", "file": "references/first/topics.json", "summary": "Open when you work with first.",
             "keywords": []},
            {"topic": "Second", "file": "references/second/topics.json",
             "summary": "Open when you work with second.", "keywords": []},
            {"topic": "Reference Language Selection", "file": "references/languages.md",
             "summary": "Open when you need a language version of references other than English.",
             "keywords": ["reference language", "translated references"]}])
        language = skill_profile.data()["language"]
        for folder, count in (("first", 60), ("second", 40)):
            # A focused catalog declares its area as its owner, names its files from it and ends with the area's own
            # selector.
            self.assertEqual(json.loads(self.text(f"references/{folder}/topics.json"))["owner"], f"references/{folder}")
            records = json.loads(self.text(f"references/{folder}/topics.json"))["topics"]
            self.assertEqual(len(records), count + 1)
            self.assertTrue(all("/" not in item["file"] and f"references/{folder}/{item['file']}" in self.staged
                                for item in records[:-1]))
            self.assertEqual(self.text(f"references/{folder}/topics.json").splitlines()[-3],
                             selector_record("languages.md"))
            self.assertEqual(self.text(f"references/{folder}/languages.md"), selector(language["none"]))
            self.assertEqual(self.text(f"references/{folder}/INDEX.md").splitlines()[-1],
                             LANGUAGE.format("languages.md").rstrip("\n"))

    def test_a_declared_translation_lists_only_the_files_it_holds(self):
        def translated(request):
            value = fx.place(profile={"translations": [{"tag": "es", "name": "Español"}]})(request)
            spanish = [item for item in value["areas"] if (item["path"] + "/").startswith("references/es/")]
            return dict(value, outputs=[dict(item, summary=None) if item["path"].startswith("references/es/") else item
                                        for item in value["outputs"]],
                        areas=[item for item in value["areas"] if item not in spanish])

        campaign = self.run_campaign({"SKILL.md": ENTRY, **GUIDES, "references/es/guides/reading-items.md":
                                      "El trabajador lee cada elemento.\n"}, translated)
        self.assertEqual(self.findings(campaign), ("review_required", []))
        language = skill_profile.data()["language"]
        self.assertEqual(self.text("references/languages.md"), selector(
            "| Language | Read | English |\n| --- | --- | --- |\n| Español (`es`) | "
            "[es/guides/reading-items.md](es/guides/reading-items.md) | [guides/reading-items.md](guides/reading-items"
            f".md) |\n\n{language['available']}"))
        self.assertEqual(self.text("references/guides/INDEX.md"), (
            "- Open when you need reading items. [reading-items.md](reading-items.md).\n"
            "- Open when you need writing items. [writing-items.md](writing-items.md).\n"
            + LANGUAGE.format("../languages.md")))
        self.assertEqual([item["file"] for item in json.loads(self.text("references/topics.json"))["topics"]],
                         [READING, WRITING, "references/languages.md"])


class Roots(Profile):
    def test_a_tree_without_an_entrypoint_becomes_a_skill(self):
        campaign = self.run_campaign({"guide.md": "The worker reads each item.\n",
                                      "setup/install.md": "Run the installer once.\n"})
        self.assertEqual(self.findings(campaign), ("review_required", []))
        today = campaign.read("proposal.json")["profile"]["last_updated"]
        self.assertEqual(self.text("SKILL.md"), entrypoint(
            today, "- Open when you work with references. [References](references/INDEX.md).\n"
                   "- Open when you work with setup. [Setup](references/setup/INDEX.md).\n"))

    def test_a_product_root_gets_an_entrypoint_of_its_own(self):
        guides = {"path": "product/references/guides", "topic": "Guides",
                  "summary": "Open when you work with the product's guides.",
                  "router": "product/references/guides/INDEX.md"}

        def with_product(request):
            value = fx.place(profile={"product_roots": [PRODUCT]})(request)
            outputs = [dict(item, path=item["path"][len("references/"):])
                       if item["path"].startswith("references/product/") else item for item in value["outputs"]]
            areas = [item for item in value["areas"] if not item["path"].startswith("references/product")]
            return dict(value, outputs=outputs, areas=areas + ([guides] if guides not in request["areas"] else []))

        campaign = self.run_campaign({"SKILL.md": ENTRY, **GUIDES, "product/SKILL.md": (
            "---\nname: product\ndescription: Use when working with the product.\nlicense: MIT\n---\n\nRead.\n"),
            "product/references/guides/setup.md": "Set the product up.\n"}, with_product)
        self.assertEqual(self.findings(campaign), ("review_required", []))
        today = campaign.read("proposal.json")["profile"]["last_updated"]
        self.assertEqual(self.text("SKILL.md"), entrypoint(
            today, "- Open when you work with guides. [Guides](references/guides/INDEX.md).\n"
                   "- Open when you work with the product. [Product](references/products.md).\n", collection=True))
        # The Context Router links only into references, so the product selector routes to the product's SKILL.md.
        self.assertEqual(self.text("references/products.md"),
                         "- Open when you work with the product. [Product](../product/SKILL.md).\n")
        self.assertEqual(self.text("references/topics.json"), catalog_text(
            [record("Guides", READING, "Open when you need reading items."),
             record("Guides", WRITING, "Open when you need writing items."),
             '    {"topic": "Product selection", "file": "references/products.md", "summary": "Open when selecting a '
             'bundled product skill.", "keywords": ["product selection"]}',
             selector_record("references/languages.md")]))
        self.assertEqual(self.text("product/SKILL.md"), entrypoint(
            today, "- Open when you work with the product's guides. [Guides](references/guides/INDEX.md).\n",
            url=PRODUCT["documentation_url"], front='license: "MIT"\n').replace(
            'name: fixture\ndescription: "Use when reading or writing items of the fixture queue."',
            'name: product\ndescription: "Use when working with the product."'))
        self.assertEqual(self.text("product/references/topics.json"), catalog_text(
            [record("Guides", "references/guides/setup.md", "Open when you need setup."),
             selector_record("references/languages.md")], owner="product"))
        self.assertIn("product/references/languages.md", self.staged)
        placeholders = sorted(path for path in self.staged if path.startswith("product/") and path.endswith(".gitkeep"))
        self.assertEqual(placeholders, [f"product/{folder}/.gitkeep" for folder in ("assets", "evals", "scripts")])
        # Only the main root declares the collection value, and exactly.
        inventory, proposal = campaign.read("inventory.json"), campaign.read("proposal.json")
        main, product, date = self.text("SKILL.md"), self.text("product/SKILL.md"), f'last-updated: "{today}"'
        detail = "metadata skill-type is collection exactly at the main root of a skill with product roots"
        for path, changed in (("SKILL.md", main.replace('  skill-type: "collection"\n', "")),
                              ("SKILL.md", main.replace('skill-type: "collection"', 'skill-type: "bundle"')),
                              ("product/SKILL.md", product.replace(date, f'skill-type: "collection"\n  {date}'))):
            with self.subTest(path=path, changed=changed):
                files = dict(self.staged, **{path: changed.encode()})
                self.assertEqual([(item["code"], item["path"], item["detail"])
                                  for item in skill_profile.findings(inventory, proposal, files)],
                                 [("front_matter", path, detail)])


class Capacity(Profile):
    def test_a_folder_holds_at_most_the_line_limit_minus_seven_entries(self):
        router, catalog = "references/items/INDEX.md", "references/items/topics.json"
        # A router holds a route a file and the selector route; the catalog adds its six frame lines.
        for count, found in ((93, []), (94, [("line_limit", catalog, "101 lines, the limit is 100")]),
                             (98, [("line_limit", catalog, "105 lines, the limit is 100")])):
            with self.subTest(count=count):
                campaign = self.run_campaign({"SKILL.md": ENTRY, **items(count)})
                self.assertEqual(self.findings(campaign), ("review_required" if not found else "structural_failure",
                                                           found))
                self.assertEqual(len(self.staged[router].splitlines()), count + 1)

    def test_a_correction_for_a_folder_over_it_reaches_every_batch_with_a_file_there(self):
        def splitting(request):
            share = {"batch-01": "early", "batch-02": "late"}[request["batch"]]
            moved = any(item["code"] == "line_limit" for item in request["findings"])
            return fx.place(moves={source["path"]: f"references/items/{share}/{posixpath.basename(source['path'])}"
                                   for source in request["sources"] if moved and source["role"] == "markdown"})(request)

        campaign = self.run_campaign({"SKILL.md": ENTRY, **items(98, lines=16)}, splitting)
        self.assertEqual([(item["kind"], item["subject"]) for item in self.outcomes if item["kind"] == "decompose"], [
            ("decompose", f"round-{number}/batch-0{batch}") for number in (1, 2) for batch in (1, 2)])
        self.assertEqual(self.findings(campaign), ("review_required", []))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        held = {posixpath.dirname(path) for path in self.staged if path.startswith("references/items/")}
        self.assertEqual(held, {"references/items", "references/items/early", "references/items/late"})


class Data(unittest.TestCase):
    def test_a_profile_missing_a_value_or_holding_a_broken_form_is_refused(self):
        self.assertEqual(skill_profile.data()["max_lines"], 100)
        text = skill_profile.PATH.read_text(encoding="utf-8")
        form = "name = '[a-z0-9]+(?:(?:-|(?<=[0-9])\\.(?=[0-9]))[a-z0-9]+)*'\n"
        self.assertIn(form, text)
        folder = fx.scratch(self, "profile-")
        self.addCleanup(skill_profile.data.cache_clear)
        for name, changed in (("missing", text.replace('date = "last-updated"\n', "")),
                              ("pattern", text.replace(form, "name = '[a-z'\n")),
                              ("footer", text.replace("({url})", "(https://example.com)")),
                              ("route", text.replace("[{label}]", "[Read]"))):
            with self.subTest(name=name):
                path = folder / f"{name}.toml"
                path.write_bytes(changed.encode("utf-8"))
                skill_profile.data.cache_clear()
                with mock.patch.object(skill_profile, "PATH", path), self.assertRaises(Failure) as caught:
                    skill_profile.data()
                self.assertEqual(caught.exception.code, "profile")


if __name__ == "__main__":
    unittest.main()
