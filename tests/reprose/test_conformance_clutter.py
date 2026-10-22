"""Conformance clutter: the export residue the engine removes itself. Anchor labels below headings leave in the export's
and authoring's forms, the rewordings earlier authoring wrote included, read as a paragraph or as a setext heading,
while prose under a heading, prose beside a label word and a colon, and a heading of its own stay; a heading stacked
right below one with the same words leaves, an anchor label between them aside, while different headings stay; a code
block's copy flattened onto the line after it leaves, read as a paragraph or a setext heading, while a paragraph that
differs from the block stays; "Open when", breadcrumb and "Context:" lines at the top of a source leave, a breadcrumb
whose crumbs name the skill and the path's folders included, while a breadcrumb naming more than the skill and the path,
a single link and such lines below content stay; the end units from a thematic break that three sources repeat retire,
while two sources, a footer with no thematic break and a source that is all footer keep them; and every removal passes
the proposal's check wherever it stands in its file."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.clutter",
    "kaizen_components.reprose_engine.conformance.proposal"]}

import unittest

from kaizen_components.reprose_engine.conformance import clutter, inventory as inventories, markdown, proposal
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
FOOTER = "\n---\n\n© 2026 Example Docs. All rights reserved.\n\n[Sponsor](https://example.com/sponsor)\n"


def residue(case, files):
    """The engine's operations over a campaign of these files, with the inventory: each removal as (path, kind, 0-based
    line, text) and each retirement as (path, unit text, reason)."""

    built = fx.Campaign(case, {"SKILL.md": ENTRY, **files}).inventory()
    found = clutter.operations(built)
    index = inventories.unit_index(built)
    sources = {source["path"]: source for source in built["sources"]}
    removals = [(index[item["unit"]][0], item["kind"], item["at"], item["line"]) for item in found["removals"]]
    retirements = []
    for item in found["retirements"]:
        path, unit = index[item["target"]]
        text = proposal.unit_text(inventories.source_bytes(sources[path]), unit).strip()
        retirements.append((path, text, item["reason"]))
    return built, found, removals, retirements


class AnchorLabels(unittest.TestCase):
    def test_the_exports_and_authorings_label_forms_leave(self):
        page = ("## Permissions\n\nSection titled “Permissions”\n\nGrant each permission.\n\n## Scopes\n\n"
                "Anchor for the “Scopes” section\n\nScopes group permissions.\n\n## Events\n\nEvents section\n\n"
                "Events report changes.\n\n## Don’t panic\n\nHeading: “Don’t panic”\n\nStay calm.\n")
        _built, _found, removals, _retired = residue(self, {"references/security.md": page})
        self.assertEqual(removals, [
            ("references/security.md", "anchor", 2, "Section titled “Permissions”"),
            ("references/security.md", "anchor", 8, "Anchor for the “Scopes” section"),
            ("references/security.md", "anchor", 14, "Events section"),
            ("references/security.md", "anchor", 20, "Heading: “Don’t panic”")])

    def test_the_rewordings_earlier_authoring_wrote_leave(self):
        page = ("## Configuration\n\nSection named “Configuration”\n\nSet each option.\n\n## Prerequisites\n\n"
                "This section is titled “Prerequisites”\n\nInstall the tools.\n\n## Accessing State\n\n"
                "Heading: Accessing State\n\nRead the state.\n\n## Do you need `Arc`?\n\nHeading: Do you need Arc?\n\n"
                "Usually not.\n\n## Path syntax\n\nSection: Path syntax\n\nUse slashes.\n")
        _built, _found, removals, _retired = residue(self, {"references/state.md": page})
        self.assertEqual(removals, [
            ("references/state.md", "anchor", 2, "Section named “Configuration”"),
            ("references/state.md", "anchor", 8, "This section is titled “Prerequisites”"),
            ("references/state.md", "anchor", 14, "Heading: Accessing State"),
            ("references/state.md", "anchor", 20, "Heading: Do you need Arc?"),
            ("references/state.md", "anchor", 26, "Section: Path syntax")])

    def test_prose_beside_a_label_word_and_a_colon_stays(self):
        for heading, line in (("Setup", "Heading levels follow the Setup steps."), ("Setup", "Note: Setup"),
                              ("Setup", "Heading: Setup and teardown"), ("Section", "Section: Section"),
                              ("Setup", "The section named Setup is next.")):
            with self.subTest(line=line):
                self.assertFalse(clutter.label(heading, line))

    def test_a_label_read_as_a_setext_heading_leaves(self):
        page = "## Permissions\n\nSection titled “Permissions”\n-\n\nGrant each permission.\n"
        blocks = markdown.blocks(page.encode())
        self.assertEqual(blocks[1]["kind"], "heading")
        _built, _found, removals, _retired = residue(self, {"references/security.md": page})
        self.assertEqual(removals, [("references/security.md", "anchor", 2, "Section titled “Permissions”")])

    def test_prose_under_a_heading_and_a_heading_of_its_own_stay(self):
        page = ("## Permissions\n\nPermissions for this section are listed below.\n\n### OPTIONS\n\n"
                "### Section options\n\nEach option.\n\n## Links\n\nThe link section of the page names each link.\n")
        _built, _found, removals, _retired = residue(self, {"references/options.md": page})
        self.assertEqual(removals, [])
        self.assertFalse(clutter.label("Permissions", "Permissions are granted per section."))
        self.assertTrue(clutter.label("Permissions", "Section titled “Permissions”"))


class DuplicateHeadings(unittest.TestCase):
    def test_a_stacked_heading_with_the_same_words_leaves_and_different_headings_stay(self):
        page = ("## CrabNebula DevTools\n\n### CrabNebula DevTools\n\nInspect the app.\n\n## Setup\n\n"
                "Section titled “Setup”\n\n### Setup\n\nInstall it.\n\n## Usage\n\n### Running\n\nRun it.\n")
        _built, _found, removals, _retired = residue(self, {"references/devtools.md": page})
        self.assertEqual(removals, [
            ("references/devtools.md", "duplicate_heading", 2, "### CrabNebula DevTools"),
            ("references/devtools.md", "anchor", 8, "Section titled “Setup”"),
            ("references/devtools.md", "duplicate_heading", 10, "### Setup")])


class CodeCopies(unittest.TestCase):
    def test_a_code_blocks_flattened_copy_leaves_and_a_paragraph_that_differs_stays(self):
        page = ("Run the check:\n\n```\nqueue-tool --check\n    --quiet\n```\n\nqueue-tool --check --quiet\n\n"
                "Then read the log:\n\n```\ntail queue.log\n```\n\ntail queue.log\n-\n\n"
                "Count the items:\n\n```\ncount items\n```\n\nThe count lists each item.\n")
        built, found, removals, _retired = residue(self, {"references/checks.md": page})
        # The second copy, with a list dash the export broke below it, reads as a setext heading.
        self.assertEqual(removals, [
            ("references/checks.md", "code_copy", 7, "queue-tool --check --quiet"),
            ("references/checks.md", "code_copy", 15, "tail queue.log")])
        _edits, findings = proposal.unit_edits(built, found["retirements"], [], found["removals"])
        self.assertEqual(findings, [])


class TopLines(unittest.TestCase):
    def test_open_when_breadcrumb_and_context_lines_at_the_top_leave(self):
        page = ("# Reading items\n\nOpen when you need reading items.\n\n"
                "[Guides](../INDEX.md) > [Reading items](reading-items.md)\n\nContext: guides / reading items\n\n"
                "## Steps\n\nThe worker reads each item.\n")
        _built, _found, removals, _retired = residue(self, {"references/guides/reading-items.md": page})
        path = "references/guides/reading-items.md"
        self.assertEqual(removals, [
            (path, "open_when", 2, "Open when you need reading items."),
            (path, "breadcrumb", 4, "[Guides](../INDEX.md) > [Reading items](reading-items.md)"),
            (path, "context", 6, "Context: guides / reading items")])

    def test_a_breadcrumb_whose_first_crumb_names_the_skill_leaves(self):
        crumb = "[Fixture](../../SKILL.md) > [Guides](../INDEX.md) > [Reading items](reading-items.md)"
        path = "references/guides/reading-items.md"
        _built, _found, removals, _retired = residue(self, {path: f"{crumb}\n\nThe worker reads each item.\n"})
        self.assertEqual(removals, [(path, "breadcrumb", 0, crumb)])

    def test_a_breadcrumb_naming_more_a_single_link_and_lines_below_content_stay(self):
        files = {"references/rust/vec.md": "[std](../std.md) > [alloc](alloc.md) > [vec](vec.md)\n\nA vector.\n",
                 "references/rust/guides.md": "[Guides](../INDEX.md)\n\nOpen when you need guides.\n",
                 "references/rust/later.md": "A list.\n\nOpen when you need lists.\n\nContext: rust / later\n"}
        _built, _found, removals, _retired = residue(self, files)
        self.assertEqual(removals, [])
        self.assertEqual([clutter.top_kind(line) for line in ("Open when x.", "Context: a / b", "[a](a.md) > [b](b.md)",
                                                              "[a](a.md)", "See [a](a.md) and [b](b.md).")],
                         ["open_when", "context", "breadcrumb", None, None])


class Footers(unittest.TestCase):
    def test_a_footer_three_sources_end_with_retires(self):
        files = {f"references/{name}.md": f"## {name.title()}\n\nThe {name} page.\n" + FOOTER
                 for name in ("alpha", "beta", "gamma")}
        _built, _found, _removals, retired = residue(self, files)
        reason = clutter.FOOTER_REASON.format(count=3)
        self.assertEqual(retired, [(path, text, reason) for path in sorted(files) for text in (
            "---", "© 2026 Example Docs. All rights reserved.", "[Sponsor](https://example.com/sponsor)")])

    def test_two_sources_a_footer_without_a_rule_and_a_source_all_footer_keep_it(self):
        cases = [{f"references/{name}.md": f"The {name} page.\n" + FOOTER for name in ("alpha", "beta")},
                 {f"references/{name}.md": f"The {name} page.\n\n© 2026 Example Docs.\n"
                  for name in ("alpha", "beta", "gamma")},
                 {"references/alpha.md": "The alpha page.\n" + FOOTER,
                  "references/beta.md": "The beta page.\n" + FOOTER, "references/footer.md": FOOTER.lstrip("\n")}]
        for number, files in enumerate(cases):
            with self.subTest(case=number):
                _built, _found, _removals, retired = residue(self, files)
                self.assertEqual([item for item in retired if item[0] == "references/footer.md"], [])
                if number < 2:
                    self.assertEqual(retired, [])


class ProposalCheck(unittest.TestCase):
    def test_removals_anywhere_in_a_file_pass_the_proposal_check(self):
        files = {"references/devtools.md": ("Intro.\n\n## Setup\n\nSection titled “Setup”\n\n### Setup\n\nInstall.\n"
                                            "\n## Usage\n\nUsage section\n\nRun.\n"),
                 "references/guides/reading-items.md": "Open when you need reading items.\n\nRead each item.\n"}
        files.update({f"references/{name}.md": f"The {name} page.\n" + FOOTER for name in ("alpha", "beta", "gamma")})
        built, found, removals, retired = residue(self, files)
        self.assertEqual([item[:3] for item in removals], [
            ("references/devtools.md", "anchor", 4), ("references/devtools.md", "duplicate_heading", 6),
            ("references/devtools.md", "anchor", 12), ("references/guides/reading-items.md", "open_when", 0)])
        self.assertEqual(len(retired), 9)
        _edits, findings = proposal.unit_edits(built, found["retirements"], [], found["removals"])
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
