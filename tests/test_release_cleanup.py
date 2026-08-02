"""Focused filesystem-state evidence contracts for release cleanup."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import release_validation
from tests._fixture_isolation import inherited_test_root
from tests.release_cleanup import (
    FilesystemSnapshot,
    FilesystemState,
    retire_new_empty_directories,
    snapshot_filesystem,
)
from tests.release_process_snapshot import ProcessSnapshot


def _identity_field(state: FilesystemState, name: str) -> str:
    fields = dict(item.split("=", 1) for item in state.identity.split(","))
    return fields[name]


class ReleaseCleanupTest(unittest.TestCase):
    def _cleanup_check(
        self,
        before: FilesystemSnapshot,
        after: FilesystemSnapshot,
    ) -> release_validation.Check:
        with mock.patch.object(
            release_validation,
            "_snapshot_entries",
            return_value=frozenset(),
        ), mock.patch.object(
            release_validation,
            "_snapshot_filesystem",
            return_value=after,
        ), mock.patch.object(
            release_validation,
            "_retire_new_empty_directories",
            return_value=(),
        ), mock.patch.object(
            release_validation,
            "process_snapshot",
            return_value=ProcessSnapshot({}),
        ):
            return release_validation._cleanup_check(
                run_id="20250101T000000000000Z",
                before_work=frozenset(),
                before_runtime=before,
                before_processes=ProcessSnapshot({}),
                launched_processes=frozenset(),
                wsl_evaluated=True,
            )

    def test_same_bytes_rewritten_at_a_new_mtime_are_modified(self) -> None:
        with tempfile.TemporaryDirectory(dir=inherited_test_root()) as temp:
            runtime = Path(temp)
            payload = runtime / "state.json"
            payload.write_text("{}", encoding="utf-8")
            before = snapshot_filesystem(runtime)
            prior = before.by_path()["state.json"]
            payload.write_text("{}", encoding="utf-8")
            written = payload.stat()
            new_mtime = int(_identity_field(prior, "mtime_ns")) + 2_000_000_000
            os.utime(payload, ns=(written.st_atime_ns, new_mtime))
            after = snapshot_filesystem(runtime)

        current = after.by_path()["state.json"]
        self.assertEqual(_identity_field(prior, "sha256"), _identity_field(current, "sha256"))
        self.assertNotEqual(prior.identity, current.identity)
        changes = release_validation._snapshot_changes(before, after)
        self.assertTrue(any(change.startswith("modified path=state.json ") for change in changes))

    def test_cleanup_reports_every_runtime_state_change_exactly(self) -> None:
        before = FilesystemSnapshot((
            FilesystemState("modified.json", "file", "mtime_ns=1,sha256=aaa"),
            FilesystemState("removed.lock", "file", "mtime_ns=1,sha256=bbb"),
            FilesystemState("typed", "file", "mtime_ns=1,sha256=ccc"),
            FilesystemState("untouched", "directory"),
        ))
        after = FilesystemSnapshot((
            FilesystemState("added.sock", "socket"),
            FilesystemState("modified.json", "file", "mtime_ns=2,sha256=aaa"),
            FilesystemState("typed", "directory"),
            FilesystemState("untouched", "directory"),
        ))

        check = self._cleanup_check(before, after)

        self.assertEqual(check.status, "FAIL")
        self.assertIn("runtime_change=added path=added.sock state=socket", check.output_tail)
        self.assertIn("runtime_change=modified path=modified.json", check.output_tail)
        self.assertIn("runtime_change=removed path=removed.lock", check.output_tail)
        self.assertIn("runtime_change=type_changed path=typed", check.output_tail)
        self.assertNotIn("runtime_change=modified path=untouched", check.output_tail)

    def test_cleanup_accepts_untouched_preexisting_runtime_state(self) -> None:
        before = FilesystemSnapshot((
            FilesystemState("orchestration", "directory", "mode=777,mtime_ns=1"),
            FilesystemState(
                "orchestration/state.json",
                "file",
                "mode=666,size=2,mtime_ns=1,sha256=aaa",
            ),
        ))

        check = self._cleanup_check(before, before)

        self.assertEqual(check.status, "PASS", check.output_tail)
        self.assertNotIn("runtime_change=", check.output_tail)

    def test_incomplete_runtime_snapshot_is_an_error(self) -> None:
        before = FilesystemSnapshot(errors=("state.json: PermissionError: denied",))

        check = self._cleanup_check(before, FilesystemSnapshot())

        self.assertEqual(check.status, "ERROR")
        self.assertIn("runtime_evidence_error=before: state.json", check.output_tail)

    def test_snapshot_does_not_traverse_a_symlink(self) -> None:
        with tempfile.TemporaryDirectory(dir=inherited_test_root()) as temp:
            container = Path(temp)
            runtime = container / "runtime"
            target = container / "target"
            runtime.mkdir()
            target.mkdir()
            (target / "outside.txt").write_text("outside", encoding="utf-8")
            link = runtime / "linked"
            try:
                link.symlink_to(target, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlink unavailable: {error}")
            snapshot = snapshot_filesystem(runtime)

        self.assertEqual(snapshot.errors, ())
        self.assertIn(snapshot.by_path()["linked"].kind, {"symlink", "junction"})
        self.assertNotIn("linked/outside.txt", snapshot.paths)

    def test_retired_empty_directory_still_changes_parent_identity(self) -> None:
        with tempfile.TemporaryDirectory(dir=inherited_test_root()) as temp:
            runtime = Path(temp)
            before = snapshot_filesystem(runtime)
            created = runtime / "ephemeral"
            created.mkdir()
            errors = retire_new_empty_directories(runtime, before)
            prior_mtime = int(_identity_field(before.by_path()["."], "mtime_ns"))
            current = runtime.stat()
            if current.st_mtime_ns == prior_mtime:
                os.utime(runtime, ns=(current.st_atime_ns, prior_mtime + 2_000_000_000))
            after = snapshot_filesystem(runtime)
            retired = not created.exists()

        self.assertEqual(errors, ())
        self.assertTrue(retired)
        changes = release_validation._snapshot_changes(before, after)
        self.assertEqual(len(changes), 1)
        self.assertTrue(changes[0].startswith("modified path=. before=directory:"))


if __name__ == "__main__":
    unittest.main()
