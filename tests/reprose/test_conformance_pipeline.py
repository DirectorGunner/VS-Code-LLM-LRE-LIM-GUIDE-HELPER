"""Conformance pipeline: a campaign's conformance steps run as claimed tasks from the audit to the stage, with scripted
model answers. Every output renders from source bytes and declared operations alone: each unit placed once, byte
accounting that refuses one added line, the export's top lines and a level-one title removed by the engine itself, a
heading that repeats the path removed by its words or a decompose answer's titles, with a section heading the filename
names below a page title and a title below units the engine removes whole, and kept below content, the publication
marker in either staging sentence and a split part line, table continuations that repeat only their header rows, the
100-line limit, code and table bytes kept exactly, repairs checked and asked again in their own task, which leaves out
the ones still refused, the changes that keep whitespace or tokens yet still fail, a review revert of a repair that
broke meaning, the engine's own label of a fence whose language the text before it names, read in that language by the
audit, a repair of a retired unit left out, a unit holding code over the limit split by the engine after its repairs and
one with no safe cut kept whole, paths staging cannot hold, repeated ancestors, a manual tree with no entrypoint, and
artifacts that are not current. The cases read the placement round limit at three rounds."""

KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem", "subjects": [
    "kaizen_components.reprose_engine.conformance.assembly",
    "kaizen_components.reprose_engine.conformance.pipeline",
    "kaizen_components.reprose_engine.conformance.proposal",
    "kaizen_components.reprose_engine.conformance.render",
    "kaizen_components.reprose_engine.conformance.review",
    "kaizen_components.reprose_engine.conformance.verify"]}

import copy
import hashlib
import posixpath
import unittest
from unittest import mock

from kaizen_components.reprose_engine.conformance import model_contract, pipeline, proposal
from kaizen_components.reprose_engine.conformance.contracts import canonical, seal, sha
from kaizen_components.reprose_engine.conformance.deployment import STAGED
from kaizen_components.reprose_engine.conformance.verify import verify
from kaizen_components.reprose_engine.database import tasks
from kaizen_components.reprose_engine.runners.provider_process_jobs import ProviderInvocationError
from tests.reprose import conformance_fixture as fx

ENTRY = "---\nname: fixture\ndescription: Use when working with the fixture queue.\n---\n\nRead the guides.\n"
READING, WRITING = "references/guides/reading-items.md", "references/guides/writing-items.md"
BREADCRUMB = "[Guides](../INDEX.md) > [Reading items](reading-items.md)"
TOP = (f"# Reading items\n\nOpen when you need reading items.\n\n{BREADCRUMB}\n\nContext: guides / reading items\n\n"
       "## Steps\n\nThe worker reads each item.\n")
GUIDES = {"SKILL.md": ENTRY, READING: TOP, WRITING: "The writer adds each item.\n"}
MARKER = "> Fixture reference. Original prose; identifiers preserved verbatim."
# The other sentence a staging step wrote, and the line it wrote at the top of each part of a page it split.
VERBATIM = "> Fixture reference. Verbatim docs; identifiers preserved verbatim."
PART = "> Split part 2 of 3 from `reading-items.md`. Verbatim docs; identifiers preserved verbatim."
SORTING = "references/guides/sorting-items.md"
EXAMPLE = "references/examples/examples.md"
EXAMPLES = ("Flattened example:\n\n```python\ndef total(items):\nreturn sum(items)\n```\n\nPlain output:\n\n"
            "```\ndone\n```\n\nShader-like mix:\n\n```c\nfloat y = mix(a, b, (y.5));\n```\n")
VALUES, MORE_VALUES = "references/examples/values.md", "references/examples/more-values.md"
LONG = "Values:\n\n```python\n" + "".join(f"x{i} = {i}\n" for i in range(1, 139)) + "```\n"
# The engine's split of LONG at 100 lines: the last top-level line that leaves the first part within the limit.
SPLIT = ["Values:\n\n```python\n" + "".join(f"x{i} = {i}\n" for i in range(1, 97)) + "```\n",
         "```python\n" + "".join(f"x{i} = {i}\n" for i in range(97, 139)) + "```\n"]
# The same values as one flattened line in a fence with no language, and the engine's split once a layout repair
# restores its line breaks.
FLAT_LINE = " ".join(f"x{i} = {i};" for i in range(1, 139))
FLAT = f"Values:\n\n```\n{FLAT_LINE}\n```\n"
LAID = ["Values:\n\n```\n" + "".join(f"x{i} = {i};\n" for i in range(1, 97)) + "```\n",
        "```\n" + "".join(f"x{i} = {i};\n" for i in range(97, 139)) + "```\n"]
REASON = "The path names what the file holds, so this line repeats it."
FIX = "The source lost this in extraction, and the change restores it."
SEALED = ("schema_version", "kind", "implementation", "digest")
REVIEWED = [("audit", "audit", "done"), ("prepare", "round-1/repairs", "done"),
            ("decompose", "round-1/batch-01", "done"), ("prepare", "round-1", "done"),
            ("review", "round-1/batch-01", "done"), ("prepare", "round-1/review", "done"), ("stage", "stage", "done")]
REPAIRED = REVIEWED[:1] + [("repair", "round-1/batch-01", "done")] + REVIEWED[1:]


def placing_rounds(count):
    """The steps of a campaign whose ``count`` placement rounds all end with findings."""

    found = [("audit", "audit", "done"), ("prepare", "round-1/repairs", "done")]
    for number in range(1, count + 1):
        found += [("decompose", f"round-{number}/batch-01", "done"), ("prepare", f"round-{number}", "done")]
    return found + [("stage", "stage", "done")]


def steps(outcomes):
    return [(item["kind"], item["subject"], item["outcome"]) for item in outcomes]


def found(verification):
    return [(item["code"], item["path"], item["detail"]) for item in verification["findings"]]


def resealed(artifact, kind, **changes):
    return seal(kind, **{key: item for key, item in {**artifact, **changes}.items() if key not in SEALED})


