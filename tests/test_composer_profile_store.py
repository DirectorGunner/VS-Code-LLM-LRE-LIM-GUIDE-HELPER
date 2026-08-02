"""Encrypted composer Profile state and one-time-passphrase transfer contracts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tests._fixture_isolation import inherited_test_root

import sqlite3


REPO_ROOT = Path(__file__).resolve().parents[1]
KAIZEN = REPO_ROOT / "kaizen.py"
TEST_TEMP_ROOT = inherited_test_root() / "test-temp"


def profile(
    profile_id: str,
    name: str = "Work",
    auth_mode: str = "subscription",
    *,
    created_at: int | None = None,
    updated_at: int | None = None,
) -> dict[str, Any]:
    value: dict[str, Any] = {"id": profile_id, "serviceValue": "engine:codex", "name": name, "authMode": auth_mode}
    if created_at is not None:
        value["createdAt"] = created_at
    if updated_at is not None:
        value["updatedAt"] = updated_at
    return value


def state(*profiles: dict[str, str]) -> dict[str, Any]:
    return {
        "version": 1,
        "mru": {"services": ["engine:codex"], "modelsByService": {"engine:codex": ["gpt-5"]}},
        "profiles": list(profiles),
        "selectedProfileByService": {"engine:codex": profiles[0]["id"]} if profiles else {},
    }


class ComposerProfileStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        TEST_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="composer-profile-store-", dir=TEST_TEMP_ROOT)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        self.destination = self.root / "destination"
        self.source.mkdir()
        self.destination.mkdir()
        # Creating a database is K1's deliberate job; no operation stands one up as a side effect,
        # so each plane this suite writes profiles into must be initialized first.
        for plane in (self.source, self.destination):
            completed = subprocess.run(
                [sys.executable, str(KAIZEN), "K1", "--json"],
                cwd=REPO_ROOT,
                env={**os.environ, "KAIZEN_REPO_ROOT": str(plane)},
                text=True, encoding="utf-8",
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=False,
            )
            self.assertEqual(completed.returncode, 0,
                             f"K1 init failed for {plane}: {completed.stderr or completed.stdout}")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def request(self, root: Path, request: dict[str, Any]) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
        environment = os.environ.copy()
        environment["KAIZEN_REPO_ROOT"] = str(root)
        completed = subprocess.run(
            [sys.executable, str(KAIZEN), "profile-store", "--json"],
            cwd=REPO_ROOT,
            env=environment,
            input=json.dumps(request, ensure_ascii=False),
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=20,
            check=False,
        )
        output = completed.stdout.strip() or completed.stderr.strip()
        self.assertTrue(output, completed)
        return completed, json.loads(output)

    @staticmethod
    def settings(root: Path) -> dict[str, str]:
        connection = sqlite3.connect(str(root / "AI" / "db" / "kaizen.db"))
        try:
            return {str(key): str(value) for key, value in connection.execute(
                "SELECT key, value FROM db_settings WHERE key LIKE 'composer_profile_%' ORDER BY key"
            ).fetchall()}
        finally:
            connection.close()

    def test_workspace_state_is_sanitized_and_ciphertext_only(self) -> None:
        dirty = state(profile("profile:work", "  \u202e Work\x00   Account  "))
        completed, saved = self.request(self.source, {"action": "save", "state": dirty})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(saved["state"]["profiles"][0]["name"], "Work Account")

        completed, loaded = self.request(self.source, {"action": "load"})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(loaded["state"], saved["state"])

        settings = self.settings(self.source)
        self.assertEqual(set(settings), {"composer_profile_key_v1", "composer_profile_state_v1"})
        self.assertNotIn("Work Account", settings["composer_profile_state_v1"])
        self.assertNotIn("engine:codex", settings["composer_profile_state_v1"])
        self.assertNotEqual(settings["composer_profile_key_v1"], settings["composer_profile_state_v1"])

    def test_bundle_authenticates_then_reencrypts_under_destination_key(self) -> None:
        passphrase = "one-time transfer passphrase 123!"
        bundle = self.root / "profiles.akprofile"
        self.request(self.source, {"action": "save", "state": state(profile("profile:work"))})
        source_settings = self.settings(self.source)

        completed, exported = self.request(self.source, {
            "action": "export",
            "destinationPath": str(bundle),
            "passphrase": passphrase,
            "allowOverwrite": False,
        })
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(exported["profileCount"], 1)
        bundle_text = bundle.read_text(encoding="utf-8")
        self.assertNotIn(passphrase, bundle_text)
        self.assertNotIn("Work", bundle_text)
        self.assertEqual(list(self.root.glob(".profiles.akprofile.*.tmp")), [])

        completed, denied = self.request(self.destination, {
            "action": "inspect-import",
            "sourcePath": str(bundle),
            "passphrase": "wrong passphrase value",
        })
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(denied["code"], "DENIED_PROFILE_BUNDLE_AUTH")
        self.assertNotIn("wrong passphrase value", completed.stdout + completed.stderr)

        completed, inspected = self.request(self.destination, {
            "action": "inspect-import",
            "sourcePath": str(bundle),
            "passphrase": passphrase,
        })
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(inspected["profiles"], [profile("profile:work")])
        self.assertEqual(inspected["conflicts"], [])

        completed, imported = self.request(self.destination, {
            "action": "import",
            "sourcePath": str(bundle),
            "passphrase": passphrase,
            "conflictPolicy": "abort",
        })
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(imported["importedCount"], 1)
        destination_settings = self.settings(self.destination)
        self.assertNotEqual(source_settings["composer_profile_key_v1"], destination_settings["composer_profile_key_v1"])
        self.assertNotEqual(source_settings["composer_profile_state_v1"], destination_settings["composer_profile_state_v1"])
        _, loaded = self.request(self.destination, {"action": "load"})
        self.assertEqual(loaded["state"]["profiles"], [profile("profile:work")])
        self.assertEqual(loaded["state"]["mru"], {"services": [], "modelsByService": {}})

    def test_import_requires_explicit_conflict_policy_and_never_mutates_on_abort(self) -> None:
        passphrase = "single-use conflict passphrase"
        bundle = self.root / "conflict.akprofile"
        self.request(self.source, {"action": "save", "state": state(profile("profile:source", "Client"))})
        self.request(self.source, {
            "action": "export", "destinationPath": str(bundle), "passphrase": passphrase, "allowOverwrite": False,
        })
        original = state(profile("profile:destination", "client", "api-key"))
        self.request(self.destination, {"action": "save", "state": original})

        completed, denied = self.request(self.destination, {
            "action": "import", "sourcePath": str(bundle), "passphrase": passphrase, "conflictPolicy": "abort",
        })
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(denied["code"], "DENIED_PROFILE_BUNDLE_CONFLICT")
        _, after_abort = self.request(self.destination, {"action": "load"})
        self.assertEqual(after_abort["state"]["profiles"], original["profiles"])

        completed, kept = self.request(self.destination, {
            "action": "import", "sourcePath": str(bundle), "passphrase": passphrase, "conflictPolicy": "keep-existing",
        })
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual((kept["importedCount"], kept["skippedCount"]), (0, 1))

        completed, replaced = self.request(self.destination, {
            "action": "import", "sourcePath": str(bundle), "passphrase": passphrase, "conflictPolicy": "replace-existing",
        })
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual((replaced["importedCount"], replaced["replacedCount"]), (1, 1))
        self.assertEqual(replaced["state"]["profiles"], [profile("profile:source", "Client")])
        self.assertEqual(replaced["state"]["selectedProfileByService"], {})

    def test_import_resolves_each_conflict_from_timestamped_source_and_workspace_metadata(self) -> None:
        passphrase = "per-profile resolution passphrase"
        bundle = self.root / "per-profile.akprofile"
        source_profiles = [
            profile("profile:source-a", "Client A", created_at=100, updated_at=300),
            profile("profile:source-b", "Client B", created_at=100, updated_at=200),
        ]
        workspace_profiles = [
            profile("profile:workspace-a", "client a", "api-key", created_at=100, updated_at=200),
            profile("profile:workspace-b", "client b", "api-key", created_at=100, updated_at=400),
        ]
        self.request(self.source, {"action": "save", "state": state(*source_profiles)})
        self.request(self.source, {
            "action": "export", "destinationPath": str(bundle), "passphrase": passphrase, "allowOverwrite": False,
        })
        original = state(*workspace_profiles)
        self.request(self.destination, {"action": "save", "state": original})

        completed, inspected = self.request(self.destination, {
            "action": "inspect-import", "sourcePath": str(bundle), "passphrase": passphrase,
        })
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(inspected["conflicts"][0]["imported"]["updatedAt"], 300)
        self.assertEqual(inspected["conflicts"][0]["existing"][0]["updatedAt"], 200)
        self.assertEqual(inspected["conflicts"][1]["existing"][0]["updatedAt"], 400)

        completed, denied = self.request(self.destination, {
            "action": "import",
            "sourcePath": str(bundle),
            "passphrase": passphrase,
            "conflictPolicy": "resolve",
            "conflictResolutions": [{"importedId": "profile:source-a", "choice": "imported"}],
        })
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(denied["code"], "DENIED_PROFILE_BUNDLE_CONFLICT_RESOLUTION")
        _, unchanged = self.request(self.destination, {"action": "load"})
        self.assertEqual(unchanged["state"]["profiles"], workspace_profiles)

        completed, imported = self.request(self.destination, {
            "action": "import",
            "sourcePath": str(bundle),
            "passphrase": passphrase,
            "conflictPolicy": "resolve",
            "conflictResolutions": [
                {"importedId": "profile:source-a", "choice": "imported"},
                {"importedId": "profile:source-b", "choice": "existing", "existingId": "profile:workspace-b"},
            ],
        })
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual((imported["importedCount"], imported["skippedCount"], imported["replacedCount"]), (1, 1, 1))
        self.assertEqual(
            {row["id"] for row in imported["state"]["profiles"]},
            {"profile:source-a", "profile:workspace-b"},
        )


if __name__ == "__main__":
    unittest.main()
