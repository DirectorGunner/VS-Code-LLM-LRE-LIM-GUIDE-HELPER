"""Test-prefixed record and run-owned file fixture for specification package checks."""

from pathlib import Path
import os
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components import db
from kaizen_components import paths
from kaizen_components import plan_aggregate_records as plans
from kaizen_components.scope import plan_qa_records as qa
import kaizen_components.adapt.completion_authority as adapt_completion_authority
import kaizen_components.adapt.plan_lifecycle as adapt_plan_lifecycle
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.design_specs import import_plan_spec
from kaizen_components.design_specs.validation import canonical, digest


class DesignSpecFixture:
    def __init__(self, testcase, *modules):
        self.records = RecordsFixture(
                           db,
                           adapt_completion_authority,
                           adapt_plan_lifecycle,
                           plans,
                           scope_plan_authoring,
                           qa,
                           *modules,
                       )
        testcase.addCleanup(self.records.close)
        allocation = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        allocation.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=allocation, prefix="design-spec-")
        testcase.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.work = self.root / "work"
        self.work.mkdir()
        testcase.enterContext(patch.object(paths, "WORK_ROOT", self.work))
        testcase.enterContext(patch.object(paths, "DB_PATH", self.root / "db" / "fixture.db"))
        for table in ("plans", "plan_revision"):
            columns = {row[1] for row in self.records.execute(f"PRAGMA table_info({table})")}
            if "design_spec_json" not in columns:
                self.records.execute(f"ALTER TABLE {table} ADD COLUMN design_spec_json TEXT")
        self.records.db.commit()
        self.plan = scope_plan_authoring.create_plan(plan_payload())
        question = qa.add_question(SimpleNamespace(
            id=self.plan["id"], body="Which design is authorized?", body_file=None,
            expected_record_revision_id=self.plan["revision_id"]))
        self.answer = qa.answer_question(SimpleNamespace(
            id=question["id"], body="Preserve the exact specification and disclose sections conditionally.",
            body_file=None, expected_content_hash=question["content_hash"],
            expected_record_revision_id=self.plan["revision_id"], answered_by="owner"))
        core = b"Preserve the user's exact specification.\n"
        section = b"Read this entire section before changing storage.\n"
        (self.work / "CORE.md").write_bytes(core)
        (self.work / "STORAGE.md").write_bytes(section)
        self.manifest = {
            "format": 1, "core": {"path": "CORE.md", "sha256": digest(core)},
            "sections": [{"key": "storage", "path": "STORAGE.md", "sha256": digest(section),
                          "covers": "Specification storage", "load_when": "changing storage"}],
            "sources": [{"id": self.answer["id"], "content_hash": self.answer["content_hash"],
                         "record_id": self.plan["id"], "revision_id": self.plan["revision_id"], "role": "binding"}],
            "coverage": [{"source_id": self.answer["id"], "requirement": "Preserve specification",
                          "targets": ["core", "storage"]}],
        }
        self.path = self.work / "source.json"
        self.save()

    def save(self):
        self.path.write_text(canonical(self.manifest), encoding="utf-8")

    def write(self, operation, *, failure_cleanup=None, **kwargs):
        self.records.db.execute("BEGIN IMMEDIATE")
        try:
            result = operation(self.records, 1)
            self.records.db.commit()
            return result
        except BaseException as error:
            if failure_cleanup is not None:
                failure_cleanup(self.records.db, error)
            self.records.db.rollback()
            raise

    def bind(self, conn, _attempt, binding):
        conn.execute("UPDATE plans SET design_spec_json=? WHERE id=?", (binding, self.plan["id"]))
        return binding

    def import_spec(self):
        return import_plan_spec(str(self.path), self.bind, write_tx=self.write)
