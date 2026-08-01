"""Static test mixins for local_model_io."""

from __future__ import annotations

from tests.local_model_io.support import (
    L,
    LocalModelIOBinder,
    engine,
    final_reply,
    hashlib,
    json,
    make_adapter,
    scripted_provider,
)
class FlatTurnBoundariesTestPart1:
    def test_flat_turn_persists_configuration_request_and_response_rows(self):
        """One OK turn yields committed query_configuration, user_message, and sdk_message rows."""
        provider = scripted_provider([final_reply("done")])
        adapter = self.bound_adapter(provider)
        result = adapter.start_turn("hello")
        self.assertEqual(result["status"], "OK", result)
        rows = self.rows()
        self.assertEqual(
            [(r[0], r[1], r[2], r[3]) for r in rows],
            [
                ("local:turn-1:qc", "query_configuration", "outbound", "committed"),
                ("local:turn-1:um:0", "user_message", "outbound", "committed"),
                ("local:turn-1:sm:0", "sdk_message", "inbound", "committed"),
            ],
        )
        config = json.loads(bytes(rows[0][4]).decode("utf-8"))
        self.assertEqual(config["provider"], "local_llm")
        self.assertEqual(config["max_turns"], 8)
        request = json.loads(bytes(rows[1][4]).decode("utf-8"))
        self.assertEqual(request["messages"][-1], {"role": "user", "content": "hello"})
        response = json.loads(bytes(rows[2][4]).decode("utf-8"))
        self.assertEqual(response["response"], {"text": final_reply("done")})

    def test_configuration_context_sha256_hashes_exact_payload(self):
        """The query_configuration creation event carries context_sha256 equal to its payload digest."""
        adapter = self.bound_adapter(scripted_provider([final_reply("done")]))
        adapter.start_turn("hello")
        row = self.conn.execute(
            "SELECT payload, body FROM model_io_entries m JOIN agent_events e ON e.id = m.created_event_id "
            "WHERE m.boundary_kind = 'query_configuration'",
        ).fetchone()
        body = json.loads(row[1])
        self.assertEqual(body["context_sha256"], hashlib.sha256(bytes(row[0])).hexdigest())

    def test_local_target_identity_is_frozen_into_query_configuration(self):
        """The production Ollama target and transport remain explicit in the canonical turn config."""
        adapter = self.bound_adapter(
            scripted_provider([final_reply("done")]),
            provider_target_id="ollama",
            transport_id="ollama",
        )
        adapter.start_turn("hello")
        config = json.loads(bytes(self.rows()[0][4]).decode("utf-8"))
        self.assertEqual(config["provider_target_id"], "ollama")
        self.assertEqual(config["transport_id"], "ollama")

    def test_multi_iteration_turn_persists_one_pair_per_provider_call(self):
        """A corrective re-prompt iteration adds its own exact request/response occurrence pair."""
        provider = scripted_provider(["not json at all", final_reply("done")])
        adapter = self.bound_adapter(provider)
        result = adapter.start_turn("hello")
        self.assertEqual(result["iterations"], 2, result)
        sources = [r[0] for r in self.rows()]
        self.assertEqual(sources, [
            "local:turn-1:qc",
            "local:turn-1:um:0", "local:turn-1:sm:0",
            "local:turn-1:um:1", "local:turn-1:sm:1",
        ])
        self.assertTrue(all(r[3] == "committed" for r in self.rows()))

class FailureBoundariesTestPart1:
    def test_provider_failure_marks_outbound_uncertain_and_turn_fails(self):
        """A raising provider leaves its user_message terminal uncertain and the turn BACKEND_ERROR."""
        def provider(_messages, **_opts):
            raise RuntimeError("connection refused")

        adapter = self.bound_adapter(provider)
        result = adapter.start_turn("hello")
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["code"], L.BACKEND_ERROR)
        states = {r[0]: r[3] for r in self.rows()}
        self.assertEqual(states["local:turn-1:um:0"], "uncertain")
        self.assertEqual(states["local:turn-1:qc"], "committed")
        self.assertNotIn("local:turn-1:sm:0", states)

    def test_persistence_failure_before_provider_call_fails_turn_without_provider_call(self):
        """An outbound DB failure sends nothing to the provider and terminalizes the turn."""
        provider = scripted_provider([final_reply("done")])
        adapter = make_adapter(engine(), provider, tools={})
        adapter.bind_session("session-1")

        class _BrokenStore:
            def prepare_outbound(self, **_kwargs):
                raise RuntimeError("db down")

        adapter._model_io = LocalModelIOBinder(
            _BrokenStore(), agent_run_id="run-1", session_id_getter=lambda: "session-1",
        )
        result = adapter.start_turn("hello")
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["code"], "DENIED_MODEL_IO_PERSISTENCE")
        self.assertEqual(provider.state["calls"], [])
        closes = [e for e in adapter.test_events if e["event_kind"] == "turn" and e["marker"] == "close_fail"]
        self.assertEqual([e.get("code") for e in closes], ["DENIED_MODEL_IO_PERSISTENCE"])

    def test_missing_session_binding_fails_closed_before_provider_call(self):
        """Binding without a session refuses the boundary instead of writing an unparented row."""
        provider = scripted_provider([final_reply("done")])
        adapter = make_adapter(engine(), provider, tools={})
        adapter.bind_model_io(self.store, "run-1")
        result = adapter.start_turn("hello")
        self.assertEqual(result["code"], "DENIED_MODEL_IO_PERSISTENCE")
        self.assertEqual(provider.state["calls"], [])
        self.assertEqual(self.rows(), [])
