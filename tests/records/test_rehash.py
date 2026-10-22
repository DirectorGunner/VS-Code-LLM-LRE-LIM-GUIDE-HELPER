"""Scope rehash on a scratch control database under the run's fixture root.

The returns recompute every stored digest. A rehash restamps only the computed columns of the revisions that differ
and its head, lifts a revision table's update trigger only inside its own transaction and restores its exact
definition, rolls back on any fault, lists the approvals it stales without changing them, refuses while a doctrine
publication holds one, lists pending dependents, and cascades to exactly the programs pinning a restamped plan
revision. The scratch database is shaped by the declared schema under its real table and trigger names, because a
rehash reads the trigger's stored definition by name, and every write goes through the shipped write retry and the
sanitizing connection.
"""

import inspect
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from records_fixture import owner_completes, plan_payload, seed_doctrine
from rehash_fixture import (ANSWER_KEYS, COMPUTED, GUARDS, HEADS, NOUNS, RECORD_TABLES, REQUEST, STAMP, ScratchStore,
                            approve)
from kaizen_components import db_schema
from kaizen_components import plan_aggregate_records as plans
from kaizen_components import plan_owned_task_records as tasks
from kaizen_components import program_records
from kaizen_components.adapt import plan_resume, program_resume
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine.publication_journal import advance_publication, begin_publication
from kaizen_components.savmi import help_text, parser
from kaizen_components.scope import plan_qa_records as qa
from kaizen_components.scope import rehash
from kaizen_components.scope import service as scope_service
from kaizen_components.scope.surface import SCOPE
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.scope.program_authoring as scope_program_authoring


class RehashChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture_root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]).resolve()
        cls.temporary = tempfile.TemporaryDirectory(dir=fixture_root, prefix="rehash-")
        cls.root = Path(cls.temporary.name).resolve()
        cls.root.relative_to(fixture_root)
        cls.template = cls.root / "template.db"
        conn = sqlite3.connect(cls.template, isolation_level=None)
        try:
            conn.execute("BEGIN")
            for sql in (*db_schema.DDL, *db_schema.INDEXES):
                conn.execute(sql)
            for table, column, definition in db_schema.ADDITIVE_COLUMNS:
                columns = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
                if columns and column not in columns:
                    conn.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {definition}')
            seed_doctrine(conn.execute)
            conn.execute("COMMIT")
            cursor = conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type='trigger' "
                                  "AND name IN (?,?,?) ORDER BY name", tuple(GUARDS.values()))
            cls.declared_guards = [dict(zip(("type", "name", "tbl_name", "sql"), row, strict=True))
                                   for row in cursor.fetchall()]
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def setUp(self):
        folder = Path(tempfile.mkdtemp(dir=self.root, prefix="case-")).resolve()
        folder.relative_to(self.root)
        self.store = ScratchStore(folder, self.template)
        self.addCleanup(self.store.close)
        self.store.start()
        self.groups = 0

    def rows(self, table):
        return {row["id"]: row for row in self.store.query(f"SELECT * FROM {table}")}

    def rest(self):
        """Every schema line and every row outside the record tables, in any order."""

        kept = [line for line in self.store.dump()
                if not (line.startswith("INSERT INTO ") and line.split()[2].strip('"') in RECORD_TABLES)]
        return sorted(kept)

    def rehash(self, operation):
        """Run one rehash and hold it to its bounds: the guards keep their rows from before it, which are the declared
        ones, only the computed columns of the listed revisions and of the heads it names change, and every other
        row and the files stay."""

        before = {table: self.rows(table) for table in RECORD_TABLES}
        guards, rest, files = self.store.guards(), self.rest(), self.store.listing()
        self.assertEqual(guards, self.declared_guards)
        result = operation()
        self.assertEqual(self.store.guards(), guards)
        restamped, heads = [], set()
        for table in RECORD_TABLES:
            after = self.rows(table)
            self.assertEqual(after.keys(), before[table].keys())
            for row_id, row in after.items():
                changed = {column for column in row if row[column] != before[table][row_id][column]}
                if table in HEADS:
                    self.assertLessEqual(changed, COMPUTED, (table, row_id))
                    restamped += [row_id] if changed else []
                else:
                    self.assertLessEqual(changed, {"content_hash"}, (table, row_id))
                    heads |= {row_id} if changed else set()
        self.assertEqual(sorted(result["restamped_revision_ids"]), sorted(restamped))
        self.assertLessEqual(heads, {result["id"], *result.get("rehashed_program_ids", ())})
        self.assertEqual(self.rest(), rest)
        self.assertEqual(self.store.listing(), files)
        self.assertEqual(set(result) - {"rehashed_program_ids"}, ANSWER_KEYS)
        self.assertTrue(result["content_hash_verified"])
        return result

    def group(self):
        self.groups += 1
        return f"group-rehash-{self.groups}"

    def plan(self, plan_type="plan", group=None):
        return scope_plan_authoring.create_plan({**plan_payload(), **({"plan_group_id": group} if group else {})},
                                                plan_type)

    def revise(self, created, **fields):
        return scope_plan_authoring.revise_plan(created["id"], {"expected_revision_id": created["revision_id"],
                                                                "summary": "Revised summary.", **fields})

    def revision_ids(self, table, column, record_id):
        return [row["id"] for row in self.store.query(
            f"SELECT id FROM {table} WHERE {column}=? ORDER BY revision_number", (record_id,))]

    def two_revisions(self, noun):
        """A record of the noun with two revisions: its id, its revision table, its revision ids in order, its
        rehash and its return."""

        if noun == "program":
            group = self.group()
            self.plan(group=group)
            admitted = self.plan(group=group)["program_admission"]
            program_id = admitted["program_id"]
            scope_program_authoring.revise_program(program_id, {"expected_revision_id": admitted["program_revision_id"],
                                                                "summary": "Revised program."})
            return (program_id, "program_revision", self.revision_ids("program_revision", "program_id", program_id),
                    lambda: rehash.rehash_program(program_id), lambda: program_records.inspect_program(program_id))
        if noun == "task":
            created = self.plan()
            task = plans.inspect_plan(created["id"])["record"]["tasks"][0]
            task_id = task["task_id"]
            scope_task_revision.revise_task(task_id, {"expected_revision_id": task["task_revision_id"],
                                                      "expected_plan_revision_id": created["revision_id"],
                                                      "summary": "Revised task."})
            return (task_id, "task_revision", self.revision_ids("task_revision", "task_id", task_id),
                    lambda: rehash.rehash_task(task_id), lambda: tasks.inspect_task(task_id))
        created = self.plan(noun)
        self.revise(created)
        plan_id = created["id"]
        return (plan_id, "plan_revision", self.revision_ids("plan_revision", "plan_id", plan_id),
                lambda: rehash.rehash_plan(plan_id, noun), lambda: plans.inspect_plan(plan_id, noun))

    def test_returns_verify_authored_records_and_refuse_altered_ones(self):
        for noun in NOUNS:
            with self.subTest(noun=noun):
                _record_id, table, revisions, _rehash, read = self.two_revisions(noun)
                self.assertTrue(read()["content_hash_verified"])
                self.store.alter(table, revisions[0], title="Altered in place")
                self.assertFalse(read()["content_hash_verified"])
                record_id, table, revisions, _rehash, read = self.two_revisions(noun)
                self.store.alter(HEADS[table], record_id, summary="Altered in place")
                self.assertFalse(read()["content_hash_verified"])
                record_id, table, revisions, _rehash, read = self.two_revisions(noun)
                self.store.alter(table, revisions[-1], summary="Altered in place")
                self.store.alter(HEADS[table], record_id, summary="Altered in place")
                self.assertFalse(read()["content_hash_verified"])

    def test_each_noun_restamps_the_altered_revision_and_every_later_one(self):
        for noun in NOUNS:
            with self.subTest(noun=noun):
                record_id, table, revisions, run, read = self.two_revisions(noun)
                self.store.alter(table, revisions[0], title="Altered in place")
                result = self.rehash(run)
                self.assertEqual((result["id"], result["restamped_revision_ids"]), (record_id, revisions))
                self.assertEqual((result["stale_question_ids"], result["pending_dependent_ids"]), ([], []))
                if noun in ("plan", "research"):
                    self.assertEqual(result["rehashed_program_ids"], [])
                current = self.store.query(f"SELECT content_hash FROM {table} WHERE id=?", (revisions[-1],))
                head = self.store.query(f"SELECT content_hash FROM {HEADS[table]} WHERE id=?", (record_id,))
                self.assertEqual(result["content_hash"], current[0]["content_hash"])
                self.assertEqual(result["content_hash"], head[0]["content_hash"])
                self.assertTrue(read()["content_hash_verified"])
                dump = self.store.dump()
                again = self.rehash(run)
                self.assertEqual((again["restamped_revision_ids"], again["content_hash"]),
                                 ([], result["content_hash"]))
                self.assertEqual(self.store.dump(), dump)

    def test_a_restamped_approval_goes_stale_and_a_held_publication_refuses(self):
        created = self.plan()
        revised = self.revise(created)
        task = plans.inspect_plan(created["id"])["record"]["tasks"][0]
        adapt_task_lifecycle.transition_task(task["task_id"], {"expected_revision_id": task["task_revision_id"],
                                                               "expected_plan_revision_id": revised["revision_id"]},
                                             "complete")
        question = approve(created["id"], revised["revision_id"])
        held = self.store.query("SELECT * FROM plan_qa WHERE id=?", (question,))
        request = {"selected_revisions": [], "authorization": held, "expected_heads": {}, "outputs": []}
        journal = self.store.transact(lambda conn: begin_publication(
            conn, request_id=REQUEST, namespace_id="namespace-rehash", request=request, created_at=STAMP))
        self.store.alter("plan_revision", created["revision_id"], title="Altered in place")
        for state in ("prepared", "staged", "promoting", "recoverable"):
            with self.subTest(state=state):
                if journal["state"] != state:
                    journal = self.store.transact(lambda conn: advance_publication(
                        conn, request_id=REQUEST, expected_event_sha256=journal["event_sha256"], state=state,
                        details={}, created_at=STAMP))
                dump = self.store.dump()
                with self.assertRaises(KaizenDenied) as denied:
                    rehash.rehash_plan(created["id"], "plan")
                self.assertEqual(denied.exception.code, "DENIED_REHASH_PUBLICATION_HOLDS_APPROVAL")
                self.assertEqual({key: denied.exception.fields[key] for key in ("request_id", "state", "question_ids")},
                                 {"request_id": REQUEST, "state": state, "question_ids": [question]})
                self.assertIn("required_action", denied.exception.fields)
                self.assertEqual(self.store.dump(), dump)
        self.store.transact(lambda conn: advance_publication(
            conn, request_id=REQUEST, expected_event_sha256=journal["event_sha256"], state="aborted", details={},
            created_at=STAMP))
        questions = self.store.query("SELECT * FROM plan_qa ORDER BY id")
        result = self.rehash(lambda: rehash.rehash_plan(created["id"], "plan"))
        self.assertEqual(self.store.query("SELECT * FROM plan_qa ORDER BY id"), questions)
        self.assertEqual(result["restamped_revision_ids"], [created["revision_id"], revised["revision_id"]])
        self.assertEqual(result["stale_question_ids"], [question])
        complete = {"expected_revision_id": revised["revision_id"]}
        with owner_completes(plan=True):
            with self.assertRaises(KaizenDenied) as denied:
                adapt_plan_lifecycle.transition_plan(created["id"], complete, "complete")
            self.assertEqual(denied.exception.code, "DENIED_COMPLETION_NOT_OWNER_AUTHORIZED")
            self.assertEqual(plans.inspect_plan(created["id"])["record"]["state"], "implemented")
            approve(created["id"], revised["revision_id"])
            self.assertEqual(adapt_plan_lifecycle.transition_plan(created["id"], complete, "complete")["state"],
                             "completed")

    def test_pending_dependents_are_listed_and_finished_ones_keep_their_payloads(self):
        created = self.plan()
        revised = self.revise(created)
        receipt = ("INSERT INTO operation_receipt (request_id,operation,state,result_hash,result_json,created_at,"
                   "updated_at) VALUES (?,?,?,?,?,?,?)")
        packet = ("INSERT INTO subagent_packets (id,created_at,target_id,request_id,packet_type,title,summary,body,"
                  "payload_json,content_hash) VALUES (?,?,?,?,?,?,?,?,?,?)")
        sources = json.dumps({"sources": [revised["content_hash"]]})
        self.store.run(
            (receipt, ("rcp_claimed", "plan revise", "claimed", revised["content_hash"], None, STAMP, STAMP)),
            (receipt, ("rcp_prepared", "plan revise", "prepared", None,
                       json.dumps({"previous_hash": created["content_hash"]}), STAMP, STAMP)),
            (receipt, ("rcp_completed", "plan revise", "completed", revised["content_hash"], None, STAMP, STAMP)),
            (packet, ("pkt_open", STAMP, created["id"], None, "request", "Open", "Open.", "", sources, "0" * 64)),
            (packet, ("pkt_answered", STAMP, created["id"], None, "request", "Answered", "Answered.", "", sources,
                      "0" * 64)),
            (packet, ("pkt_ingest", STAMP, created["id"], "pkt_answered", "ingest", "Ingest", "Ingest.", "", "{}",
                      "0" * 64)),
        )
        self.store.alter("plan_revision", created["revision_id"], title="Altered in place")
        result = self.rehash(lambda: rehash.rehash_plan(created["id"], "plan"))
        self.assertEqual(result["pending_dependent_ids"], ["pkt_open", "rcp_claimed", "rcp_prepared"])

    def test_a_plan_rehash_cascades_to_exactly_the_programs_pinning_a_restamped_revision(self):
        group = self.group()
        first = self.plan(group=group)
        second = self.plan(group=group)
        program_id = second["program_admission"]["program_id"]
        revised = self.revise(first)
        repinned = scope_program_authoring.revise_program(program_id, {
            "expected_revision_id": second["program_admission"]["program_revision_id"],
            "members": [{"plan_id": first["id"], "plan_revision_id": revised["revision_id"]},
                        {"plan_id": second["id"], "plan_revision_id": second["revision_id"]}]})
        asked = qa.add_question(SimpleNamespace(id=program_id, body="Does the program run in this order?",
                                                body_file=None, expected_record_revision_id=repinned["revision_id"]))
        other_group = self.group()
        self.plan(group=other_group)
        other = self.plan(group=other_group)["program_admission"]["program_id"]

        def untouched():
            return (self.store.query("SELECT * FROM programs WHERE id=?", (other,)),
                    self.store.query("SELECT * FROM program_revision WHERE program_id=? ORDER BY id", (other,)),
                    self.store.query("SELECT m.* FROM program_member m JOIN program_revision r "
                                     "ON r.id=m.program_revision_id WHERE r.program_id=? "
                                     "ORDER BY m.program_revision_id,m.execution_order", (other,)))

        kept = untouched()
        self.store.alter("plan_revision", first["revision_id"], title="Altered in place")
        result = self.rehash(lambda: rehash.rehash_plan(first["id"], "plan"))
        self.assertEqual(result["rehashed_program_ids"], [program_id])
        self.assertEqual(result["restamped_revision_ids"],
                         [first["revision_id"], revised["revision_id"],
                          *self.revision_ids("program_revision", "program_id", program_id)])
        self.assertEqual(result["stale_question_ids"], [asked["id"]])
        self.assertEqual(program_resume.resume_program(program_id)["status"], "OK")
        self.assertTrue(program_records.inspect_program(program_id)["content_hash_verified"])
        self.assertTrue(plans.inspect_plan(second["id"])["content_hash_verified"])
        self.assertEqual(untouched(), kept)

    def test_a_task_rehash_leaves_its_plan_resumable_and_its_digest_unchanged(self):
        record_id, table, revisions, run, _read = self.two_revisions("task")
        plan_id = self.store.query("SELECT plan_id FROM tasks WHERE id=?", (record_id,))[0]["plan_id"]
        plan_rows = [self.store.query(f"SELECT * FROM {name} WHERE {column}=? ORDER BY id", (plan_id,))
                     for name, column in (("plans", "id"), ("plan_revision", "plan_id"))]
        self.store.alter(table, revisions[0], title="Altered in place")
        result = self.rehash(run)
        self.assertEqual(result["restamped_revision_ids"], revisions)
        resumed = plan_resume.resume_standalone_plan(plan_id)
        self.assertEqual((resumed["status"], resumed["plan"]["content_hash"]),
                         ("OK", plan_rows[0][0]["content_hash"]))
        self.assertEqual(resumed["current"]["task_revision"]["content_hash"], result["content_hash"])
        self.assertEqual([self.store.query(f"SELECT * FROM {name} WHERE {column}=? ORDER BY id", (plan_id,))
                          for name, column in (("plans", "id"), ("plan_revision", "plan_id"))], plan_rows)

    def test_a_fault_after_the_guard_is_lifted_rolls_every_row_and_guard_back(self):
        _record_id, table, revisions, run, _read = self.two_revisions("plan")
        self.store.alter(table, revisions[0], title="Altered in place")
        dump = self.store.dump()
        for after in ("DROP TRIGGER", "UPDATE plan_revision SET", "CREATE TRIGGER", "UPDATE plans SET"):
            with self.subTest(after=after):
                def fault(_conn, sql, after=after):
                    if sql.startswith(after):
                        raise RuntimeError(f"injected fault after {after}")

                self.store.hook = fault
                try:
                    with self.assertRaises(RuntimeError) as raised:
                        run()
                finally:
                    self.store.hook = None
                self.assertEqual(str(raised.exception), f"injected fault after {after}")
                self.assertEqual(self.store.dump(), dump)
                self.assertEqual(self.store.guards(), self.declared_guards)
        self.assertEqual(self.rehash(run)["restamped_revision_ids"], revisions)

    def test_a_change_beside_the_digests_or_to_the_guard_aborts_the_rehash(self):
        _record_id, table, revisions, run, _read = self.two_revisions("plan")
        self.store.alter(table, revisions[0], title="Altered in place")
        dump = self.store.dump()

        def widen(conn, sql):
            if sql.startswith("UPDATE plan_revision SET") and not widen.done:
                widen.done = True
                conn.execute("UPDATE plan_revision SET summary='Changed beside the digest' WHERE id=?",
                             (revisions[0],))

        def rewrite(conn, sql):
            if sql.startswith("CREATE TRIGGER"):
                definition = conn.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",
                                          (GUARDS[table],)).fetchone()[0]
                conn.execute(f'DROP TRIGGER "{GUARDS[table]}"')
                conn.execute(definition.replace("append-only", "append-only, rewritten"))

        widen.done = False
        for hook, code, fields in ((widen, "DENIED_REHASH_ROW_CHANGED",
                                    {"table": table, "id": revisions[0], "columns": ["summary"]}),
                                   (rewrite, "DENIED_REHASH_GUARD_CHANGED",
                                    {"table": table, "trigger": GUARDS[table]})):
            with self.subTest(code=code):
                self.store.hook = hook
                try:
                    with self.assertRaises(KaizenDenied) as denied:
                        run()
                finally:
                    self.store.hook = None
                self.assertEqual(denied.exception.code, code)
                self.assertEqual({key: denied.exception.fields[key] for key in fields}, fields)
                self.assertIn("required_action", denied.exception.fields)
                self.assertEqual(self.store.dump(), dump)
                self.assertEqual(self.store.guards(), self.declared_guards)
        definition = self.declared_guards[[guard["name"] for guard in self.declared_guards].index(GUARDS[table])]
        self.store.run((f'DROP TRIGGER "{GUARDS[table]}"', ()))
        lifted = self.store.dump()
        with self.assertRaises(KaizenDenied) as denied:
            run()
        self.assertEqual((denied.exception.code, denied.exception.fields["trigger"]),
                         ("DENIED_REHASH_GUARD_MISSING", GUARDS[table]))
        self.assertEqual(self.store.dump(), lifted)
        self.store.run((definition["sql"], ()))
        self.assertEqual(self.rehash(run)["restamped_revision_ids"], revisions)

    def test_the_leaves_take_an_id_and_admit_only_their_own_record_type(self):
        self.assertEqual(rehash.__all__, ["rehash_plan", "rehash_program", "rehash_task"])
        self.assertEqual({name: list(inspect.signature(getattr(rehash, name)).parameters) for name in rehash.__all__},
                         {"rehash_plan": ["plan_id", "plan_type"], "rehash_program": ["program_id"],
                          "rehash_task": ["task_id"]})
        records = {noun: self.two_revisions(noun)[0] for noun in NOUNS}
        for area in NOUNS:
            with self.subTest(area=area):
                self.assertEqual((SCOPE[area]["rehash"].flags, SCOPE[area]["rehash"].effect),
                                 (("--id",), f"effect.{area}.rehash"))
                invocation = parser.parse(["scope", area, "rehash", "--id", records[area]])
                result = scope_service.execute(invocation.leaf, invocation.options)
                self.assertEqual((result["status"], result["id"], result["restamped_revision_ids"]),
                                 ("OK", records[area], []))
                self.assertIn(f"kaizen.py scope {area} rehash --id", help_text.render_leaf("scope", area, "rehash"))
        for area, other in (("plan", "research"), ("research", "plan")):
            invocation = parser.parse(["scope", area, "rehash", "--id", records[other]])
            with self.assertRaises(KaizenDenied) as denied:
                scope_service.execute(invocation.leaf, invocation.options)
            self.assertEqual((denied.exception.code, denied.exception.fields["expected"]), ("DENIED_RECORD_TYPE", area))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.planning_digests",
        "kaizen_components.scope.rehash",
        "kaizen_components.program_records",
        "kaizen_components.plan_aggregate_records",
        "kaizen_components.plan_owned_task_records",
        "kaizen_components.scope.service",
        "kaizen_components.scope.surface",
        "kaizen_components.scope.languages.english.english_selectors_areas",
        "kaizen_components.scope.languages.english.english_selectors_verbs",
        "kaizen_components.scope.languages.english.english_selectors_arguments",
        "kaizen_components.scope.languages.english.english_effects",
        "kaizen_components.adapt.plan_resume",
        "kaizen_components.adapt.program_resume",
        "kaizen_components.adapt.completion_authority",
        "kaizen_components.scope.plan_qa_records",
    ],
    "effect": "database",
}


if __name__ == "__main__":
    unittest.main(verbosity=2)
