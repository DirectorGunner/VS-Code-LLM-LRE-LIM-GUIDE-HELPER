"""Skill validation is folder links alone: package content never fails a skill, and a broken or wrong link does. The store index names no host path, and link parity names the surface lacking a link."""

from contextlib import suppress
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile
import unittest

from records_fixture import ROOT
from kaizen_components.skill_management import (
    apply_store_index_plan, build_link_plan, build_store_index_plan, index_status, validate_skill_package,
    validation_status)
from kaizen_components.skill_management.links import _create_directory_link, link_parity

# SKILL.md text the content checks refused: no frontmatter, a link to a missing evals file, and a placeholder.
LOOSE = "# Loose\n\nRecord problems in [the gotcha list](evals/GOTCHA.md). TODO\n"
TIDY = "---\nname: tidy\ndescription: Use when a fixture needs a well-formed skill.\n---\n\n# Tidy\n"


def unlink(path: Path) -> None:
    """Remove one folder link and never its target: a symlink unlinks, and a Windows junction is removed as a directory."""
    if path.is_symlink():
        path.unlink()
    else:
        os.rmdir(path)


class SkillLinkChecks(unittest.TestCase):
    def setUp(self):
        allocation = ROOT / "work" / (
            datetime.now(timezone.utc).strftime("%Y%m%d%H%M") + "_records_skill_link_fixtures")
        allocation.mkdir(parents=True, exist_ok=True)

        def remove_empty_allocation():
            with suppress(OSError):
                allocation.rmdir()

        self.addCleanup(remove_empty_allocation)
        temporary = tempfile.TemporaryDirectory(dir=allocation, prefix="case-")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.store = root / "store"
        self.project = root / "project"
        self.elsewhere = root / "elsewhere"
        for name, text in (("loose", LOOSE), ("tidy", TIDY)):
            (self.store / name).mkdir(parents=True)
            (self.store / name / "SKILL.md").write_text(text, encoding="utf-8", newline="\n")
        self.surfaces = {"codex": self.project / ".agents" / "skills", "claude": self.project / ".claude" / "skills"}
        for surface in self.surfaces.values():
            surface.mkdir(parents=True)

    def link(self, host: str, name: str, target: Path) -> None:
        _create_directory_link(self.surfaces[host] / name, target)

    def test_package_content_does_not_fail_validation(self):
        record = validate_skill_package(self.store / "loose")
        self.assertTrue(record["valid"])
        self.assertEqual(record["errors"], [])
        self.assertEqual((record["name"], record["description"]), ("loose", ""))
        self.assertRegex(record["skill_md_sha256"], "^[0-9a-f]{64}$")
        self.assertRegex(record["package_sha256"], "^[0-9a-f]{64}$")

    def test_a_package_without_a_skill_md_fails(self):
        (self.store / "bare").mkdir()
        record = validate_skill_package(self.store / "bare")
        self.assertFalse(record["valid"])
        self.assertEqual(record["errors"], ["missing SKILL.md"])

    def test_validation_reports_each_skill_on_its_folder_links(self):
        for host in self.surfaces:
            self.link(host, "loose", self.store / "loose")
        (self.elsewhere / "tidy").mkdir(parents=True)
        self.link("claude", "tidy", self.elsewhere / "tidy")
        gone = self.elsewhere / "gone"
        gone.mkdir()
        self.link("codex", "tidy", gone)
        gone.rmdir()
        answer = validation_status(self.project, self.store)
        self.assertFalse(answer["valid"])
        self.assertEqual(answer["package_errors"], [])
        self.assertEqual([(row["name"], row["host"], row["status"]) for row in answer["link_conflicts"]],
                         [("tidy", "codex", "dangling_link"), ("tidy", "claude", "wrong_target")])
        states = {row["name"]: {host: surface["status"] for host, surface in row["hosts"].items()}
                  for row in answer["packages"]}
        self.assertEqual(states, {"loose": {"codex": "correct", "claude": "correct"},
                                  "tidy": {"codex": "dangling_link", "claude": "wrong_target"}})
        self.assertNotIn("stale_indexes", answer)
        for host, surface in self.surfaces.items():
            unlink(surface / "tidy")
            self.link(host, "tidy", self.store / "tidy")
        self.assertTrue(validation_status(self.project, self.store)["valid"])

    def test_link_planning_takes_a_package_the_content_checks_refused(self):
        plan = build_link_plan(self.project, self.store, skill_names=["loose"])
        self.assertEqual(plan["errors"], [])
        self.assertEqual([(row["op"], row["host"], row["name"]) for row in plan["operations"]],
                         [("create_link", "claude", "loose"), ("create_link", "codex", "loose")])

    def test_the_store_index_plan_names_no_host_path(self):
        for host in self.surfaces:
            self.link(host, "tidy", self.store / "tidy")
        self.assertEqual(index_status(self.store)["status"], "missing")
        plan = build_store_index_plan(self.store)
        self.assertEqual(plan["errors"], [])
        self.assertEqual([row["op"] for row in plan["operations"]], ["write_index"])
        self.assertEqual(Path(plan["operations"][0]["path"]).resolve(), (self.store / "INDEX.md").resolve())
        for surface in self.surfaces.values():
            for row in plan["operations"]:
                self.assertNotIn(surface.resolve(), Path(row["path"]).resolve().parents)
        applied = apply_store_index_plan(self.store, confirm_plan=plan["plan_sha256"])
        self.assertEqual(applied["applied"], 1)
        self.assertEqual(index_status(self.store)["status"], "up_to_date")
        for surface in self.surfaces.values():
            self.assertFalse((surface / "INDEX.md").exists())

    def test_link_parity_names_the_surface_lacking_a_link(self):
        for host in self.surfaces:
            self.link(host, "loose", self.store / "loose")
        self.link("codex", "tidy", self.store / "tidy")
        answer = link_parity(self.project)
        self.assertFalse(answer["parity"])
        self.assertEqual([(row["code"], row["host"], row["missing"]) for row in answer["findings"]],
                         [("skill-link-parity", "claude", ["tidy"])])
        self.assertIn("manage skills register", answer["findings"][0]["required_action"])
        self.link("claude", "tidy", self.store / "tidy")
        answer = link_parity(self.project)
        self.assertTrue(answer["parity"])
        self.assertEqual(answer["links"], {"codex": ["loose", "tidy"], "claude": ["loose", "tidy"]})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.skill_management",
        "kaizen_components.skill_management.links",
    ],
    "effect": "filesystem",
}



if __name__ == "__main__":
    unittest.main()