def continuing(request):
    """A decompose answer placing every file whole, except that a unit with parts puts its parts from the 91st on in
    a ``more-`` file beside it."""

    value, outputs = fx.place()(request), []
    for item in value["outputs"]:
        source = next(source for source in request["sources"] if source["path"] == item["path"])
        unit = next((unit for unit in source["units"] if unit["parts"]), None)
        if unit is None:
            outputs.append(item)
            continue
        parts = [part["id"] for part in unit["parts"]]
        folder, name = posixpath.split(item["path"])
        more = f"{folder}/more-{name}"
        outputs += [dict(item, units=parts[:90]), {"path": more, "units": parts[90:], "summary": fx.summary(more)}]
    return dict(value, outputs=outputs)


def placing_parts(request):
    """A decompose answer placing every file whole, except that the parts after the first of a unit the engine split
    go to ``MORE_VALUES``."""

    value, outputs = fx.place()(request), []
    later = {part["id"] for item in request["restructures"] for part in item["parts"][1:]}
    for item in value["outputs"]:
        moved = [ref for ref in item["units"] if ref in later]
        if not moved:
            outputs.append(item)
            continue
        outputs += [dict(item, units=[ref for ref in item["units"] if ref not in later]),
                    {"path": MORE_VALUES, "units": moved, "summary": fx.summary(MORE_VALUES)}]
    return dict(value, outputs=outputs)


def repairing(fixes, cite=True):
    """A repair answer for each finding whose code ``fixes`` maps to (kind, before, after), a content repair citing
    its finding while ``cite`` holds."""

    def answer(request):
        return {"repairs": [{"unit": item["unit"], "kind": kind, "before": before, "after": after, "reason": FIX,
                             "evidence": [item["id"]] if cite and kind == "content" else []}
                            for item in request["findings"] if item["code"] in fixes
                            for kind, before, after in [fixes[item["code"]]]]}

    return answer


def by_text(fixes):
    """A repair answer for each unit holding a marker ``fixes`` maps to (kind, before, after), citing nothing."""

    def answer(request):
        return {"repairs": [{"unit": unit["id"], "kind": kind, "before": before, "after": after, "reason": FIX,
                             "evidence": []}
                            for unit in request["units"] for marker, (kind, before, after) in fixes.items()
                            if marker in (unit["text"] or "")]}

    return answer


