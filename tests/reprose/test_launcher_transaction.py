"""Abandoned startup cleanup authority and committed-work isolation."""

from copy import deepcopy
from pathlib import Path
import tempfile
import os
import unittest
from unittest.mock import patch

from kaizen_components.reprose_engine.controllers import launcher_job as jobs
from kaizen_components.reprose_engine.controllers import launcher_recovery as recovery
from kaizen_components.reprose_engine.controllers import launcher_transaction as transaction


class TransactionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.creator = {"state": "ok", "pid": 123, "creation_time_100ns": 100, "image_path": "C:\\python.exe"}
        self.journal = recovery.LaunchJournal.create(
            self.directory, recovery.launch_id(), windows=True, creator_identity=self.creator, contained=True,
        )
        self.journal.prepare_controller(1, self.directory / f"controller-{self.journal.payload['launch_id']}-1.log", activated=False)
        self.record = self.journal.payload
        self.name = self.record["controllers"][0]["job_name"]
        self.empty = {"state": "empty", "reason": "job_empty", "active_processes": 0, "name": self.name}
        self.active = {"state": "active", "reason": "job_active", "active_processes": 2, "name": self.name}
        self.dead = {"state": "unavailable", "reason": "exited"}
        self.query = patch.object(jobs, "inspect_name", return_value=self.active)
        self.terminate = patch.object(jobs, "terminate_and_wait", return_value=self.empty)
        self.inspect = self.query.start()
        self.stop = self.terminate.start()
        self.addCleanup(self.query.stop)
        self.addCleanup(self.terminate.stop)

    def reconcile(self, *, apply=True, observation=None):
        return transaction.reconcile(self.directory, self.record, apply=apply,
                                     capture_identity=lambda pid: self.dead if observation is None else observation)

    def commit(self):
        self.journal.record_process(1, {"pid": 456, "birth_identity": {**self.creator, "pid": 456}})
        self.journal.record_activation(1)
        self.journal.record_launch_complete()

    def test_interrupted_pending_pid_recovers_exact_job(self):
        proof, problem = self.reconcile()
        self.assertIsNone(problem)
        self.assertIsNone(transaction.proof_problem(self.directory, self.record, proof))
        self.stop.assert_called_once_with(self.name)

    def test_preview_plans_cleanup_without_mutation_or_terminal_absence(self):
        original = self.journal.path.read_bytes()
        proof, problem = self.reconcile(apply=False)
        self.assertIsNone(problem)
        self.stop.assert_not_called()
        self.assertIsNotNone(transaction.proof_problem(self.directory, self.record, proof))
        self.assertEqual(original, self.journal.path.read_bytes())

    def test_live_or_unknown_launcher_never_authorizes_cleanup(self):
        for observed in (self.creator, {"state": "unavailable", "reason": "access_denied"}):
            with self.subTest(observed=observed):
                proof, problem = self.reconcile(observation=observed)
                self.assertIsNone(proof)
                self.assertTrue(problem)
        self.inspect.assert_not_called()
        self.stop.assert_not_called()

    def test_reused_creator_pid_is_not_a_live_launcher(self):
        proof, problem = self.reconcile(observation={**self.creator, "creation_time_100ns": 200})
        self.assertIsNone(problem)
        self.assertIsNone(transaction.proof_problem(self.directory, self.record, proof))

    def test_committed_active_work_is_never_cancelled(self):
        self.commit()
        proof, problem = self.reconcile()
        self.assertTrue(proof["active_launch"])
        self.assertIsNone(problem)
        self.stop.assert_not_called()

    def test_committed_empty_job_does_not_require_launcher_exit(self):
        self.commit()
        self.inspect.return_value = self.empty
        proof, problem = self.reconcile(observation=self.creator)
        self.assertIsNone(problem)
        self.assertIsNone(transaction.proof_problem(self.directory, self.record, proof))
        self.stop.assert_not_called()

    def test_unknown_query_and_failed_cleanup_block(self):
        unknown = {"state": "unavailable", "reason": "access_denied", "active_processes": None}
        self.inspect.return_value = unknown
        self.assertIsNone(self.reconcile()[0])
        self.stop.assert_not_called()
        self.inspect.return_value = self.active
        self.stop.return_value = unknown
        self.assertIsNone(self.reconcile()[0])

    def test_forged_job_or_missing_contract_never_targets_processes(self):
        original = deepcopy(self.record)
        for key, value in (("job_contract", "windows-job-list/v1"), ("job_name", "wrong"),
                           ("launch_token", "bad"), ("log_path", str(self.directory / "wrong.log"))):
            self.record = deepcopy(original)
            self.record["controllers"][0][key] = value
            self.assertIsNone(self.reconcile()[0])
        self.stop.assert_not_called()
        self.inspect.assert_not_called()

    def test_saved_proof_requires_matching_name_and_zero_active_processes(self):
        proof, _ = self.reconcile()
        for key, value in (("state", "active"), ("active_processes", 1), ("reason", "job_open_failed")):
            altered = deepcopy(proof)
            altered["controllers"][0]["observation"][key] = value
            self.assertTrue(transaction.proof_problem(self.directory, self.record, altered))
        altered = deepcopy(proof)
        altered["controllers"][0]["job_name"] = "wrong"
        self.assertTrue(transaction.proof_problem(self.directory, self.record, altered))

    def test_journal_commit_retries_transient_windows_reader_sharing(self):
        original = recovery.os.replace
        failure = PermissionError("shared reader")
        failure.winerror = 32
        calls = 0

        def replace(source, target):
            nonlocal calls
            calls += 1
            if calls < 3:
                raise failure
            return original(source, target)

        with patch.object(recovery.os, "replace", side_effect=replace), patch.object(recovery.time, "sleep"):
            self.journal.record_launch_complete()
        self.assertEqual(calls, 3)
        self.assertIn(b"launch_complete_at", self.journal.path.read_bytes())

    def test_permanent_commit_denial_removes_uncommitted_temporary(self):
        failure = PermissionError("persistent denial")
        failure.winerror = 5
        original = self.journal.path.read_bytes()
        with patch.object(recovery.os, "replace", side_effect=failure), \
                patch.object(recovery.time, "monotonic", side_effect=[0, 4]):
            with self.assertRaises(PermissionError):
                self.journal.record_launch_complete()
        self.assertEqual(original, self.journal.path.read_bytes())
        self.assertFalse(list(self.directory.glob("*.tmp")))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.reprose_engine.controllers.launcher_job",
        "kaizen_components.reprose_engine.controllers.launcher_recovery",
        "kaizen_components.reprose_engine.controllers.launcher_transaction",
    ],
}


if __name__ == "__main__":
    unittest.main()
