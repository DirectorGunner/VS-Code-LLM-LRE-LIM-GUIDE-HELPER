"""W2-W9: task updates, plan create/revise/read, and subagent/diagnostic packets."""

from __future__ import annotations

import re
import subprocess
import sys
from types import SimpleNamespace
from unittest import mock

from tests._harness import IsolatedDBTest
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import utc_text_hash
from kaizen_components import plan_records

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


def _stored_plan_status(database, plan_id: str) -> str:
    script = (
        "import sqlite3, sys\n"
        "conn=sqlite3.connect(sys.argv[1])\n"
        "print(conn.execute('SELECT status FROM plans WHERE id = ?', (sys.argv[2],)).fetchone()[0])\n"
        "conn.close()\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script, str(database), plan_id], capture_output=True, text=True, timeout=30,
    )
    if completed.returncode:
        raise AssertionError(completed.stderr or completed.stdout)
    return completed.stdout.strip()


_MIRROR_SUMMARY_MARKER = "\n\n## Summary\n\n"
_MIRROR_BODY_MARKER = "\n\n## Body\n\n"


def _plan_mirror_text(record: dict) -> str:
    """Render the ARC-031 export mirror of a plan record: the hash it recorded plus every field that hash covers."""
    return (
        f"# {record['title']}\n\n"
        f"id: {record['id']}\n"
        f"content_hash: {record['content_hash']}"
        f"{_MIRROR_SUMMARY_MARKER}{record['summary']}"
        f"{_MIRROR_BODY_MARKER}{record['body']}\n"
    )


def _parse_plan_mirror(text: str) -> tuple[dict[str, str], str]:
    """Parse mirror bytes into (hashed fields, the hash the mirror records); AssertionError on malformed input so a bad parse can never read as agreement."""
    header, marker, tail = text.partition(_MIRROR_SUMMARY_MARKER)
    if not marker:
        raise AssertionError(f"mirror has no summary section: {text!r}")
    summary, marker, body = tail.partition(_MIRROR_BODY_MARKER)
    if not marker:
        raise AssertionError(f"mirror has no body section: {text!r}")
    if not body.endswith("\n"):
        raise AssertionError(f"mirror body is not newline-terminated: {text!r}")
    lines = header.split("\n")
    if len(lines) != 4 or not lines[0].startswith("# ") or lines[1] or not lines[2].startswith("id: "):
        raise AssertionError(f"mirror header is malformed: {header!r}")
    if not lines[3].startswith("content_hash: "):
        raise AssertionError(f"mirror header records no content hash: {header!r}")
    fields = {
        "id": lines[2][len("id: "):],
        "title": lines[0][len("# "):],
        "summary": summary,
        "body": body[:-1],
    }
    return fields, lines[3][len("content_hash: "):]


def _mirror_agrees_with_record(mirror, stored_hash: str) -> bool:
    """True only when the mirror's own bytes recompute to the record's stored hash AND the mirror records that same hash."""
    fields, recorded = _parse_plan_mirror(mirror.read_text(encoding="utf-8"))
    return utc_text_hash(fields) == stored_hash == recorded


def _set_stored_plan_status(database, plan_id: str, status: str) -> None:
    script = (
        "import sqlite3, sys\n"
        "conn=sqlite3.connect(sys.argv[1])\n"
        "conn.execute('UPDATE plans SET status = ? WHERE id = ?', (sys.argv[3], sys.argv[2]))\n"
        "conn.commit()\n"
        "conn.close()\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script, str(database), plan_id, status], capture_output=True, text=True, timeout=30,
    )
    if completed.returncode:
        raise AssertionError(completed.stderr or completed.stdout)


