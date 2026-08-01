"""Static test mixins for skill_context."""

from __future__ import annotations

from tests._skill_context_target_support import (
    _execute_sql,
    _read_sql,
)
class SkillContextTestPart3:

    def test_description_stopwords_do_not_route_unrelated_skills(self) -> None:
        self.skill("git")
        unrelated = (
            ("cli-design", "Use when working with a terminal interface or other command-line work."),
            ("davinci-resolve", "Use when working with a video timeline or other editing work."),
            ("discord-developers", "Use when working with a chat integration or other bot work."),
        )
        for name, description in unrelated:
            self.skill(name, description=description, covers=(name,))
        for name in ("git", *(item[0] for item in unrelated)):
            self.surface(name, "codex")
        self.apply()

        rc, payload = self.kz(
            "SK7", "--query", "prepare a git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual([match["name"] for match in payload["matches"]], ["git"])
        self.assertEqual(payload["excluded"], [])

        rc, boilerplate = self.kz(
            "SK7", "--query", "use git", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, boilerplate)
        self.assertEqual([match["name"] for match in boilerplate["matches"]], ["git"])
        self.assertEqual(boilerplate["excluded"], [])

        for query in ("working with git", "work with git"):
            with self.subTest(query=query):
                rc, live_shape = self.kz(
                    "SK7", "--query", query, "--host", "codex", "--store-root", str(self.store)
                )
                self.assertEqual(rc, 0, live_shape)
                self.assertEqual([match["name"] for match in live_shape["matches"]], ["git"])
                self.assertEqual(live_shape["excluded"], [])

        rc, description_match = self.kz(
            "SK7", "--query", "terminal interface", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, description_match)
        self.assertEqual([match["name"] for match in description_match["matches"]], ["cli-design"])

    def test_schema_rejects_values_outside_finite_context_vocabularies(self) -> None:
        self.skill("git")
        self.apply()
        statements = (
            "UPDATE skill_context_syncs SET status = 'partial' WHERE is_current = 1",
            "UPDATE skill_context_syncs SET is_current = 2 WHERE is_current = 1",
            "UPDATE skill_context_surfaces SET host = 'agents'",
            "UPDATE skill_context_surfaces SET path_kind = 'copy'",
            "UPDATE skill_contexts SET publication_status = 'private'",
            "UPDATE skill_context_surfaces SET policy_state = 'default'",
            "UPDATE skill_context_events SET event_type = 'queried'",
        )
        for statement in statements:
            proc = _execute_sql(self.db_path, statement)
            self.assertNotEqual(proc.returncode, 0, statement)
        self.assertEqual(_read_sql(self.db_path, "SELECT status, is_current FROM skill_context_syncs"), [["complete", 1]])
        self.assertEqual(
            _read_sql(self.db_path, "SELECT DISTINCT host FROM skill_context_surfaces ORDER BY host"),
            [["claude"], ["codex"]],
        )
