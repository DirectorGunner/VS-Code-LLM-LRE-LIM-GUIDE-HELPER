"""The succession works the first campaign's own staged skill first, whatever that skill is named."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.reprose import campaign_fixture
from kaizen_components.reprose_engine.controllers import succession

WORK = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "reprose_first_campaign_fixtures"
PAGE = b"# Index\n\nThe widget stores one named value.\n"


def setUpModule():
    WORK.mkdir(parents=True)


def tearDownModule():
    if list(WORK.iterdir()):
        raise AssertionError("owned test allocation is not empty")
    WORK.rmdir()


class FirstCampaignSkillTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=WORK)
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.staged = base / "staged"
        for skill in ("alpha-guides", "zeta-guides"):
            (self.staged / skill).mkdir(parents=True)
            (self.staged / skill / "index.md").write_bytes(PAGE)
        pair, _ = campaign_fixture.initialize(self, base, self.staged / "zeta-guides", "zeta-guides")
        self.first = pair.campaign_folder

    def test_the_first_campaigns_skill_leads_the_staged_order(self):
        skill = succession.first_campaign_skill(self.first)
        self.assertEqual(skill, "zeta-guides")
        self.assertEqual([source.skill for source in succession.staged_skill_sources(self.staged, first_skill=skill)],
                         ["zeta-guides", "alpha-guides"])

    def test_a_first_campaign_without_its_campaign_file_stops(self):
        (self.first / succession.CAMPAIGN_FILE).unlink()
        with self.assertRaises(succession.SuccessionStop) as stopped:
            succession.first_campaign_skill(self.first)
        self.assertEqual(stopped.exception.reason, "first-campaign-missing")

    def test_an_unreadable_first_campaign_stops(self):
        (self.first / succession.CAMPAIGN_FILE).write_bytes(b"{}\n")
        with self.assertRaises(succession.SuccessionStop) as stopped:
            succession.first_campaign_skill(self.first)
        self.assertEqual(stopped.exception.reason, "first-campaign-invalid")

    def test_a_first_skill_that_is_not_staged_stops(self):
        with self.assertRaises(succession.SuccessionStop) as stopped:
            succession.staged_skill_sources(self.staged, first_skill="missing-guides")
        self.assertEqual(stopped.exception.reason, "first-skill-missing")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.reprose_engine.controllers.succession"],
}


if __name__ == "__main__":
    unittest.main()
