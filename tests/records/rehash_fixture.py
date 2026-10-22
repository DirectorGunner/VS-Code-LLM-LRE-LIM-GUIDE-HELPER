"""The scratch control database the rehash tests run on, and the names they share.

The scratch database is shaped by the declared schema under its real table and trigger names, because a rehash reads
the trigger's stored definition by name. Every store access of the modules a rehash reaches is replaced by the shipped
write retry and the sanitizing connection on it, and every opener of the real control database refuses.
"""

from contextlib import ExitStack
import os
import shutil
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

from kaizen_components import db, paths, planning_support
from kaizen_components import plan_aggregate_records as plans
from kaizen_components import plan_owned_task_records as tasks
from kaizen_components import program_records
from kaizen_components.adapt import plan_resume, program_resume
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
from kaizen_components.database_lifecycle import queries_and_integrity, schema_connections
from kaizen_components.database_lifecycle.write_sanitization import SanitizingConnection
from kaizen_components.db_retry import with_retry
from kaizen_components.scope import plan_qa_records as qa
from kaizen_components.scope import rehash
import kaizen_components.scope.plan_authoring as scope_plan_authoring
import kaizen_components.scope.program_authoring as scope_program_authoring
import kaizen_components.scope.task_creation as scope_task_creation


# The update trigger guarding each revision table, and each revision table's head table.
GUARDS = {"program_revision": "trg_program_revision_no_update", "plan_revision": "trg_plan_revision_no_update",
          "task_revision": "trg_task_revision_no_update"}
HEADS = {"program_revision": "programs", "plan_revision": "plans", "task_revision": "tasks"}
RECORD_TABLES = (*HEADS.values(), *HEADS)
COMPUTED = {"content_hash", "previous_hash", "member_manifest_hash"}
ANSWER_KEYS = {"status", "id", "restamped_revision_ids", "stale_question_ids", "pending_dependent_ids",
               "content_hash", "content_hash_verified"}
NOUNS = ("program", "plan", "research", "task")
REQUEST = "pub_rehash_hold"
STAMP = "2026-09-29T00:00:00Z"
# Every module whose store access the scratch database replaces.
MODULES = (db, rehash, program_records, plans, tasks, plan_resume, program_resume, adapt_completion_authority,
           adapt_plan_lifecycle, adapt_task_lifecycle, scope_task_revision, qa, scope_plan_authoring,
           scope_program_authoring, scope_task_creation, scope_task_revision)


def _refuse(*_arguments, **_options):
    raise AssertionError("the rehash tests never open the real control database")


def approve(record_id, revision_id):
    """Ask the completion question of the record at its current revision and record the owner's approval."""

    asked = qa.add_question(SimpleNamespace(id=record_id, body="Is this plan complete? Every task is.",
                                            body_file=None, expected_record_revision_id=revision_id))
    qa.answer_question(SimpleNamespace(id=asked["id"], body="Yes.", body_file=None,
                                       expected_record_revision_id=revision_id,
                                       expected_content_hash=asked["content_hash"], decision="approved",
                                       answered_by="owner"))
    return asked["id"]


class Hooked:
    """A connection that hands each statement it ran to a hook, which may raise or write beside it."""

    def __init__(self, conn, hook):
        self._conn, self._hook = conn, hook

    def execute(self, sql, parameters=()):
        cursor = self._conn.execute(sql, parameters)
        self._hook(self._conn, " ".join(sql.split()))
        return cursor

    def __getattr__(self, name):
        return getattr(self._conn, name)