class Conformance(unittest.TestCase):
    def setUp(self):
        # The limit acts the same at any number of rounds, and three keep the cases that reach it short. One review
        # batch a round keeps the step lists short; the provider tests cover how review items are batched.
        for patch in (mock.patch.object(pipeline, "MAX_LAYOUT_ROUNDS", 3),
                      mock.patch.object(model_contract, "REVIEW_ITEMS", 25)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_campaign(self, files, caller=None):
        """A campaign over ``files`` whose conformance steps ran until none was left, and their outcomes."""

        campaign = fx.Campaign(self, files)
        campaign.start()
        return campaign, campaign.drive(caller or fx.Scripted())

    def artifacts(self, campaign):
        """The campaign's inventory, proposal and candidate, and the staged bytes of each candidate file."""

        inventory, value, candidate = (campaign.read(name) for name in
                                       ("inventory.json", "proposal.json", "candidate.json"))
        files = {record["path"]: (campaign.folder / STAGED / record["path"]).read_bytes()
                 for record in candidate["outputs"]}
        return inventory, value, candidate, files

    def text(self, campaign, path):
        return (campaign.folder / STAGED / path).read_bytes().decode("utf-8")

    def verified(self, campaign):
        verification = campaign.read("verification.json")
        return verification["condition"], found(verification)

    def bare(self, value):
        """A sealed proposal's value without its seal, as ``proposal.validate`` takes it."""

        return {key: item for key, item in copy.deepcopy(value).items() if key not in (*SEALED, "inventory_digest")}


class Steps(Conformance):
    def test_each_step_is_a_claimed_task_from_the_audit_to_the_stage(self):
        corpus = "references/search/chunks.jsonl"
        campaign, outcomes = self.run_campaign(dict(GUIDES, **{corpus: '{"id": 1, "text": "Read each item."}\n'}))
        self.assertEqual(steps(outcomes), REVIEWED)
        self.assertEqual(campaign.stage(), "review")
        self.assertEqual(self.verified(campaign), ("review_required", []))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        _, value, candidate, files = self.artifacts(campaign)
        self.assertEqual([(item["unit"], item["kind"]) for item in value["removals"]],
                         [("u3", "open_when"), ("u4", "breadcrumb"), ("u5", "context"), ("u3", "title")])
        self.assertEqual([item["at"] for item in value["removals"]], [2, 4, 6, 0])
        self.assertEqual([(item["kind"], item["line"]) for item in campaign.read("engine.json")["removals"]],
                         [("open_when", "Open when you need reading items."), ("breadcrumb", BREADCRUMB),
                          ("context", "Context: guides / reading items")])
        self.assertIn((corpus, "artifact"), [(item["target"], item["kind"]) for item in value["retirements"]])
        self.assertEqual(files[READING], b"## Steps\n\nThe worker reads each item.\n")
        self.assertEqual(files[WRITING], b"The writer adds each item.\n")
        records = {record["path"]: record for record in candidate["outputs"]}
        self.assertNotIn(corpus, records)
        self.assertEqual(records[READING]["changes"], ["navigation"])
        for path, raw in files.items():
            self.assertEqual(hashlib.sha256(raw).hexdigest(), records[path]["sha256"], path)
        required = {item["id"]: item["operations"] for item in candidate["required_reviews"]}
        self.assertEqual(sorted(item for item in required[f"path:{READING}"] if item[0] == "removals"),
                         [["removals", 0], ["removals", 1], ["removals", 2], ["removals", 3]])
        self.assertIn(f"retirement:{corpus}", required)


class Accounting(Conformance):
    def test_one_added_title_line_is_refused(self):
        campaign, _ = self.run_campaign(GUIDES)
        inventory, value, candidate, files = self.artifacts(campaign)
        self.assertEqual(found(verify(inventory, value, candidate, files)), [])
        added = dict(files, **{READING: b"# Reading items\n\n" + files[READING]})
        result = verify(inventory, value, candidate, added)
        self.assertEqual((result["condition"], found(result)), ("structural_failure", [
            ("accounting", READING, "the output differs from its pieces rebuilt from the source"),
            ("staged_mismatch", READING, "the staged bytes differ from the candidate's")]))
        records = copy.deepcopy(candidate["outputs"])
        next(item for item in records if item["path"] == READING)["segments"].insert(
            0, {"role": "separator", "text": "# Reading items\n\n"})
        result = verify(inventory, value, resealed(candidate, "candidate", outputs=records), added)
        self.assertIn(("accounting", READING, "a separator holds more than line endings"), found(result))
        self.assertIn(("candidate_mismatch", "candidate", "the candidate differs from the proposal's rendering"),
                      found(result))

    def test_each_unit_is_placed_once_at_a_path_staging_can_hold(self):
        campaign, _ = self.run_campaign(GUIDES)
        inventory, value, _, _ = self.artifacts(campaign)
        cited = {item["id"]: item["unit"] for item in campaign.read("audit.json")["findings"]}
        base = self.bare(value)

        def check(change):
            changed = copy.deepcopy(base)
            change({item["path"]: item for item in changed["outputs"]})
            return [(item["code"], item["path"], item["detail"])
                    for item in proposal.validate(inventory, changed, cited)[1]]

        self.assertEqual(check(lambda outputs: None), [])
        self.assertEqual(check(lambda outputs: outputs[READING]["units"].remove("u6")),
                         [("unit_unplaced", READING, "u6 is neither placed nor retired")])
        self.assertEqual(check(lambda outputs: outputs[WRITING]["units"].append("u6")),
                         [("unit_repeated", READING, "u6 is placed 2 times")])
        cased = "references/guides/Reading-items.md"
        self.assertIn(("case_collision", cased, f"differs only by case from {READING}"),
                      check(lambda outputs: outputs[WRITING].update(path=cased)))
        self.assertIn(("prefix_collision", f"{READING}/writing-items.md", f"{READING} is a file"),
                      check(lambda outputs: outputs[WRITING].update(path=f"{READING}/writing-items.md")))

    def test_an_area_router_is_named_by_its_path_from_the_skill_root(self):
        campaign, _ = self.run_campaign(GUIDES)
        inventory, value, _, _ = self.artifacts(campaign)
        cited = {item["id"]: item["unit"] for item in campaign.read("audit.json")["findings"]}
        changed = self.bare(value)
        area = next(item for item in changed["areas"] if item["path"] == "references/guides")
        self.assertEqual(area["router"], "references/guides/INDEX.md")
        area["router"] = "INDEX.md"
        detail = ("the router INDEX.md is not a Markdown file directly inside its area at a path the skill profile "
                  "leaves free: a router is named by its path from the skill root, such as references/guides/INDEX.md")
        self.assertEqual([(item["code"], item["path"], item["detail"])
                          for item in proposal.validate(inventory, changed, cited)[1]],
                         [("area_router", "references/guides", detail)])


class Titles(Conformance):
    def test_a_heading_repeating_the_path_leaves_by_its_words_or_a_titles_answer(self):
        files = {"SKILL.md": ENTRY, "references/guides/permissions.md": "### Permissions\n\nGrant each permission.\n",
                 "references/guides/access.md": "### Access rules\n\nGrant access.\n",
                 "references/guides/notes.md": "### Notes on access\n\nKeep notes.\n"}
        campaign, outcomes = self.run_campaign(files, fx.Scripted(decompose=fx.place(
            titles=["references/guides/access.md"])))
        self.assertEqual(steps(outcomes), REVIEWED)
        self.assertEqual([self.text(campaign, f"references/guides/{name}.md") for name in
                          ("permissions", "access", "notes")],
                         ["Grant each permission.\n", "Grant access.\n", "### Notes on access\n\nKeep notes.\n"])
        self.assertEqual(self.verified(campaign), ("review_required", []))

    def test_a_page_title_over_a_section_heading_the_filename_names_both_leave(self):
        weekly, overview = "references/maintenance/weekly-tasks.md", "references/maintenance/overview.md"
        files = {"SKILL.md": ENTRY, weekly: "# Maintenance Schedule\n\n## Weekly tasks\n\nCheck the parts weekly.\n",
                 overview: "# Maintenance Schedule\n\n## Parts\n\nThe parts list.\n"}
        campaign, outcomes = self.run_campaign(files)
        self.assertEqual(steps(outcomes), REVIEWED)
        self.assertEqual((self.text(campaign, weekly), self.text(campaign, overview)),
                         ("Check the parts weekly.\n", "## Parts\n\nThe parts list.\n"))
        inventory = campaign.read("inventory.json")
        homes = {unit["id"]: source["path"] for source in inventory["sources"] for unit in source["units"]}
        self.assertEqual(sorted((homes[item["unit"]], item["at"], item["line"])
                                for item in campaign.read("proposal.json")["removals"]),
                         [(overview, 0, "# Maintenance Schedule"), (weekly, 0, "# Maintenance Schedule"),
                          (weekly, 2, "## Weekly tasks")])
        self.assertEqual(self.verified(campaign), ("review_required", []))

    def test_a_title_below_lines_the_engine_removes_in_units_of_their_own_leaves(self):
        checks = "references/operations/daily-checks.md"
        crumb = "[Fixture](../../SKILL.md) > [Operations](index.md)"
        text = f"{crumb}\n\nContext: Operations > Daily checks\n\n# Daily Checks\n\nRead the battery voltage.\n"
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, checks: text})
        # The breadcrumb's broken link lies on a line the engine removes, so no repair batch runs.
        self.assertEqual(steps(outcomes), REVIEWED)
        self.assertEqual(self.text(campaign, checks), "Read the battery voltage.\n")
        self.assertEqual([(item["kind"], item["at"]) for item in campaign.read("proposal.json")["removals"]],
                         [("breadcrumb", 0), ("context", 2), ("title", 4)])
        self.assertEqual(self.verified(campaign), ("review_required", []))

    def test_a_named_title_below_kept_content_stays_with_no_finding(self):
        text = "Intro.\n\n## Reading items\n\nThe worker reads each item.\n"
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, READING: text},
                                               fx.Scripted(decompose=fx.place(titles=[READING])))
        self.assertEqual(steps(outcomes), REVIEWED)
        self.assertEqual(self.text(campaign, READING), text)
        self.assertEqual(self.verified(campaign), ("review_required", []))

    def test_a_removal_of_another_kind_is_refused(self):
        campaign, _ = self.run_campaign(GUIDES)
        inventory, value, _, _ = self.artifacts(campaign)
        changed = self.bare(value)
        changed["removals"].append({"unit": "u6", "line": "## Steps", "kind": "breadcrumb", "reason": REASON, "at": 8})
        self.assertEqual([(item["code"], item["path"], item["detail"])
                          for item in proposal.validate(inventory, changed, {})[1]],
                         [("removal_kind", READING, "line 9 is no breadcrumb line")])

    def test_a_publication_marker_leaves_as_a_fixed_recorded_removal(self):
        files = {"SKILL.md": ENTRY, READING: f"# Reading items\n\n{MARKER}\n\n{PART}\n\nThe worker reads each item.\n",
                 SORTING: f"# Sorting items\n\n{VERBATIM}\n\nThe sorter orders each item.\n",
                 WRITING: f"# Writing items\n\n{MARKER}\n\nThe writer adds each item.\n"}
        # Authoring drops the marker from the files it authors, so only the files it left carry one.
        authored = "# Writing items\n\nEach item is added by the writer.\n"
        campaign = fx.Campaign(self, files, authored={WRITING: authored})
        campaign.start()
        caller = fx.Scripted()
        self.assertEqual(steps(campaign.drive(caller)), REVIEWED)
        _, value, candidate, staged = self.artifacts(campaign)
        self.assertEqual((staged[READING], staged[SORTING], staged[WRITING]),
                         (b"The worker reads each item.\n", b"The sorter orders each item.\n",
                          b"Each item is added by the writer.\n"))
        removed = caller.requests("decompose")[0]["fixed"]["removed"]
        self.assertEqual([(item["line"], item["kind"]) for item in removed],
                         [(MARKER, "marker"), (PART, "marker"), (VERBATIM, "marker")])
        self.assertEqual([(item["kind"], item["line"]) for item in value["removals"]],
                         [("marker", MARKER), ("marker", PART), ("marker", VERBATIM), ("title", "# Reading items"),
                          ("title", "# Sorting items"), ("title", "# Writing items")])
        records = {record["path"]: record["changes"] for record in candidate["outputs"]}
        self.assertEqual((records[READING], records[SORTING], records[WRITING]),
                         (["navigation"], ["navigation"], ["navigation"]))
        lines = {item["path"]: sorted(entry["line"] for entry in item["context"]["removed"])
                 for request in caller.requests("review") for item in request["items"] if item["kind"] == "path"}
        self.assertEqual((lines[READING], lines[SORTING], lines[WRITING]),
                         (sorted([MARKER, PART, "# Reading items"]), sorted([VERBATIM, "# Sorting items"]),
                          ["# Writing items"]))
        self.assertEqual(self.verified(campaign), ("review_required", []))

    def test_each_page_of_a_joined_source_loses_its_title_at_the_top_of_its_own_file(self):
        pages = "references/guides/items.md"
        text = "# Reading items\n\nThe worker reads each item.\n\n# Sorting items\n\nThe sorter orders each item.\n"

        def splitting(apart):
            def answer(request):
                value = fx.place()(request)
                first, second = (unit["id"] for source in request["sources"] if source["path"] == pages
                                 for unit in source["units"])
                placed = [(READING, [first]), (SORTING, [second])] if apart else [(pages, [first, second])]
                outputs = [item for item in value["outputs"] if item["path"] != pages] + [
                    {"path": path, "units": units, "summary": fx.summary(path)} for path, units in placed]
                return dict(value, outputs=outputs)

            return answer

        campaign, _ = self.run_campaign({"SKILL.md": ENTRY, pages: text}, fx.Scripted(decompose=splitting(True)))
        self.assertEqual(self.verified(campaign), ("review_required", []))
        self.assertEqual((self.text(campaign, READING), self.text(campaign, SORTING)),
                         ("The worker reads each item.\n", "The sorter orders each item.\n"))
        # Placed below the first page in one file, the second title is no top line, so it stays.
        campaign, _ = self.run_campaign({"SKILL.md": ENTRY, pages: text}, fx.Scripted(decompose=splitting(False)))
        self.assertEqual(self.verified(campaign), ("review_required", []))
        self.assertEqual(self.text(campaign, pages),
                         "The worker reads each item.\n\n# Sorting items\n\nThe sorter orders each item.\n")


