"""Static test mixins for claude_runtime."""

from __future__ import annotations

from tests._claude_runtime_support import (
    Path,
    json,
    os,
    unittest,
)
class CompiledFakeWorkerTestPart4:

    def test_non_oauth_and_partial_profile_fail_closed(self) -> None:
        for environment, expected in (
            ({"FAKE_AUTH_SOURCE": "api-key"}, "DENIED_AUTH_MODE_MISMATCH"),
            ({"FAKE_AUTH_SOURCE": "oauth", "FAKE_TOKEN_SOURCE": "api-key"},
             "DENIED_AUTH_MODE_MISMATCH"),
            ({"FAKE_AUTH_SOURCE": "missing", "FAKE_TOKEN_SOURCE": "missing"},
             "DENIED_AUTH_UNAVAILABLE"),
        ):
            with self.subTest(expected=expected):
                process, output = self.start_worker(**environment)
                values = self.initialize(process, output, {"auth_mode": "subscription"})
                response = next(value for value in values if value.get("type") == "response")
                self.assertFalse(response["ok"])
                self.assertEqual(response["error"]["code"], expected)
                self.assertTrue(any(value.get("event") == "fatal" for value in values))
                self.assert_failed_process_exit(process)

        process, output = self.start_worker()
        values = self.initialize(process, output, {"auth_mode": "subscription", "model": "model-a"})
        response = next(value for value in values if value.get("type") == "response")
        self.assertTrue(response["ok"])
        self.assertEqual(response["body"]["selected_model"], "model-a")
        self.assertNotIn("reasoning_effort", response["body"])
        self.assertFalse(any(value.get("event") == "turn.open" for value in values))
        self.assertTrue(self.close_session(process, output, "close-default-effort")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)

        process, output = self.start_worker()
        values = self.initialize(process, output, {
            "auth_mode": "subscription", "reasoning_effort": "high",
        })
        response = next(value for value in values if value.get("type") == "response")
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], {
            "code": "DENIED_WORKER_PROTOCOL", "field": "profile",
        })
        self.assert_failed_process_exit(process)

        process, output = self.start_worker(FAKE_NO_EFFORT="1")
        values = self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a", "max_turns": 1,
        })
        response = next(value for value in values if value.get("type") == "response")
        self.assertTrue(response["ok"])
        self.assertEqual(response["body"]["models"][0]["reasoning_efforts"], [])
        prompt = "no effort model turn"
        self.start_turn(process, output, "turn-no-effort", "turn-no-effort", prompt)
        seen: list[dict[str, object]] = []
        while not any(value.get("event") == "turn.result" for value in seen):
            seen.extend(self.receive(output))
        accepted = next(value for value in seen if value.get("id") == "turn-no-effort")
        self.assertTrue(accepted["ok"])
        opened = next(value for value in seen if value.get("event") == "turn.open")
        self.assertNotIn("reasoning_effort", opened["body"])
        result = next(value for value in seen if value.get("event") == "turn.result")
        self.assertTrue(result["body"]["ok"])
        self.assertTrue(self.close_session(process, output, "close-no-effort")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)
        self.assert_no_text_model_io_artifacts(prompt)

    def test_novel_provider_effort_is_preserved_and_scoped_to_its_model(self) -> None:
        """A novel advertised effort passes through exactly while an effort advertised only by another model is denied."""
        catalog = [
            {"value": "model-a", "displayName": "Model A", "description": "future effort", "supportedEffortLevels": ["frontier-v7"]},
            {"value": "model-b", "displayName": "Model B", "description": "legacy effort", "supportedEffortLevels": ["high"]},
        ]
        encoded = json.dumps(catalog, separators=(",", ":"))
        process, output = self.start_worker(FAKE_MODEL_CATALOG=encoded, FAKE_EXPECT_EFFORT="frontier-v7")
        values = self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a", "reasoning_effort": "frontier-v7", "max_turns": 1,
        })
        initialized = next(value for value in values if value.get("type") == "response")
        self.assertTrue(initialized["ok"], initialized)
        self.assertEqual(initialized["body"]["reasoning_effort"], "frontier-v7")
        self.assertEqual(initialized["body"]["models"][0]["reasoning_efforts"], ["frontier-v7"])
        self.start_turn(process, output, "turn-novel-effort", "turn-novel-effort", "novel effort turn")
        seen: list[dict[str, object]] = []
        while not any(value.get("event") == "turn.result" for value in seen):
            seen.extend(self.receive(output))
        opened = next(value for value in seen if value.get("event") == "turn.open")
        self.assertEqual(opened["body"]["reasoning_effort"], "frontier-v7")
        self.assertTrue(self.close_session(process, output, "close-novel-effort")["ok"])
        process.wait(timeout=5)

        rejected, rejected_output = self.start_worker(FAKE_MODEL_CATALOG=encoded)
        values = self.initialize(rejected, rejected_output, {
            "auth_mode": "subscription", "model": "model-a", "reasoning_effort": "high", "max_turns": 1,
        })
        response = next(value for value in values if value.get("type") == "response")
        self.assertFalse(response["ok"], response)
        self.assertEqual(response["error"], {"code": "DENIED_EFFORT_UNSUPPORTED", "field": "reasoning_effort"})
        self.assert_failed_process_exit(rejected)

    def test_provider_effort_catalog_is_exact_deduplicated_and_bounded(self) -> None:
        """Empty, padded, duplicate, overlong, and oversized provider effort catalogs fail closed."""
        malformed_efforts = (
            [""],
            [" high"],
            ["high "],
            ["future", "future"],
            ["x" * 65],
            [f"future-{index}" for index in range(33)],
        )
        for index, efforts in enumerate(malformed_efforts):
            with self.subTest(index=index):
                catalog = [{
                    "value": "model-a", "displayName": "Model A", "description": "malformed effort fixture",
                    "supportedEffortLevels": efforts,
                }]
                process, output = self.start_worker(FAKE_MODEL_CATALOG=json.dumps(catalog, separators=(",", ":")))
                values = self.initialize(process, output, {"auth_mode": "subscription", "model": "model-a", "max_turns": 1})
                response = next(value for value in values if value.get("type") == "response")
                self.assertFalse(response["ok"], response)
                self.assertEqual(response["error"]["code"], "DENIED_MODEL_UNAVAILABLE")
                self.assert_failed_process_exit(process)

    def test_malformed_protocol_frame_is_fatal_and_exits_without_host_teardown(self) -> None:
        process, output = self.start_worker()
        assert process.stdin is not None
        process.stdin.write("{not-json}\n")
        process.stdin.flush()
        self.assert_failed_process_exit(process)
        self.assertTrue(output.empty())

    def test_reparse_roots_fail_before_worker_child_writes(self) -> None:
        for label, variable in (
            ("workspace", "KAIZEN_WORKSPACE_ROOT"),
            ("runtime", "KAIZEN_CLAUDE_SESSION_ROOT"),
            ("cache", "KAIZEN_CLAUDE_CACHE_ROOT"),
        ):
            with self.subTest(label=label):
                outside = self.root / f"outside-{label}-{id(self)}"
                linked = self.root / f"linked-{label}-{id(self)}"
                outside.mkdir()
                self.make_directory_link(linked, outside)
                process, output = self.start_worker(**{variable: str(linked)})
                values = self.initialize(process, output, {
                    "auth_mode": "subscription", "model": "model-a",
                    "reasoning_effort": "high", "max_turns": 8,
                })
                response = next(value for value in values if value.get("type") == "response")
                self.assertFalse(response["ok"])
                self.assertEqual(response["error"], {
                    "code": "DENIED_WORKER_PROTOCOL", "field": f"{label}_root",
                })
                self.assertEqual(list(outside.iterdir()), [])
                self.assert_failed_process_exit(process)

    def test_stage_text_rejects_replaced_outbox_before_out_of_root_bytes(self) -> None:
        process, output = self.start_worker()
        self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a",
            "reasoning_effort": "high", "max_turns": 8,
        })
        outbox = self.session / "outbox"
        outbox.rmdir()
        outside = self.root / f"outside-outbox-{id(self)}"
        outside.mkdir()
        self.make_directory_link(outbox, outside)
        self.send(process, self.frame(
            "probe-reparse-outbox", "capability.probe",
            body={"feature": "diff_snapshots", "challenge": "reparse-outbox"},
        ))
        response = self.receive(output)[0]
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], {
            "code": "DENIED_WORKER_PROTOCOL", "field": "outbox",
        })
        self.assertEqual(list(outside.iterdir()), [])
        self.assertTrue(self.close_session(process, output, "close-reparse-outbox")["ok"])

    @unittest.skipUnless(os.name == "nt", "Windows directory junction semantics")
    def test_windows_junction_runtime_root_and_outbox_fail_before_external_writes(self) -> None:
        outside_root = self.root / f"outside-junction-root-{id(self)}"
        junction_root = self.root / f"junction-root-{id(self)}"
        outside_root.mkdir()
        self.make_directory_junction(junction_root, outside_root)
        process, output = self.start_worker(KAIZEN_CLAUDE_SESSION_ROOT=str(junction_root))
        values = self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a",
            "reasoning_effort": "high", "max_turns": 8,
        })
        response = next(value for value in values if value.get("type") == "response")
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], {
            "code": "DENIED_WORKER_PROTOCOL", "field": "runtime_root",
        })
        self.assertEqual(list(outside_root.iterdir()), [])
        self.assert_failed_process_exit(process)

        process, output = self.start_worker()
        self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a",
            "reasoning_effort": "high", "max_turns": 8,
        })
        outbox = self.session / "outbox"
        outbox.rmdir()
        outside_outbox = self.root / f"outside-junction-outbox-{id(self)}"
        outside_outbox.mkdir()
        self.make_directory_junction(outbox, outside_outbox)
        self.send(process, self.frame(
            "probe-junction-outbox", "capability.probe",
            body={"feature": "diff_snapshots", "challenge": "junction-outbox"},
        ))
        response = self.receive(output)[0]
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], {
            "code": "DENIED_WORKER_PROTOCOL", "field": "outbox",
        })
        self.assertEqual(list(outside_outbox.iterdir()), [])
        self.assertTrue(self.close_session(process, output, "close-junction-outbox")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)

    def test_stage_text_race_results_remove_temps_and_preserve_primary_denial(self) -> None:
        for index, race in enumerate(("same", "collision")):
            with self.subTest(race=race):
                environment = {"KAIZEN_FAKE_CLAUDE_STAGE_RENAME_RACE": race}
                if race == "collision":
                    environment["KAIZEN_FAKE_CLAUDE_STAGE_CLEANUP_ERROR"] = "1"
                process, output = self.start_worker(**environment)
                self.initialize(process, output, {
                    "auth_mode": "subscription", "model": "model-a",
                    "reasoning_effort": "high", "max_turns": 8,
                })
                challenge = f"staged-race-{race}-{index}"
                self.send(process, self.frame(
                    f"probe-staged-race-{index}", "capability.probe",
                    body={"feature": "diff_snapshots", "challenge": challenge},
                ))
                response = self.receive(output)[0]
                if race == "same":
                    self.assertTrue(response["ok"], response)
                    artifact = response["body"]["artifact_ref"]
                    self.assertEqual(
                        (self.session / Path(artifact["path"])).read_text(encoding="utf-8"),
                        f"KAIZEN_CAPABILITY_DIFF:{challenge}",
                    )
                else:
                    self.assertFalse(response["ok"])
                    self.assertEqual(response["error"], {
                        "code": "DENIED_WORKER_PROTOCOL", "field": "outbox_collision",
                    })
                self.assertEqual(self.staged_files(), [])
                self.assertTrue(self.close_session(
                    process, output, f"close-staged-race-{index}",
                )["ok"])
                process.wait(timeout=5)
                self.assertEqual(process.returncode, 0)

    def test_disabled_sdk_surfaces_accept_absence_but_reject_malformed_values(self) -> None:
        absent, absent_output = self.start_worker(
            FAKE_CONTROL_AGENTS="missing", FAKE_CONTROL_SKILLS="missing",
            FAKE_CONTROL_PLUGINS="missing", FAKE_INIT_AGENTS="missing",
            FAKE_INIT_SKILLS="missing", FAKE_INIT_PLUGINS="missing",
        )
        absent_values = self.initialize(absent, absent_output, {"auth_mode": "subscription"})
        self.assertTrue(next(value for value in absent_values if value.get("type") == "response")["ok"])
        self.assertTrue(self.close_session(absent, absent_output, "close-absent-surfaces")["ok"])
        absent.wait(timeout=5)

        for source in ("CONTROL", "INIT"):
            for surface in ("AGENTS", "SKILLS", "PLUGINS"):
                with self.subTest(source=source, surface=surface):
                    process, output = self.start_worker(**{f"FAKE_{source}_{surface}": "malformed"})
                    values = self.initialize(process, output, {"auth_mode": "subscription"})
                    response = next(value for value in values if value.get("type") == "response")
                    fatal = next(value for value in values if value.get("event") == "fatal")
                    self.assertFalse(response["ok"])
                    self.assertEqual(response["error"], {
                        "code": "DENIED_TOOL_UNSUPPORTED", "field": f"reported_{surface.lower()}",
                    })
                    self.assertEqual(fatal["body"], response["error"])
                    self.assert_failed_process_exit(process)

    def test_malformed_journal_user_messages_fail_before_sdk_input(self) -> None:
        cases = (
            ("object", {"prompt": {"text": "not-a-string"}}),
            ("missing", {"contexts": ["orphaned context"]}),
        )
        for index, (label, message) in enumerate(cases):
            with self.subTest(label=label):
                process, output = self.start_worker()
                self.initialize(process, output, {
                    "auth_mode": "subscription", "model": "model-a",
                    "reasoning_effort": "high", "max_turns": 8,
                })
                request_id = f"turn-invalid-text-{index}"
                journal_id, prepared = self.put_journal(
                    process, output, "user_message", message, turn_id=request_id,
                )
                self.assertTrue(prepared["ok"], prepared)
                self.send(process, self.frame(
                    request_id, "turn.start", turn_id=request_id, body={"journal_id": journal_id},
                ))
                response = self.wait_response(output, request_id)
                self.assertFalse(response["ok"])
                self.assertEqual(response["error"], {
                    "code": "DENIED_WORKER_PROTOCOL", "field": "prompt",
                })
                self.assertTrue(self.close_session(
                    process, output, f"close-invalid-text-{index}",
                )["ok"])
                process.wait(timeout=5)
                self.assertEqual(process.returncode, 0)
                self.assert_no_text_model_io_artifacts("not-a-string", "orphaned context")

    def test_sdk_environment_sanitizes_injection_and_retry_zero_is_explicit_provider_control(self) -> None:
        ordinary, ordinary_output = self.start_worker(
            FAKE_EXPECT_RETRIES="absent", FAKE_ASSERT_ENV_SANITIZED="1",
            CLAUDE_CODE_MAX_RETRIES="9", mixed_Session_Token="secret",
            Provider_CREDENTIALS_Path="secret-file", NODE_OPTIONS="--no-warnings", NODE_PATH="D:\\attacker",
        )
        ordinary_values = self.initialize(ordinary, ordinary_output, {"auth_mode": "subscription"})
        self.assertTrue(next(value for value in ordinary_values if value.get("type") == "response")["ok"])

        bounded, bounded_output = self.start_worker(
            FAKE_EXPECT_RETRIES="0", KAIZEN_CLAUDE_PROVIDER_RETRIES="0",
        )
        bounded_values = self.initialize(bounded, bounded_output, {"auth_mode": "subscription"})
        self.assertTrue(next(value for value in bounded_values if value.get("type") == "response")["ok"])

    def test_effective_model_requires_nonconflicting_turn_evidence(self) -> None:
        cases = (
            ({"FAKE_ASSISTANT_MODEL": "missing"}, "fatal"),
            ({"FAKE_ASSISTANT_MODEL": "wrong-model"}, "fatal"),
            ({"FAKE_MODEL_USAGE": "conflict"}, "fatal"),
            ({"FAKE_ASSISTANT_MODEL": "missing", "FAKE_MODEL_USAGE": "selected"}, "turn.result"),
        )
        for index, (environment, terminal) in enumerate(cases):
            with self.subTest(environment=environment):
                process, output = self.start_worker(**environment)
                self.initialize(process, output, {
                    "auth_mode": "subscription", "model": "model-a",
                    "reasoning_effort": "high", "max_turns": 8,
                })
                prompt = "model evidence"
                self.start_turn(
                    process, output, f"turn-model-{index}", f"turn-model-{index}", prompt,
                )
                seen: list[dict[str, object]] = []
                while not any(value.get("event") == terminal for value in seen):
                    seen.extend(self.receive(output))
                if terminal == "fatal":
                    fatal = next(value for value in seen if value.get("event") == "fatal")
                    self.assertEqual(fatal["body"]["code"], "DENIED_MODEL_UNAVAILABLE")
                    self.assert_failed_process_exit(process)
                else:
                    self.assertTrue(self.close_session(
                        process, output, f"close-model-{index}",
                    )["ok"])
                    process.wait(timeout=5)
                    self.assertEqual(process.returncode, 0)
                self.assert_no_text_model_io_artifacts(prompt)
