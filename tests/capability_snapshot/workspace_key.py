"""Static test mixins for capability_snapshot_read."""

from __future__ import annotations

from tests.capability_snapshot.support import (
    Path,
    REPO_ROOT,
    _BREAK_SNAPSHOT_TABLE,
    _DRIFT_STATE,
    _FIXTURE_BUILDER,
    _offline_provider_targets,
    cs,
    json,
    kaizen,
    mock,
    os,
    shutil,
    subprocess,
    sys,
    tempfile,
)
class CapabilitySnapshotReadTestPart1:

    UP_ROOT = r"D:\dev\snapshot-fixture"
    LO_ROOT = r"d:\dev\snapshot-fixture"

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-c9-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        rc, payload = kaizen(self.root, "K1")
        self.assertEqual(rc, 0, payload)

    def _build_fixture(self) -> dict[str, object]:
        """Write engine and exact-target snapshots under the uppercase root."""
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        env["KAIZEN_REPO_ROOT_REPO"] = str(REPO_ROOT)
        env["FIXTURE_UP_ROOT"] = self.UP_ROOT
        env["FIXTURE_LO_ROOT"] = self.LO_ROOT
        proc = subprocess.run(
            [sys.executable, "-c", _FIXTURE_BUILDER],
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(REPO_ROOT), env=env, timeout=120.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        captured: dict[str, object] = {}
        for line in proc.stdout.splitlines():
            if line.startswith("DISTINCT_ROOTS "):
                captured["distinct"] = json.loads(line[len("DISTINCT_ROOTS "):])
            elif line.startswith("NORMALIZE_UP "):
                captured["normalize_up"] = line[len("NORMALIZE_UP "):]
            elif line.startswith("NORMALIZE_POSIX "):
                captured["normalize_posix"] = line[len("NORMALIZE_POSIX "):]
        for key in ("distinct", "normalize_up", "normalize_posix"):
            self.assertIn(key, captured, f"builder never emitted {key}: {proc.stdout}\n{proc.stderr}")
        return captured

    def _drift_state(
        self,
        *,
        corrupt_manifest: bool = False,
        schema_version: int | None = None,
        migration_id: str | None = None,
        snapshot_json: str | None = None,
    ) -> dict[str, object]:
        """Inspect the isolated warm database, optionally applying one bounded corruption."""
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        env["KAIZEN_REPO_ROOT_REPO"] = str(REPO_ROOT)
        if corrupt_manifest:
            env["CORRUPT_MANIFEST"] = "1"
        if schema_version is not None:
            env["SCHEMA_VERSION_OVERRIDE"] = str(schema_version)
        if migration_id is not None:
            env["MIGRATION_ID_OVERRIDE"] = migration_id
        if snapshot_json is not None:
            env["SNAPSHOT_JSON_OVERRIDE"] = snapshot_json
        proc = subprocess.run(
            [sys.executable, "-c", _DRIFT_STATE],
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(REPO_ROOT), env=env, timeout=120.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def _assert_c9_read_error(self) -> None:
        rc, payload = kaizen(self.root, "C9", "--workspace-root", self.LO_ROOT)
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "ERROR")
        self.assertEqual(payload["code"], "ERROR_CAPABILITY_SNAPSHOT_READ")

    def _break_snapshot_table(self, mode: str) -> None:
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        env["KAIZEN_REPO_ROOT_REPO"] = str(REPO_ROOT)
        env["BREAK_MODE"] = mode
        proc = subprocess.run(
            [sys.executable, "-c", _BREAK_SNAPSHOT_TABLE],
            capture_output=True, text=True, encoding="utf-8",
            cwd=str(REPO_ROOT), env=env, timeout=120.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    @staticmethod
    def _exact_claude_target(
        transport_id: str = "claude-vscode",
        digest: str = "a" * 64,
    ) -> dict[str, object]:
        return {
            "id": "claude",
            "label": "Claude",
            "transport_id": transport_id,
            "drivable": True,
            "availability": {"state": "available", "code": "PROVIDER_TRANSPORT_DETECTED"},
            "models": [{
                "id": f"{transport_id}-model",
                "label": "Claude model",
                "selector_kind": "provider_alias",
                "transport_id": transport_id,
                "reasoning_efforts": ["low", "high"],
                "default_effort": "low",
            }],
            "default_model": f"{transport_id}-model",
            "default_reasoning_effort": "high",
            "auth_modes": ["subscription"],
            "permission_modes": ["plan"],
            "provenance": {
                "transport_id": transport_id,
                "command_sha256": digest,
            },
        }

    # --- casing normalization ---------------------------------------------------------------------

    def test_write_normalizes_the_workspace_root_key_and_never_duplicates_a_row(self) -> None:
        fixture = self._build_fixture()
        # A win32 drive-letter root is casefolded on write; the three engines collapse to ONE stored root.
        self.assertEqual(fixture["normalize_up"], self.LO_ROOT)
        self.assertEqual(fixture["distinct"], [self.LO_ROOT])
        # A POSIX (case-sensitive) root is returned unchanged -- only win32 drive-letter roots normalize.
        self.assertEqual(fixture["normalize_posix"], "/home/x/proj")

    def test_c9_lowercase_root_read_hits_uppercase_probed_rows(self) -> None:
        # The owner symptom: rows probed while the window opened as D:\ must still resolve when a reinstall
        # reopens the window as d:\ (or vice versa). C9 read under the lowercase root hits the uppercase rows.
        self._build_fixture()
        rc, payload = kaizen(self.root, "C9", "--workspace-root", self.LO_ROOT)
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK")
        self.assertEqual([e["id"] for e in payload["engines"]], ["local_llm", "codex", "claude"])
        self.assertEqual(
            [target["id"] for target in payload["provider_targets"]],
            [
                "codex_extension", "claude_code_extension", "codex_cli",
                "claude_cli", "ollama", "llama_cpp", "transformers",
            ],
        )
        self.assertTrue(all(isinstance(target["detected"], bool) for target in payload["provider_targets"]))

    def test_c9_reads_exact_persisted_snapshots_during_manifest_drift_without_writing(self) -> None:
        self._build_fixture()
        before = self._drift_state()
        drifted = self._drift_state(corrupt_manifest=True)
        self.assertEqual(drifted["schema"][:2], before["schema"][:2])
        self.assertNotEqual(drifted["schema"][2], before["schema"][2])
        self.assertEqual(drifted["columns"], before["columns"])
        self.assertEqual(drifted["snapshots"], before["snapshots"])

        rc_status, status = kaizen(self.root, "K2")
        self.assertEqual(rc_status, 0, status)
        self.assertTrue(status["schema"]["schema_ok"])
        self.assertFalse(status["schema"]["manifest_match"])

        rc, payload = kaizen(self.root, "C9", "--workspace-root", self.LO_ROOT)
        self.assertEqual(rc, 0, payload)
        engines = {engine["id"]: engine for engine in payload["engines"]}
        self.assertEqual(engines["local_llm"]["models"], [{"id": "persisted-local-model", "label": "Persisted Local Model"}])
        self.assertEqual(engines["codex"]["models"], [{"id": "persisted-codex-model", "label": "Persisted Codex Model"}])
        self.assertEqual(engines["claude"]["models"], [{"id": "persisted-claude-model", "label": "Persisted Claude Model"}])
        self.assertEqual(self._drift_state(), drifted)

    def test_c9_keeps_a_missing_snapshot_table_as_an_error(self) -> None:
        self._break_snapshot_table("missing")
        self._assert_c9_read_error()

    def test_c9_keeps_an_invalid_snapshot_table_shape_as_an_error(self) -> None:
        self._break_snapshot_table("invalid_shape")
        self._assert_c9_read_error()

    def test_c9_rejects_a_wrong_schema_version_before_reading_snapshots(self) -> None:
        self._build_fixture()
        self._drift_state(schema_version=999)
        self._assert_c9_read_error()

    def test_c9_rejects_a_wrong_migration_id_before_reading_snapshots(self) -> None:
        self._build_fixture()
        self._drift_state(migration_id="wrong-migration")
        self._assert_c9_read_error()

    def test_c9_keeps_malformed_snapshot_json_as_an_error(self) -> None:
        self._build_fixture()
        self._drift_state(snapshot_json="{")
        self._assert_c9_read_error()

    def test_c9_keeps_non_object_snapshot_json_as_an_error(self) -> None:
        self._build_fixture()
        self._drift_state(snapshot_json="[]")
        self._assert_c9_read_error()

    def test_read_snapshots_propagates_a_genuine_read_failure(self) -> None:
        from kaizen_components import capability_snapshots

        with mock.patch.object(capability_snapshots, "read_retry", side_effect=OSError("read failed")):
            with self.assertRaisesRegex(OSError, "read failed"):
                capability_snapshots.read_snapshots(self.LO_ROOT)

    def test_target_snapshot_canonicalizes_only_supported_selector_and_default_effort(self) -> None:
        descriptor = self._exact_claude_target()
        descriptor["models"][0]["selector_kind"] = "opaque-provider-token"
        descriptor["default_reasoning_effort"] = "unsupported"
        envelope = cs.provider_target_snapshot({"claude-vscode": descriptor})
        self.assertIsNotNone(envelope)
        parsed = cs.parse_provider_target_snapshot(envelope)
        self.assertIsNotNone(parsed)
        model = parsed["claude-vscode"]["models"][0]
        self.assertNotIn("selector_kind", model)
        self.assertNotIn("default_reasoning_effort", parsed["claude-vscode"])

    def test_target_snapshot_rejects_extension_incompatible_model_labels(self) -> None:
        for label in (None, "", " ", "x" * 257):
            with self.subTest(label=label):
                descriptor = self._exact_claude_target()
                descriptor["models"][0]["label"] = label
                self.assertIsNone(cs.provider_target_snapshot({"claude-vscode": descriptor}))
                mixed = self._exact_claude_target()
                mixed["models"].append({
                    "id": "malformed-second-model",
                    "label": label,
                })
                self.assertIsNone(cs.provider_target_snapshot({"claude-vscode": mixed}))

        duplicate = self._exact_claude_target()
        duplicate["models"].append({
            "id": "claude-vscode-model",
            "label": "Duplicate model",
        })
        self.assertIsNone(cs.provider_target_snapshot({"claude-vscode": duplicate}))

        canonical = cs.provider_target_snapshot({"claude-vscode": self._exact_claude_target()})
        self.assertIsNotNone(canonical)
        for label in (None, "", " ", "x" * 257):
            with self.subTest(persisted_label=label):
                corrupt = json.loads(json.dumps(canonical))
                corrupt["targets"][0]["descriptor"]["models"][0]["label"] = label
                self.assertIsNone(cs.parse_provider_target_snapshot(corrupt))

    def test_target_snapshot_rejects_noncanonical_semantic_tuples(self) -> None:
        canonical = cs.provider_target_snapshot({"claude-vscode": self._exact_claude_target()})
        self.assertIsNotNone(canonical)

        def corrupt(mutator) -> dict[str, object]:
            value = json.loads(json.dumps(canonical))
            mutator(value["targets"][0]["descriptor"])
            return value

        cases = {
            "unknown_selector": corrupt(
                lambda descriptor: descriptor["models"][0].update({"selector_kind": "opaque"})
            ),
            "invalid_state": corrupt(
                lambda descriptor: descriptor["availability"].update({"state": "discovering"})
            ),
            "invalid_code": corrupt(
                lambda descriptor: descriptor["availability"].update({"code": "not_uppercase"})
            ),
            "degraded_drivable": corrupt(
                lambda descriptor: descriptor["availability"].update({"state": "degraded"})
            ),
            "empty_drivable_catalog": corrupt(
                lambda descriptor: descriptor.update({"models": [], "default_model": None})
            ),
            "unsupported_default_effort": corrupt(
                lambda descriptor: descriptor.update({"default_reasoning_effort": "unsupported"})
            ),
        }
        for name, value in cases.items():
            with self.subTest(name=name):
                self.assertIsNone(cs.parse_provider_target_snapshot(value))

        second = self._exact_claude_target("claude-cli", "b" * 64)
        ordered = cs.provider_target_snapshot({
            "claude-vscode": self._exact_claude_target(),
            "claude-cli": second,
        })
        self.assertIsNotNone(ordered)
        ordered["targets"].reverse()
        self.assertIsNone(cs.parse_provider_target_snapshot(ordered))

    def test_offline_targets_require_an_exact_catalog_default_and_never_pick_first(self) -> None:
        engines = [
            {
                "id": "codex",
                "model_catalog_transport_id": "codex-cli",
                "models": [{"id": "codex-first"}, {"id": "codex-second"}],
                "default_model": "not-in-codex-catalog",
            },
            {
                "id": "claude",
                "model_catalog_transport_id": "claude-cli",
                "models": [{"id": "claude-first"}, {"id": "claude-second"}],
                "default_model": "claude-second",
            },
        ]
        with mock.patch(
            "kaizen_components.orchestration.session_reads.shutil.which",
            side_effect=lambda name: f"D:/bin/{name}.exe",
        ), mock.patch(
            "kaizen_components.orchestration.session_reads.read_managed_ollama_models",
            return_value=["ollama-first", "ollama-second"],
        ), mock.patch(
            "kaizen_components.orchestration.session_reads.read_active_pointer",
            side_effect=lambda platform_id: object() if platform_id == "ollama" else None,
        ):
            targets = {target["id"]: target for target in _offline_provider_targets(engines)}

        self.assertIsNone(targets["codex_cli"]["default_model"])
        self.assertEqual(targets["claude_cli"]["default_model"], "claude-second")
        self.assertEqual(
            [model["id"] for model in targets["ollama"]["models"]],
            ["ollama-first", "ollama-second"],
        )
        self.assertIsNone(targets["ollama"]["default_model"])
        self.assertEqual(targets["ollama"]["label"], "Ollama (DEVROOT managed)")
        self.assertEqual(targets["llama_cpp"]["label"], "llama.cpp (DEVROOT managed)")
        self.assertEqual(targets["ollama"]["availability"]["state"], "degraded")
        self.assertEqual(targets["ollama"]["availability"]["code"], "PROVIDER_RUNTIME_SELECTED")
        self.assertNotIn("daemon", targets["ollama"]["availability"]["message"].casefold())

    def test_c9_retains_last_known_extension_detection_but_never_claims_live_send(self) -> None:
        self._build_fixture()
        rc, payload = kaizen(self.root, "C9", "--workspace-root", self.LO_ROOT)
        self.assertEqual(rc, 0, payload)
        targets = {target["id"]: target for target in payload["provider_targets"]}
        expected = {
            "codex_extension": "codex-vscode-persisted",
            "claude_code_extension": "claude-vscode-persisted",
            "codex_cli": "codex-cli-persisted",
            "claude_cli": "claude-cli-persisted",
            "ollama": "ollama-persisted",
            "llama_cpp": "llama-cpp-persisted",
        }
        self.assertEqual(
            {
                target_id: [model["id"] for model in targets[target_id]["models"]]
                for target_id in expected
            },
            {target_id: [model_id] for target_id, model_id in expected.items()},
        )
        self.assertEqual(
            {target_id: targets[target_id]["default_model"] for target_id in expected},
            expected,
        )
        self.assertTrue(all(target["drivable"] is False for target in targets.values()))
        for target_id in ("codex_extension", "claude_code_extension"):
            target = targets[target_id]
            self.assertTrue(target["detected"])
            self.assertEqual(target["availability"]["state"], "degraded")
            self.assertEqual(target["availability"]["code"], "PROVIDER_EXTENSION_LAST_KNOWN")
            self.assertIn("last provider discovery", target["availability"]["message"])
            self.assertEqual(target["observation"]["state"], "unavailable")
            self.assertEqual(target["observation"]["code"], "DENIED_EXTENSION_RUNTIME_UNREGISTERED")

    def test_c9_availability_is_truthful_and_never_promotes_beyond_the_snapshot(self) -> None:
        # UIX-034 / change 4: C9 reports exactly what the snapshot recorded; it never marks an engine
        # available-for-send beyond the persisted availability. Send still requires the live engine path.
        self._build_fixture()
        rc, payload = kaizen(self.root, "C9", "--workspace-root", self.LO_ROOT)
        self.assertEqual(rc, 0, payload)
        for engine in payload["engines"]:
            self.assertEqual(engine["availability"], {"state": "available"})
