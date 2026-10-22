"""External project runtime and machine fleet ownership over isolated fixture roots."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.fleet import holder, records, store
from kaizen_components.orchestration import children, policy
from kaizen_components.orchestration.adapters import create_adapter
from kaizen_components.orchestration.artifact_cache import ArtifactCache
from kaizen_components.orchestration.supervision.adapter_lifecycle import SupervisorAdapterLifecyclePart


class ProjectRuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="project-runtime-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.source = self.base / "source"
        self.data = self.base / "PROJECTS" / "Kaizen_source"
        self.source.mkdir()
        self.data.mkdir(parents=True)

    def test_real_codex_constructor_through_supervisor(self):
        vendor = self.data / "runtime/orchestration/runtime/vendor-driving/codex/run"
        fake = SimpleNamespace(
            workspace_root=self.source, repo_root=self.data, _adapter_factory=None,
            _make_recorder=lambda _: lambda event: None,
            _new_vendor_runtime=lambda _: (vendor, {"CODEX_HOME": str(vendor / "codex-home")}),
            log=lambda _: None,
        )
        snapshot = Mock(spec=policy.PolicySnapshot)
        snapshot.build_engine.return_value = object()
        adapter = SupervisorAdapterLifecyclePart._build_driven_adapter(fake, "run", {"engine_name": "codex"}, snapshot)
        adapter._create_private_runtime(str(self.source))
        self.assertTrue(adapter._runtime_home.is_relative_to(self.data))
        self.assertEqual(list(self.source.iterdir()), [])
        self.assertEqual(adapter._stop_runtime(), [])
        self.assertIsNone(adapter._runtime_dir)

    def test_codex_refuses_another_projects_home(self):
        adapter = create_adapter("codex", object(), workspace_root=self.source, data_root=self.data,
                                 codex_home=str(self.base / "PROJECTS" / "Kaizen_other" / "runtime" / "home"))
        with self.assertRaises(Exception) as raised:
            adapter._create_private_runtime(str(self.source))
        self.assertIn("runtime", str(raised.exception))
        self.assertFalse((self.base / "PROJECTS" / "Kaizen_other").exists())
        self.assertEqual(list(self.source.iterdir()), [])

    def test_artifact_roundtrip_uses_data_root(self):
        cache = ArtifactCache(self.data)
        artifact = cache.store("context", b"selected source text", scope_id="run")
        loaded = cache.read("context", artifact.artifact_ref)
        self.assertEqual(loaded, b"selected source text")
        self.assertTrue(cache.cache_root.is_relative_to(self.data / "runtime"))
        self.assertEqual(list(self.source.iterdir()), [])


class FleetOwnershipTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="fleet-holder-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.holder_path = self.base / "runtime/fleet/holder.json"
        for name, value in (("TOOL_ROOT", self.base), ("HOLDER_PATH", self.holder_path)):
            replacement = patch.object(holder, name, value)
            replacement.start()
            self.addCleanup(replacement.stop)
        environment = patch.dict(os.environ, {"DEVROOT": str(self.base)})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(lambda: holder.release_holder(pid=os.getpid(), nonce="first"))
        self.addCleanup(lambda: holder.release_holder(pid=os.getpid(), nonce="second"))

    def claim(self, name="one", nonce="first"):
        data = self.base / name
        runtime = data / "runtime/orchestration/runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        (runtime / "supervisor.pid").write_text(json.dumps({"pid": os.getpid(), "nonce": nonce}), encoding="utf-8")
        holder.claim_holder(pid=os.getpid(), nonce=nonce, data_root=data, runtime_dir=runtime)
        return data, runtime

    def test_second_project_cannot_claim_and_first_stays_unchanged(self):
        self.claim()
        original = self.holder_path.read_bytes()
        with self.assertRaises(KaizenDenied):
            self.claim("two", "second")
        self.assertEqual(self.holder_path.read_bytes(), original)
        self.assertTrue(store.daemon_is_live())

    def test_breakglass_refuses_daemon_and_lifetime_lock(self):
        self.claim()
        with self.assertRaises(KaizenDenied), patch.object(store, "FleetStore") as factory:
            store.open_store_breakglass()
        factory.assert_not_called()
        holder.release_holder(pid=os.getpid(), nonce="first")
        _authority, release = holder.acquire_store_lock()
        try:
            with self.assertRaises(KaizenDenied):
                self.claim("two", "second")
        finally:
            release()
        self.claim("two", "second")

    def test_stale_pidfile_nonce_is_not_routing_authority(self):
        _data, runtime = self.claim()
        (runtime / "supervisor.pid").write_text(json.dumps({"pid": os.getpid(), "nonce": "other"}), encoding="utf-8")
        self.assertIsNone(holder.live_holder())
        with self.assertRaises(KaizenDenied), patch.object(store, "FleetStore") as factory:
            store.open_store_breakglass()
        factory.assert_not_called()

    def test_release_and_reclaim(self):
        self.claim()
        self.assertFalse(holder.release_holder(pid=os.getpid(), nonce="second"))
        self.assertTrue(holder.release_holder(pid=os.getpid(), nonce="first"))
        self.assertFalse(self.holder_path.exists())
        self.claim("two", "second")
        self.assertEqual(holder.live_holder()["nonce"], "second")

    def test_other_process_excludes_open_and_dead_owner_can_be_replaced(self):
        script = self.base / "fleet_child.py"
        script.write_text("\n".join([
            "import json, os, sys",
            "from pathlib import Path",
            "from kaizen_components.fleet import holder",
            "base = Path(sys.argv[1])",
            "holder.TOOL_ROOT = base",
            "holder.HOLDER_PATH = base / 'runtime/fleet/holder.json'",
            "runtime = base / 'child/runtime/orchestration/runtime'",
            "runtime.mkdir(parents=True)",
            "identity = {'pid': os.getpid(), 'nonce': 'child'}",
            "(runtime / 'supervisor.pid').write_text(json.dumps(identity), encoding='utf-8')",
            "holder.claim_holder(**identity, data_root=base / 'child', runtime_dir=runtime)",
            "print('ready', flush=True)",
            "sys.stdin.read()",
        ]) + "\n", encoding="utf-8")
        owned = children.spawn_owned([sys.executable, str(script), str(self.base)],
                                     env=dict(os.environ), stdin=subprocess.PIPE)
        child = owned.process
        try:
            self.assertEqual(child.stdout.readline().strip(), "ready")
            with self.assertRaises(KaizenDenied):
                self.claim()
            self.assertEqual(holder.live_holder()["nonce"], "child")
            daemon_pid = holder.live_holder()["pid"]
            self.assertTrue(owned.owns_pid(daemon_pid))
            owned.kill_tree()
            deadline = time.monotonic() + 5
            while children.pid_alive(daemon_pid) and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertFalse(children.pid_alive(daemon_pid))
            self.assertIsNone(holder.live_holder())
            self.claim()
            self.assertEqual(holder.live_holder()["nonce"], "first")
        finally:
            owned.kill_tree()
            for stream in (child.stdin, child.stdout, child.stderr):
                stream.close()

    def test_loopback_routes_to_other_projects_holder(self):
        data, runtime = self.claim()
        (runtime / "control.token").write_text("fixture-token", encoding="utf-8")
        with patch("kaizen_components.orchestration.loopback.send_request", return_value={"status": "OK"}) as send:
            reply = records._loopback_send("fleet/test", {})
        self.assertEqual(reply["via"], "loopback")
        self.assertEqual(send.call_args.args[:2], (data, runtime))
        self.assertEqual(send.call_args.args[2]["token"], "fixture-token")

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        'kaizen_components.fleet.holder',
        'kaizen_components.fleet.store',
        'kaizen_components.artifact_cache',
    ],
    "effect": "subprocess",
}
