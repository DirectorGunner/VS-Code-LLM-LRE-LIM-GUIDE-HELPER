"""An explicit K1 scan owns the funnel it started, and only that one (CODEX I-03/INV-05, P-05d).

``K1 --integrity`` reaches the shard through ``scan_code_vector_shard_invariants`` -> a typed funnel
read -> ``request`` -> ``_spawn_funnel``, and nothing in that chain ever stopped the daemon it
started: the funnel then held the shard open for ``DEFAULT_IDLE_SECONDS`` after a one-shot operator
command had exited.

The hard question is which funnel a scan is entitled to stop. ``_spawn_funnel`` is a fire-and-forget
``Popen``, so "a funnel is answering now" says nothing about who started it, and two racing K1s both
see nothing live and both spawn. The predicate proved here is ownership by START LABEL: the seam
mints one per start, the daemon republishes it in its identity file, and the scan owns the incumbent
only when that label is one of its own. The label rather than the pid, because a Windows venv
``python.exe`` is a launcher stub whose ``Popen.pid`` is not the process that ends up holding the
shard. The shutdown then names the funnel's per-run nonce, so a successor that took over in between
refuses it rather than dying for somebody else.

No process is spawned here -- ``subprocess.Popen`` is replaced by an answering machine that publishes
and retires a real identity file. The real-daemon proof is ``tests/test_vector_funnel_lifecycle``.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from unittest import mock

from kaizen_components import agent_runs, db, vector_funnel, vector_registry, vector_store
from kaizen_components.database_lifecycle import queries_and_integrity
from kaizen_components.orchestration import children

from tests._fixture_isolation import guard_path, temp_test_root


def _clean(name: str) -> dict[str, object]:
    return {"invariant": name, "violations": 0, "sample": []}


class _ShardPath:
    """Stands in for the resolved shard path; no file is created (see ``integrity_cases``)."""

    def __init__(self, exists: bool) -> None:
        self._exists = exists

    def exists(self) -> bool:
        return self._exists


class _FakeFunnel:
    """A funnel-shaped answering machine: no process, no transport, a REAL identity file.

    The identity file is real because that is the artefact ownership is decided from -- a fake that
    returned a dict from ``read_identity`` would not prove the scan reads what a daemon publishes.
    """

    def __init__(self, runtime_dir: Path, *, pid: int, nonce: str = "run-one",
                 start_id: str | None = None, listening: bool = False) -> None:
        self.runtime_dir = runtime_dir
        self.pid = pid
        self.nonce = nonce
        self.start_id = start_id
        self.listening = listening
        self.alive = listening
        self.requests: list[tuple[str, dict]] = []
        if listening:
            self.publish()

    # --- daemon-side effects ------------------------------------------------

    def publish(self) -> None:
        (self.runtime_dir / vector_funnel.PIDFILE_NAME).write_text(
            json.dumps({"format": vector_funnel.FUNNEL_PROTOCOL, "corpus_id": "code-vectors",
                        "corpus_type": "code", "pid": self.pid, "nonce": self.nonce,
                        "start_id": self.start_id, "token_sha256": "0" * 64, "endpoint": "pipe",
                        "started_at": "2026-07-30T00:00:00Z"}),
            encoding="utf-8",
        )
        (self.runtime_dir / vector_funnel.TOKEN_NAME).write_text("tok", encoding="utf-8")
        self.listening = True
        self.alive = True

    def retire(self) -> None:
        """What ``run_funnel``'s finally block leaves behind: no process, no identity, no token."""

        for name in (vector_funnel.PIDFILE_NAME, vector_funnel.TOKEN_NAME):
            (self.runtime_dir / name).unlink(missing_ok=True)
        self.listening = False
        self.alive = False

    # --- client-side seam ---------------------------------------------------

    def send(self, corpus_id: str, op: str, args: dict, *, timeout: float = 0.0,
             shard_path: object = None) -> dict:
        self.requests.append((op, dict(args)))
        if not self.listening:
            raise ConnectionError("no funnel token present")
        if op == "shutdown":
            named = args.get("nonce")
            if named is not None and named != self.nonce:
                return {"status": "DENIED", "code": "DENIED_VECTOR_SHUTDOWN_IDENTITY",
                        "corpus_id": corpus_id}
            self.retire()
            return {"status": "OK", "stopping": True}
        if op == "ping":
            return {"status": "OK", "protocol": vector_funnel.FUNNEL_PROTOCOL,
                    "corpus_id": corpus_id, "corpus_type": "code", "pid": self.pid,
                    "nonce": self.nonce, "idle_seconds": 0.0}
        return {"status": "OK", "rows": [], "rowcount": 0}

    def ops(self) -> list[str]:
        return [op for op, _ in self.requests]