class ScratchStore:
    """A copy of the declared-schema database in the case's folder, and stand-ins for the data root's work,
    generation and user folders beside it. The real control database openers refuse while it is active."""

    def __init__(self, folder, template):
        self.path = folder / "db" / "control.db"
        self.path.parent.mkdir()
        shutil.copyfile(template, self.path)
        self.data = folder / "data"
        for name in ("work", "generation", "user"):
            (self.data / name).mkdir(parents=True)
            (self.data / name / "kept.txt").write_text(f"{name}\n", encoding="utf-8", newline="\n")
        self.hook = None
        self.patches = ExitStack()

    def start(self):
        provenance = planning_support.CreatorProvenance(machine_id_hash="a" * 64)
        replacements = {"write_tx": self.write, "read_retry": self.read, "fetch_one": self.fetch_one,
                        "fetch_all": self.fetch_all, "creator_provenance": lambda: provenance}
        for module in MODULES:
            for name, value in replacements.items():
                if hasattr(module, name):
                    self.patches.enter_context(patch.object(module, name, value))
        for module, name in ((db, "connect"), (db, "connect_readonly"), (schema_connections, "connect"),
                             (schema_connections, "connect_readonly"), (queries_and_integrity, "connect")):
            self.patches.enter_context(patch.object(module, name, _refuse))
        for name, folder in (("DATA_ROOT", self.data), ("WORK_ROOT", self.data / "work"),
                             ("GENERATED_ROOT", self.data / "generation"), ("USER_ROOT", self.data / "user")):
            self.patches.enter_context(patch.object(paths, name, folder))

    def close(self):
        self.patches.close()

    def connect(self):
        return sqlite3.connect(self.path, isolation_level=None)

    def write(self, operation, **options):
        """The shipped retry: a fresh connection, BEGIN IMMEDIATE, the operation on the sanitizing connection,
        COMMIT, and a rollback on any failure."""

        assert not options, options

        def admitted(conn, attempt):
            handle = conn if self.hook is None else Hooked(conn, self.hook)
            return operation(SanitizingConnection(handle), attempt)

        return with_retry(self.connect, admitted)

    def read(self, operation, **options):
        assert not options, options
        conn = self.connect()
        try:
            conn.execute("PRAGMA query_only=ON")
            return operation(conn)
        finally:
            conn.close()

    def fetch_one(self, sql, parameters=()):
        return self.read(lambda conn: conn.execute(sql, parameters).fetchone())

    def fetch_all(self, sql, parameters=()):
        return self.read(lambda conn: conn.execute(sql, parameters).fetchall())

    def transact(self, operation):
        """Run the operation on a connection of the test's own inside one committed transaction."""

        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            result = operation(conn)
            conn.execute("COMMIT")
            return result
        finally:
            conn.close()

    def run(self, *statements):
        self.transact(lambda conn: [conn.execute(sql, parameters) for sql, parameters in statements])

    def alter(self, table, row_id, **values):
        """Change stored columns in place with the table's update trigger lifted, as a stored-content rewrite does."""

        def operation(conn):
            guard = GUARDS.get(table)
            definition = None
            if guard is not None:
                definition = conn.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",
                                          (guard,)).fetchone()[0]
                conn.execute(f'DROP TRIGGER "{guard}"')
            changed = conn.execute(f"UPDATE {table} SET {','.join(f'{column}=?' for column in values)} WHERE id=?",
                                   (*values.values(), row_id)).rowcount
            if definition is not None:
                conn.execute(definition)
            return changed

        assert self.transact(operation) == 1, (table, row_id)

    def query(self, sql, parameters=()):
        conn = self.connect()
        try:
            cursor = conn.execute(sql, parameters)
            names = [item[0] for item in cursor.description]
            return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        finally:
            conn.close()

    def dump(self):
        conn = self.connect()
        try:
            return list(conn.iterdump())
        finally:
            conn.close()

    def guards(self):
        return self.query("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE type='trigger' AND name IN (?,?,?) "
                          "ORDER BY name", tuple(GUARDS.values()))

    def listing(self):
        """The data root's work, generation and user folders by name, size and modification time, and the names in
        the database's folder."""

        entries = sorted((path.relative_to(self.data).as_posix(), path.stat().st_size, path.stat().st_mtime_ns)
                         for path in self.data.rglob("*"))
        return entries, sorted(os.listdir(self.path.parent))
