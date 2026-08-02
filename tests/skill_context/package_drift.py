"""Static test mixins for skill_context."""

from __future__ import annotations

from tests._skill_context_target_support import (
    REPO_ROOT,
    _execute_sql,
    _read_sql,
    json,
    os,
    subprocess,
    sys,
    utc_text_hash,
)
class SkillContextTestPart2:

    def test_package_only_drift_is_excluded_without_a_telemetry_write(self) -> None:
        root = self.skill(
            "git",
            body="# Git\n\nSee [rules](references/rules.md) before changing history.\n",
        )
        references = root / "references"
        (references / "rules.md").write_text("Initial rules.\n", encoding="utf-8")
        self.surface("git", "codex")
        self.apply()
        skill_hash = _read_sql(self.db_path, "SELECT skill_sha256 FROM skill_contexts")[0][0]
        event_count = _read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_events")

        (references / "rules.md").write_text("Changed rules.\n", encoding="utf-8")
        self.assertEqual(_read_sql(self.db_path, "SELECT skill_sha256 FROM skill_contexts")[0][0], skill_hash)
        rc, payload = self.kz(
            "SK7", "--query", "git history", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["matches"], [])
        self.assertEqual(payload["excluded"][0]["reason"], "stale_package")
        self.assertEqual(payload["excluded"][0]["publication_status"], "staged")
        self.assertFalse(payload["current"])
        self.assertEqual(_read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_events"), event_count)

    def test_fully_enumerated_invalid_package_is_retained_but_never_loaded(self) -> None:
        self.skill("git")
        self.skill("broken", valid=False, body="# Broken\n")
        self.surface("git", "codex")
        self.surface("broken", "codex")
        (self.store / "missing-skill-md").mkdir()
        plan = self.plan()
        self.assertEqual(plan["skill_count"], 3)
        self.apply()
        rows = _read_sql(
            self.db_path,
            "SELECT skill_name, validation_status FROM skill_contexts ORDER BY skill_name",
        )
        self.assertEqual(rows, [["broken", "invalid"], ["git", "valid"], ["missing-skill-md", "invalid"]])

        rc, payload = self.kz(
            "SK7", "--query", "broken git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual([match["name"] for match in payload["matches"]], ["git"])
        self.assertIn("invalid", [item["reason"] for item in payload["excluded"] if item["name"] == "broken"])
        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["current"], status)
        self.assertFalse(status["validation_healthy"])
        self.assertEqual(status["invalid"], 2)

    def test_persisted_validation_errors_redact_known_absolute_roots(self) -> None:
        from kaizen_components import skill_context as sc

        package = self.store / "broken"
        package.mkdir()
        inventory = {
            "schema_version": 1,
            "complete": True,
            "scan_errors": [],
            "store_root": str(self.store),
            "hosts": ["codex", "claude"],
            "skills": [
                {
                    "name": "broken",
                    "source_path": str(package),
                    "source_relpath": "broken",
                    "skill_md_relative_path": "broken/SKILL.md",
                    "skill_md_sha256": "",
                    "package_sha256": "a" * 64,
                    "publication_status": "staged",
                    "publication_reason": "no_remote",
                    "valid": False,
                    "description": "",
                    "covers": [],
                    "errors": [f"cannot read {package / 'SKILL.md'}"],
                    "hosts": {},
                }
            ],
        }
        records = sc._normalize_inventory(inventory, ("codex", "claude"))
        diagnostic = records[0]["validation_errors"][0]
        self.assertNotIn(str(self.store), diagnostic)
        self.assertIn("<skill-package>", diagnostic)

    def test_failed_recompute_does_not_retire_the_current_snapshot(self) -> None:
        self.skill("git")
        applied = self.apply()
        before = _read_sql(
            self.db_path,
            "SELECT id, is_current, inventory_hash FROM skill_context_syncs WHERE is_current = 1",
        )
        missing = self.root / "missing-store"
        rc, denied = self.kz(
            "SK6",
            "--action",
            "apply",
            "--confirm-plan",
            applied["plan_sha256"],
            "--store-root",
            str(missing),
        )
        self.assertNotEqual(rc, 0, denied)
        self.assertEqual(denied["code"], "DENIED_SKILL_STORE_NOT_FOUND")
        self.assertEqual(
            _read_sql(self.db_path, "SELECT id, is_current, inventory_hash FROM skill_context_syncs WHERE is_current = 1"),
            before,
        )

        script = (
            "import json,sys\n"
            "from types import SimpleNamespace\n"
            "from kaizen_components import skill_context as sc\n"
            "from kaizen_components.denials import KaizenDenied\n"
            "sc.discover_skills=lambda *a,**k:{'schema_version':1,'complete':False,'scan_errors':['enumeration failed'],'skills':[]}\n"
            "args=SimpleNamespace(action='apply',store_root=sys.argv[1],host=None,confirm_plan=sys.argv[2],test=False)\n"
            "try:\n"
            " sc.context_sync(args)\n"
            "except KaizenDenied as exc:\n"
            " print(json.dumps(exc.payload()))\n"
            "else:\n"
            " raise SystemExit('expected denial')\n"
        )
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        env["TEMP"] = env["TMP"] = env["TMPDIR"] = str(self.root / "AI" / "work")
        proc = subprocess.run(
            [sys.executable, "-c", script, str(self.store), applied["plan_sha256"]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=str(REPO_ROOT),
            env=env,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertEqual(json.loads(proc.stdout)["code"], "DENIED_SKILL_CONTEXT_SCAN_INCOMPLETE")
        self.assertEqual(
            _read_sql(self.db_path, "SELECT id, is_current, inventory_hash FROM skill_context_syncs WHERE is_current = 1"),
            before,
        )

    def test_snapshot_children_are_production_shaped_in_the_isolated_database(self) -> None:
        self.skill("git")
        self.apply()
        self.assertEqual(
            _read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_syncs WHERE is_test <> 0"),
            [[0]],
        )
        for table in ("skill_context_surfaces", "skill_context_events", "skill_contexts"):
            self.assertGreater(_read_sql(self.db_path, f"SELECT COUNT(*) FROM {table}")[0][0], 0, table)

    def test_replayed_apply_is_a_no_op_without_snapshot_or_event_churn(self) -> None:
        self.skill("git")
        first = self.apply()
        before_syncs = _read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_syncs")
        before_events = _read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_events")
        plan = self.plan()
        rc, replay = self.kz(
            "SK6",
            "--action",
            "apply",
            "--confirm-plan",
            plan["plan_sha256"],
            "--store-root",
            str(self.store),
        )
        self.assertEqual(rc, 0, replay)
        self.assertTrue(replay["no_op"])
        self.assertEqual(replay["sync_id"], first["sync_id"])
        self.assertEqual(_read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_syncs"), before_syncs)
        self.assertEqual(_read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_events"), before_events)

    def test_integrity_failure_is_unavailable_and_confirmed_reapply_repairs_it(self) -> None:
        self.skill("git")
        first = self.apply()
        corrupted = _execute_sql(self.db_path, "UPDATE skill_contexts SET description = 'corrupt'")
        self.assertEqual(corrupted.returncode, 0, corrupted.stderr)
        rc, query = self.kz(
            "SK7", "--query", "git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, query)
        self.assertFalse(query["available"])
        self.assertEqual(query["reason"], "DENIED_SKILL_CONTEXT_INTEGRITY")
        plan = self.plan()
        rc, repaired = self.kz(
            "SK6",
            "--action",
            "apply",
            "--confirm-plan",
            plan["plan_sha256"],
            "--store-root",
            str(self.store),
        )
        self.assertEqual(rc, 0, repaired)
        self.assertFalse(repaired["no_op"])
        self.assertNotEqual(repaired["sync_id"], first["sync_id"])
        rc, status = self.kz("SK8", "--store-root", str(self.store))
        self.assertEqual(rc, 0, status)
        self.assertTrue(status["current"], status)

    def test_self_consistent_child_forgery_cannot_bypass_snapshot_inventory_hash(self) -> None:
        self.skill("git")
        first = self.apply()
        row = _read_sql(
            self.db_path,
            "SELECT id, skill_name, description, covers_json, skill_md_relpath, skill_sha256, "
            "package_sha256, validation_status, validation_errors_json, publication_status, "
            "publication_reason FROM skill_contexts",
        )[0]
        surface_rows = _read_sql(
            self.db_path,
            "SELECT host, surface_relpath, path_kind, validation_status, policy_state, content_hash "
            "FROM skill_context_surfaces WHERE context_id = '" + row[0] + "' ORDER BY host",
        )
        forged_description = "forged routing metadata"
        record = {
            "name": row[1],
            "description": forged_description,
            "covers": json.loads(row[3]),
            "skill_md_relpath": row[4],
            "skill_sha256": row[5],
            "package_sha256": row[6],
            "validation_status": row[7],
            "validation_errors": json.loads(row[8]),
            "publication_status": row[9],
            "publication_reason": row[10],
            "surfaces": [
                {
                    "host": surface[0],
                    "surface_relpath": surface[1],
                    "path_kind": surface[2],
                    "validation_status": surface[3],
                    "policy_state": surface[4],
                    "content_hash": surface[5],
                }
                for surface in sorted(surface_rows, key=lambda item: ("codex", "claude").index(item[0]))
            ],
        }
        forged_hash = utc_text_hash(record)
        update = _execute_sql(
            self.db_path,
            "UPDATE skill_contexts SET description = 'forged routing metadata', content_hash = '"
            + forged_hash
            + "'",
        )
        self.assertEqual(update.returncode, 0, update.stderr)
        rc, query = self.kz(
            "SK7", "--query", "git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, query)
        self.assertFalse(query["available"])
        self.assertEqual(query["reason"], "DENIED_SKILL_CONTEXT_INTEGRITY")
        plan = self.plan()
        rc, repaired = self.kz(
            "SK6",
            "--action",
            "apply",
            "--confirm-plan",
            plan["plan_sha256"],
            "--store-root",
            str(self.store),
        )
        self.assertEqual(rc, 0, repaired)
        self.assertFalse(repaired["no_op"])
        self.assertNotEqual(repaired["sync_id"], first["sync_id"])

    def test_missing_additive_column_returns_structured_k1_guidance(self) -> None:
        dropped = _execute_sql(self.db_path, "ALTER TABLE skill_context_surfaces DROP COLUMN policy_state")
        self.assertEqual(dropped.returncode, 0, dropped.stderr)
        rc, payload = self.kz(
            "SK7", "--query", "git commit", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, payload)
        self.assertFalse(payload["available"])
        self.assertEqual(payload["reason"], "DENIED_SKILL_CONTEXT_SCHEMA_REQUIRED")
        self.assertIn("run K1", payload["required_action"])
        rc, initialized = self.kz("K1")
        self.assertEqual(rc, 0, initialized)

    def test_replayed_snapshot_preserves_the_current_production_snapshot(self) -> None:
        self.skill("git")
        live = self.apply()
        replayed = self.apply()
        self.assertTrue(replayed["no_op"], replayed)
        self.assertEqual(replayed["sync_id"], live["sync_id"])
        self.assertEqual(
            _read_sql(self.db_path, "SELECT id FROM skill_context_syncs WHERE is_current = 1"),
            [[live["sync_id"]]],
        )
        self.assertEqual(
            _read_sql(self.db_path, "SELECT COUNT(*) FROM skill_context_syncs WHERE is_test <> 0"),
            [[0]],
        )

    def test_host_order_is_canonical_and_part_of_the_plan_hash(self) -> None:
        self.skill("git")
        reversed_hosts = self.plan(hosts=("claude", "codex"))
        normal_hosts = self.plan(hosts=("codex", "claude"))
        codex_only = self.plan(hosts=("codex",))
        self.assertEqual(reversed_hosts["hosts"], ["codex", "claude"])
        self.assertEqual(reversed_hosts["plan_sha256"], normal_hosts["plan_sha256"])
        self.assertNotEqual(reversed_hosts["plan_sha256"], codex_only["plan_sha256"])

    def test_query_is_unavailable_not_denied_before_store_bootstrap(self) -> None:
        missing = self.root / "missing-store"
        rc, payload = self.kz(
            "SK7", "--query", "git commit", "--host", "codex", "--store-root", str(missing)
        )
        self.assertEqual(rc, 0, payload)
        self.assertFalse(payload["available"])
        self.assertEqual(payload["reason"], "DENIED_SKILL_STORE_NOT_FOUND")

    def test_existing_v1_additive_upgrade_applies_and_reconciles_in_one_k1(self) -> None:
        """Inverted by plan task 3.9: this required a reviewed manual restamp before SK6 could apply.

        Four declared tables absent from a warm database is ARC-067's expected-additive class. K1
        re-creates them and reconciles the stored identity inside the same transaction, so the
        apply that used to be denied now runs on the first attempt and the manual restamp has
        nothing left to do.
        """

        self.skill("git")
        for table in ("skill_context_events", "skill_context_surfaces", "skill_contexts", "skill_context_syncs"):
            dropped = _execute_sql(self.db_path, f"DROP TABLE {table}")
            self.assertEqual(dropped.returncode, 0, dropped.stderr)
        drifted = _execute_sql(
            self.db_path,
            "UPDATE schema_version SET manifest_hash = 'pre-skill-context-v1' WHERE id = 'current'",
        )
        self.assertEqual(drifted.returncode, 0, drifted.stderr)
        rc, initialized = self.kz("K1")
        self.assertEqual(rc, 0, initialized)
        self.assertTrue(initialized["schema"]["manifest_match"])
        plan = self.plan()
        rc, applied = self.kz(
            "SK6",
            "--action",
            "apply",
            "--confirm-plan",
            plan["plan_sha256"],
            "--store-root",
            str(self.store),
        )
        self.assertEqual(rc, 0, applied)
        rc, restamped = self.kz("K1", "--restamp-manifest")
        self.assertEqual(rc, 0, restamped)
        self.assertFalse(restamped["restamped"])

    def test_name_matching_uses_tokens_not_substrings(self) -> None:
        self.skill("git")
        self.apply()
        rc, payload = self.kz(
            "SK7", "--query", "digital painting", "--host", "codex", "--store-root", str(self.store)
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["matches"], [])
