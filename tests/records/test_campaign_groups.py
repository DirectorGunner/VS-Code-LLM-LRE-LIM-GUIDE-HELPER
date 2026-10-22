"""Campaign grouping over immutable synthetic provider transcripts and real test-table DDL."""

from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from import_fixture import ImportCase
from kaizen_components.denials import KaizenDenied
from kaizen_components.session_import import campaign_groups, group_reads, group_schema, imports, session_reads
from kaizen_components.session_import.schema import SESSION_IMPORT_TABLES
from kaizen_components.session_import.storage import TABLE_MAP, resolve_source, source_sql


def message(identity, text="retained needle", ordinal=0):
    return {"type": "user", "sessionId": identity, "uuid": f"{identity}-{ordinal}",
            "timestamp": "2026-09-18T00:00:00Z", "message": {"content": text}}


class CampaignGroupChecks(ImportCase):
    def setUp(self):
        super().setUp()
        execute = self.fixture.execute

        def metadata_execute(sql, parameters=()):
            if "sqlite_master" in sql:
                parameters = tuple("test_" + value if isinstance(value, str) and value in self.fixture.names
                                   and not value.startswith("test_") else value for value in parameters)
            return execute(sql, parameters)

        self.fixture.execute = metadata_execute
        self.enterContext(patch.object(campaign_groups, "write_tx", self.fixture.write))
        self.enterContext(patch.object(campaign_groups, "read_retry", side_effect=lambda fn: fn(self.fixture)))

    def source(self, identity, provider="claude", text="retained needle", records=1):
        if provider == "claude":
            return self.register(provider, identity + ".jsonl",
                                 *(message(identity, text, index) for index in range(records)))
        return self.register(provider, identity + ".jsonl",
            {"type": "session_meta", "timestamp": "2026-09-18T00:00:00Z", "payload": {"id": identity}},
            {"type": "response_item", "timestamp": "2026-09-18T00:00:01Z", "payload": {
                "type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}})

    def member(self, saved):
        provider = saved["provider"]
        row = resolve_source(self.fixture, provider, saved["native_session_id"]).row
        size, digest = row["verified_prefix_bytes"], row["verified_prefix_sha256"]
        return {"provider": provider, "native_session_id": saved["native_session_id"],
                "verified_prefix_bytes": size, "verified_prefix_sha256": digest}

    def payload(self, *sources, campaign="campaign", apply=True):
        return {"campaign_path": self.path(campaign), "title": "Synthetic campaign",
                "evidence_ref": self.path("receipt.json") + "#campaign=" + campaign,
                "members": [self.member(source) for source in sources], "apply": apply}

    def group(self, *sources, campaign="campaign"):
        return campaign_groups.group_sessions(self.payload(*sources, campaign=campaign))

    def provider_snapshot(self):
        excluded = {*group_schema.GROUP_TABLES, *TABLE_MAP.values(), "reprose_storage_move"}
        return {table: self.fixture.execute(
                    f"SELECT * FROM {source_sql(self.fixture, table) if table in TABLE_MAP else table} ORDER BY id").fetchall()
                for table in SESSION_IMPORT_TABLES if table not in excluded}

    def source_row(self, saved, columns):
        source = source_sql(self.fixture, saved["provider"] + "_agent_sessions")
        return self.fixture.execute(f"SELECT {columns} FROM {source} WHERE id=?", (saved["session_id"],)).fetchone()

    def totals(self, **filters):
        return session_reads.check_provider_sessions({"total": True, **filters})

    def detail(self, group_id, **filters):
        return session_reads.check_provider_sessions({"by_session_id": group_id, **filters})["sessions"]

    def test_preview_does_not_create_tables_or_change_any_provider_row(self):
        source = self.source("preview")
        for table in reversed(group_schema.GROUP_TABLES):
            self.fixture.execute(f"DROP TABLE {table}")
        self.fixture.db.commit()
        before = self.provider_snapshot()
        changes = self.fixture.db.total_changes
        result = campaign_groups.group_sessions(self.payload(source, apply=False))
        self.assertFalse(result["applied"])
        self.assertFalse(result["created"])
        self.assertEqual(result["would_add"], 1)
        self.assertIsNone(result["group_id"])
        self.assertFalse(group_schema.groups_present(self.fixture))
        self.assertEqual(self.fixture.db.total_changes, changes)
        self.assertEqual(self.provider_snapshot(), before)

    def test_apply_and_replay_preserve_all_original_rows(self):
        first, second = self.source("first"), self.source("second", "codex")
        before = self.provider_snapshot()
        initial = self.group(first, second)
        stored = {table: self.fixture.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                  for table in group_schema.GROUP_TABLES}
        repeated = self.group(first, second)
        self.assertEqual(initial["group_id"], repeated["group_id"])
        self.assertEqual(initial["added"], 2)
        self.assertEqual(repeated["added"], 0)
        self.assertEqual(repeated["already_grouped"], 2)
        self.assertFalse(repeated["created"])
        self.assertEqual(self.provider_snapshot(), before)
        for provider in ("claude", "codex"):
            self.assertEqual(self.count(provider + "_agent_sessions"), 0)
            self.assertEqual(self.count(TABLE_MAP[provider + "_agent_sessions"]), 1)
        for table, held in stored.items():
            self.assertEqual(self.fixture.execute(f"SELECT * FROM {table} ORDER BY id").fetchall(), held)

    def test_apply_creates_missing_group_tables_without_changing_provider_evidence(self):
        source = self.source("first")
        for table in reversed(group_schema.GROUP_TABLES):
            self.fixture.execute(f"DROP TABLE {table}")
        self.fixture.db.commit()
        before = self.provider_snapshot()
        result = self.group(source)
        self.assertTrue(result["created"])
        self.assertTrue(group_schema.groups_present(self.fixture))
        self.assertEqual(self.provider_snapshot(), before)
        names = [row[0] for row in self.fixture.db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        self.assertTrue(all(name.startswith(("test_", "sqlite_")) for name in names))

    def test_existing_group_can_add_verified_members(self):
        first, second = self.source("first"), self.source("second")
        initial = self.group(first)
        extended = self.group(first, second)
        self.assertEqual(extended["group_id"], initial["group_id"])
        self.assertEqual((extended["added"], extended["already_grouped"]), (1, 1))
        self.assertEqual(self.count("provider_session_member"), 2)

    def test_direct_counts_timelines_and_drift_preserve_moved_source_identity(self):
        sources = [self.source("claude-worker", records=2), self.source("codex-worker", "codex")]
        before = {saved["session_id"]: self.detail(saved["session_id"], timeline=True)[0] for saved in sources}
        group = self.group(*sources)["group_id"]
        for saved in sources:
            with self.subTest(provider=saved["provider"]):
                by_id = self.detail(saved["session_id"], timeline=True)[0]
                by_native = self.detail(saved["native_session_id"], timeline=True)[0]
                self.assertEqual(by_id, by_native)
                expected = {**before[saved["session_id"]], "logical_session_id": group, "campaign_group_id": group}
                self.assertEqual(by_id, expected)
                self.assertEqual(self.count(saved["provider"] + "_agent_sessions"), 0)
        with patch.object(session_reads, "_current_length", side_effect=lambda path: len(self.sources[path]) + 7):
            drift = session_reads.check_provider_sessions({"drift": True})["drift"]
        self.assertEqual({row["id"] for row in drift["grown"]}, set(before))
        self.assertTrue(all(row["grown_bytes"] == 7 for row in drift["grown"]))

    def test_relocation_failure_rolls_back_both_providers_and_memberships(self):
        sources = [self.source("claude-worker"), self.source("codex-worker", "codex")]
        before = self.provider_snapshot()
        relocate = campaign_groups.relocate_sources

        def fail_after_move(conn, provider, source_ids):
            result = relocate(conn, provider, source_ids)
            if provider == "codex":
                raise RuntimeError("synthetic relocation interruption")
            return result

        with patch.object(campaign_groups, "relocate_sources", side_effect=fail_after_move):
            with self.assertRaisesRegex(RuntimeError, "synthetic relocation interruption"):
                self.group(*sources)
        self.assertEqual(self.provider_snapshot(), before)
        self.assertEqual(self.count("provider_session_group"), 0)
        self.assertEqual(self.count("provider_session_member"), 0)
        for provider in ("claude", "codex"):
            self.assertEqual(self.count(provider + "_agent_sessions"), 1)
            self.assertEqual(self.count(TABLE_MAP[provider + "_agent_sessions"]), 0)

    def test_replay_moves_an_existing_member_from_ordinary_storage(self):
        saved = self.source("held-worker")
        with patch.object(campaign_groups, "relocate_sources", return_value={}):
            group = self.group(saved)["group_id"]
        self.assertEqual(self.count("claude_agent_sessions"), 1)
        before = self.provider_snapshot()
        replay = imports.register_session({"provider": "claude", "source_path": self.path("held-worker.jsonl")})
        self.assertEqual((replay["session_id"], replay["logical_session_id"]), (saved["session_id"], group))
        self.assertEqual(self.count("claude_agent_sessions"), 0)
        self.assertEqual(self.count(TABLE_MAP["claude_agent_sessions"]), 1)
        self.assertEqual(self.count("provider_session_member"), 1)
        after = self.provider_snapshot()
        for table in TABLE_MAP:
            self.assertEqual(after[table], before[table])

    def test_prefix_conflict_rolls_back_group_creation(self):
        first, second = self.source("first"), self.source("second")
        payload = self.payload(first, second)
        payload["members"][1]["verified_prefix_sha256"] = "0" * 64
        before = self.provider_snapshot()
        with self.assertRaises(KaizenDenied):
            campaign_groups.group_sessions(payload)
        self.assertEqual(self.count("provider_session_group"), 0)
        self.assertEqual(self.count("provider_session_member"), 0)
        self.assertEqual(self.provider_snapshot(), before)

    def test_conflicting_membership_cannot_partially_add_new_campaign(self):
        first, second = self.source("first"), self.source("second")
        self.group(first)
        before = self.provider_snapshot()
        with self.assertRaises(KaizenDenied):
            self.group(second, first, campaign="other-campaign")
        self.assertEqual(self.count("provider_session_group"), 1)
        self.assertEqual(self.count("provider_session_member"), 1)
        self.assertEqual(self.provider_snapshot(), before)

    def test_campaign_restarts_extend_one_group_and_other_campaigns_stay_separate(self):
        first, second = self.source("first"), self.source("second")
        a, b = self.group(first), self.group(second)
        self.assertEqual(a["group_id"], b["group_id"])
        self.assertEqual(self.totals()["totals"]["all"], 1)
        c = self.group(self.source("third"), campaign="other-campaign")
        self.assertNotEqual(a["group_id"], c["group_id"])
        self.assertEqual(self.totals()["totals"]["all"], 2)
        self.assertEqual(self.count("provider_session_group"), 2)

    def test_changed_campaign_evidence_is_a_conflict(self):
        first = self.source("first")
        self.group(first)
        payload = self.payload(first)
        payload["evidence_ref"] += "-different"
        with self.assertRaises(KaizenDenied):
            campaign_groups.group_sessions(payload)
        self.assertEqual(self.count("provider_session_group"), 1)

    def test_cross_provider_group_counts_once_globally(self):
        a, b, c = self.source("a"), self.source("b"), self.source("c", "codex")
        self.source("ungrouped")
        self.group(a, b, c)
        result = self.totals()
        self.assertEqual(result["transcript_totals"], {"claude": 3, "codex": 1, "all": 4})
        self.assertEqual(result["totals"], {"claude": 2, "codex": 1, "all": 2})
        self.assertEqual(self.totals(provider="claude")["totals"], {"claude": 2, "all": 2})
        self.assertEqual(self.totals(provider="codex")["totals"], {"codex": 1, "all": 1})

    def test_logical_group_state_partitions_totals_details_and_search(self):
        a, b = self.source("active"), self.source("sealed", "codex")
        self.fixture.execute("UPDATE codex_agent_sessions SET state='sealed' WHERE id=?", (b["session_id"],))
        self.fixture.db.commit()
        group = self.group(a, b)["group_id"]
        active = self.detail(group, in_state="active", timeline=True)[0]
        self.assertEqual((active["provider"], active["state"], active["transcript_count"]), ("mixed", "active", 2))
        self.assertEqual({row["provider"] for row in active["timeline"]}, {"claude", "codex"})
        self.assertEqual(self.detail(group, in_state="sealed"), [])
        self.assertEqual(self.detail(group, provider="claude", in_state="sealed"), [])
        codex = self.detail(group, provider="codex", in_state="active")[0]
        self.assertEqual((codex["provider"], codex["state"], codex["transcript_count"]), ("codex", "active", 1))
        self.assertEqual(self.totals(in_state="sealed")["totals"], {"claude": 0, "codex": 0, "all": 0})
        self.assertEqual(self.totals(in_state="active")["totals"], {"claude": 1, "codex": 1, "all": 1})
        found = session_reads.search_provider_sessions({"search_text": "needle", "by_session_id": group,
                                                       "state": "active"})["matches"]
        self.assertEqual({row["provider"] for row in found}, {"claude", "codex"})
        sealed = session_reads.search_provider_sessions({"search_text": "needle", "by_session_id": group,
                                                        "state": "sealed"})
        self.assertEqual(sealed["matches"], [])

    def test_recent_listing_replaces_worker_rows_with_one_group(self):
        a, b, c = self.source("a"), self.source("b"), self.source("c", "codex")
        held = self.group(a, b, c)["group_id"]
        recent = session_reads.check_provider_sessions({"list_recent": 10})["recent"]
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["id"], held)
        self.assertEqual(recent[0]["kind"], "campaign")
        self.assertEqual(recent[0]["transcript_count"], 3)

    def test_group_search_is_bounded_and_preserves_each_source_locator(self):
        a, b = self.source("a"), self.source("b", "codex")
        self.source("outside")
        group = self.group(a, b)["group_id"]
        found = session_reads.search_provider_sessions({"search_text": "retained needle", "by_session_id": group,
                                                       "limit": 10})["matches"]
        self.assertEqual({row["session_id"] for row in found}, {a["session_id"], b["session_id"]})
        self.assertTrue(all(row["logical_session_id"] == group and row["campaign_group_id"] == group for row in found))
        self.assertTrue(all(row["transcript_path"] and row["record_id"] and row["line"] > 0 for row in found))
        self.assertEqual(session_reads.search_provider_sessions({"search_text": "retained needle",
                         "by_session_id": group, "limit": 1})["count"], 1)
        native = self.detail(a["native_session_id"])[0]
        self.assertEqual(native["id"], a["session_id"])
        self.assertEqual(native["logical_session_id"], group)

    def test_group_timeline_and_member_lists_enforce_global_bounds(self):
        sources = [self.source("large", records=group_reads.TIMELINE_LIMIT + 1)]
        sources.extend(self.source(f"worker-{index}") for index in range(group_reads.MEMBER_LIMIT))
        group = self.group(*sources)["group_id"]
        found = self.detail(group, timeline=True)[0]
        self.assertEqual(len(found["timeline"]), group_reads.TIMELINE_LIMIT)
        self.assertTrue(found["timeline_truncated"])
        self.assertEqual(len(found["members"]), group_reads.MEMBER_LIMIT)
        self.assertTrue(found["members_truncated"])
        self.assertTrue(all(row["source_session_id"] in {source["session_id"] for source in sources}
                            for row in found["timeline"]))

    def test_register_can_attach_and_replay_a_new_source(self):
        held = self.group(self.source("first"))["group_id"]
        path = self.replace("attached.jsonl", message("attached"))
        payload = {"provider": "claude", "source_path": path, "group_id": held}
        first, replay = imports.register_session(payload), imports.register_session(payload)
        self.assertEqual(first["logical_session_id"], held)
        self.assertEqual(replay["session_id"], first["session_id"])
        self.assertEqual(self.count("provider_session_member"), 2)
        self.assertEqual(self.totals()["totals"]["all"], 1)

    def test_explicit_group_assignment_overrides_automatic_cwd_for_a_new_source(self):
        inferred = self.group(self.source("inferred-seed"))["group_id"]
        explicit = self.group(self.source("explicit-seed"), campaign="explicit-campaign")["group_id"]
        path = self.replace("assigned.jsonl", {
            **message("assigned"), "cwd": self.path("campaign/shards/worker")})
        saved = imports.register_session({"provider": "claude", "source_path": path, "group_id": explicit})
        self.assertEqual(saved["logical_session_id"], explicit)
        self.assertNotEqual(saved["logical_session_id"], inferred)
        self.assertEqual(self.count("provider_session_member"), 3)

    def test_explicit_assignment_cannot_move_an_existing_member(self):
        original = self.group(self.source("original-seed"))["group_id"]
        other = self.group(self.source("other-seed"), campaign="other-campaign")["group_id"]
        first = {**message("held"), "cwd": self.path("campaign/shards/worker")}
        saved = self.register("claude", "held.jsonl", first)
        path = self.replace("held.jsonl", first, {**message("held", ordinal=1), "cwd": self.path("campaign")})
        with self.assertRaises(KaizenDenied):
            imports.register_session({"provider": "claude", "source_path": path, "group_id": other})
        member = self.fixture.execute(
            "SELECT group_id FROM provider_session_member WHERE claude_session_id=?", (saved["session_id"],)).fetchone()
        self.assertEqual(member[0], original)
        self.assertEqual(self.source_row(saved, "record_count")[0], 1)

    def test_automatic_attachment_uses_both_provider_cwds_without_opening_campaign_files(self):
        held = self.group(self.source("seed"))["group_id"]
        cwd = self.path("campaign/shards/worker-1")
        self.assertFalse(Path(cwd).exists())
        claude_row = {**message("claude-auto"), "cwd": cwd}
        codex_row = {"type": "session_meta", "timestamp": "2026-09-18T00:00:00Z",
                     "payload": {"id": "codex-auto", "cwd": cwd}}
        with patch.object(Path, "open", side_effect=AssertionError("campaign files must not be opened")):
            claude = self.register("claude", "claude-auto.jsonl", claude_row)
            codex = self.register("codex", "codex-auto.jsonl", codex_row)
        self.assertEqual(claude["logical_session_id"], held)
        self.assertEqual(codex["logical_session_id"], held)
        self.assertEqual(self.count("provider_session_member"), 3)
        self.assertEqual(self.totals()["totals"]["all"], 1)

    def test_automatic_attachment_chooses_the_most_specific_known_campaign(self):
        outer = self.group(self.source("outer-seed"))["group_id"]
        inner = self.group(self.source("inner-seed"), campaign="campaign/nested")["group_id"]
        nested = self.register("claude", "nested.jsonl", {
            **message("nested"), "cwd": self.path("campaign/nested/shards/worker")})
        sibling = self.register("claude", "sibling.jsonl", {
            **message("sibling"), "cwd": self.path("campaign/nested-other")})
        self.assertEqual(nested["logical_session_id"], inner)
        self.assertEqual(sibling["logical_session_id"], outer)

    def test_unknown_or_relative_cwd_preserves_an_ungrouped_transcript(self):
        self.group(self.source("seed"))
        for index, cwd in enumerate((self.path("campaign-other"), "campaign/shards/worker")):
            with self.subTest(cwd=cwd):
                saved = self.register("claude", f"unknown-{index}.jsonl", {
                    **message(f"unknown-{index}"), "cwd": cwd})
                self.assertEqual(saved["status"], "OK")
                self.assertNotIn("logical_session_id", saved)
                self.assertEqual(self.fixture.execute(
                    "SELECT COUNT(*) FROM provider_session_member WHERE claude_session_id=?",
                    (saved["session_id"],)).fetchone()[0], 0)

    def test_conflicting_or_partially_unmatched_cwds_remain_explicitly_unassigned(self):
        self.group(self.source("first-seed"))
        self.group(self.source("second-seed"), campaign="other-campaign")
        for index, second in enumerate(("other-campaign", "unknown-campaign")):
            with self.subTest(second=second):
                identity = f"ambiguous-{index}"
                saved = self.register("claude", identity + ".jsonl",
                    {**message(identity, ordinal=0), "cwd": self.path("campaign/shards/first")},
                    {**message(identity, ordinal=1), "cwd": self.path(second + "/shards/second")})
                self.assertEqual(saved["status"], "OK")
                self.assertEqual(saved["campaign_grouping"], {
                    "status": "unassigned", "reason": "multiple_or_unmatched_source_directories"})
                self.assertNotIn("logical_session_id", saved)
                self.assertEqual(self.fixture.execute(
                    "SELECT COUNT(*) FROM provider_session_member WHERE claude_session_id=?",
                    (saved["session_id"],)).fetchone()[0], 0)
        self.assertEqual(self.count("claude_agent_sessions"), 2)
        self.assertEqual(self.count(TABLE_MAP["claude_agent_sessions"]), 2)
        self.assertEqual(self.count("provider_session_member"), 2)

    def test_multiple_worker_directories_within_one_campaign_attach_once(self):
        held = self.group(self.source("seed"))["group_id"]
        saved = self.register("claude", "worker.jsonl",
            {**message("worker", ordinal=0), "cwd": self.path("campaign/shards/first")},
            {**message("worker", ordinal=1), "cwd": self.path("campaign/process-scratch/second")})
        self.assertEqual(saved["logical_session_id"], held)
        self.assertEqual(self.count("provider_session_member"), 2)

    def test_appending_source_preserves_existing_campaign_membership(self):
        held = self.group(self.source("seed"))["group_id"]
        self.group(self.source("other-seed"), campaign="other-campaign")
        first = {**message("worker", ordinal=0), "cwd": self.path("campaign/shards/worker")}
        saved = self.register("claude", "worker.jsonl", first)
        path = self.replace("worker.jsonl", first, {
            **message("worker", ordinal=1), "cwd": self.path("other-campaign")})
        appended = imports.register_session({"provider": "claude", "source_path": path})
        self.assertEqual(saved["logical_session_id"], held)
        self.assertEqual(appended["logical_session_id"], held)
        self.assertEqual(self.count("provider_session_member"), 3)
        self.assertEqual(self.source_row(saved, "record_count")[0], 2)

    def test_reconcile_attaches_a_registered_worker_after_campaign_becomes_known(self):
        first = {**message("worker", ordinal=0), "cwd": self.path("campaign/shards/worker")}
        saved = self.register("claude", "worker.jsonl", first)
        self.assertNotIn("logical_session_id", saved)
        held = self.group(self.source("seed"))["group_id"]
        self.replace("worker.jsonl", first, {
            **message("worker", ordinal=1), "cwd": self.path("campaign/shards/worker")})
        result = imports.reconcile_sessions({"provider": "claude", "by_session_id": saved["session_id"]})
        self.assertEqual(result["reconciled"], 1)
        self.assertEqual(result["sessions"][0]["logical_session_id"], held)
        self.assertEqual(self.count("provider_session_member"), 2)
        self.assertEqual(self.totals()["totals"]["all"], 1)

    def test_group_timeline_preserves_source_order_and_original_regressing_timestamps(self):
        first = message("clock", ordinal=0)
        first["timestamp"] = "2026-09-18T00:03:00Z"
        second = message("clock", ordinal=1)
        second["timestamp"] = "2026-09-18T00:01:00Z"
        third = message("clock", ordinal=2)
        third.pop("timestamp")
        source = self.register("claude", "clock.jsonl", first, second, third)
        held = self.group(source, self.source("other", "codex"))["group_id"]
        timeline = self.detail(held, timeline=True)[0]["timeline"]
        own = [row for row in timeline if row["source_session_id"] == source["session_id"]]
        self.assertEqual([row["line"] for row in own], [1, 2, 3])
        stored = self.fixture.execute(
            f"SELECT occurred_at FROM {source_sql(self.fixture, 'claude_session_record')} "
            "WHERE claude_session_id=? ORDER BY line",
            (source["session_id"],)).fetchall()
        self.assertEqual([row["occurred_at"] for row in own], [row[0] for row in stored])
        self.assertTrue(all("sort_at" not in row for row in timeline))

    def test_unknown_attach_rolls_back_source_and_records_but_audits_failure(self):
        path = self.replace("unknown.jsonl", message("unknown"))
        with self.assertRaises(KaizenDenied):
            imports.register_session({"provider": "claude", "source_path": path, "group_id": "missing-group"})
        self.assertEqual(self.count("claude_agent_sessions"), 0)
        self.assertEqual(self.count("claude_session_record"), 0)
        self.assertEqual(self.count("provider_session_member"), 0)
        self.assertEqual(self.fixture.execute("SELECT state FROM import_attempt").fetchall(), [("failed",)])

    def test_malformed_contracts_fail_without_writes(self):
        source = self.source("first")
        valid = self.payload(source)
        mutations = [("campaign_path", "relative/campaign"), ("title", ""), ("members", []),
                     ("members", [valid["members"][0], valid["members"][0]]), ("members", [None]),
                     ("apply", "yes"), ("unexpected", True)]
        before = self.provider_snapshot()
        for field, value in mutations:
            with self.subTest(field=field, value=value):
                payload = {**valid, field: value}
                with self.assertRaises(KaizenDenied):
                    campaign_groups.group_sessions(payload)
        for field, value in (("provider", "other"), ("verified_prefix_bytes", True),
                             ("verified_prefix_sha256", "x" * 64), ("native_session_id", "")):
            with self.subTest(member_field=field):
                payload = deepcopy(valid)
                payload["members"][0][field] = value
                with self.assertRaises(KaizenDenied):
                    campaign_groups.group_sessions(payload)
        self.assertEqual(self.count("provider_session_group"), 0)
        self.assertEqual(self.provider_snapshot(), before)

    def test_real_group_schema_rejects_divergent_columns_before_write(self):
        source = self.source("first")
        self.fixture.execute("ALTER TABLE provider_session_group RENAME COLUMN campaign_path TO unexpected_key")
        self.fixture.db.commit()
        with self.assertRaises(KaizenDenied) as denied:
            self.group(source)
        self.assertEqual(denied.exception.code, "DENIED_SCHEMA_STATUS")
        self.assertEqual(self.count("provider_session_group"), 0)
        self.assertEqual(self.count("provider_session_member"), 0)
        names = [row[0] for row in self.fixture.db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        self.assertTrue(all(name.startswith(("test_", "sqlite_")) for name in names))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "database",
    "subjects": [
        "kaizen_components.session_import.campaign_groups",
        "kaizen_components.session_import.group_reads",
        "kaizen_components.session_import.group_schema",
        "kaizen_components.session_import.imports",
        "kaizen_components.session_import.schema",
        "kaizen_components.session_import.session_reads",
        "kaizen_components.session_import.storage",
    ],
}