class Continuation(Conformance):
    def test_a_continued_table_repeats_only_its_header_rows_and_a_list_nothing(self):
        table = "## Limits\n\nThe limits:\n\n| Name | Value |\n| --- | --- |\n" + "".join(
            f"| item {i} | {i} |\n" for i in range(1, 151))
        listed = "## Steps\n\nFollow these:\n\n" + "".join(f"- step {i}\n" for i in range(1, 151))
        files = {"SKILL.md": ENTRY, "references/limits/limits.md": table, "references/steps/steps.md": listed}
        campaign, outcomes = self.run_campaign(files, fx.Scripted(decompose=continuing))
        self.assertEqual(steps(outcomes), REVIEWED)
        _, _, candidate, staged = self.artifacts(campaign)
        cut, at = table.index("| item 91 |"), listed.index("- step 91")
        self.assertEqual(staged["references/limits/limits.md"], table[:cut].encode())
        self.assertEqual(staged["references/limits/more-limits.md"],
                         ("| Name | Value |\n| --- | --- |\n" + table[cut:]).encode())
        self.assertEqual(staged["references/steps/steps.md"], listed[:at].encode())
        self.assertEqual(staged["references/steps/more-steps.md"], listed[at:].encode())
        records = {record["path"]: record for record in candidate["outputs"]}
        self.assertEqual([piece["role"] for piece in records["references/limits/more-limits.md"]["segments"][:2]],
                         ["header", "part"])
        self.assertEqual({piece["role"] for piece in records["references/steps/more-steps.md"]["segments"]}, {"part"})
        self.assertEqual(campaign.read("engine.json")["repairs"], [])