class ScanFunnelLifecyclePart:
    """Bound to a ``TestCase`` in ``tests/test_schema``."""

    def _scan(self, *, mode: str = "operator-full", incumbent: _FakeFunnel | None = None,
              foreign_start_id: str | None = None, unlabelled: bool = False,
              touch_shard: bool = True, shard_exists: bool = True):
        """Run the real ``integrity_scan`` with every control leg stubbed and the funnel observed.

        ``incumbent`` is a funnel already answering before the scan starts. ``foreign_start_id``
        makes the spawned funnel publish somebody else's label, which is how the lost-lifetime-lock
        race is staged: our start loses, and the winner republishes its own. ``unlabelled`` stages a
        daemon nobody claimed -- a funnel started before this contract, or by hand.

        Returns the report, the funnel, and the runtime directory's residue sampled BEFORE the
        throwaway root is torn down -- an assertion after teardown would read "the file is gone"
        from the cleanup instead of from the funnel.
        """

        with temp_test_root(prefix="k1-funnel-") as root:
            runtime = guard_path(root / "vector" / "code-vectors", test_root=root)
            runtime.mkdir(parents=True)
            funnel = incumbent or _FakeFunnel(runtime, pid=4242)
            if incumbent is not None:
                funnel.runtime_dir = runtime
                funnel.publish()

            def popen(command, **_kwargs):
                """The spawn seam: a daemon appears and republishes the label it was handed.

                Reading the label off the command line is the point -- it proves the seam hands one
                to the process it starts, which is the whole basis of the ownership claim.
                """

                handed = command[command.index("--start-id") + 1]
                funnel.start_id = None if unlabelled else (foreign_start_id or handed)
                funnel.publish()
                return mock.Mock(pid=999999)

            def shard_leg():
                if touch_shard:
                    # Any op reaching the seam spawns a funnel; the typed id page is the one the
                    # real leg issues since plan task 6.1, and it replaced the ``vector/exec``
                    # probe this used when 6.3 removed that endpoint.
                    vector_store.request("code-vectors", "vector/id-page",
                                         {"scope": "line", "storage": "float32"})
                return [_clean("code_vector_blank_absence")]

            with mock.patch.object(db, "REFERENCES", []), \
                    mock.patch.object(db, "ensure_schema"), \
                    mock.patch.object(db, "read_retry", side_effect=lambda operation: operation(None)), \
                    mock.patch.object(agent_runs, "find_child_leaks",
                                      return_value=_clean("parent_completed_with_live_children")), \
                    mock.patch("kaizen_components.orchestration.model_io_protocol.scan_model_io_invariants",
                               return_value=_clean("model_io_integrity")), \
                    mock.patch("kaizen_components.orchestration.provider_io_store.scan_provider_io_invariants",
                               return_value=_clean("provider_io_exact_append_only")), \
                    mock.patch("kaizen_components.code_vectors.integrity.scan_code_line_audit_invariants",
                               return_value=[_clean("verification_code_singletons")]), \
                    mock.patch("kaizen_components.code_vectors.integrity.scan_code_vector_shard_invariants",
                               side_effect=shard_leg), \
                    mock.patch.object(vector_registry, "funnel_runtime_dir", return_value=runtime), \
                    mock.patch.object(vector_registry, "corpus_row",
                                      return_value={"corpus_id": "code-vectors", "funnel_pid": None}), \
                    mock.patch.object(vector_registry, "shard_file", return_value=_ShardPath(shard_exists)), \
                    mock.patch.object(vector_store, "_send", side_effect=funnel.send), \
                    mock.patch.object(vector_store.subprocess, "Popen", side_effect=popen), \
                    mock.patch.object(vector_store, "_FUNNEL_EXIT_WAIT_SECONDS", 2.0, create=True), \
                    mock.patch.object(children, "pid_alive", side_effect=lambda pid: funnel.alive):
                report = queries_and_integrity.integrity_scan(mode=mode)
            residue = {name: (runtime / name).exists()
                       for name in (vector_funnel.PIDFILE_NAME, vector_funnel.TOKEN_NAME)}
            return report, funnel, residue

    # --- the funnel a scan started -----------------------------------------

    def test_a_scan_that_started_a_funnel_stops_it_naming_its_own_run(self) -> None:
        """The headline obligation: started by this scan, stopped by this scan, exit and cleanup proved."""

        report, funnel, residue = self._scan()
        self.assertIn("shutdown", funnel.ops(),
                      "the scan never asked the funnel it started to stop")
        lifecycle = report["funnel_lifecycle"]
        self.assertIs(lifecycle["started"], True, lifecycle)
        self.assertEqual(lifecycle["shutdown"], "authenticated", lifecycle)
        self.assertEqual(lifecycle["pid"], 4242, lifecycle)
        # The funnel that answered republished the label this scan minted for it.
        self.assertEqual(lifecycle["starts"], [funnel.start_id], lifecycle)
        # Authenticated means the request NAMED the run: an unnamed shutdown stops whatever is there.
        named = [args for op, args in funnel.requests if op == "shutdown"]
        self.assertEqual([args.get("nonce") for args in named], [funnel.nonce], named)
        # Exit and cleanup are verified, not assumed.
        self.assertIs(lifecycle["exited"], True, lifecycle)
        self.assertIs(lifecycle["cleaned"]["identity_file"], True, lifecycle)
        self.assertIs(lifecycle["cleaned"]["token_file"], True, lifecycle)
        self.assertIs(lifecycle["verified"], True, lifecycle)
        self.assertEqual(residue, {vector_funnel.PIDFILE_NAME: False, vector_funnel.TOKEN_NAME: False},
                         "the stopped funnel left its identity or token behind")

    def test_the_scan_keeps_its_integrity_result_and_gains_the_lifecycle_record(self) -> None:
        """The lifecycle is additive: K1's aggregate and its typed domains are unchanged."""

        report, _, _ = self._scan()
        self.assertIs(report["ok"], True, report)
        self.assertEqual(report["scan_mode"], "operator-full")
        self.assertEqual(report["domains"]["derived_vectors"]["state"], "ready")
        self.assertEqual(report["funnel_lifecycle"]["corpus_id"], "code-vectors")

    # --- the funnel a scan did NOT start ------------------------------------

    def test_a_funnel_that_was_already_live_is_left_running(self) -> None:
        """A scan that started nothing owns nothing: the operator's funnel survives its own K1."""

        report, funnel, residue = self._scan(
            incumbent=_FakeFunnel(Path("."), pid=99, nonce="theirs", start_id="theirs-start"))
        self.assertNotIn("shutdown", funnel.ops(),
                         "the scan stopped a funnel it did not start")
        lifecycle = report["funnel_lifecycle"]
        self.assertIs(lifecycle["started"], False, lifecycle)
        self.assertEqual(lifecycle["shutdown"], "none", lifecycle)
        self.assertEqual(lifecycle["starts"], [], lifecycle)
        self.assertTrue(funnel.alive, "the incumbent funnel was killed")
        self.assertIs(residue[vector_funnel.PIDFILE_NAME], True,
                      "the incumbent's identity file was retired by a scan that does not own it")

    def test_losing_the_lifetime_lock_race_leaves_the_winner_alone(self) -> None:
        """We started a daemon, but the identity carries somebody else's label: ours lost and exited.

        This is the case a "was anything live before, is anything live now" predicate gets wrong --
        it sees absence then presence and concludes ownership. Ownership is the published label.
        """

        report, funnel, _ = self._scan(foreign_start_id="another-scans-start")
        self.assertNotIn("shutdown", funnel.ops(),
                         "the scan stopped the funnel that won the lifetime lock")
        lifecycle = report["funnel_lifecycle"]
        self.assertIs(lifecycle["started"], False, lifecycle)
        self.assertEqual(lifecycle["shutdown"], "not_owned", lifecycle)
        self.assertEqual(len(lifecycle["starts"]), 1, lifecycle)
        self.assertNotIn("another-scans-start", lifecycle["starts"], lifecycle)
        self.assertEqual(lifecycle["incumbent_start_id"], "another-scans-start", lifecycle)
        self.assertTrue(funnel.alive)

    def test_a_funnel_that_publishes_no_label_is_never_claimed(self) -> None:
        """A daemon started by something that claimed nothing belongs to nobody: leave it running."""

        report, funnel, _ = self._scan(unlabelled=True)
        self.assertNotIn("shutdown", funnel.ops(), "an unlabelled funnel was claimed")
        self.assertEqual(report["funnel_lifecycle"]["shutdown"], "not_owned",
                         report["funnel_lifecycle"])

    def test_startup_safe_reports_a_lifecycle_that_started_and_stopped_nothing(self) -> None:
        """The record is emitted in both modes, so "boot touched no funnel" is a stated fact."""

        report, funnel, _ = self._scan(mode="startup-safe", shard_exists=True)
        self.assertEqual(funnel.ops(), [], funnel.ops())
        lifecycle = report["funnel_lifecycle"]
        self.assertIs(lifecycle["started"], False, lifecycle)
        self.assertEqual(lifecycle["shutdown"], "none", lifecycle)

    def test_an_absent_shard_still_reports_a_lifecycle(self) -> None:
        """The shard-absent early return is a real scan outcome; the field must not silently vanish."""

        report, funnel, _ = self._scan(touch_shard=False, shard_exists=False)
        self.assertEqual(funnel.ops(), [], funnel.ops())
        self.assertEqual(report["funnel_lifecycle"]["shutdown"], "none")

    # --- the funnel's own side of the handshake -----------------------------

    def _service(self, nonce: str = "mine"):
        """A ``FunnelService`` without its shard connection: the shutdown branch needs three fields."""

        service = object.__new__(vector_funnel.FunnelService)
        service.corpus_id = "code-vectors"
        service.corpus_type = "code"
        service.nonce = nonce
        service.stop_event = threading.Event()
        return service

    def test_a_shutdown_naming_another_run_is_refused(self) -> None:
        """The nonce closes the gap between deciding to stop a funnel and reaching its successor."""

        service = self._service()
        denied = service.handle({"op": "shutdown", "args": {"nonce": "theirs"}})
        self.assertEqual(denied["status"], "DENIED", denied)
        self.assertEqual(denied["code"], "DENIED_VECTOR_SHUTDOWN_IDENTITY", denied)
        self.assertFalse(service.stop_event.is_set(), "a refused shutdown still stopped the funnel")

    def test_a_shutdown_naming_this_run_is_accepted(self) -> None:
        service = self._service()
        accepted = service.handle({"op": "shutdown", "args": {"nonce": "mine"}})
        self.assertEqual(accepted["status"], "OK", accepted)
        self.assertTrue(service.stop_event.is_set())

    def test_an_unnamed_shutdown_still_stops_the_funnel(self) -> None:
        """``code_vectors/legacy_reset`` deliberately stops whatever holds the corpus; keep it working."""

        service = self._service()
        accepted = service.handle({"op": "shutdown", "args": {}})
        self.assertEqual(accepted["status"], "OK", accepted)
        self.assertTrue(service.stop_event.is_set())
