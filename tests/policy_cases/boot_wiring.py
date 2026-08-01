"""Static test mixins for policy."""

from __future__ import annotations

from tests._policy_target_support import (
    P,
    Path,
    _run_policy_snippet,
)
class SupervisorBootWiringTestPart1:

    def test_boot_reports_policy_loaded(self):
        import tempfile
        from tests._harness import kaizen, run

        root = Path(tempfile.mkdtemp(prefix="kaizen-m3-"))
        self.addCleanup(__import__("shutil").rmtree, root, ignore_errors=True)
        rc, _ = kaizen(root, "K1")
        self.assertEqual(rc, 0)
        # Mint a protected-path row so the boot engine loads at least one prefix.
        rc, _ = kaizen(
            root, "X1", "--title", "Boot guard", "--trigger", "protected-path",
            "--summary", "Guard prefix present at boot.", "--body", "c:\\kaizen-scratch\\bootguard",
        )
        self.assertEqual(rc, 0)
        # Boot the supervisor in-process against the isolated root and read its boot summary.
        result = _run_policy_snippet(
            root,
            "from kaizen_components.orchestration.supervisor import Supervisor\n"
            "from kaizen_components.paths import REPO_ROOT\n"
            "sup = Supervisor(REPO_ROOT)\n"
            "summary = sup.boot()\n"
            "sup.shutdown()\n"
            "print(json.dumps({'policy_loaded': summary.get('policy_loaded'),"
            " 'protected': summary['policy']['protected_paths'] if summary.get('policy') else None}))\n",
        )
        self.assertTrue(result["policy_loaded"], result)
        self.assertGreaterEqual(result["protected"], 1, result)

class SnapshotSerializationTestPart1:

    def test_snapshot_round_trips_verbatim(self):
        snap = P.build_policy_snapshot(
            engine="local_llm",
            permission_mode="plan",
            workspace_root="D:/w",
            designated_write_roots=["D:/w/AI/work", "D:/w/AI/generation"],
            rules=[{
                "id": "r_allow", "rule_type": "allow", "verb": "file_write",
                "match_kind": "path_prefix", "pattern": "D:/w/AI/work", "engine": None, "enabled": True,
            }],
            protected_paths=["C:/protected"],
            vendor_config_paths=[],
        )
        again = P.snapshot_from_json(P.snapshot_to_json(snap))
        self.assertEqual(again, snap)
        self.assertEqual(again.profile_hash, snap.profile_hash)
        self.assertEqual(again.rule_dicts(), snap.rule_dicts())

    def test_malformed_stored_snapshot_raises_for_fail_closed_callers(self):
        with self.assertRaises((ValueError, KeyError, TypeError)):
            P.snapshot_from_json("{\"engine\": \"local_llm\"}")
        with self.assertRaises((ValueError, KeyError, TypeError)):
            P.snapshot_from_json("not-json")