class Limits(Conformance):
    def test_99_and_100_lines_pass_and_101_fail(self):
        for count in (99, 100, 101):
            with self.subTest(count=count):
                listed = "".join(f"- item {i}\n" for i in range(1, count + 1))
                campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, "references/items/items.md": listed})
                self.assertEqual(self.text(campaign, "references/items/items.md"), listed)
                if count <= 100:
                    self.assertEqual(steps(outcomes), REVIEWED)
                    self.assertEqual(campaign.read("review.json")["condition"], "verified")
                    continue
                self.assertEqual(steps(outcomes), placing_rounds(3))
                self.assertEqual(self.verified(campaign), ("structural_failure", [
                    ("line_limit", "references/items/items.md", "101 lines, the limit is 100")]))


class Code(Conformance):
    def test_code_and_table_bytes_stay_exact_in_the_files_they_move_to(self):
        text = ("## Setup\n\nRun this once:\n\n```python\n# keep this comment\ndef first(items):\n    if items:\n"
                "        return items[0]  # the head\n    return None\n```\n\n## Values\n\n| Name | Value |\n"
                "| :--- | ---: |\n| a\\|b | `p_Width` |\n| `__init__` | 2 |\n")

        def split(request):
            value = fx.place()(request)
            first, second = [unit["id"] for source in request["sources"] if source["path"] == EXAMPLE
                             for unit in source["units"]]
            outputs = [item for item in value["outputs"] if item["path"] != EXAMPLE]
            outputs += [{"path": f"references/examples/{name}.md", "units": [uid], "summary": fx.summary(name)}
                        for name, uid in (("setup", first), ("values", second))]
            return dict(value, outputs=outputs)

        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: text}, fx.Scripted(decompose=split))
        self.assertEqual(steps(outcomes), REVIEWED)
        # Each file's heading says what its filename says, so the engine removes it as its title.
        cut = text.index("## Values")
        self.assertEqual(self.text(campaign, "references/examples/setup.md"),
                         text[len("## Setup\n\n"):cut].rstrip("\n") + "\n")
        self.assertEqual(self.text(campaign, "references/examples/values.md"), text[cut + len("## Values\n\n"):])


