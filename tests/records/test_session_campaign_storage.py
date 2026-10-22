"""Campaign evidence relocation and continued imports over isolated provider tables."""

from hashlib import sha256
import re
from unittest.mock import patch

from import_fixture import ImportCase, encode
from kaizen_components import db_schema
from kaizen_components.denials import KaizenDenied
from kaizen_components.session_import import campaign_groups, campaign_migration, campaign_schema
from kaizen_components.session_import import imports, session_reads, writer_support
from kaizen_components.session_import.claude_code.schema import CLAUDE_SESSION_REFERENCES, CLAUDE_SESSION_TABLES
from kaizen_components.session_import.codex.schema import CODEX_SESSION_REFERENCES, CODEX_SESSION_TABLES

TABLES = {"claude": CLAUDE_SESSION_TABLES, "codex": CODEX_SESSION_TABLES}
REFERENCES = {"claude": CLAUDE_SESSION_REFERENCES, "codex": CODEX_SESSION_REFERENCES}
STAMP = "2026-09-19T00:00:00Z"


def campaign_table(table):
    provider, suffix = table.split("_", 1)
    return f"reprose_{provider}_" + ("source" if suffix == "agent_sessions" else suffix.removeprefix("session_"))


def message(provider, identity, text="campaign needle", cwd=None):
    if provider == "claude":
        return {"type": "user", "sessionId": identity, "uuid": text, "timestamp": STAMP,
                "cwd": cwd, "message": {"content": text}}
    return {"type": "response_item", "timestamp": STAMP, "payload": {
        "type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}}


class CampaignStorageChecks(ImportCase):
    def setUp(self):
        super().setUp()
        execute = self.fixture.execute

        def metadata_execute(sql, parameters=()):
            if "sqlite_master" in sql:
                parameters = tuple("test_" + value if isinstance(value, str) and value in self.fixture.names
                                   and not value.startswith("test_") else value for value in parameters)
            return execute(sql, parameters)

        self.fixture.execute = metadata_execute
        for module in (campaign_groups, campaign_migration):
            self.enterContext(patch.object(module, "write_tx", self.fixture.write))
            self.enterContext(patch.object(module, "read_retry", side_effect=lambda fn: fn(self.fixture)))
        self.fixture.execute("INSERT INTO schema_version "
            "(id,schema_version,migration_id,applied_at,tool_version) VALUES ('current',?,?,?,?)",
            (db_schema.SCHEMA_VERSION, db_schema.MIGRATION_ID, STAMP, "fixture"))
        self.fixture.db.commit()

    def rows(self, table):
        return self.fixture.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()

    def snapshot(self):
        return list(self.fixture.db.iterdump())

    def evidence_snapshot(self):
        tables = [table for plane in TABLES.values() for table in plane]
        tables += [campaign_table(table) for table in tables]
        tables += ["provider_session_group", "provider_session_member", "import_attempt"]
        return {table: self.rows(table) for table in tables}

    def source(self, provider, identity, cwd=None):
        rows = [message(provider, identity, cwd=cwd)]
        if provider == "codex":
            rows.insert(0, {"type": "session_meta", "timestamp": STAMP,
                            "payload": {"id": identity, "cwd": cwd}})
            rows.append(message(provider, identity, "second needle"))
        return self.register(provider, identity + ".jsonl", *rows)

    def member(self, source):
        provider = source["provider"]
        hits = []
        for table in (f"{provider}_agent_sessions", f"reprose_{provider}_source"):
            if self.fixture.execute(f"PRAGMA table_info({table})").fetchall():
                hits.extend(self.fixture.execute(
                    f"SELECT verified_prefix_bytes,verified_prefix_sha256 FROM {table} WHERE id=?",
                    (source["session_id"],)).fetchall())
        self.assertEqual(len(hits), 1)
        return {"provider": provider, "native_session_id": source["native_session_id"],
                "verified_prefix_bytes": hits[0][0], "verified_prefix_sha256": hits[0][1]}

    def group_payload(self, *sources, campaign="campaign"):
        return {"campaign_path": self.path(campaign), "title": "Synthetic campaign",
                "evidence_ref": self.path("receipt.json") + "#" + campaign,
                "members": [self.member(source) for source in sources], "apply": True}

    def legacy_group(self, *sources):
        payload = self.group_payload(*sources, campaign="legacy-" + sources[0]["native_session_id"])
        group = writer_support.insert_row(self.fixture, "provider_session_group", "psg", {
            **{key: payload[key] for key in ("campaign_path", "title", "evidence_ref")}, "created_at": STAMP})
        for source, member in zip(sources, payload["members"], strict=True):
            writer_support.insert_row(self.fixture, "provider_session_member", "psm", {
                "group_id": group, "provider": source["provider"],
                f"{source['provider']}_session_id": source["session_id"],
                "verified_prefix_bytes": member["verified_prefix_bytes"],
                "verified_prefix_sha256": member["verified_prefix_sha256"], "created_at": STAMP})
        self.fixture.db.commit()
        return group

    def migrate(self):
        try:
            preview = campaign_migration.separate_campaign_storage({"apply": False})
        except KaizenDenied as error:
            self.fail(f"Migration preview denied: {error.code}: {error.fields}")
        self.assertEqual(len(preview["preview_digest"]), 64)
        return campaign_migration.separate_campaign_storage({
            "apply": True, "preview_digest": preview["preview_digest"]})

    def fill_children(self, source):
        provider, source_id = source["provider"], source["session_id"]
        records = self.fixture.execute(f"SELECT id FROM {provider}_session_record "
                                      f"WHERE {provider}_session_id=? ORDER BY line", (source_id,)).fetchall()
        first, last = records[0][0], records[-1][0]

        def add(suffix, **values):
            return writer_support.insert_row(self.fixture, f"{provider}_session_{suffix}", "fixture", values)

        if provider == "claude":
            add("attachment", record_id=first, hook_name="fixture")
            add("compaction", record_id=first, trigger="manual", preserved_messages=1)
            add("file_history", claude_session_id=source_id, entry_kind="snapshot", message_id="same")
            agent = add("subagent", claude_session_id=source_id, agent_id="worker", run_key="same",
                        returned=1, result_line=1)
            add("subagent_output", subagent_id=agent, output_kind="findings", output_index=0,
                body="journal needle", value_sha256=sha256(b"journal needle").hexdigest(), value_bytes=14)
            add("queue_event", claude_session_id=source_id, operation="enqueue", occurred_at=STAMP,
                source_line=1, byte_start=0, byte_length=1)
            usage = add("token_usage", record_id=first, input_tokens=1, cache_creation_input_tokens=0,
                        cache_read_input_tokens=0, output_tokens=1)
            add("token_iteration", token_usage_id=usage, iteration_index=0, input_tokens=1)
        else:
            add("token_usage", record_id=first, input_tokens=1)
            add("turn", codex_session_id=source_id, turn_id="same", turn_state="completed")
            add("world_state", record_id=first, cwd=self.path("campaign"))
            add("patch", record_id=first, status="completed", changed_path_count=1)
            add("subagent", codex_session_id=source_id, record_id=first, source_line=1, kind="completed")
            compaction = add("compaction", record_id=last, replacement_count=1, summary_message="summary needle")
            add("compaction_message", compaction_id=compaction, message_index=0, role="assistant",
                codex_session_record_id=records[1][0], value_sha256=sha256(b"campaign needle").hexdigest(),
                value_bytes=15)
            search = add("web_search", record_id=first, query="synthetic", result_count=1)
            add("web_search_result", web_search_id=search, result_index=0, title="Synthetic result")
        self.fixture.db.commit()

    def assert_references(self, provider):
        for table, column, parent, parent_column in REFERENCES[provider]:
            parent = campaign_table(parent) if parent in TABLES[provider] else parent
            missing = self.fixture.execute(
                f"SELECT COUNT(*) FROM {campaign_table(table)} c LEFT JOIN {parent} p "
                f"ON p.{parent_column}=c.{column} WHERE c.{column} IS NOT NULL AND p.{parent_column} IS NULL"
            ).fetchone()[0]
            self.assertEqual(missing, 0, (table, column, parent))
        if provider == "codex":
            missing = self.fixture.execute(
                "SELECT COUNT(*) FROM reprose_codex_compaction_message m "
                "LEFT JOIN reprose_codex_record r ON r.id=m.codex_session_record_id "
                "WHERE m.codex_session_record_id IS NOT NULL AND r.id IS NULL").fetchone()[0]
            self.assertEqual(missing, 0)

    def test_complete_provider_closures_keep_every_value_and_unrelated_rows(self):
        for provider in TABLES:
            with self.subTest(provider=provider):
                workers = [self.source(provider, provider + suffix) for suffix in ("-first", "-second")]
                for worker in workers:
                    self.fill_children(worker)
                before = {table: self.rows(table) for table in TABLES[provider]}
                self.assertTrue(all(before.values()), "every declared provider table must be populated")
                self.source(provider, provider + "-ordinary")
                remaining = {table: [row for row in self.rows(table) if row not in before[table]]
                             for table in TABLES[provider]}
                group = self.legacy_group(*workers)
                receipts = self.rows("import_attempt")
                self.migrate()
                for table, rows in before.items():
                    self.assertEqual(self.rows(campaign_table(table)), rows, table)
                    self.assertEqual(self.rows(table), remaining[table], table)
                self.assertEqual(self.rows("import_attempt"), receipts)
                lines = self.fixture.execute(f"SELECT line,COUNT(DISTINCT {provider}_session_id) "
                    f"FROM reprose_{provider}_record GROUP BY line ORDER BY line").fetchall()
                self.assertTrue(lines)
                self.assertTrue(all(count == 2 for _, count in lines))
                self.assertEqual(self.fixture.execute("SELECT COUNT(*) FROM provider_session_member "
                                                     "WHERE group_id=?", (group,)).fetchone()[0], 2)
                self.assert_references(provider)

    def test_preview_changes_no_schema_or_rows_and_repeated_apply_is_no_op(self):
        self.legacy_group(self.source("claude", "preview"))
        before = self.snapshot()
        first = campaign_migration.separate_campaign_storage({"apply": False})
        repeated = campaign_migration.separate_campaign_storage({"apply": False})
        self.assertEqual(first["preview_digest"], repeated["preview_digest"])
        self.assertEqual(self.snapshot(), before)
        self.migrate()
        moved = self.evidence_snapshot()
        self.migrate()
        self.assertEqual(self.evidence_snapshot(), moved)

    def test_wrong_preview_digest_preserves_all_rows(self):
        self.legacy_group(self.source("claude", "wrong-digest"))
        before = self.snapshot()
        with self.assertRaises(KaizenDenied):
            campaign_migration.separate_campaign_storage({"apply": True, "preview_digest": "0" * 64})
        self.assertEqual(self.snapshot(), before)

    def test_preview_refuses_membership_view_that_would_change_during_move(self):
        self.legacy_group(self.source("claude", "view-member"))
        self.fixture.execute("CREATE TABLE test_member_snapshot AS SELECT * FROM provider_session_member")
        self.fixture.execute("DROP TABLE provider_session_member")
        self.fixture.execute("CREATE VIEW provider_session_member AS SELECT m.* FROM test_member_snapshot m "
                             "JOIN claude_agent_sessions s ON s.id=m.claude_session_id")
        self.fixture.db.commit()
        before = self.snapshot()
        with self.assertRaises(KaizenDenied):
            campaign_migration.separate_campaign_storage({"apply": False})
        self.assertEqual(self.snapshot(), before)

    def test_changed_evidence_after_preview_is_refused_without_partial_move(self):
        source = self.source("codex", "stale-preview")
        self.legacy_group(source)
        preview = campaign_migration.separate_campaign_storage({"apply": False})
        part = self.fixture.execute("SELECT id FROM codex_session_record_part ORDER BY id LIMIT 1").fetchone()[0]
        writer_support.update_row(self.fixture, "codex_session_record_part", part, {"tool_name": "changed"})
        self.fixture.db.commit()
        before = self.snapshot()
        with self.assertRaises(KaizenDenied):
            campaign_migration.separate_campaign_storage({"apply": True,
                                                          "preview_digest": preview["preview_digest"]})
        self.assertEqual(self.snapshot(), before)

    def test_caller_transaction_rolls_back_copy_and_delete_failure(self):
        source = self.source("claude", "rollback")
        self.fill_children(source)
        self.legacy_group(source)
        before = self.snapshot()
        execute = self.fixture.execute
        reached_delete = []

        def fail_delete(sql, parameters=()):
            if re.search(r'\bDELETE\s+FROM\s+"?claude_session_', sql, re.I):
                reached_delete.append(sql)
                raise RuntimeError("synthetic relocation failure")
            return execute(sql, parameters)

        with patch.object(self.fixture, "execute", side_effect=fail_delete):
            with self.assertRaisesRegex(RuntimeError, "synthetic relocation failure"):
                self.fixture.write(lambda conn, _attempt: campaign_migration.relocate_sources(
                    conn, "claude", [source["session_id"]]))
        self.assertTrue(reached_delete)
        self.assertEqual(self.snapshot(), before)

    def test_replay_append_and_prefix_conflict_stay_in_campaign_plane(self):
        for provider in TABLES:
            with self.subTest(provider=provider):
                identity = provider + "-append"
                source = self.source(provider, identity)
                self.legacy_group(source)
                self.migrate()
                table = f"reprose_{provider}_record"
                original = self.rows(table)
                payload = {"provider": provider, "by_session_id": source["session_id"]}
                imports.reconcile_sessions(payload)
                self.assertEqual(self.rows(table), original)
                self.assertEqual(self.count(f"{provider}_agent_sessions"), 0)
                self.sources[self.path(identity + ".jsonl")] += encode(message(provider, identity, "appended needle"))
                imports.reconcile_sessions(payload)
                grown = self.rows(table)
                self.assertEqual(len(grown), len(original) + 1)
                self.assertTrue(set(original) <= set(grown))
                self.assertEqual(self.count(f"{provider}_agent_sessions"), 0)
                self.assertEqual(self.count(f"reprose_{provider}_source"), 1)
                prefix = self.member(source)
                self.sources[self.path(identity + ".jsonl")] = self.sources[
                    self.path(identity + ".jsonl")].replace(b"campaign needle", b"modified needle", 1)
                with self.assertRaises(KaizenDenied) as caught:
                    imports.reconcile_sessions(payload)
                self.assertEqual(caught.exception.code, "DENIED_TRANSCRIPT_PREFIX_CHANGED")
                self.assertEqual(self.rows(table), grown)
                self.assertEqual(self.member(source), prefix)
                self.assertEqual(self.count(f"{provider}_agent_sessions"), 0)

    def test_late_grouping_moves_existing_source_and_replays_membership(self):
        for provider in TABLES:
            with self.subTest(provider=provider):
                source = self.source(provider, provider + "-late")
                before = {table: self.rows(table) for table in TABLES[provider]}
                initial = campaign_groups.group_sessions(self.group_payload(source, campaign=provider))
                repeated = campaign_groups.group_sessions(self.group_payload(source, campaign=provider))
                self.assertEqual(initial["group_id"], repeated["group_id"])
                self.assertEqual(repeated["added"], 0)
                for table, rows in before.items():
                    self.assertEqual(self.rows(campaign_table(table)), rows)
                    self.assertEqual(self.rows(table), [])

    def test_explicit_and_automatic_new_workers_never_return_to_normal_tables(self):
        seed = self.source("claude", "seed")
        group = campaign_groups.group_sessions(self.group_payload(seed))["group_id"]
        for provider in TABLES:
            for mode in ("explicit", "automatic"):
                with self.subTest(provider=provider, mode=mode):
                    identity = provider + "-" + mode
                    cwd = self.path("campaign/worker") if mode == "automatic" else None
                    rows = [message(provider, identity, cwd=cwd)]
                    if provider == "codex":
                        rows.insert(0, {"type": "session_meta", "payload": {"id": identity, "cwd": cwd}})
                    path = self.replace(identity + ".jsonl", *rows)
                    payload = {"provider": provider, "source_path": path}
                    if mode == "explicit":
                        payload["group_id"] = group
                    imported = imports.register_session(payload)
                    replay = imports.register_session(payload)
                    self.assertEqual(imported["logical_session_id"], group)
                    self.assertEqual(replay["session_id"], imported["session_id"])
                    self.assertEqual(self.count(f"{provider}_agent_sessions"), 0)

    def test_cross_plane_duplicate_native_identity_refuses_import_and_migration(self):
        for provider in TABLES:
            with self.subTest(provider=provider):
                source = self.source(provider, provider + "-duplicate")
                self.legacy_group(source)
                campaign_schema.ensure_campaign_schema(self.fixture, provider)
                normal, target = f"{provider}_agent_sessions", f"reprose_{provider}_source"
                cursor = self.fixture.execute(f"SELECT * FROM {normal}")
                stored = dict(zip((column[0] for column in cursor.description), cursor.fetchone(), strict=True))
                fields = {key: value for key, value in stored.items() if key not in {
                    "id", "content_hash", "machine_id_hash", "model_execution_id", "creator_kind"}}
                duplicate = writer_support.insert_row(self.fixture, target, "fixture", fields)
                self.assertNotEqual(duplicate, source["session_id"])
                self.fixture.db.commit()
                before = self.rows(normal), self.rows(target)
                with self.assertRaises(KaizenDenied):
                    self.fixture.write(lambda conn, _attempt: campaign_migration.relocate_sources(
                        conn, provider, [source["session_id"]]))
                with self.assertRaises(KaizenDenied):
                    imports.register_session({"provider": provider,
                                              "source_path": self.path(source["native_session_id"] + ".jsonl")})
                self.assertEqual((self.rows(normal), self.rows(target)), before)

    def test_mixed_campaign_reads_keep_source_ids_chronology_and_search_locators(self):
        sources = [self.source(provider, provider + "-read") for provider in TABLES]
        ordinary = self.source("claude", "outside")
        group = self.legacy_group(*sources)
        self.migrate()
        totals = session_reads.check_provider_sessions({"total": True})
        self.assertEqual(totals["transcript_totals"], {"claude": 2, "codex": 1, "all": 3})
        self.assertEqual(totals["totals"], {"claude": 2, "codex": 1, "all": 2})
        recent = session_reads.check_provider_sessions({"list_recent": 10})["recent"]
        self.assertEqual({row["id"] for row in recent}, {group, ordinary["session_id"]})
        detail = session_reads.check_provider_sessions({"by_session_id": group, "timeline": True})["sessions"][0]
        self.assertEqual(detail["transcript_count"], 2)
        for source in sources:
            direct = session_reads.check_provider_sessions({"by_session_id": source["native_session_id"]})["sessions"]
            self.assertEqual(direct[0]["id"], source["session_id"])
            self.assertEqual(direct[0]["logical_session_id"], group)
            lines = [row["line"] for row in detail["timeline"] if row["source_session_id"] == source["session_id"]]
            self.assertTrue(lines)
            self.assertEqual(lines, sorted(lines))
        found = session_reads.search_provider_sessions({"search_text": "campaign needle", "by_session_id": group,
                                                       "limit": 10})["matches"]
        self.assertEqual({row["session_id"] for row in found}, {row["session_id"] for row in sources})
        self.assertTrue(all(row["logical_session_id"] == group and row["record_id"] and row["line"] > 0
                            and row["transcript_path"] for row in found))

    def test_relocated_compaction_and_latest_journal_outputs_remain_searchable(self):
        sources = [self.source(provider, provider + "-supplement") for provider in TABLES]
        for source in sources:
            self.fill_children(source)
        compaction = self.fixture.execute("SELECT id FROM codex_session_compaction").fetchone()[0]
        writer_support.insert_row(self.fixture, "codex_session_compaction_message", "fixture", {
            "compaction_id": compaction, "message_index": 1, "role": "assistant", "value": "replacement needle",
            "value_sha256": sha256(b"replacement needle").hexdigest(), "value_bytes": 18})
        writer_support.update_row(self.fixture, "codex_session_compaction", compaction, {"replacement_count": 2})
        self.fixture.db.commit()
        group = self.legacy_group(*sources)
        self.migrate()
        cases = (("journal needle", "subagent_output", sources[0]),
                 ("summary needle", "compaction_summary", sources[1]),
                 ("replacement needle", "compaction_message", sources[1]))
        for text, kind, source in cases:
            with self.subTest(source_kind=kind):
                found = session_reads.search_provider_sessions({"search_text": text, "by_session_id": group,
                                                               "limit": 10})["matches"]
                self.assertEqual(len(found), 1)
                self.assertEqual((found[0]["source_kind"], found[0]["session_id"]), (kind, source["session_id"]))
                self.assertEqual(found[0]["logical_session_id"], group)
                self.assertTrue(found[0]["source_id"] and found[0]["transcript_path"] and found[0]["line"])

    def test_optional_links_keep_cross_plane_and_unresolved_resolution(self):
        moved, ordinary = self.source("codex", "link-moved"), self.source("codex", "link-ordinary")
        for source in (moved, ordinary):
            self.fill_children(source)
        record_ids = {source["session_id"]: self.fixture.execute(
            "SELECT id FROM codex_session_record WHERE codex_session_id=? AND line=2",
            (source["session_id"],)).fetchone()[0] for source in (moved, ordinary)}
        message_ids = {}
        for source, linked in ((moved, ordinary), (ordinary, moved)):
            row = self.fixture.execute("SELECT m.id,m.compaction_id FROM codex_session_compaction_message m "
                "JOIN codex_session_compaction c ON c.id=m.compaction_id "
                "JOIN codex_session_record r ON r.id=c.record_id WHERE r.codex_session_id=?",
                (source["session_id"],)).fetchone()
            message_ids[source["session_id"]] = row
            writer_support.update_row(self.fixture, "codex_session_compaction_message", row[0],
                                      {"codex_session_record_id": record_ids[linked["session_id"]]})
        compaction = message_ids[moved["session_id"]][1]
        unresolved = writer_support.insert_row(self.fixture, "codex_session_compaction_message", "fixture", {
            "compaction_id": compaction, "message_index": 1, "role": "assistant",
            "codex_session_record_id": "unresolved-source-record", "value": "retained replacement",
            "value_sha256": sha256(b"retained replacement").hexdigest(), "value_bytes": 20})
        writer_support.update_row(self.fixture, "codex_session_compaction", compaction, {"replacement_count": 2})
        self.fixture.db.commit()

        def resolution():
            return self.fixture.execute("SELECT m.id,m.codex_session_record_id,r.id,r.codex_session_id,"
                "r.line,r.content_hash FROM (SELECT * FROM codex_session_compaction_message UNION ALL "
                "SELECT * FROM reprose_codex_compaction_message) m LEFT JOIN "
                "(SELECT * FROM codex_session_record UNION ALL SELECT * FROM reprose_codex_record) r "
                "ON r.id=m.codex_session_record_id ORDER BY m.id").fetchall()

        before = resolution()
        self.assertEqual(sum(row[2] is None for row in before), 1)
        self.legacy_group(moved)
        self.migrate()
        self.assertEqual(resolution(), before)
        self.assertEqual(self.fixture.execute("SELECT codex_session_record_id FROM reprose_codex_compaction_message "
                                              "WHERE id=?", (unresolved,)).fetchone(), ("unresolved-source-record",))
        self.assertEqual((self.count("codex_agent_sessions"), self.count("reprose_codex_source")), (1, 1))
        self.assertEqual((self.count("codex_session_compaction_message"),
                          self.count("reprose_codex_compaction_message")), (1, 2))

    def test_unselected_mandatory_child_cannot_lose_its_moving_parent(self):
        moved, ordinary = self.source("codex", "parent-moved"), self.source("codex", "child-ordinary")
        self.fill_children(ordinary)
        parent = self.fixture.execute("SELECT id FROM codex_session_record WHERE codex_session_id=? AND line=2",
                                      (moved["session_id"],)).fetchone()[0]
        child = self.fixture.execute("SELECT id FROM codex_session_subagent WHERE codex_session_id=?",
                                     (ordinary["session_id"],)).fetchone()[0]
        writer_support.update_row(self.fixture, "codex_session_subagent", child, {"record_id": parent})
        self.fixture.db.commit()
        self.legacy_group(moved)
        before = self.snapshot()
        with self.assertRaises(KaizenDenied):
            self.fixture.write(lambda conn, _attempt: campaign_migration.relocate_sources(
                conn, "codex", [moved["session_id"]]))
        self.assertEqual(self.snapshot(), before)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.session_import.campaign_migration",
                 "kaizen_components.session_import.campaign_schema", "kaizen_components.session_import.imports",
                 "kaizen_components.session_import.campaign_groups", "kaizen_components.session_import.session_reads"],
    "effect": "database",
}
