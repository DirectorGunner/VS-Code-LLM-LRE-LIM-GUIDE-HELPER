"""W6/CP-4 hub exchange: the simulated two-node exercise over a REAL control_http service.

Two FleetStores (main A + sibling B) share one scratch plane; A serves the star's hub endpoints on
127.0.0.1. The exercise proves: coordinator claim travels B-ward via pull (main == the coordinator
holder per CP-4), B's events land at A via push (idempotent replay), the DENIED_STALE_FENCE drill
refuses a stale-epoch grant against the exchanged ledger, a user-named submission stages under
AI/work with every SHA-256 verified, a corrupted chunk is refused, and approval stages the
submission WITHOUT touching the working tree, appending submission/received+approved to the ledger.
A sibling never writes to main: main is the only writer, its one destination is the AI/work staging
folder, and turning staged content into repository changes is a separate SAVMI process on main.
Unsigned by ruling — the tailnet (here, loopback) is the trust boundary. The real-tailnet leg is
the owner-assisted follow-up.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests._harness import REPO_ROOT, kaizen  # noqa: E402

_EXERCISE = r'''
import json
from pathlib import Path
from kaizen_components import db
from kaizen_components.denials import KaizenDenied
from kaizen_components.fleet import coordination, hub
from kaizen_components.fleet.control_http import ControlService
from kaizen_components.fleet.store import FleetStore
from kaizen_components.paths import REPO_ROOT

plane = Path(str(REPO_ROOT))
a = FleetStore(db_path=plane / "AI" / "db" / "fleetA.db", node={"node_id": "nMainA0000001"})
b = FleetStore(db_path=plane / "AI" / "db" / "fleetB.db", node={"node_id": "nSiblingB0001"})
service = ControlService(a, {"node_id": "nMainA0000001"}, bind="127.0.0.1:0")
service.start()
url = f"http://{service.address[0]}:{service.address[1]}"
out = {}
try:
    claim = coordination.claim_coordinator(a, summary="Main claims the role.")
    out["claim_status"] = claim["status"]

    b.append_coord_event("heartbeat", "point", summary="hb from B")
    out["push"] = hub.push_events(b, url)
    out["pull"] = {k: v for k, v in hub.pull_events(b, url).items() if k != "cursor"}
    out["holder_at_b"] = b.digest()["coordinator"]["holder"]
    out["hb_at_a"] = any(
        e["event_kind"] == "heartbeat" and e["node_id"] == "nSiblingB0001" for e in a.coord_events())
    out["push_again"] = hub.push_events(b, url)

    try:
        coordination.grant_lease(b, "p/scope", b.node_id, summary="foreign grant", assumed_epoch=0)
        out["foreign_grant"] = "NOT-RAISED"
    except KaizenDenied as e:
        out["foreign_grant"] = e.code
    try:
        coordination.grant_lease(a, "p/scope", a.node_id, summary="stale grant", assumed_epoch=0)
        out["fence"] = "NOT-RAISED"
    except KaizenDenied as e:
        out["fence"] = e.code

    sender = plane / "senderRepo"
    (sender / "src").mkdir(parents=True)
    (sender / "src" / "feature.txt").write_text("new feature body\n", encoding="utf-8")
    (sender / "notes.md").write_text("about the change\n", encoding="utf-8")
    manifest = hub.build_manifest(
        sender, "composer fixes", "SiblingB", ["src/feature.txt", "notes.md"], [], "Send fixes.")
    sent = hub.send_submission(url, sender, manifest)
    out["sent"] = {k: sent.get(k) for k in ("status", "submission_id", "files")}
    sid = str(sent["submission_id"])
    out["tracking"] = db.fetch_one(
        'SELECT run_id,subject,relative_path FROM "temp" WHERE run_id=?', (sid,))
    out["received_event"] = any(
        e["event_kind"] == "submission" and e["marker"] == "received" for e in a.coord_events())
    out["status_count"] = hub.submission_status(plane)["count"]

    bad = hub.http_json(url, "POST", "/v1/submission/chunk", {
        "submission_id": sid, "path": "src/feature.txt", "index": 0,
        "data_b64": "AAAA", "chunk_sha256": "0" * 64})
    out["bad_chunk"] = bad.get("code")
    resend = hub.send_submission(url, sender, manifest)
    sid = str(resend["submission_id"])

    out["copy_refused"] = hub.apply_submission(a, plane, sid, "copy").get("code")
    applied = hub.apply_submission(a, plane, sid)
    out["applied"] = {k: applied.get(k) for k in ("status", "mode", "files")}
    # The working tree must be untouched: approval stages only, it never lands repository files.
    out["tree_untouched"] = not (plane / "src" / "feature.txt").exists() and not (plane / "notes.md").exists()
    out["staged_bytes_present"] = (
        Path(applied["staged_at"]) / "files" / "src" / "feature.txt"
    ).read_text(encoding="utf-8") == "new feature body\n"
    out["applied_event"] = any(
        e["event_kind"] == "submission" and e["marker"] == "approved" for e in a.coord_events())
finally:
    service.stop()
    a.close()
    b.close()
print("RESULT " + json.dumps(out))
'''


class HubTwoNodeExerciseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-hub-"))
        self.addCleanup(shutil.rmtree, self.root)
        rc, payload = kaizen(self.root, "K1")
        self.assertEqual(rc, 0, payload)
        (self.root / "AI" / "work").mkdir()

    def test_two_node_star_exchange_end_to_end(self) -> None:
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", _EXERCISE],
            capture_output=True, text=True, cwd=str(REPO_ROOT), env=env, timeout=120,
        )
        line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")), None)
        self.assertIsNotNone(line, f"no RESULT.\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        out = json.loads(line[len("RESULT "):])

        self.assertEqual(out["claim_status"], "OK", out)
        self.assertEqual(out["push"]["status"], "OK", out)
        self.assertGreaterEqual(out["push"]["appended"], 1, out)
        self.assertEqual(out["pull"]["status"], "OK", out)
        self.assertGreaterEqual(out["pull"]["ingested"], 1, out)
        self.assertEqual(out["pull"]["max_epoch"], 1, out)
        self.assertEqual(out["holder_at_b"], "nMainA0000001",
                         "the coordinator claim must travel to the sibling via pull")
        self.assertTrue(out["hb_at_a"], "the sibling's heartbeat must land at main via push")
        self.assertEqual(out["push_again"]["appended"], 0, "replayed push is fully deduped")
        self.assertEqual(out["foreign_grant"], "DENIED_NOT_COORDINATOR",
                         "the single-grantor rule must travel with the exchanged ledger")
        self.assertEqual(out["fence"], "DENIED_STALE_FENCE",
                         "a stale-epoch grant on the coordinator must refuse")
        self.assertEqual(out["sent"]["status"], "OK", out)
        self.assertEqual(out["sent"]["files"], 2, out)
        self.assertEqual(out["tracking"][0], out["sent"]["submission_id"], out)
        self.assertEqual(out["tracking"][1], "fleet_submission", out)
        self.assertEqual(
            out["tracking"][2],
            f"AI/work/{out['sent']['submission_id']}/fleet_submission",
            out,
        )
        self.assertTrue(out["received_event"], "staging must append submission/received")
        self.assertGreaterEqual(out["status_count"], 1, out)
        self.assertEqual(out["bad_chunk"], "DENIED_SUBMISSION_CHUNK_HASH",
                         "a corrupted chunk must be refused by its hash")
        self.assertEqual(out["copy_refused"], "DENIED_HUB_APPLY_MODE",
                         "the exchange must refuse to write into the working tree")
        self.assertEqual(out["applied"]["status"], "OK", out)
        self.assertEqual(out["applied"]["mode"], "stage", out)
        self.assertEqual(out["applied"]["files"], 2, out)
        self.assertTrue(out["tree_untouched"],
                        "approval must stage only -- a sibling's files never land in the working tree")
        self.assertTrue(out["staged_bytes_present"],
                        "the verified bytes must remain available under AI/work for SAVMI implementation")
        self.assertTrue(out["applied_event"], "apply must append submission/applied")


class SubmissionPathGuardTest(unittest.TestCase):
    """Staged chunks land at ``<staged>/files/<declared path>``, so a declared path carrying ``..``
    segments, an absolute root, or a drive letter would write OUTSIDE the submission directory. The
    CP-4 threat model is ERRORS rather than adversaries, and a sender emitting a malformed path is
    exactly such an error, so the manifest gate refuses it up front and the chunk writer re-proves
    containment before opening the file."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-hubpath-"))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "AI" / "work").mkdir(parents=True)
        allocator = mock.patch(
            "kaizen_components.fleet.hub.allocate_tracked_work_directory",
            side_effect=self._allocate_submission,
        )
        allocator.start()
        self.addCleanup(allocator.stop)

    def _allocate_submission(self, *, work_root: Path, subject: str) -> dict[str, str]:
        run_id = "20260801T000000000000Z"
        path = Path(work_root) / run_id / subject
        path.mkdir(parents=True)
        return {"run_id": run_id, "subject": subject, "path": str(path)}

    def _manifest(self, path: str) -> dict:
        import hashlib

        from kaizen_components.fleet import hub

        manifest = {
            "name": "guard", "machine": "test", "created_at": "2026-07-28T00:00:00Z",
            "reasoning": "path guard test", "deletes": [],
            "files": [{"path": path, "sha256": hashlib.sha256(b"x").hexdigest(), "bytes": 1}],
        }
        manifest["manifest_sha256"] = hub.manifest_sha256(manifest)
        return manifest

    def test_safe_relative_path_classifies_every_family(self) -> None:
        from kaizen_components.fleet import hub

        for good in ("a.txt", "src/a.txt", "a/b/c/d.bin", "dot.name/x", "nested/deep/tiny.dat"):
            self.assertTrue(hub.safe_relative_path(good), good)
        for bad in ("", "..", "../x", "a/../../x", "/etc/passwd", "C:/x", "C:\\x", "..\\x", None,
                    ".git", ".git/config", ".git/hooks/pre-commit", ".GIT/hooks/pre-commit",
                    "extension/.git/config", "a/.git/objects/ab/cdef"):
            self.assertFalse(hub.safe_relative_path(bad), repr(bad))
        for tracked in (".gitignore", ".github/workflows/ci.yml", "docs/.gitkeep"):
            self.assertTrue(hub.safe_relative_path(tracked),
                            f"{tracked} is a tracked project file, not git metadata")

    def test_manifest_declaring_a_traversal_path_is_refused_and_stages_nothing(self) -> None:
        from kaizen_components.fleet import hub

        result = hub.receive_manifest(self.root, self._manifest("../../escaped.bin"))
        self.assertEqual(result["code"], "DENIED_SUBMISSION_PATH", result)
        self.assertEqual(list((self.root / "AI" / "work").iterdir()), [],
                         "a refused manifest must leave no staging directory behind")

    def test_manifest_deletes_are_guarded_too(self) -> None:
        from kaizen_components.fleet import hub

        manifest = self._manifest("src/ok.bin")
        manifest["deletes"] = ["../../wipe-me.txt"]
        manifest["manifest_sha256"] = hub.manifest_sha256(
            {k: v for k, v in manifest.items() if k != "manifest_sha256"})
        result = hub.receive_manifest(self.root, manifest)
        self.assertEqual(result["code"], "DENIED_SUBMISSION_PATH", result)

    def test_clean_relative_manifest_still_stages(self) -> None:
        from kaizen_components.fleet import hub

        result = hub.receive_manifest(self.root, self._manifest("src/ok.bin"))
        self.assertEqual(result["status"], "OK", result)

    def test_git_metadata_is_refused_at_the_receiving_gate(self) -> None:
        from kaizen_components.fleet import hub

        result = hub.receive_manifest(self.root, self._manifest(".git/hooks/pre-commit"))
        self.assertEqual(result["code"], "DENIED_SUBMISSION_PATH", result)
        self.assertEqual(list((self.root / "AI" / "work").iterdir()), [],
                         "a refused manifest must leave no staging directory behind")

    def test_git_metadata_is_refused_before_it_can_be_sent(self) -> None:
        """It must never become a sent thing: the sender refuses it while building the manifest,
        so it never reaches main at all."""
        from kaizen_components.denials import KaizenDenied
        from kaizen_components.fleet import hub

        (self.root / ".git" / "hooks").mkdir(parents=True)
        (self.root / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")
        with self.assertRaises(KaizenDenied) as raised:
            hub.build_manifest(self.root, "s", "node", [".git/hooks/pre-commit"], [], "why")
        self.assertEqual(raised.exception.code, "DENIED_SUBMISSION_PATH")

    def test_git_metadata_is_refused_in_a_declared_delete(self) -> None:
        from kaizen_components.denials import KaizenDenied
        from kaizen_components.fleet import hub

        with self.assertRaises(KaizenDenied) as raised:
            hub.build_manifest(self.root, "s", "node", [], [".git/config"], "why")
        self.assertEqual(raised.exception.code, "DENIED_SUBMISSION_PATH")

    def test_chunk_writer_refuses_a_traversal_path_from_a_legacy_manifest(self) -> None:
        # Defense in depth: a manifest staged by an OLDER build predates the gate, so the writer must
        # still refuse rather than trusting the declaration it finds on disk.
        import base64
        import hashlib

        from kaizen_components.fleet import hub

        opened = hub.receive_manifest(self.root, self._manifest("src/ok.bin"))
        staged = self.root / "AI" / "work" / opened["submission_id"] / "fleet_submission"
        manifest = json.loads((staged / "manifest.json").read_text(encoding="utf-8"))
        manifest["files"][0]["path"] = "../../escaped.bin"
        (staged / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        result = hub.receive_chunk(self.root, {
            "submission_id": opened["submission_id"], "path": "../../escaped.bin", "index": 0,
            "data_b64": base64.b64encode(b"x").decode("ascii"),
            "chunk_sha256": hashlib.sha256(b"x").hexdigest(),
        })
        self.assertEqual(result["code"], "DENIED_SUBMISSION_PATH", result)
        self.assertFalse((self.root / "AI" / "work" / "escaped.bin").exists(),
                         "no byte may be written outside the submission's files/ directory")


if __name__ == "__main__":
    unittest.main()
