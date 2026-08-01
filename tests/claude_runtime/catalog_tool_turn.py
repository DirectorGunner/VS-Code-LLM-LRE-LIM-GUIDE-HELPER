"""Static test mixins for claude_runtime."""

from __future__ import annotations

from tests._claude_runtime_support import (
    CAPABILITY_PROBE_FEATURES,
    Path,
    SDK_VERSION,
    canonical_workflow_probe_input,
    hashlib,
    json,
    queue,
    time,
    validate_capability_probe_result,
    workflow_input_sha256,
)
class CompiledFakeWorkerTestPart3:

    def test_catalog_probe_and_selected_tool_turn_use_protocol_only_stdout(self) -> None:
        probe, probe_output = self.start_worker()
        values = self.initialize(probe, probe_output, {"auth_mode": "subscription"})
        initialized = next(value for value in values if value.get("type") == "response")["body"]
        self.assertEqual(initialized["auth_source"], "oauth")
        self.assertEqual(initialized["runtime_version"], SDK_VERSION)
        self.assertEqual(initialized["tools"], [
            "kaizen_read_file", "kaizen_list_files", "kaizen_search_text",
            "kaizen_run_process", "kaizen_propose_changes",
        ])
        self.assertNotIn("selected_model", initialized)
        self.assertTrue(self.close_session(probe, probe_output, "close-probe")["ok"])
        probe.wait(timeout=5)

        process, output = self.start_worker()
        values = self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a", "reasoning_effort": "high", "max_turns": 8,
        })
        self.assertTrue(any(value.get("event") == "initialized" for value in values))
        prompt = "TOOL then answer"
        self.start_turn(process, output, "turn-1", "turn-1", prompt)
        seen: list[dict[str, object]] = []
        while not any(value.get("event") == "tool.invoke" for value in seen):
            seen.extend(self.receive(output))
        tool_open = next(value for value in seen if value.get("event") == "tool.open")
        callback_input = self.journal_value(tool_open["body"]["journal_id"])
        self.assertEqual(callback_input["input"]["executable"], "fixture.exe")
        invoke = next(value for value in seen if value.get("event") == "tool.invoke")
        call_id = invoke["body"]["call_id"]
        accepted = self.send_tool_result(
            process, output, "tool-result-1", "turn-1",
            {"call_id": call_id, "ok": True, "result": {"exit_code": 0}},
        )
        self.assertTrue(accepted["ok"], accepted)
        while not any(value.get("event") == "turn.result" for value in seen):
            seen.extend(self.receive(output))
        deltas = [value["body"]["text"] for value in seen if value.get("event") == "delta"]
        self.assertEqual(deltas, ["fake-delta"])
        result = next(value for value in seen if value.get("event") == "turn.result")
        self.assertNotIn("result", result["body"])
        self.assertEqual(self.journal_value(result["body"]["journal_id"])["result"], "fake-final")
        close_started = time.monotonic()
        self.assertTrue(self.close_session(process, output, "close-1")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)
        self.assertLess(time.monotonic() - close_started, 2.0)
        self.assertTrue(all(isinstance(value, dict) for value in seen))
        self.assert_no_text_model_io_artifacts(prompt, "fake-final")

    def test_nested_workflow_callbacks_use_one_governed_forced_denial_resolution(self) -> None:
        """Every recursive or malformed Workflow callback opens one forced host resolution and emits no inbound output."""
        workflow_input = json.dumps(canonical_workflow_probe_input("probe-nested-callback"), separators=(",", ":"))
        for scenario, phase in (
            ("can-nested", "can_use_tool"),
            ("can-malformed", "can_use_tool"),
            ("pre-nested", "pre_tool_use"),
            ("pre-malformed", "pre_tool_use"),
        ):
            with self.subTest(scenario=scenario):
                prior_journals = set(self._journal_payloads)
                process, output = self.start_worker(FAKE_WORKFLOW_CALLBACK=scenario, FAKE_WORKFLOW_INPUT=workflow_input)
                self.initialize(process, output, {"auth_mode": "subscription", "model": "model-a", "max_turns": 2})
                self.start_turn(process, output, f"turn-{scenario}", f"turn-{scenario}", "exercise callback boundary")
                seen: list[dict[str, object]] = []
                while not any(value.get("event") == "tool.invoke" for value in seen):
                    seen.extend(self.receive(output))
                invocations = [value for value in seen if value.get("event") == "tool.invoke"]
                self.assertEqual(len(invocations), 1, seen)
                invocation = invocations[0]
                self.assertEqual(invocation["body"]["phase"], phase)
                self.assertTrue(str(invocation["body"]["forced_code"]).startswith("DENIED_"), invocation)
                call_id = str(invocation["body"]["call_id"])
                new_journals = set(self._journal_payloads) - prior_journals
                callback_inputs = [
                    self.journal_value(journal_id) for journal_id in new_journals
                    if self._journal_boundaries[journal_id] == "callback_input"
                ]
                self.assertTrue(any(value.get("tool_name") == "Workflow" for value in callback_inputs), callback_inputs)
                self.assertFalse(any(self._journal_boundaries[journal_id] == "callback_output" for journal_id in new_journals))
                accepted = self.send_tool_result(
                    process,
                    output,
                    f"deny-{scenario}",
                    f"turn-{scenario}",
                    {"call_id": call_id, "ok": False, "error": {"code": invocation["body"]["forced_code"]}},
                )
                self.assertTrue(accepted["ok"], accepted)
                while not any(value.get("event") in {"turn.result", "fatal"} for value in seen):
                    seen.extend(self.receive(output))
                self.assertFalse(any(value.get("event") == "fatal" for value in seen), seen)
                self.assertEqual(len([value for value in seen if value.get("event") == "tool.invoke"]), 1, seen)
                self.assertTrue(self.close_session(process, output, f"close-{scenario}")["ok"])
                process.wait(timeout=5)

    def test_forced_workflow_denial_crosses_real_outbound_model_io_once(self) -> None:
        """A compiled recursive Workflow callback persists exactly one inbound request and one outbound denial."""
        workflow_input = json.dumps(canonical_workflow_probe_input("probe-real-model-io"), separators=(",", ":"))
        process, output = self.start_worker(FAKE_WORKFLOW_CALLBACK="can-nested", FAKE_WORKFLOW_INPUT=workflow_input)
        self.initialize(process, output, {"auth_mode": "subscription", "model": "model-a", "max_turns": 2})
        connection, store, journal, request = self.bind_real_model_io(process, output)
        turn_id = "turn-real-model-io-denial"
        self.start_turn(process, output, turn_id, turn_id, "exercise real model-I/O denial")
        seen: list[dict[str, object]] = []
        while not any(value.get("event") == "tool.invoke" for value in seen):
            seen.extend(self.receive(output))
        invocation = next(value for value in seen if value.get("event") == "tool.invoke")
        self.assertEqual(invocation["body"]["forced_code"], "DENIED_WORKFLOW_RECURSIVE")
        callback, callback_model_io_id = journal.take_inbound_record(invocation["body"]["journal_id"])
        self.assertEqual(callback["tool_name"], "Workflow")
        inbound = store.get(callback_model_io_id)
        self.assertEqual((inbound["direction"], inbound["boundary_kind"], inbound["delivery_state"]),
                         ("inbound", "callback_input", "committed"))
        callback_output = {
            "call_id": invocation["body"]["call_id"],
            "ok": False,
            "error": {"code": invocation["body"]["forced_code"]},
        }
        prepared = journal.prepare_outbound("callback_output", callback_output, turn_id=turn_id)
        settled = request(
            "tool.result",
            session_id="worker-1",
            turn_id=turn_id,
            body={"journal_id": prepared["journal_id"]},
        )
        self.assertTrue(settled["accepted"])
        accepted = journal.transition_outbound(prepared["ack"], "accepted")
        committed = journal.transition_outbound(accepted, "committed")
        outbound = store.get(committed["model_io_id"])
        self.assertEqual((outbound["direction"], outbound["boundary_kind"], outbound["delivery_state"]),
                         ("outbound", "callback_output", "committed"))
        while not any(value.get("event") in {"turn.result", "fatal"} for value in seen):
            seen.extend(self.receive(output))
        self.assertFalse(any(value.get("event") == "fatal" for value in seen), seen)
        self.assertEqual(connection.execute(
            "SELECT direction, boundary_kind, COUNT(*) FROM model_io_entries "
            "WHERE boundary_kind IN ('callback_input','callback_output') GROUP BY direction,boundary_kind ORDER BY direction",
        ).fetchall(), [("inbound", "callback_input", 1), ("outbound", "callback_output", 1)])
        self.assertTrue(self.close_session(process, output, "close-real-model-io-denial")["ok"])
        process.wait(timeout=5)

    def test_relaunch_turn_waits_for_exact_idempotent_release_before_sdk_input(self) -> None:
        process, output = self.start_worker()
        self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a", "reasoning_effort": "high", "max_turns": 2,
        })
        turn_id = "turn-relaunch-release"
        source_input = {"script": "return 1"}
        expected_input = {**source_input, "resumeFromRunId": "wf_predecessor-1"}
        intent = {
            "schema": "workflow_relaunch_intent_v1",
            "route": "resume",
            "session_id": "as-test",
            "source_workflow_id": "workflow-source",
            "source_model_io_id": "mi-source",
            "source_input": source_input,
            "source_input_sha256": workflow_input_sha256(source_input),
            "predecessor_state": "killed",
            "predecessor_run_id": "wf_predecessor-1",
            "expected_input": expected_input,
            "expected_input_sha256": workflow_input_sha256(expected_input),
        }
        user_journal, user_ready = self.put_journal(
            process, output, "user_message", {"prompt": "release-gated relaunch"}, turn_id=turn_id,
        )
        self.assertTrue(user_ready["ok"], user_ready)
        relaunch_journal, relaunch_ready = self.put_journal(
            process, output, "control_request", intent,
        )
        self.assertTrue(relaunch_ready["ok"], relaunch_ready)
        self.send(process, self.frame(
            "start-relaunch", "turn.start", turn_id=turn_id,
            body={"journal_id": user_journal, "relaunch_journal_id": relaunch_journal},
        ))
        ready = self.wait_response(output, "start-relaunch")
        self.assertEqual(ready["body"], {
            "accepted": True,
            "relaunch_ready": True,
            "release_required": True,
            "relaunch_journal_id": relaunch_journal,
        })
        self.assertEqual(self._deferred_frames[id(output)], [])
        with self.assertRaises(queue.Empty):
            output.get(timeout=0.2)

        self.send(process, self.frame(
            "release-drift", "turn.release", turn_id=turn_id,
            body={"relaunch_journal_id": "jo-wrong"},
        ))
        drift = self.wait_response(output, "release-drift")
        self.assertFalse(drift["ok"])
        self.assertEqual(drift["error"], {
            "code": "DENIED_MODEL_IO_REPLAY_MISMATCH", "field": "relaunch_journal_id",
        })
        with self.assertRaises(queue.Empty):
            output.get(timeout=0.2)

        for request_id in ("release-first", "release-retry"):
            self.send(process, self.frame(
                request_id, "turn.release", turn_id=turn_id,
                body={"relaunch_journal_id": relaunch_journal},
            ))
        first = self.wait_response(output, "release-first")
        retry = self.wait_response(output, "release-retry")
        self.assertEqual(first["body"], {
            "released": True, "idempotent": False, "relaunch_journal_id": relaunch_journal,
        })
        self.assertEqual(retry["body"], {
            "released": True, "idempotent": True, "relaunch_journal_id": relaunch_journal,
        })
        seen: list[dict[str, object]] = []
        while not any(value.get("event") == "turn.result" for value in seen):
            seen.extend(self.receive(output))
        self.assertEqual(sum(value.get("event") == "turn.open" for value in seen), 1)
        self.assertEqual(sum(value.get("event") == "delta" for value in seen), 1)
        self.assertEqual(sum(value.get("event") == "turn.result" for value in seen), 1)
        terminal = next(value for value in seen if value.get("event") == "turn.result")
        self.assertFalse(terminal["body"]["ok"])
        self.assertEqual(terminal["body"]["code"], "DENIED_WORKFLOW_ROUTE_UNPROVEN")
        self.assertTrue(self.close_session(process, output, "close-relaunch-release")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)

    def test_parent_workflow_duplicate_callbacks_and_nested_kaizen_tools_retain_host_mediation(self) -> None:
        workflow_input = json.dumps(canonical_workflow_probe_input("probe-parent-callback"), separators=(",", ":"))
        process, output = self.start_worker(FAKE_WORKFLOW_CALLBACK="parent-duplicate", FAKE_WORKFLOW_INPUT=workflow_input)
        self.initialize(process, output, {"auth_mode": "subscription", "model": "model-a", "max_turns": 2})
        self.start_turn(process, output, "turn-parent-duplicate", "turn-parent-duplicate", "exercise parent callbacks")
        seen: list[dict[str, object]] = []
        for index in range(2):
            while len([value for value in seen if value.get("event") == "tool.open"]) <= index:
                seen.extend(self.receive(output))
            opened = [value for value in seen if value.get("event") == "tool.open"][index]
            self.assertEqual(opened["body"]["name"], "Workflow")
            accepted = self.send_tool_result(
                process, output, f"allow-parent-{index}", "turn-parent-duplicate",
                {"call_id": opened["body"]["call_id"], "ok": True, "result": {"status": "OK", "decision": "allow"}},
            )
            self.assertTrue(accepted["ok"], accepted)
        while not any(value.get("event") in {"turn.result", "fatal"} for value in seen):
            seen.extend(self.receive(output))
        self.assertFalse(any(value.get("event") == "fatal" for value in seen), seen)
        self.assertEqual(sum(value.get("event") == "workflow.event" for value in seen), 1)
        self.assertTrue(self.close_session(process, output, "close-parent-duplicate")["ok"])
        process.wait(timeout=5)

        nested, nested_output = self.start_worker(FAKE_WORKFLOW_CALLBACK="nested-kaizen")
        self.initialize(nested, nested_output, {"auth_mode": "subscription", "model": "model-a", "max_turns": 2})
        self.start_turn(nested, nested_output, "turn-nested-kaizen", "turn-nested-kaizen", "exercise nested Kaizen mediation")
        nested_seen: list[dict[str, object]] = []
        while not any(value.get("event") == "tool.open" for value in nested_seen):
            nested_seen.extend(self.receive(nested_output))
        opened = next(value for value in nested_seen if value.get("event") == "tool.open")
        self.assertEqual(opened["body"]["name"], "mcp__kaizen__kaizen_read_file")
        accepted = self.send_tool_result(
            nested, nested_output, "allow-nested-kaizen", "turn-nested-kaizen",
            {"call_id": opened["body"]["call_id"], "ok": True, "result": {"status": "OK", "decision": "allow"}},
        )
        self.assertTrue(accepted["ok"], accepted)
        while not any(value.get("event") in {"turn.result", "fatal"} for value in nested_seen):
            nested_seen.extend(self.receive(nested_output))
        self.assertFalse(any(value.get("event") == "fatal" for value in nested_seen), nested_seen)
        self.assertTrue(self.close_session(nested, nested_output, "close-nested-kaizen")["ok"])
        nested.wait(timeout=5)

    def test_max_turns_resets_for_two_messages_on_one_worker_query(self) -> None:
        process, output = self.start_worker(FAKE_ASSERT_TURN_BUDGET_RESET="1")
        initialized = self.initialize(process, output, {
            "auth_mode": "subscription", "model": "model-a", "reasoning_effort": "low",
            "max_turns": 1,
        })
        self.assertEqual(sum(value.get("event") == "initialized" for value in initialized), 1)
        self.assertTrue(next(value for value in initialized if value.get("type") == "response")["ok"])
        observed = list(initialized)

        for index in (1, 2):
            prompt = f"bounded sequential prompt {index}"
            request_id, turn_id = f"turn-request-{index}", f"bounded-turn-{index}"
            self.start_turn(process, output, request_id, turn_id, prompt)
            turn_values: list[dict[str, object]] = []
            while not any(value.get("event") in {"turn.result", "fatal"} for value in turn_values):
                turn_values.extend(self.receive(output))
            observed.extend(turn_values)
            self.assertFalse(any(value.get("event") == "fatal" for value in turn_values), turn_values)
            accepted = next(value for value in turn_values if value.get("id") == request_id)
            self.assertTrue(accepted["ok"])
            result = next(value for value in turn_values if value.get("event") == "turn.result")
            self.assertEqual(result["turn_id"], turn_id)
            self.assertTrue(result["body"]["ok"])
            self.assertEqual(result["body"]["num_turns"], 1)
            self.assertNotIn("result", result["body"])
            exact_result = self.journal_value(result["body"]["journal_id"])
            self.assertEqual(exact_result["result"], f"fake-final:q1:i1:p{index}:m1")

        self.assertEqual(sum(value.get("event") == "initialized" for value in observed), 1)
        self.assertEqual(sum(value.get("event") == "turn.result" for value in observed), 2)
        self.assertTrue(self.close_session(process, output, "close-budget-reset")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)
        self.assert_no_text_model_io_artifacts("bounded sequential prompt 1", "bounded sequential prompt 2")

    def test_each_advanced_capability_has_bounded_no_turn_worker_evidence(self) -> None:
        process, output = self.start_worker()
        self.initialize(process, output, {"auth_mode": "subscription"})

        image = bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c02"
            "0000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082"
        )
        image_path = self.session / "capability/image.png"
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(image)
        image_ref = {
            "root": "runtime", "path": "capability/image.png",
            "sha256": hashlib.sha256(image).hexdigest(), "bytes": len(image), "media_type": "image/png",
        }
        for index, feature in enumerate(CAPABILITY_PROBE_FEATURES):
            challenge = f"cp-runtime-{index}"
            body: dict[str, object] = {"feature": feature, "challenge": challenge}
            if feature == "image_attachments":
                body.update({"prompt": "KAIZEN_CAPABILITY_PROBE_PROMPT", "image_ref": image_ref})
            elif feature == "governed_context":
                body.update({"prompt": "KAIZEN_CAPABILITY_PROBE_PROMPT", "context": "KAIZEN_CAPABILITY_CONTEXT"})
            self.send(process, self.frame(f"probe-{index}", "capability.probe", body=body))
            response = self.receive(output)[0]
            self.assertTrue(response["ok"], response)
            result_body = dict(response["body"])
            control_journal_id = result_body.pop("control_journal_id")
            self.assertEqual(self.journal_value(control_journal_id), {
                "operation": "capability.probe", "result": result_body,
            })
            result = validate_capability_probe_result(
                result_body, feature=feature, challenge=challenge,
            )
            if feature == "diff_snapshots":
                artifact = result["artifact_ref"]
                landed = self.session / Path(artifact["path"])
                self.assertEqual(landed.read_text(encoding="utf-8"), f"KAIZEN_CAPABILITY_DIFF:{challenge}")
        self.assertTrue(self.close_session(process, output, "close-probes")["ok"])
        process.wait(timeout=5)
        self.assertEqual(process.returncode, 0)
        self.assert_no_text_model_io_artifacts("KAIZEN_CAPABILITY_PROBE_PROMPT", "KAIZEN_CAPABILITY_CONTEXT")