class Repairs(Conformance):
    def refused(self, campaign):
        artifact = campaign.read("repair/round-1/batch-01.json")
        return artifact["answer"]["repairs"], [(item["repair"]["unit"], item["problem"])
                                               for item in artifact["refused"]]

    def test_each_repair_kind_applies_and_review_sees_it(self):
        good = {"lost_indentation": ("layout", "return sum(items)", "    return sum(items)"),
                "missing_language": ("label", "```\ndone", "```text\ndone"),
                "digit_member": ("content", "(y.5)", "(y-.5)")}
        caller = fx.Scripted(repair=repairing(good))
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: EXAMPLES}, caller)
        self.assertEqual(steps(outcomes), REPAIRED)
        self.assertEqual(len(caller.requests("repair")), 1)
        self.assertEqual(self.text(campaign, EXAMPLE), EXAMPLES.replace("return sum", "    return sum").replace(
            "```\ndone", "```text\ndone").replace("(y.5)", "(y-.5)"))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        context = next(item["context"] for item in caller.requests("review")[0]["items"]
                       if item["id"] == f"path:{EXAMPLE}")
        self.assertEqual([(item["unit"], item["kind"]) for item in context["repairs"]],
                         [("u3", "layout"), ("u4", "label"), ("u5", "content")])

    def test_a_repair_outside_its_kind_is_refused_and_asked_again_in_its_task(self):
        bad = {"lost_indentation": ("layout", "return sum(items)", "    return total(items)"),
               "missing_language": ("label", "```\ndone", "```text\nfinished")}
        caller = fx.Scripted(repair=repairing(bad))
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: EXAMPLES}, caller)
        self.assertEqual(steps(outcomes), REPAIRED)
        problems = [("u3", "changes more than whitespace"), ("u4", "changes more than a fence's language")]
        requests = caller.requests("repair")
        self.assertEqual(len(requests), pipeline.REPAIR_ATTEMPTS)
        self.assertEqual(requests[0]["previous"], [])
        self.assertEqual([(item["repair"]["unit"], item["problem"]) for item in requests[1]["previous"]], problems)
        self.assertEqual(self.refused(campaign), ([], problems))
        self.assertEqual(self.text(campaign, EXAMPLE), EXAMPLES)
        self.assertEqual(self.verified(campaign), ("review_required", []))

    def test_code_a_label_names_that_its_parser_refuses_is_listed_once(self):
        flat = "Example:\n\n```\ndef total(items):\nreturn sum(items)\n```\n"

        def answer(request):
            if request["refusals"]:
                return {"repairs": [{"unit": item["unit"], "kind": "layout", "before": "return sum(items)",
                                     "after": "    return sum(items)", "reason": FIX, "evidence": []}
                                    for item in request["refusals"]]}
            return repairing({"missing_language": ("label", "```\ndef", "```python\ndef")})(request)

        caller = fx.Scripted(repair=answer)
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: flat}, caller)
        self.assertEqual(steps(outcomes), REPAIRED)
        requests = caller.requests("repair")
        self.assertEqual([request["refusals"] for request in requests[:1]], [[]])
        self.assertEqual([[(item["language"], item["parser"], item["code"]) for item in request["refusals"]]
                          for request in requests[1:]], [[("python", "python", "def total(items):")]])
        self.assertEqual(requests[1]["previous"], [])
        self.assertEqual(outcomes[1]["result"]["refusals"], 1)
        self.assertEqual(self.text(campaign, EXAMPLE),
                         flat.replace("```\ndef", "```python\ndef").replace("return sum", "    return sum"))
        caller = fx.Scripted(repair=repairing({"missing_language": ("label", "```\nx", "```python\nx")}))
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: "Example:\n\n```\nx = 1\n```\n"}, caller)
        self.assertEqual(steps(outcomes), REPAIRED)
        self.assertEqual(len(caller.requests("repair")), 1)
        self.assertEqual(self.text(campaign, EXAMPLE), "Example:\n\n```python\nx = 1\n```\n")

    def test_a_content_repair_without_evidence_is_refused(self):
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: EXAMPLES}, fx.Scripted(
            repair=repairing({"digit_member": ("content", "(y.5)", "(y-.5)")}, cite=False)))
        self.assertEqual(steps(outcomes), REPAIRED)
        self.assertEqual(self.refused(campaign), ([], [("u5", "a content repair cites the finding it repairs")]))
        self.assertEqual(self.verified(campaign), ("review_required", []))

    def test_changes_that_keep_whitespace_or_tokens_still_fail(self):
        kept = ("Read `(y.5)` as written:\n\n```python\ndef f():\n    return 1\n```\n\nRead `(w.5)` with this:\n\n"
                "```c\nx = mix(a, b);\n```\n")
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: kept}, fx.Scripted(repair=by_text(
            {"def f()": ("layout", "    return 1", "return 1"), "mix(a, b)": ("layout", "mix(a, b)", "mix(b, a)")})))
        self.assertEqual(steps(outcomes), REPAIRED)
        self.assertEqual(self.refused(campaign), ([], [
            ("u3", "leaves python code its parser refuses: line 2: expected an indented block after function "
                   "definition on line 1"),
            ("u4", "changes more than whitespace")]))
        self.assertEqual(self.text(campaign, EXAMPLE), kept)

    def test_a_broken_link_no_repair_fixes_keeps_its_text_without_the_link(self):
        text = "Read [the setup](setup.md) first, then the [usage](usage.md#run) notes.\n"
        files = {"SKILL.md": ENTRY, READING: text, "references/guides/usage.md": "## Run\n\nRun it.\n"}
        campaign, outcomes = self.run_campaign(files)
        self.assertEqual(steps(outcomes), REPAIRED)
        self.assertEqual(self.text(campaign, READING), "Read the setup first, then the [usage](usage.md#run) notes.\n")
        repairs, refused = self.refused(campaign)
        self.assertEqual(([(item["kind"], item["before"], item["after"], item["reason"]) for item in repairs],
                          refused),
                         ([("content", "[the setup](setup.md)", "the setup", pipeline.UNLINK_REASON)], []))
        self.assertEqual(self.verified(campaign), ("review_required", []))

    def test_a_repair_flattening_yaml_that_parses_is_reverted_by_a_review_edit(self):
        nested = "Read `(z.5)` as written:\n\n```yaml\nouter:\n  inner: 1\n```\n"
        path = f"path:{EXAMPLE}"

        def review(request):
            rejected = request["round"] == 1 and not request["refused"]
            fixes = [{"kind": "edit", "type": "layout", "target": None, "before": "inner: 1", "after": "  inner: 1",
                      "path": None, "summary": None, "text": None, "reason": FIX}] if rejected else []
            return {"decisions": [{"id": item["id"], "reviewer": fx.REVIEWER,
                                   "result": "rejected" if fixes and item["id"] == path else "accepted",
                                   "evidence": fx.EVIDENCE, "fixes": fixes if item["id"] == path else []}
                                  for item in request["items"]]}

        caller = fx.Scripted(repair=by_text({"outer:": ("layout", "  inner: 1", "inner: 1")}), review=review)
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: nested}, caller)
        self.assertEqual(steps(outcomes)[-4:], [
            ("prepare", "round-1/review", "done"), ("review", "round-2/batch-01", "done"),
            ("prepare", "round-2/review", "done"), ("stage", "stage", "done")])
        self.assertEqual([(item["kind"], item["after"]) for item in campaign.read("repair/round-1/batch-01.json")[
            "answer"]["repairs"]], [("layout", "inner: 1")])
        self.assertEqual(campaign.read("review/round-1/fixes.json")["items"][path][0]["outcome"], "applied")
        self.assertEqual(campaign.read("proposal.json")["repairs"], [])
        self.assertEqual(self.text(campaign, EXAMPLE), nested)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")


