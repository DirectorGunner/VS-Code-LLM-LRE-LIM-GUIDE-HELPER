"""Static test mixins for capability_snapshot_read."""

from __future__ import annotations

from tests.capability_snapshot.support import (
    Path,
    REPO_ROOT,
    _FORCED_PASS_BUILDER,
    _canonical,
    json,
    kaizen,
    os,
    run,
    shutil,
    subprocess,
    sys,
    tempfile,
)
class CapabilitySnapshotReadTestPart2:

    def test_snapshot_persists_and_c9_reads_it_after_a_forced_pass(self) -> None:
        # fix F3 #5 (ARC-039/ARC-042): a forced discovery pass persists every REAL probe result (models or
        # an honest demotion, never a 'discovering' placeholder) into the frozen capability_snapshots
        # identity, and the zero-process C9 read serves those rows.
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        env["KAIZEN_REPO_ROOT_REPO"] = str(REPO_ROOT)
        proc = subprocess.run(
            [sys.executable, "-c", _FORCED_PASS_BUILDER],
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(REPO_ROOT), env=env, timeout=120.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("FORCED_PASS_DONE", proc.stdout)
        rc, payload = kaizen(self.root, "C9", "--workspace-root", str(self.root))
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        engines = {engine["id"]: engine for engine in payload["engines"]}
        self.assertEqual(set(engines), {"local_llm", "codex", "claude"})
        self.assertEqual(
            [model["id"] for model in engines["local_llm"]["models"]],
            ["forced-local-model"],
        )
        # Demotions persist honestly; no engine is served as an invented 'discovering' row.
        self.assertEqual(engines["codex"]["availability"]["code"], "DENIED_ENGINE_UNAVAILABLE")
        self.assertEqual(engines["claude"]["availability"]["code"], "DENIED_SDK_UNAVAILABLE")
        for engine in payload["engines"]:
            self.assertTrue(engine.get("probed_at"), engine["id"])
            self.assertNotEqual(engine["availability"].get("state"), "discovering")

    def test_c9_alias_and_code_forms_agree(self) -> None:
        self._build_fixture()
        rc_code, by_code = kaizen(self.root, "C9", "--workspace-root", self.LO_ROOT)
        rc_alias, by_alias = kaizen(self.root, "capability-snapshot", "--workspace-root", self.LO_ROOT)
        self.assertEqual((rc_code, rc_alias), (0, 0), (by_code, by_alias))
        self.assertEqual(_canonical(by_code), _canonical(by_alias))

    # --- zero-process invariants ------------------------------------------------------------------

    def test_c9_returns_empty_ok_with_no_snapshot_and_creates_no_db(self) -> None:
        # A fresh workspace with no persisted snapshot: OK with an empty engines list, no DB minted for a
        # never-initialized plane, and never an invented pending/placeholder engine.
        empty_root = Path(tempfile.mkdtemp(prefix="kaizen-c9-empty-"))
        self.addCleanup(shutil.rmtree, empty_root, ignore_errors=True)
        rc, payload = kaizen(empty_root, "C9", "--workspace-root", self.LO_ROOT)
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        self.assertEqual(payload["engines"], [])
        self.assertEqual(len(payload["provider_targets"]), 7)
        self.assertEqual(payload["workspace_targeting"], {"available": True, "workspace_root": self.LO_ROOT})
        self.assertFalse((empty_root / "AI" / "db" / "kaizen.db").exists(), "a pure read must not create a DB")

    def test_c9_denies_a_missing_workspace_root(self) -> None:
        # A missing --workspace-root returns the DENIED payload on the read-op convention (mirrors C7/C8:
        # the zero-process reads carry the denial in the JSON status, exit 0, and never raise).
        rc, payload = kaizen(self.root, "C9")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "DENIED")
        self.assertEqual(payload["code"], "DENIED_CAPABILITY_WORKSPACE_ROOT")

    def test_c9_succeeds_with_no_daemon_running(self) -> None:
        self._build_fixture()
        status = run(self.root, "daemon", "status", "--json", timeout=30.0)
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertFalse(json.loads(status.stdout)["running"])
        rc, payload = kaizen(self.root, "C9", "--workspace-root", self.LO_ROOT)
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")

    def test_c9_creates_no_daemon_runtime_artifacts(self) -> None:
        self._build_fixture()
        rc, payload = kaizen(self.root, "C9", "--workspace-root", self.LO_ROOT)
        self.assertEqual(rc, 0, payload)
        runtime = self.root / "AI" / "work" / "orchestration" / "runtime"
        names = sorted(path.name for path in runtime.iterdir()) if runtime.exists() else []
        forbidden = {"supervisor.pid", "control.token", "control.addr", "control.sock", "supervisor.lock"}
        self.assertEqual(set(names) & forbidden, set(), names)

    # --- K0 routing -------------------------------------------------------------------------------

    def test_k0_routes_the_capability_snapshot_intent_to_c9(self) -> None:
        rc, payload = kaizen(self.root, "K0", "--query", "read persisted capability snapshot providers zero process")
        self.assertEqual(rc, 0, payload)
        top_codes = [record["code"] for record in payload["records"][:3]]
        self.assertIn("C9", top_codes, payload)
