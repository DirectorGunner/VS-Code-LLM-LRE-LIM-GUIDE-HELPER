"""Report ownership, preserved report filters and isolated reference generation."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import tomllib
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components import db
from kaizen_components import paths
from kaizen_components.manage import reports
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue
from kaizen_components.manage import command_doc
from kaizen_components.savmi import help_text
from kaizen_components.savmi import leaf_inputs
from kaizen_components.manage import service as manage_service
from kaizen_components.savmi import parser
from kaizen_components.manage import schema_doc
from kaizen_components.verify import service as verify_service
from kaizen_components.savmi.contract import AREAS, FAMILIES, LEAVES, VERBS


def invoke(family, area, verb, *flags):
    parsed = parser.parse([family, area, verb, *flags])
    service = {"manage": manage_service, "verify": verify_service}[family]
    return service.execute(parsed.leaf, parsed.options)


class GeneratedReportChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, reports)
        self.addCleanup(self.fixture.close)
        self.root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / self._testMethodName
        self.root.mkdir()
        self.report_patch = patch.object(reports, "REPORT_ROOT", self.root / "reports")
        self.report_patch.start()
        self.addCleanup(self.report_patch.stop)
        self.fixture.execute("INSERT INTO reports VALUES (?,?,?,?,?,?,?)",
            ("r_fixture", "created", "task", "project", "user/report.md", "Fixture report", "a" * 64))
        self.fixture.db.commit()

    def create(self, payload):
        path = self.root / "payload.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return invoke("manage", "report", "create", "--input_json", str(path))

    def test_generated_report_default_search_kind_filter_and_return(self):
        for flags in ((), ("--kind", "task"), ("--query", "FIXTURE", "--limit", "1")):
            result = invoke("manage", "report", "search", *flags)
            self.assertEqual(result["records"][0]["id"], "r_fixture")
        self.assertEqual(invoke("manage", "report", "return", "--id", "r_fixture")["path"], "user/report.md")
        self.assertEqual(invoke("manage", "report", "search", "--kind", "weekly")["records"], [])
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(KaizenDenied):
            invoke("manage", "report", "search", "--kind", "authority")

    def test_all_kinds_create_retrievable_files_without_changing_existing_reports(self):
        before = invoke("manage", "report", "return", "--id", "r_fixture")
        for kind in reports.REPORT_MAP:
            with self.subTest(kind=kind):
                payload = {"kind": kind, "limit": 3, "scope": "fixture"}
                if kind == "topic":
                    payload["query"] = "fixture"
                if kind == "evidence":
                    payload.update(severity="high", actionability="actionable")
                created = self.create(payload)
                saved = invoke("manage", "report", "return", "--id", created["id"])
                self.assertEqual((saved["kind"], saved["scope"]), (kind, "fixture"))
                content = (paths.TOOL_ROOT / created["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(content).hexdigest(), saved["sha256"])
                self.assertIn(f"# {kind.title()} Report".encode(), content)
                found = invoke("manage", "report", "search", "--kind", kind)["records"]
                self.assertIn(created["id"], [row["id"] for row in found])
        self.assertEqual(before, invoke("manage", "report", "return", "--id", "r_fixture"))

    def test_periodic_windows_and_topic_query_preserve_receipt_selection(self):
        now = datetime.now(timezone.utc)
        for age in (1, 10, 100, 400):
            stamp = (now - timedelta(days=age)).isoformat()
            self.fixture.execute(
                "INSERT INTO operation_receipt (request_id,operation,state,created_at,updated_at) VALUES (?,?,?,?,?)",
                (f"fixture_{age}_days", "report_fixture", "completed", stamp, stamp))
        self.fixture.db.commit()
        for kind, count in (("weekly", 1), ("monthly", 2), ("yearly", 3)):
            self.assertEqual(self.create({"kind": kind})["rows"], count)
        topic = self.create({"kind": "topic", "query": "fixture_400_days"})
        self.assertEqual(topic["rows"], 1)
        self.assertIn("fixture_400_days", (paths.TOOL_ROOT / topic["path"]).read_text(encoding="utf-8"))

    def test_invalid_or_speculative_payloads_have_no_report_side_effect(self):
        cases = [({"kind": "authority"}, "DENIED_REPORT_KIND_INVALID"),
                 ({"kind": ["task"]}, "DENIED_REPORT_KIND_INVALID"),
                 ({"kind": {"task": True}}, "DENIED_REPORT_KIND_INVALID"),
                 ({"kind": "topic"}, "DENIED_QUERY_REQUIRED"),
                 ({"kind": "task", "severity": "high"}, "DENIED_FILTER_UNSUPPORTED")]
        cases.extend(({"kind": "weekly", field: "idea"}, "DENIED_REPORT_SPECULATION") for field in
                     ("hypothesis", "hypotheses", "proposal", "proposals", "proposed_change", "proposed_changes"))
        for payload, code in cases:
            with self.subTest(payload=payload), self.assertRaises(KaizenDenied) as denied:
                self.create(payload)
            self.assertEqual(denied.exception.code, code)
            self.assertTrue(denied.exception.fields["required_action"])
        self.assertFalse((self.root / "reports").exists())
        self.assertEqual(invoke("manage", "report", "search")["count"], 1)


class ReportContractChecks(unittest.TestCase):

    def test_contract_has_exact_item_verbs_and_no_parallel_authoring_routes(self):
        wanted = {"search", "return", "hash", "create", "edit", "sync"}
        for noun in ("rules", "definitions"):
            self.assertEqual(set(VERBS[("manage", noun)]), wanted)
        self.assertNotIn("policy", AREAS["manage"])
        self.assertEqual(set(VERBS[("manage", "report")]), {"search", "return", "create"})
        self.assertEqual(set(VERBS[("manage", "cli")]), {"help", "commands"})
        self.assertNotIn("cli", AREAS["verify"])
        self.assertEqual(set(VERBS[("verify", "database")]), {"check"})
        for words in (["manage", "policy", "create"], ["manage", "report", "approve"],
                      ["manage", "report", "sync"], ["manage", "rules", "show"]):
            with self.assertRaises(KaizenDenied):
                parser.parse(words)

    def test_all_help_paths_and_generated_reference_render(self):
        self.assertTrue(help_text.render(None, None, None))
        for family in FAMILIES:
            self.assertTrue(help_text.render(family, None, None))
            for area in AREAS[family]:
                self.assertTrue(help_text.render(family, area, None))
        for family, area, verb in LEAVES:
            self.assertTrue(help_text.render(family, area, verb))
        pages = command_doc.render_tree()
        self.assertIn(f"{command_doc.DIRECTORY}/{command_doc.page_path('manage', 'rules')}", pages)
        self.assertIn(f"{command_doc.DIRECTORY}/{command_doc.page_path('manage', 'report')}", pages)
        self.assertNotIn(f"{command_doc.DIRECTORY}/MANAGE/CLI_MANAGE_policy.md", pages)
        for kind in reports.REPORT_MAP:
            self.assertIn(kind, help_text.render("manage", "report", "create"))


class ReferenceOwnershipChecks(unittest.TestCase):
    def _isolated_root(self, name):
        root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / name
        (root / "docs").mkdir(parents=True)
        return root

    def _no_live_database(self, root):
        return (patch.multiple(paths, TOOL_ROOT=root, DATA_ROOT=root),
                patch.object(db, "initialize", side_effect=AssertionError("live database write")),
                patch.object(db, "schema_status", side_effect=AssertionError("live database read")))

    def test_schema_reference_write_and_check_is_isolated_from_other_files_and_live_database(self):
        root = self._isolated_root("reference_database")
        other = root / command_doc.DIRECTORY / command_doc.page_path()
        other.parent.mkdir()
        other.write_bytes(b"preserve unrelated file\r\n")
        roots, no_write, no_read = self._no_live_database(root)
        with roots, no_write, no_read:
            missing = invoke("manage", "database", "schema", "--check")
            self.assertTrue(missing["drift"])
            self.assertFalse((root / schema_doc.DOCUMENT).exists())
            saved = invoke("manage", "database", "schema", "--regenerate")
            self.assertFalse(saved["drift"])
            self.assertTrue(saved["reference"]["written"])
            self.assertEqual(saved["reference"]["document"], schema_doc.DOCUMENT)
            self.assertEqual((root / schema_doc.DOCUMENT).read_bytes(), schema_doc.render().encode("utf-8"))
            self.assertFalse(invoke("manage", "database", "schema", "--check")["drift"])
            self.assertFalse(invoke("manage", "database", "schema", "--regenerate")["reference"]["changed"])
            (root / schema_doc.DOCUMENT).write_bytes(b"drift")
            self.assertTrue(invoke("manage", "database", "schema", "--check")["drift"])
            self.assertEqual((root / schema_doc.DOCUMENT).read_bytes(), b"drift")
            self.assertEqual(other.read_bytes(), b"preserve unrelated file\r\n")

    def test_cli_reference_tree_write_and_check_own_the_directory_and_nothing_else(self):
        root = self._isolated_root("reference_cli")
        other = root / schema_doc.DOCUMENT
        other.write_bytes(b"preserve unrelated file\r\n")
        pages = command_doc.render_tree()
        first = f"{command_doc.DIRECTORY}/{command_doc.page_path()}"
        roots, no_write, no_read = self._no_live_database(root)
        with roots, no_write, no_read:
            missing = invoke("manage", "cli", "commands", "--check")
            self.assertTrue(missing["drift"])
            self.assertEqual(missing["reference"]["missing"], list(pages))
            self.assertNotIn("drifted", missing["reference"])
            self.assertNotIn("stray", missing["reference"])
            self.assertEqual(missing["reference"]["pages"], len(pages))
            self.assertEqual(missing["reference"]["verbs_without_purpose"], 0)
            self.assertFalse((root / command_doc.DIRECTORY).exists())
            saved = invoke("manage", "cli", "commands", "--regenerate")
            self.assertFalse(saved["drift"])
            self.assertEqual((saved["reference"]["written"], saved["reference"]["changed"], saved["reference"]["removed"]),
                             (len(pages), len(pages), 0))
            for path, text in pages.items():
                self.assertEqual((root / path).read_bytes(), text.encode("utf-8"), path)
            self.assertEqual(sorted(item.name for item in (root / command_doc.DIRECTORY).iterdir()),
                             sorted([command_doc.page_path()] + [command_doc.page_path(family).split("/")[0]
                                                                 for family in FAMILIES]))
            self.assertEqual(sorted(item.relative_to(root).as_posix()
                                    for item in (root / command_doc.DIRECTORY).rglob("*") if item.is_file()),
                             sorted(pages))
            self.assertFalse(invoke("manage", "cli", "commands", "--check")["drift"])
            self.assertEqual(invoke("manage", "cli", "commands", "--regenerate")["reference"]["changed"], 0)
            (root / first).write_bytes(b"drift")
            stray = root / command_doc.DIRECTORY / "nested" / "STRAY.md"
            stray.parent.mkdir()
            stray.write_bytes(b"stray")
            flat_area = root / command_doc.DIRECTORY / "MANAGE" / "CLI_MANAGE_engines.md"
            flat_area.write_bytes(b"stale area page")
            checked = invoke("manage", "cli", "commands", "--check")
            self.assertTrue(checked["drift"])
            self.assertEqual(checked["reference"]["drifted"], [first])
            self.assertEqual(checked["reference"]["stray"],
                             [flat_area.relative_to(root).as_posix(), stray.relative_to(root).as_posix()])
            self.assertNotIn("missing", checked["reference"])
            self.assertEqual((root / first).read_bytes(), b"drift")
            self.assertTrue(stray.is_file())
            self.assertEqual(flat_area.read_bytes(), b"stale area page")
            fixed = invoke("manage", "cli", "commands", "--regenerate")
            self.assertFalse(fixed["drift"])
            self.assertEqual((fixed["reference"]["changed"], fixed["reference"]["removed"]), (1, 2))
            self.assertEqual((root / first).read_bytes(), pages[first].encode("utf-8"))
            self.assertFalse(stray.parent.exists())
            self.assertFalse(flat_area.exists())
            self.assertTrue((root / command_doc.DIRECTORY / "MANAGE" / "engines").is_dir())
            self.assertEqual(other.read_bytes(), b"preserve unrelated file\r\n")

    def test_no_action_and_conflicting_actions_cannot_touch_reference_files(self):
        for area, verb in (("cli", "commands"), ("database", "schema")):
            with self.subTest(area=area), patch(
                    "kaizen_components.manage.reference_service.reference_result",
                    side_effect=AssertionError("unexpected reference access")):
                self.assertEqual(invoke("manage", area, verb)["message"],
                                 help_text.render_leaf("manage", area, verb))
                with self.assertRaises(KaizenDenied) as denied:
                    invoke("manage", area, verb, "--check", "--regenerate")
                self.assertEqual(denied.exception.code, "DENIED_ARGUMENT_CONFLICT")
                self.assertIn("select exactly one", denied.exception.fields["required_action"])
                with self.assertRaises(KaizenDenied):
                    parser.parse(["manage", area, verb, "--input_json", "unexpected.json"])

    def test_cli_aggregate_help_still_returns_all_pages(self):
        self.assertEqual(invoke("manage", "cli", "help")["message"], help_text.render_all())


class CommandPageChecks(unittest.TestCase):
    """Complete verb pages, navigable area folders, and bounded generated documents."""

    @classmethod
    def setUpClass(cls):
        cls.pages = command_doc.render_tree()
        configuration = tomllib.loads((paths.ENGINE_ROOT / "configuration.toml").read_text(encoding="utf-8"))
        cls.bounds = configuration["skill_document"]

    def test_tree_has_root_family_area_and_verb_pages_in_area_folders(self):
        expected = {f"{command_doc.DIRECTORY}/{command_doc.page_path()}"}
        expected |= {f"{command_doc.DIRECTORY}/{command_doc.page_path(family)}" for family in FAMILIES}
        expected |= {f"{command_doc.DIRECTORY}/{command_doc.page_path(family, area)}"
                     for family in FAMILIES for area in AREAS[family]}
        expected |= {f"{command_doc.DIRECTORY}/{command_doc.page_path(family, area, verb)}"
                     for family, area, verb in LEAVES}
        self.assertEqual(set(self.pages), expected)
        self.assertEqual(len(self.pages), 1 + len(FAMILIES) + len(VERBS) + len(LEAVES))
        root = self.pages[f"{command_doc.DIRECTORY}/{command_doc.page_path()}"]
        for family in FAMILIES:
            self.assertIn(f"]({command_doc.page_path(family)})", root)
            family_page = self.pages[f"{command_doc.DIRECTORY}/{command_doc.page_path(family)}"]
            for area in AREAS[family]:
                self.assertEqual(command_doc.page_path(family, area),
                                 f"{family.upper()}/{area}/CLI_{family.upper()}_{area}.md")
                self.assertIn(f"[{area}]({command_doc.page_path(family, area)})", root)
                self.assertIn(f"]({area}/{command_doc.page_name(family, area)})", family_page)
                self.assertNotIn(f"]({command_doc.page_path(family, area)})", family_page)
                self.assertNotIn(catalogue.word(f"area.{family}.{area}.short"), root)
                area_page = self.pages[f"{command_doc.DIRECTORY}/{command_doc.page_path(family, area)}"]
                self.assertNotIn("| Argument |", area_page)
                positions = []
                for verb in VERBS[family, area]:
                    self.assertEqual(command_doc.page_path(family, area, verb),
                                     f"{family.upper()}/{area}/CLI_{family.upper()}_{area}_{verb}.md")
                    target = command_doc.page_name(family, area, verb)
                    self.assertIn(f"]({area}/{target})", family_page)
                    positions.append(area_page.index(f"]({target})"))
                self.assertEqual(positions, sorted(positions))

    def test_every_markdown_link_resolves_within_the_generated_tree(self):
        for path, page in self.pages.items():
            for target in re.findall(r"\]\(([^)]+)\)", page):
                with self.subTest(path=path, target=target):
                    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
                    self.assertIn(resolved, self.pages)

    def test_every_verb_has_its_own_complete_page_with_every_argument(self):
        for family, area, verb in LEAVES:
            page = self.pages[f"{command_doc.DIRECTORY}/{command_doc.page_path(family, area, verb)}"]
            heading = f"# kaizen.py {family} {area} {verb}"
            self.assertEqual([line for line in page.splitlines() if line.startswith("# ")], [heading])
            self.assertIn(f"`kaizen.py {family} {area} {verb} [flags]`", page)
            leaf = LEAVES[(family, area, verb)]
            for flag in leaf.flags:
                metavar = help_text.flag_metavar(leaf, flag)
                requires = (f"`{metavar}`" if metavar else "flag").replace("|", "\\|")
                meaning = help_text.flag_help(leaf, flag).replace("|", "\\|")
                self.assertIn(f"| `{catalogue.surface_flag(flag)}` | {requires} | {meaning} |", page)
            if "--input_json" in leaf.flags:
                declared = leaf_inputs.inputs_for(family, area, verb)
                for fields, kind in ((declared.required, "required"), (declared.optional, "optional")):
                    for name, meaning in help_text.field_rows(fields, leaf):
                        meaning = meaning.replace("|", "\\|")
                        self.assertIn(f"| `{name}` | {kind} field | {meaning} |", page)
                if declared.modes:
                    self.assertIn(catalogue.word(declared.modes).rstrip("\n"), page)
            self.assertIn(catalogue.example_text(leaf), page)
            self.assertIn(catalogue.word(f"help.leaf.{family}.{area}.{verb}.purpose"), page)
            key = f"help.leaf.{family}.{area}.{verb}"
            if catalogue.has_word(key):
                self.assertIn(catalogue.word(key).rstrip("\n"), page)

    def test_shared_guidance_stays_on_area_pages_and_verbs_link_to_it(self):
        for family, area in VERBS:
            area_page = self.pages[f"{command_doc.DIRECTORY}/{command_doc.page_path(family, area)}"]
            self.assertIn(catalogue.word(f"area.{family}.{area}.purpose"), area_page)
            for key in (f"help.area.{family}.{area}", f"doc.{family}.{area}.detail"):
                if not catalogue.has_word(key):
                    continue
                guidance = catalogue.word(key).rstrip("\n")
                self.assertIn(guidance, area_page)
                for verb in VERBS[family, area]:
                    page = self.pages[f"{command_doc.DIRECTORY}/{command_doc.page_path(family, area, verb)}"]
                    self.assertNotIn(guidance, page)
                    self.assertIn(f"]({command_doc.page_name(family, area)})", page)

    def test_every_page_is_within_the_skill_document_bounds(self):
        for path, text in self.pages.items():
            lines = text.splitlines()
            self.assertTrue(text.endswith("\n") and "\r" not in text, path)
            self.assertLessEqual(sum(1 for line in lines if line.strip()), self.bounds["hard_nonblank_line_count"], path)
            longest = max(len(line) for line in lines)
            self.assertLessEqual(longest, self.bounds["hard_line_code_points"], path)

    def test_every_verb_purpose_and_further_help_stay_within_the_owner_bounds(self):
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                pages = command_doc.render_tree()
                directory = command_doc.reference_directory()
                for leaf in LEAVES.values():
                    with self.subTest(language=language, leaf=(leaf.family, leaf.area, leaf.verb)):
                        purpose = catalogue.word(f"help.leaf.{leaf.family}.{leaf.area}.{leaf.verb}.purpose")
                        self.assertTrue(0 < len(purpose) <= 1024)
                        names = {kind: catalogue.surface(kind, getattr(leaf, kind)) for kind in ("family", "area", "verb")}
                        fixed = {purpose, catalogue.word("doc.page.usage", **names),
                                 catalogue.word("doc.page.example", example=catalogue.example_text(leaf))}
                        page = pages[f"{directory}/{command_doc.page_path(leaf.family, leaf.area, leaf.verb)}"]
                        lines = [line for line in page.splitlines() if line.strip()][2:]
                        further = [line for line in lines if line not in fixed and not line.startswith("|")]
                        self.assertLess(len(further), 100)


KAIZEN_TEST_DECLARATIONS = {"lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.manage.report_service", "kaizen_components.manage.reference_service",
                 'kaizen_components.manage.service', 'kaizen_components.savmi.service_errors', "kaizen_components.verify.service",
                 "kaizen_components.manage.reports", "kaizen_components.manage.surface"]}