class EngineLabels(Conformance):
    def test_a_fence_the_text_before_it_names_is_labelled_by_the_engine_and_asks_no_repair(self):
        text = "Add this to `settings.toml`:\n\n```\n[queue]\nsize = 4\n```\n\nPlain output:\n\n```\ndone\n```\n"
        caller = fx.Scripted(repair=repairing({"missing_language": ("label", "```\ndone", "```text\ndone")}))
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: text}, caller)
        self.assertEqual(steps(outcomes), REPAIRED)
        missing = [item["id"] for item in campaign.read("audit.json")["findings"] if item["code"] == "missing_language"]
        labels = [item for item in campaign.read("engine.json")["repairs"] if item["kind"] == "label"]
        self.assertEqual([(item["before"], item["after"], item["evidence"]) for item in labels],
                         [("```", "```toml", missing[:1])])
        self.assertEqual(outcomes[0]["result"]["labels"], 1)
        self.assertEqual([item["id"] for item in caller.requests("repair")[0]["findings"]], missing[1:])
        placed = [unit["text"] for source in caller.requests("decompose")[0]["sources"] for unit in source["units"]]
        self.assertTrue(any("```toml\n[queue]" in (body or "") for body in placed))
        self.assertEqual(self.text(campaign, EXAMPLE),
                         text.replace("```\n[queue]", "```toml\n[queue]").replace("```\ndone", "```text\ndone"))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        context = next(item["context"] for item in caller.requests("review")[0]["items"]
                       if item["id"] == f"path:{EXAMPLE}")
        self.assertEqual([(item["kind"], item["after"].split("\n")[0]) for item in context["repairs"]],
                         [("label", "```toml"), ("label", "```text")])
        self.assertIn("The text before it names \"settings.toml\".", context["repairs"][0]["reason"])

    def test_damage_the_audit_reads_in_the_engines_language_reaches_the_repairs_with_the_label_listed(self):
        text = "The Python function:\n\n```\ndef total(items):\nreturn sum(items)\n```\n"
        caller = fx.Scripted(repair=repairing({"lost_indentation": ("layout", "return sum(items)",
                                                                    "    return sum(items)")}))
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, EXAMPLE: text}, caller)
        self.assertEqual(steps(outcomes), REPAIRED)
        request = caller.requests("repair")[0]
        self.assertEqual([item["code"] for item in request["findings"]], ["lost_indentation"])
        self.assertEqual([(item["line"], item["fence"]) for item in request["units"][0]["labelled"]],
                         [(3, "```python")])
        self.assertEqual(self.text(campaign, EXAMPLE),
                         text.replace("```\ndef", "```python\ndef").replace("return sum", "    return sum"))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")


class Retired(Conformance):
    def test_a_repair_of_a_unit_the_decompose_retires_is_left_out(self):
        notes = "references/guides/notes.md"

        def retiring(request):
            value = fx.place()(request)
            old = next(unit["id"] for source in request["sources"] for unit in source["units"]
                       if (unit["text"] or "").startswith("## Old output"))
            outputs = [dict(item, units=[uid for uid in item["units"] if uid != old]) for item in value["outputs"]]
            retired = {"target": old, "kind": "content", "reason": REASON}
            return dict(value, outputs=outputs, retirements=[*value["retirements"], retired])

        caller = fx.Scripted(decompose=retiring, repair=repairing(
            {"missing_language": ("label", "```\nold output", "```text\nold output")}))
        campaign, _ = self.run_campaign(
            {"SKILL.md": ENTRY, notes: "Keep the notes.\n\n## Old output\n\n```\nold output\n```\n"}, caller)
        self.assertEqual([item["code"] for item in caller.requests("repair")[0]["findings"]], ["missing_language"])
        self.assertEqual(self.verified(campaign), ("review_required", []))
        self.assertEqual(self.text(campaign, notes), "Keep the notes.\n")
        self.assertEqual(campaign.read("proposal.json")["repairs"], [])
        self.assertEqual(campaign.read("review.json")["condition"], "verified")


class EngineSplit(Conformance):
    def test_a_unit_holding_code_over_the_limit_is_split_by_the_engine(self):
        caller = fx.Scripted(decompose=placing_parts)
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, VALUES: LONG}, caller)
        self.assertEqual(steps(outcomes), REVIEWED)
        self.assertEqual((self.text(campaign, VALUES), self.text(campaign, MORE_VALUES)), tuple(SPLIT))
        engine = campaign.read("engine.json")
        self.assertEqual([(item["id"], item["code"], item["unit"], item["detail"]) for item in engine["findings"]],
                         [("o1", "oversized_unit", "u3", "one fence unit of 142 lines after its repairs; the line "
                                                         "limit is 100")])
        self.assertEqual([(item["unit"], item["kind"], item["parts"], item["evidence"]) for item in engine["repairs"]],
                         [("u3", "restructure", SPLIT, ["o1"])])
        self.assertEqual([part["id"] for item in caller.requests("decompose")[0]["restructures"]
                          for part in item["parts"]], ["u3-r1", "u3-r2"])
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_a_unit_a_layout_repair_makes_pass_the_limit_is_split_after_it(self):
        restoring = by_text({"x1 = 1;": ("layout", FLAT_LINE, FLAT_LINE.replace("; ", ";\n"))})
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, VALUES: FLAT},
                                               fx.Scripted(decompose=placing_parts, repair=restoring))
        self.assertEqual(steps(outcomes), REPAIRED)
        self.assertEqual((self.text(campaign, VALUES), self.text(campaign, MORE_VALUES)), tuple(LAID))
        self.assertEqual(campaign.read("review.json")["condition"], "verified")

    def test_a_unit_with_no_safe_cut_stays_whole_in_its_own_file(self):
        prose = "".join(f"The worker reads item {i} and goes on.\n" for i in range(1, 121))
        campaign, outcomes = self.run_campaign({"SKILL.md": ENTRY, VALUES: prose})
        self.assertEqual(steps(outcomes), REVIEWED)
        self.assertEqual(self.text(campaign, VALUES), prose)
        self.assertEqual(campaign.read("engine.json")["repairs"], [])
        verification = campaign.read("verification.json")
        self.assertEqual((verification["condition"], found(verification), verification["metrics"]["kept_oversized"]),
                         ("review_required", [], [VALUES]))


class Naming(Conformance):
    def test_sibling_folders_reuse_a_name_and_an_ancestor_never_repeats(self):
        files = {"SKILL.md": ENTRY, "references/build/setup.md": "Build once before setup.\n",
                 "references/deploy/setup.md": "Deploy after the build.\n"}
        campaign, outcomes = self.run_campaign(files)
        self.assertEqual((steps(outcomes), self.verified(campaign)), (REVIEWED, ("review_required", [])))
        moved = "references/deploy/build/deploy/setup.md"
        campaign, outcomes = self.run_campaign(files, fx.Scripted(decompose=fx.place(
            moves={"references/deploy/setup.md": moved})))
        self.assertEqual(steps(outcomes), placing_rounds(3))
        self.assertEqual(self.verified(campaign), ("structural_failure", [
            ("repeated_ancestor", "references/deploy/build/deploy", "deploy repeats in its ancestor chain")]))
        self.assertEqual(self.text(campaign, moved), "Deploy after the build.\n")


