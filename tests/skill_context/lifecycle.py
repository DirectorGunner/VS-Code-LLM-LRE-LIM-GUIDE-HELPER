"""Static test mixins for skill_context."""

from __future__ import annotations

from tests._skill_context_target_support import (
    _create_directory_link,
    _read_sql,
    json,
)
class SkillContextTestPart1:
    def setUp(self) -> None:
        super().setUp()
        self.store = self.root / "external-skills"
        self.store.mkdir()
        self.db_path = self.root / "AI" / "db" / "kaizen.db"

    def skill(
        self,
        name: str,
        *,
        description: str = "Use when working with Git commits and repository history.",
        covers: tuple[str, ...] = ("git", "commit", "repository"),
        body: str = "# Git\n\nUse repository evidence before changing history.\n",
        valid: bool = True,
    ) -> Path:
        root = self.store / name
        root.mkdir(parents=True, exist_ok=True)
        if valid:
            frontmatter = (
                "---\n"
                f"name: {name}\n"
                f"description: {description}\n"
                f"covers: [{', '.join(covers)}]\n"
                "---\n\n"
            )
        else:
            frontmatter = f"---\nname: {name}\n---\n\n"
        guidance = (
            "\n## Workflow\n\nInspect first, then apply the bounded change.\n"
            "\n## References\n\nUse [the topic reference](references/topic.md).\n"
            "\n## Verification\n\nRe-run the focused deterministic check.\n"
            "\n## Gotchas\n\nReject stale evidence before acting.\n"
        )
        (root / "SKILL.md").write_text(frontmatter + body + guidance, encoding="utf-8")
        references = root / "references"
        references.mkdir()
        (references / "topic.md").write_text("# Topic\n\nVerified topic guidance.\n", encoding="utf-8")
        (references / "INDEX.md").write_text("# References\n\n- [Topic](topic.md)\n", encoding="utf-8")
        (references / "topics.json").write_text(
            json.dumps(
                {
                    "topics": [
                        {
                            "topic": "Topic",
                            "summary": "Verified topic guidance.",
                            "keywords": ["topic"],
                            "file": "references/topic.md",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        return root

    def surface(self, name: str, *hosts: str) -> None:
        for host in hosts or ("codex", "claude"):
            root = ".agents" if host == "codex" else ".claude"
            _create_directory_link(self.root / root / "skills" / name, self.store / name)

    def claude_policy(self, **states: str) -> None:
        path = self.root / ".claude" / "settings.local.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"skillOverrides": states}), encoding="utf-8")

    def plan(self, *, test: bool = False, hosts: tuple[str, ...] = ()) -> dict:
        args = ["SK6", "--action", "plan", "--store-root", str(self.store)]
        for host in hosts:
            args.extend(("--host", host))
        if test:
            args.append("--test")
        rc, payload = self.kz(*args)
        self.assertEqual(rc, 0, payload)
        return payload

    def apply(self, *, test: bool = False, hosts: tuple[str, ...] = ()) -> dict:
        plan = self.plan(test=test, hosts=hosts)
        args = [
            "skill-context-sync",
            "--action",
            "apply",
            "--confirm-plan",
            plan["plan_sha256"],
            "--store-root",
            str(self.store),
        ]
        for host in hosts:
            args.extend(("--host", host))
        if test:
            args.append("--test")
        rc, payload = self.kz(*args)
        self.assertEqual(rc, 0, payload)
        return payload

    def test_plan_apply_query_and_status_are_portable_and_query_is_read_only(self) -> None:
        self.skill("git")
        self.surface("git", "codex")
        plan = self.plan()
        self.assertEqual(plan["writes"], 0)
        self.assertEqual(plan["store_root"], str(self.store.resolve()))
        self.assertEqual(plan["hosts"], ["codex", "claude"])
        self.assertFalse(plan["is_test"])
        self.assertEqual(plan["skill_count"], 1)
        self.assertEqual(plan["surface_count"], 2)
        self.assertEqual(_read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_syncs"), [[0]])

        applied = self.apply()
        self.assertEqual(applied["skill_count"], 1)
        self.assertEqual(applied["surface_count"], 2)
        self.assertEqual(
            _read_sql(self.db_path, "SELECT skill_md_relpath FROM skill_contexts"),
            [["git/SKILL.md"]],
        )
        self.assertEqual(
            _read_sql(self.db_path, "SELECT host, surface_relpath FROM skill_context_surfaces ORDER BY host"),
            [["claude", ".claude/skills/git"], ["codex", ".agents/skills/git"]],
        )
        before = _read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_events")
        rc, query = self.kz(
            "SK7", "--query", "prepare a git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, query)
        self.assertEqual(query["count"], 1)
        self.assertEqual(query["matches"][0]["name"], "git")
        self.assertEqual(query["matches"][0]["publication_status"], "staged")
        self.assertEqual(query["matches"][0]["policy_state"], "on")
        self.assertIn("Use repository evidence", query["matches"][0]["context"])
        self.assertEqual(_read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_events"), before)

        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["current"], status)
        self.assertEqual(status["fresh"], 1)
        self.assertEqual(status["surface_drift"], 0)

    def test_query_requires_one_concrete_host(self) -> None:
        self.skill("git")
        self.apply()
        for host_args in ((), ("--host", "both"), ("--host", "codex", "--host", "claude")):
            with self.subTest(host_args=host_args):
                rc, payload = self.kz(
                    "SK7", "--query", "git commit", *host_args, "--store-root", str(self.store)
                )
                self.assertEqual(rc, 2, payload)
                self.assertEqual(payload["code"], "DENIED_SKILL_CONTEXT_HOST_REQUIRED")

    def test_stable_missing_surface_is_ineligible_but_not_stale(self) -> None:
        self.skill("git")
        self.apply()
        rc, payload = self.kz(
            "SK7", "--query", "git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, payload)
        self.assertTrue(payload["current"], payload)
        self.assertEqual(payload["matches"], [])
        self.assertEqual(payload["excluded"][0]["reason"], "surface_missing")
        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["current"], status)
        self.assertEqual(status["surface_counts"]["missing"], 2)
        self.assertEqual(status["automatic_context_surfaces"], 0)
        self.surface("git", "codex")
        rc, changed = self.kz(
            "SK7", "--query", "git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, changed)
        self.assertFalse(changed["current"], changed)
        self.assertEqual(changed["excluded"][0]["reason"], "stale_surface")

    def test_publication_and_host_policy_are_independent_live_dimensions(self) -> None:
        self.skill("git")
        self.surface("git", "codex", "claude")
        self.claude_policy(git="name-only")
        self.apply()
        rows = _read_sql(
            self.db_path,
            "SELECT c.publication_status, c.publication_reason, s.host, s.policy_state "
            "FROM skill_contexts c JOIN skill_context_surfaces s ON s.context_id = c.id ORDER BY s.host",
        )
        self.assertEqual(
            rows,
            [
                ["staged", "no_git_metadata", "claude", "name-only"],
                ["staged", "no_git_metadata", "codex", "on"],
            ],
        )

        rc, codex = self.kz(
            "SK7", "--query", "git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, codex)
        self.assertEqual(codex["matches"][0]["publication_status"], "staged")
        rc, claude = self.kz(
            "SK7", "--query", "git commit", "--host", "claude", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, claude)
        self.assertEqual(claude["matches"], [])
        self.assertEqual(claude["excluded"][0]["reason"], "policy_name_only")
        self.assertTrue(claude["current"], claude)

        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["current"], status)
        self.assertEqual(status["policy_counts"]["name-only"], 1)
        self.assertEqual(status["publication_counts"], {"published": 0, "staged": 1})
        self.assertEqual(status["policy_restricted_surfaces"], 1)

        self.claude_policy(git="user-invocable-only")
        rc, changed = self.kz(
            "SK7", "--query", "git commit", "--host", "claude", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, changed)
        self.assertEqual(changed["excluded"][0]["reason"], "policy_user_invocable_only")
        self.assertFalse(changed["current"], changed)

        self.claude_policy(git="off")
        rc, changed = self.kz(
            "SK7", "--query", "git commit", "--host", "claude", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, changed)
        self.assertEqual(changed["excluded"][0]["reason"], "policy_off")
        self.assertFalse(changed["current"], changed)
        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertFalse(status["current"], status)
        self.assertEqual(status["policy_drift"], 1)

    def test_validated_github_remote_is_persisted_without_its_url(self) -> None:
        package = self.skill("git")
        metadata = package / ".git"
        metadata.mkdir()
        (metadata / "config").write_text(
            '[remote "origin"]\n\turl = git@github.com:example/git-skill.git\n',
            encoding="utf-8",
        )
        self.surface("git", "codex")
        self.apply(hosts=("codex",))
        self.assertEqual(
            _read_sql(
                self.db_path,
                "SELECT publication_status, publication_reason FROM skill_contexts",
            ),
            [["published", "github_remote"]],
        )
        rc, payload = self.kz(
            "SK7", "--query", "git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["matches"][0]["publication_status"], "published")
        self.assertNotIn("github.com", json.dumps(payload))

    def test_orphan_host_surface_blocks_sync_and_makes_status_not_current(self) -> None:
        self.skill("git")
        self.apply()
        orphan = self.root / ".agents" / "skills" / "rogue"
        orphan.mkdir(parents=True)
        (orphan / "SKILL.md").write_text("# Rogue\n", encoding="utf-8")

        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertFalse(status["current"], status)
        self.assertEqual(status["orphan_surface_count"], 1)
        self.assertEqual(
            status["orphan_surfaces"],
            [
                {
                    "name": "rogue",
                    "host": "codex",
                    "status": "real_directory",
                    "surface_relpath": ".agents/skills/rogue",
                }
            ],
        )
        self.assertNotIn(str(self.root), json.dumps(status))

        rc, denied = self.kz("SK6", "--action", "plan", "--store-root", str(self.store))
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied["code"], "DENIED_SKILL_CONTEXT_ORPHAN_SURFACE")
        self.assertNotIn(str(self.root), json.dumps(denied))

    def test_same_name_real_directory_surface_blocks_sync_and_is_not_current(self) -> None:
        self.skill("git")
        self.apply()
        shadow = self.root / ".agents" / "skills" / "git"
        shadow.mkdir(parents=True)
        (shadow / "SKILL.md").write_text("# Shadow\n", encoding="utf-8")

        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertFalse(status["current"], status)
        self.assertEqual(status["surface_conflict_count"], 1)
        self.assertEqual(status["surface_conflicts"][0]["status"], "real_directory")
        self.assertFalse(status["surface_conflicts"][0]["orphan"])
        self.assertNotIn(str(self.root), json.dumps(status))

        rc, denied = self.kz("SK6", "--action", "plan", "--store-root", str(self.store))
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied["code"], "DENIED_SKILL_CONTEXT_SURFACE_CONFLICT")

    def test_same_name_wrong_target_surface_blocks_sync_and_is_not_current(self) -> None:
        self.skill("git")
        self.apply()
        outside = self.root / "outside-shadow"
        outside.mkdir()
        (outside / "SKILL.md").write_text("# Shadow\n", encoding="utf-8")
        try:
            _create_directory_link(self.root / ".agents" / "skills" / "git", outside)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")

        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertFalse(status["current"], status)
        self.assertEqual(status["surface_conflicts"][0]["status"], "wrong_target")
        self.assertFalse(status["surface_conflicts"][0]["orphan"])
        self.assertNotIn(str(self.root), json.dumps(status))

        rc, denied = self.kz("SK6", "--action", "plan", "--store-root", str(self.store))
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied["code"], "DENIED_SKILL_CONTEXT_SURFACE_CONFLICT")

    def test_sk1_through_sk5_integrated_read_only_defaults(self) -> None:
        self.skill("git")
        rc, inventory = self.kz("SK1", "--store-root", str(self.store))
        self.assertEqual(rc, 0, inventory)
        rc, validation = self.kz("SK2", "--store-root", str(self.store))
        self.assertEqual(rc, 0, validation)
        rc, links = self.kz("SK3", "--store-root", str(self.store))
        self.assertEqual(rc, 0, links)
        rc, indexes = self.kz("SK4", "--store-root", str(self.store))
        self.assertEqual(rc, 0, indexes)
        rc, policy = self.kz("SK5", "--store-root", str(self.store))
        self.assertEqual(rc, 0, policy)
        self.assertEqual(inventory["action"], "inventory")
        self.assertEqual(validation["action"], "validate")
        self.assertEqual(links["action"], "status")
        self.assertEqual(indexes["action"], "status")
        self.assertEqual(policy["action"], "status")