class PlanPacketOpsTest(IsolatedDBTest):
    """W1-W8 task, plan, subagent-packet, and diagnostic-packet contract coverage."""
    def _table_counts(self) -> dict:
        """Return the K6 manifest table-count mapping used by isolation assertions."""
        rc, p = self.kz("K6")
        self.assertEqual(rc, 0, p)
        return p["manifest"]["table_counts"]

    def _start_task(self) -> tuple[str, str]:
        """Seed W1 and return task ID followed by its first revision ID."""
        rc, p = self.kz("W1", "--title", "Seed task", "--summary", "Seed a task for update tests.", "--body", "b")
        self.assertEqual(rc, 0, p)
        return p["id"], p["revision_id"]

    # ---- W2 task-update -------------------------------------------------

    def test_w2_missing_id_is_denied(self):
        rc, p = self.kz("W2", "--status", "done")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("status"), "DENIED")
        self.assertEqual(p.get("code"), "DENIED_ID_REQUIRED")

    def test_w2_unknown_id_is_not_found(self):
        rc, p = self.kz("W2", "--id", "t_nope", "--status", "done")
        self.assertEqual(rc, 1, p)
        self.assertEqual(p.get("code"), "DENIED_RECORD_NOT_FOUND")
        self.assertEqual(p.get("table"), "tasks")
        self.assertEqual(p.get("id"), "t_nope")

    def test_w2_updates_status_and_creates_second_revision(self):
        task_id, first_revision = self._start_task()
        rc, p = self.kz("W2", "--id", task_id, "--status", "done")
        self.assertEqual(rc, 0, p)
        self.assertEqual(p["id"], task_id)
        self.assertNotEqual(p["revision_id"], first_revision, p)
        self.assertTrue(_HASH_RE.match(p.get("content_hash", "")), p)
        # revision_number bumped to 2 == two task_revision rows for this DB.
        self.assertEqual(self._table_counts()["task_revision"], 2)
        # Status is observable through the R1 task-report file (status extra column).
        rc, p = self.kz("R1")
        self.assertEqual(rc, 0, p)
        self.assertIn("status", p["columns"], p)
        report = (self.root / p["path"]).read_text(encoding="utf-8")
        line = next((candidate for candidate in report.splitlines() if task_id in candidate), None)
        self.assertIsNotNone(line, report)
        self.assertIn("status=done", line, report)

    def test_w2_each_update_returns_a_new_revision_id(self):
        task_id, first_revision = self._start_task()
        rc, p2 = self.kz("W2", "--id", task_id, "--summary", "First update to the task.")
        self.assertEqual(rc, 0, p2)
        rc, p3 = self.kz("W2", "--id", task_id, "--summary", "Second update to the task.")
        self.assertEqual(rc, 0, p3)
        self.assertEqual(len({first_revision, p2["revision_id"], p3["revision_id"]}), 3)
        self.assertEqual(self._table_counts()["task_revision"], 3)

    # ---- W3 plan-create / W4 plan-revise --------------------------------

    def test_w3_missing_title_is_denied(self):
        rc, p = self.kz("W3", "--summary", "A plan without a title.")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_TITLE_REQUIRED")

    def test_w3_title_without_summary_is_denied(self):
        rc, p = self.kz("W3", "--title", "Plan with no summary")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_SUMMARY_REQUIRED")

    def test_w3_create_returns_plan_and_first_revision(self):
        rc, p = self.kz("W3", "--title", "Rollout plan", "--summary", "Plan the rollout.", "--body", "steps")
        self.assertEqual(rc, 0, p)
        self.assertEqual(p["status"], "OK")
        self.assertTrue(p["id"].startswith("p_"), p)
        self.assertTrue(p["revision_id"].startswith("pr_"), p)
        self.assertTrue(_HASH_RE.match(p.get("content_hash", "")), p)
        counts = self._table_counts()
        self.assertEqual(counts["plans"], 1)
        self.assertEqual(counts["plan_revision"], 1)

    def test_plan_status_vocabulary_and_omitted_default_are_exact(self):
        database = self.root / "AI" / "db" / "kaizen.db"
        for status in sorted(plan_records.PLAN_STATUSES):
            with self.subTest(status=status):
                rc, payload = self.kz(
                    "W3", "--title", f"Plan {status}", "--summary", "Exact status.", "--status", status,
                )
                self.assertEqual(rc, 0, payload)
                self.assertEqual(_stored_plan_status(database, payload["id"]), status)

        rc, omitted = self.kz("W3", "--title", "Default plan", "--summary", "Omitted status.")
        self.assertEqual(rc, 0, omitted)
        self.assertEqual(_stored_plan_status(database, omitted["id"]), "draft")

    def test_unknown_or_empty_plan_status_fails_closed(self):
        for status in ("", "actve", "DONE"):
            with self.subTest(status=status):
                rc, payload = self.kz(
                    "W3", "--title", "Bad status", "--summary", "Must deny.", "--status", status,
                )
                self.assertEqual(rc, 2, payload)
                self.assertEqual(payload.get("code"), "DENIED_PLAN_STATUS_INVALID")

    def test_unknown_stored_status_denies_carry_forward_and_list(self):
        rc, created = self.kz("W3", "--title", "Stored status", "--summary", "Corrupt fixture.")
        self.assertEqual(rc, 0, created)
        database = self.root / "AI" / "db" / "kaizen.db"
        _set_stored_plan_status(database, created["id"], "legacy-unknown")

        rc, payload = self.kz("W4", "--id", created["id"], "--summary", "Carry forward.")
        self.assertEqual(rc, 2, payload)
        self.assertEqual(payload.get("code"), "DENIED_PLAN_STATUS_INVALID")

        with mock.patch.object(
            plan_records,
            "fetch_all",
            return_value=[("p_bad", None, "legacy-unknown", "Bad", "Bad", "2026-01-01T00:00:00Z")],
        ):
            with self.assertRaises(KaizenDenied) as denied:
                plan_records.list_plans(SimpleNamespace(limit=20))
        self.assertEqual(denied.exception.code, "DENIED_PLAN_STATUS_INVALID")

    def test_w4_missing_id_is_denied(self):
        rc, p = self.kz("W4", "--summary", "Revision without an id.")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_ID_REQUIRED")

    def test_w4_unknown_id_is_not_found(self):
        rc, p = self.kz("W4", "--id", "p_nope", "--summary", "Revise a missing plan.")
        self.assertEqual(rc, 1, p)
        self.assertEqual(p.get("code"), "DENIED_RECORD_NOT_FOUND")
        self.assertEqual(p.get("table"), "plans")

    def test_w4_revise_bumps_revision_each_time(self):
        rc, created = self.kz("W3", "--title", "Living plan", "--summary", "Initial plan summary.")
        self.assertEqual(rc, 0, created)
        rc, rev2 = self.kz("W4", "--id", created["id"], "--summary", "Revised plan summary.")
        self.assertEqual(rc, 0, rev2)
        self.assertEqual(rev2["id"], created["id"])
        self.assertTrue(rev2["revision_id"].startswith("pr_"), rev2)
        self.assertNotEqual(rev2["revision_id"], created["revision_id"])
        self.assertTrue(_HASH_RE.match(rev2.get("content_hash", "")), rev2)
        rc, rev3 = self.kz("W4", "--id", created["id"], "--summary", "Revised again with new text.")
        self.assertEqual(rc, 0, rev3)
        self.assertNotEqual(rev3["revision_id"], rev2["revision_id"])
        self.assertNotEqual(rev3["content_hash"], rev2["content_hash"])
        counts = self._table_counts()
        self.assertEqual(counts["plans"], 1)
        # create wrote revision 1; each W4 appended one more.
        self.assertEqual(counts["plan_revision"], 3)

    # ---- W9 plan-read ----------------------------------------------------

    def test_w9_bare_lists_created_plans(self):
        rc, first = self.kz("W3", "--title", "First plan", "--summary", "The earlier plan.")
        self.assertEqual(rc, 0, first)
        rc, second = self.kz("W3", "--title", "Second plan", "--summary", "The later plan.")
        self.assertEqual(rc, 0, second)
        rc, listed = self.kz("W9")
        self.assertEqual(rc, 0, listed)
        self.assertEqual(listed.get("status"), "OK", listed)
        self.assertEqual({r["id"] for r in listed["records"]}, {first["id"], second["id"]}, listed)
        record = next(r for r in listed["records"] if r["id"] == second["id"])
        self.assertEqual(record["title"], "Second plan", listed)
        self.assertEqual(record["status"], "draft", listed)

    def test_w9_bare_on_an_empty_plane_is_an_ok_empty_list(self):
        rc, listed = self.kz("W9")
        self.assertEqual(rc, 0, listed)
        self.assertEqual(listed.get("status"), "OK", listed)
        self.assertEqual(listed.get("records"), [], listed)

    def test_w9_unknown_id_is_not_found(self):
        rc, p = self.kz("W9", "--id", "p_nope")
        self.assertEqual(rc, 1, p)
        self.assertEqual(p.get("code"), "DENIED_RECORD_NOT_FOUND", p)
        self.assertEqual(p.get("table"), "plans", p)
        self.assertEqual(p.get("id"), "p_nope", p)

    def test_w9_read_by_id_returns_head_fields_and_the_revision_chain(self):
        rc, created = self.kz("W3", "--title", "Chained plan", "--summary", "Initial plan summary.", "--body", "steps")
        self.assertEqual(rc, 0, created)
        rc, rev2 = self.kz("W4", "--id", created["id"], "--summary", "Revised plan summary.", "--status", "active")
        self.assertEqual(rc, 0, rev2)

        rc, read = self.kz("W9", "--id", created["id"])
        self.assertEqual(rc, 0, read)
        record = read["record"]
        self.assertEqual(record["id"], created["id"], read)
        self.assertEqual(record["status"], "active", read)
        self.assertEqual(record["title"], "Chained plan", read)
        self.assertEqual(record["content_hash"], rev2["content_hash"], read)
        self.assertEqual(record["current_revision_id"], rev2["revision_id"], read)

        chain = read["revisions"]
        self.assertEqual([r["revision_number"] for r in chain], [1, 2], read)
        self.assertEqual([r["id"] for r in chain], [created["revision_id"], rev2["revision_id"]], read)
        self.assertIsNone(chain[0]["previous_hash"], read)
        self.assertEqual(chain[0]["content_hash"], created["content_hash"], read)
        # The chain is hash-linked: each revision names its predecessor's content hash.
        self.assertEqual(chain[1]["previous_hash"], chain[0]["content_hash"], read)
        self.assertEqual(chain[1]["content_hash"], record["content_hash"], read)

    def test_w9_created_content_hash_matches_its_mirror_recorded_hash(self):
        """ARC-031/ARC-062 baseline check: the created record's hash matches its mirror's recorded hash, recomputes from the mirror's own bytes, and stops matching once the mirror is edited."""
        title = "Baseline plan"
        summary = "Bind the plan record to its export mirror."
        body = "Step one: create the record.\n\nStep two: export the mirror.\nStep three: verify the hash."
        rc, created = self.kz("W3", "--title", title, "--summary", summary, "--body", body)
        self.assertEqual(rc, 0, created)

        # The baseline is the record read back through the ARC-002 host path, not the create payload.
        rc, read = self.kz("W9", "--id", created["id"])
        self.assertEqual(rc, 0, read)
        record = read["record"]
        self.assertEqual(record["content_hash"], created["content_hash"], read)

        # The export mirror carries the recorded hash and every field that hash covers, as an AI/generation mirror does.
        mirror = self.root / "plan-mirror.md"
        mirror.write_text(_plan_mirror_text(record), encoding="utf-8")

        # The plan's acceptance test: the created record's content hash is the hash its mirror records.
        _fields, recorded_hash = _parse_plan_mirror(mirror.read_text(encoding="utf-8"))
        self.assertEqual(record["content_hash"], recorded_hash, read)
        # And that hash is earned rather than copied: it recomputes from the mirror's own bytes.
        self.assertTrue(_mirror_agrees_with_record(mirror, record["content_hash"]), mirror.read_text(encoding="utf-8"))

        # ARC-031: where a mirror and its record disagree the record governs, so every edit must be detectable.
        pristine = mirror.read_text(encoding="utf-8")
        drifts = {
            "body": pristine.replace("Step two:", "Step two (edited):"),
            "body whitespace": pristine.replace("Step three:", "Step  three:"),
            "summary": pristine.replace("export mirror.", "export mirror twice."),
            "title": pristine.replace("# Baseline plan", "# Baseline plan v2"),
            "id": pristine.replace(f"id: {record['id']}\n", f"id: {record['id']}x\n"),
            "recorded hash": pristine.replace(recorded_hash, "0" * 64),
        }
        for field, drifted in drifts.items():
            with self.subTest(drift=field):
                self.assertNotEqual(drifted, pristine, f"the {field} drift changed nothing")
                mirror.write_text(drifted, encoding="utf-8")
                self.assertFalse(_mirror_agrees_with_record(mirror, record["content_hash"]), drifted)

        # Restoring the exported bytes restores agreement, so the check is a real comparison, not a stuck answer.
        mirror.write_text(pristine, encoding="utf-8")
        self.assertTrue(_mirror_agrees_with_record(mirror, record["content_hash"]), pristine)

    def test_w9_unknown_stored_status_denies_on_read(self):
        rc, created = self.kz("W3", "--title", "Stored status read", "--summary", "Corrupt fixture.")
        self.assertEqual(rc, 0, created)
        _set_stored_plan_status(self.root / "AI" / "db" / "kaizen.db", created["id"], "legacy-unknown")
        rc, payload = self.kz("W9", "--id", created["id"])
        self.assertEqual(rc, 2, payload)
        self.assertEqual(payload.get("code"), "DENIED_PLAN_STATUS_INVALID", payload)

    # ---- W5-W8 subagent / diagnostic packets -----------------------------

    def test_w5_w6_subagent_packets_round_trip(self):
        # Default payload "{}" and default title: only --summary is required.
        rc, p5 = self.kz("W5", "--summary", "Request packet for a subagent.")
        self.assertEqual(rc, 0, p5)
        self.assertTrue(p5["id"].startswith("sp_"), p5)
        self.assertTrue(_HASH_RE.match(p5.get("content_hash", "")), p5)
        rc, p6 = self.kz("W6", "--summary", "Ingest packet from a subagent.", "--payload-json", '{"result": "ok"}')
        self.assertEqual(rc, 0, p6)
        self.assertTrue(p6["id"].startswith("sp_"), p6)
        counts = self._table_counts()
        self.assertEqual(counts["subagent_packets"], 2)
        self.assertEqual(counts["diagnostic_packets"], 0)

    def test_w7_w8_diagnostic_packets_round_trip(self):
        rc, p7 = self.kz("W7", "--summary", "Diagnostic request packet.")
        self.assertEqual(rc, 0, p7)
        self.assertTrue(p7["id"].startswith("dp_"), p7)
        rc, p8 = self.kz("W8", "--summary", "Diagnostic result packet.", "--payload-json", '{"verdict": "pass"}')
        self.assertEqual(rc, 0, p8)
        self.assertTrue(p8["id"].startswith("dp_"), p8)
        counts = self._table_counts()
        self.assertEqual(counts["diagnostic_packets"], 2)
        self.assertEqual(counts["subagent_packets"], 0)

    def test_packet_missing_summary_is_denied(self):
        # Title and payload have defaults, but the summary discipline still applies.
        rc, p = self.kz("W5")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_SUMMARY_REQUIRED")

    def test_packet_invalid_payload_json_is_denied(self):
        rc, p = self.kz("W7", "--summary", "Bad payload packet.", "--payload-json", "{not json")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("status"), "DENIED")
        self.assertEqual(p.get("code"), "DENIED_JSON_INVALID")

    def test_packet_payload_json_file_is_accepted(self):
        payload_file = self.root / "packet-payload.json"
        payload_file.write_text('{"kind": "diag", "n": 1}', encoding="utf-8")
        rc, p = self.kz("W7", "--summary", "Packet payload from a file.", "--payload-json-file", str(payload_file))
        self.assertEqual(rc, 0, p)
        self.assertTrue(p["id"].startswith("dp_"), p)
        self.assertEqual(self._table_counts()["diagnostic_packets"], 1)

    def test_packet_payload_json_file_missing_is_denied(self):
        rc, p = self.kz("W5", "--summary", "Packet with a bad file path.", "--payload-json-file", str(self.root / "absent.json"))
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_FILE_NOT_FOUND")


class PacketPayloadTypeTest(IsolatedDBTest):
    """A6: packets align with the lab's object-only payload contract."""

    def test_w5_rejects_non_object_payload(self):
        rc, p = self.kz("W5", "--summary", "Packet with a list payload.", "--payload-json", "[1,2]")
        self.assertEqual(rc, 2, p)
        self.assertEqual(p.get("code"), "DENIED_PAYLOAD_TYPE", p)