class ManualTree(Conformance):
    def test_a_tree_without_an_entrypoint_becomes_a_skill(self):
        guide, install = "## Queue\n\nThe worker reads each item.\n", "## Install\n\nRun the installer once.\n"
        campaign, outcomes = self.run_campaign({"guide.md": guide, "setup/install.md": install})
        self.assertEqual(steps(outcomes), REVIEWED)
        self.assertEqual(campaign.read("review.json")["condition"], "verified")
        files = self.artifacts(campaign)[3]
        # The install heading says what the filename says, so the engine removes it; the queue heading stays.
        self.assertEqual((files["references/guide.md"], files["references/setup/install.md"]),
                         (guide.encode(), b"Run the installer once.\n"))
        self.assertTrue(files["SKILL.md"].startswith(
            b'---\nname: fixture\ndescription: "Use when reading or writing items of the fixture queue."\n'))
        self.assertFalse({"guide.md", "setup/install.md"} & set(files))


class Stale(Conformance):
    def test_artifacts_that_are_not_current_are_stale(self):
        campaign, _ = self.run_campaign(GUIDES)
        inventory, value, candidate, files = self.artifacts(campaign)
        result = verify(inventory, resealed(value, "proposal", inventory_digest="0" * 64), candidate, files)
        self.assertEqual((result["condition"], found(result)), ("stale", [
            ("stale", "candidate", "the candidate is of another inventory or proposal"),
            ("stale", "proposal", "the proposal is of another inventory")]))
        foreign = {key: item for key, item in value.items() if key != "digest"}
        foreign["implementation"] = "0" * 64
        foreign["digest"] = sha(canonical(foreign))
        result = verify(inventory, foreign, candidate, files)
        self.assertEqual((result["condition"], found(result)), ("stale", [
            ("artifact", "proposal", "stale: proposal was made by another conformance implementation")]))
        (campaign.source / WRITING).write_bytes(b"The writer changed.\n")
        result = verify(inventory, value, candidate, files)
        self.assertEqual((result["condition"], found(result)), ("stale", [
            ("source_changed", WRITING, "the live source no longer matches the inventory")]))

    def test_a_source_changed_after_the_audit_sets_its_prepare_step_aside(self):
        campaign = fx.Campaign(self, GUIDES)
        campaign.start()
        holder = tasks.holder_for("fixture-a", 0)
        audit = tasks.claim(campaign.campaign_id, holder, lease_seconds=fx.LEASE, kinds=pipeline.STEP_KINDS,
                            path=campaign.database)
        self.assertEqual(pipeline.run(audit, holder, fx.Scripted(), path=campaign.database)["outcome"], "done")
        (campaign.source / WRITING).write_bytes(b"The writer changed.\n")
        outcomes = campaign.drive(fx.Scripted())
        # The repairs' prepare reads the inventory's own bytes; the round's prepare verifies against the live source
        # and is set aside once, since a set-aside step stays aside until it is reprocessed.
        self.assertEqual([(item["subject"], item["outcome"]) for item in outcomes if item["kind"] == "prepare"],
                         [("round-1/repairs", "done"), ("round-1", "set_aside")])
        for item in outcomes:
            if item["subject"] == "round-1":
                self.assertEqual(item["code"], "verification")
                self.assertIn(f"source_changed {WRITING}: the live source no longer matches the inventory",
                              item["detail"])
        self.assertNotIn("stage", [item["kind"] for item in outcomes])
        self.assertEqual(campaign.stage(), "conforming")


def timing_out(times):
    """A review answer whose first ``times`` calls pass the call time limit, as the provider reports it, and whose
    later calls accept every item."""

    left = [times]

    def answer(request):
        if left[0]:
            left[0] -= 1
            raise ProviderInvocationError("provider call exceeded 900.0s; process tree termination was proven", b"",
                                          b"", failure_kind="timeout", return_code=None)
        return fx.accept(request)

    return answer


class ReviewTimeouts(Conformance):
    def test_a_batch_whose_call_timed_out_is_asked_again_in_halves(self):
        caller = fx.Scripted(review=timing_out(1))
        campaign, outcomes = self.run_campaign(GUIDES, caller)
        asked = [[item["id"] for item in request["items"]] for request in caller.requests("review")]
        self.assertGreater(len(asked[0]), 1)
        half = (len(asked[0]) + 1) // 2
        self.assertEqual(asked[1:], [asked[0][:half], asked[0][half:]])
        self.assertEqual(steps(outcomes), REVIEWED[:5] + [("review", "round-1/batch-01-1", "done"),
                                                          ("review", "round-1/batch-01-2", "done")] + REVIEWED[5:])
        self.assertEqual(outcomes[4]["result"],
                         {"timed_out": True, "split": [half, len(asked[0]) - half], "calls": 1})
        review = campaign.read("review.json")
        self.assertEqual(review["condition"], "verified")
        self.assertEqual(sorted(item["id"] for item in review["decisions"]), sorted(asked[0]))
        self.assertEqual(campaign.stage(), "review")

    def test_a_single_item_whose_call_timed_out_is_released_and_asked_again(self):
        with mock.patch.object(model_contract, "REVIEW_ITEMS", 1):
            caller = fx.Scripted(review=timing_out(1))
            campaign, outcomes = self.run_campaign(GUIDES, caller)
        reviews = [(item["subject"], item["outcome"]) for item in outcomes if item["kind"] == "review"]
        self.assertEqual(reviews[0], ("round-1/batch-01", "released"))
        self.assertIn(("round-1/batch-01", "done"), reviews)
        # A split half's name adds a hyphen to its batch's, and one item is never split.
        self.assertEqual([subject for subject, _outcome in reviews if subject.count("-") > 2], [])
        self.assertEqual(campaign.read("review.json")["condition"], "verified")


if __name__ == "__main__":
    unittest.main()
