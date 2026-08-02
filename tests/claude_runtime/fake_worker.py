"""Static test mixins for claude_runtime."""

from __future__ import annotations

from tests._claude_runtime_support import (
    ClaudeModelIOJournal,
    DDL,
    INDEXES,
    JournalAssembler,
    ModelIOStore,
    TOOL_SCHEMA_CONTRACT,
    canonical_json_bytes,
    chunk_payload,
    hashlib,
    json,
    os,
    queue,
    sqlite3,
    subprocess,
    threading,
)
class CompiledFakeWorkerTestPart2:

    def start_worker(self, **extra_env: str):
        env = {
            **os.environ,
            "KAIZEN_WORKSPACE_ROOT": str(self.workspace),
            "KAIZEN_CLAUDE_SESSION_ROOT": str(self.session),
            "KAIZEN_CLAUDE_CACHE_ROOT": str(self.cache),
            "TEMP": str(self.session / "outer-temp"),
            "TMP": str(self.session / "outer-temp"),
            **extra_env,
        }
        process = subprocess.Popen(
            [str(self.node), str(self.worker)], cwd=self.package, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8",
        )
        self.processes.append(process)
        output: queue.Queue[str] = queue.Queue()
        stderr_lines: list[str] = []

        def reader() -> None:
            assert process.stdout is not None
            for line in process.stdout:
                output.put(line)

        def stderr_reader() -> None:
            assert process.stderr is not None
            stderr_lines.extend(process.stderr)

        stdout_thread = threading.Thread(target=reader, daemon=True, name=f"claude-worker-stdout-{process.pid}")
        stderr_thread = threading.Thread(target=stderr_reader, daemon=True, name=f"claude-worker-stderr-{process.pid}")
        self._worker_output_context[id(output)] = (process, stderr_lines)
        self._worker_reader_threads[id(process)] = (stdout_thread, stderr_thread)
        self._deferred_frames[id(output)] = []
        self._journal_assemblers[id(output)] = JournalAssembler()
        stdout_thread.start()
        stderr_thread.start()
        return process, output

    def bind_real_model_io(self, process, output):
        """Bind the compiled worker's emitted journal chunks to a real in-memory D15 store and adapter journal."""
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.executescript(
            "CREATE TABLE agent_sessions(id TEXT PRIMARY KEY,is_test INTEGER NOT NULL DEFAULT 0);"
            "CREATE TABLE agent_runs(id TEXT PRIMARY KEY,session_id TEXT,is_test INTEGER NOT NULL DEFAULT 0);"
            "CREATE TABLE agent_events("
            "id TEXT PRIMARY KEY,created_at TEXT NOT NULL,agent_run_id TEXT NOT NULL,sequence_no INTEGER NOT NULL,"
            "source_event_id TEXT,correlation_id TEXT,event_kind TEXT NOT NULL,marker TEXT NOT NULL,code TEXT,name TEXT,"
            "status_message TEXT,summary TEXT NOT NULL,body TEXT NOT NULL,content_hash TEXT NOT NULL);"
            "CREATE UNIQUE INDEX idx_agent_events_source ON agent_events(agent_run_id,source_event_id) "
            "WHERE source_event_id IS NOT NULL;"
        )
        connection.execute(next(statement for statement in DDL if "CREATE TABLE IF NOT EXISTS model_io_entries" in statement))
        for statement in INDEXES:
            if "idx_model_io_" in statement:
                connection.execute(statement)
        connection.execute("INSERT INTO agent_sessions(id) VALUES ('runtime-session')")
        connection.execute("INSERT INTO agent_runs(id,session_id) VALUES ('runtime-run','runtime-session')")
        connection.commit()
        ticks = {"clock": 0, "event": 0, "request": 0}

        def write_tx(operation):
            """Execute one real store mutation atomically against the in-memory fixture."""
            connection.execute("BEGIN")
            try:
                result = operation(connection, 1)
                connection.commit()
                return result
            except Exception:
                connection.rollback()
                raise

        def clock() -> str:
            """Return a unique stable timestamp for each model-I/O event."""
            ticks["clock"] += 1
            return f"2026-07-18T12:00:{ticks['clock']:02d}+00:00"

        def event_id() -> str:
            """Return a unique stable agent-event identity for each occurrence transition."""
            ticks["event"] += 1
            return f"ae-runtime-{ticks['event']}"

        store = ModelIOStore(
            write_tx=write_tx,
            read_retry=lambda operation: operation(connection),
            ensure_schema=lambda: None,
            clock=clock,
            event_id_factory=event_id,
        )

        def request(operation, *, session_id, body, turn_id=None):
            """Send one correlated worker request and require its successful protocol response."""
            ticks["request"] += 1
            request_id = f"real-io-{ticks['request']}"
            self.send(process, self.frame(request_id, operation, session_id=session_id, turn_id=turn_id, body=dict(body)))
            response = self.wait_response(output, request_id)
            self.assertTrue(response["ok"], response)
            return response["body"]

        def send_oneway(operation, *, body, turn_id=None):
            """Send one adapter-owned acknowledgement while suppressing its unneeded response."""
            ticks["request"] += 1
            request_id = f"real-io-{ticks['request']}"
            self._ignored_response_ids.add(request_id)
            self.send(process, self.frame(request_id, operation, turn_id=turn_id, body=dict(body)))

        def kill_worker() -> bool:
            """Terminate the fixture process if real model-I/O persistence fails."""
            process.kill()
            return True

        journal = ClaudeModelIOJournal(
            authority_getter=lambda: (store, "runtime-run", "runtime-session"),
            worker_session_id="worker-1",
            request=request,
            send_oneway=send_oneway,
            kill_worker=kill_worker,
            state_lock=threading.RLock(),
        )
        self._journal_committers[id(output)] = journal.commit_inbound
        return connection, store, journal, request

    def send(self, process: subprocess.Popen[str], value: dict[str, object]) -> None:
        self._sent_frames.append(value)
        assert process.stdin is not None
        process.stdin.write(json.dumps(value, separators=(",", ":")) + "\n")
        process.stdin.flush()

    def _read_semantic_frame(self, output: queue.Queue[str]) -> dict[str, object]:
        while True:
            try:
                line = output.get(timeout=10)
            except queue.Empty:
                process, stderr_lines = self._worker_output_context[id(output)]
                self.fail(
                    f"worker emitted no semantic frame; returncode={process.poll()}; "
                    f"stderr={''.join(stderr_lines)[-4000:]!r}"
                )
            value = json.loads(line)
            if value.get("type") == "event" and value.get("event") == "journal.chunk":
                body = value["body"]
                committer = self._journal_committers.get(id(output))
                if committer is not None:
                    committer(value, body)
                    continue
                assembler = self._journal_assemblers[id(output)]
                payload = assembler.accept(body)
                if payload is not None:
                    transfer_id = body["chunk"]["transfer_id"]
                    self._journal_payloads[transfer_id] = payload
                    self._journal_boundaries[transfer_id] = body["boundary_kind"]
                    assembler.consume(transfer_id)
                    self._host_sequence += 1
                    request_id = f"ack-test-{self._host_sequence}"
                    self._ignored_response_ids.add(request_id)
                    process, _ = self._worker_output_context[id(output)]
                    self.send(process, self.frame(
                        request_id,
                        "journal.ack",
                        turn_id=value.get("turn_id"),
                        body={
                            "transfer_id": transfer_id,
                            "ack": {
                                "type": "model_io_ack",
                                "model_io_id": f"mi-test-{self._host_sequence}",
                                "payload_sha256": body["chunk"]["payload_sha256"],
                                "payload_bytes": body["chunk"]["payload_bytes"],
                                "delivery_state": "committed",
                            },
                        },
                    ))
                continue
            if value.get("type") == "response" and value.get("id") in self._ignored_response_ids:
                self._ignored_response_ids.remove(value["id"])
                self.assertTrue(value["ok"], value)
                continue
            return value

    def receive(self, output: queue.Queue[str], *, count: int = 1) -> list[dict[str, object]]:
        values: list[dict[str, object]] = []
        deferred = self._deferred_frames[id(output)]
        for _ in range(count):
            values.append(deferred.pop(0) if deferred else self._read_semantic_frame(output))
        return values

    def wait_response(self, output: queue.Queue[str], request_id: str) -> dict[str, object]:
        deferred = self._deferred_frames[id(output)]
        for index, value in enumerate(deferred):
            if value.get("type") == "response" and value.get("id") == request_id:
                return deferred.pop(index)
        while True:
            value = self._read_semantic_frame(output)
            if value.get("type") == "response" and value.get("id") == request_id:
                return value
            deferred.append(value)

    def put_journal(self, process, output, boundary_kind: str, value: dict[str, object], *,
                    turn_id: str | None = None, corrupt_sha256: bool = False) -> tuple[str, dict[str, object]]:
        self._host_sequence += 1
        transfer_id = f"jo-test-{self._host_sequence}"
        source_event_id = f"host-test-{self._host_sequence}"
        payload = canonical_json_bytes(value)
        last_response: dict[str, object] = {}
        for chunk in chunk_payload(payload, transfer_id):
            if corrupt_sha256:
                chunk = {**chunk, "payload_sha256": "0" * 64}
            request_id = f"put-test-{self._host_sequence}-{chunk['index']}"
            self.send(process, self.frame(
                request_id,
                "journal.put",
                turn_id=turn_id,
                body={"boundary_kind": boundary_kind, "source_event_id": source_event_id, "chunk": chunk},
            ))
            last_response = self.wait_response(output, request_id)
            if not last_response["ok"]:
                return transfer_id, last_response
            self.assertEqual(last_response["body"]["transfer_id"], transfer_id)
            self.assertEqual(last_response["body"]["index"], chunk["index"])
        self.assertTrue(last_response["body"]["complete"])
        return transfer_id, last_response

    def journal_value(self, journal_id: object) -> dict[str, object]:
        self.assertIsInstance(journal_id, str)
        payload = self._journal_payloads[str(journal_id)]
        value = json.loads(payload)
        self.assertIsInstance(value, dict)
        return value

    def start_turn(self, process, output, request_id: str, turn_id: str, prompt: str, *,
                   contexts: list[str] | None = None, images: list[dict[str, object]] | None = None) -> None:
        message: dict[str, object] = {"prompt": prompt}
        if contexts:
            message["contexts"] = contexts
        if images:
            message["images"] = images
        journal_id, response = self.put_journal(
            process, output, "user_message", message, turn_id=turn_id,
        )
        self.assertTrue(response["ok"], response)
        self.send(process, self.frame(
            request_id, "turn.start", turn_id=turn_id, body={"journal_id": journal_id},
        ))

    def send_tool_result(self, process, output, request_id: str, turn_id: str,
                         callback: dict[str, object]) -> dict[str, object]:
        journal_id, response = self.put_journal(
            process, output, "callback_output", callback, turn_id=turn_id,
        )
        self.assertTrue(response["ok"], response)
        self.send(process, self.frame(
            request_id, "tool.result", turn_id=turn_id, body={"journal_id": journal_id},
        ))
        return self.wait_response(output, request_id)

    def close_session(self, process, output, request_id: str) -> dict[str, object]:
        journal_id, prepared = self.put_journal(
            process, output, "control_request", {"op": "session.close"},
        )
        self.assertTrue(prepared["ok"], prepared)
        self.send(process, self.frame(request_id, "session.close", body={"journal_id": journal_id}))
        return self.wait_response(output, request_id)

    def assert_no_text_model_io_artifacts(self, *tokens: str) -> None:
        self.assertFalse((self.session / "inputs").exists())
        self.assertFalse((self.session / "tool-results").exists())
        leaked: list[str] = []
        encoded_tokens = [token.encode("utf-8") for token in tokens]
        for path in self.session.rglob("*"):
            if not path.is_file() or "outbox" in path.parts:
                continue
            data = path.read_bytes()
            if any(token in data for token in encoded_tokens):
                leaked.append(str(path.relative_to(self.session)))
        self.assertEqual(leaked, [])
        sent = json.dumps(self._sent_frames, separators=(",", ":"))
        for legacy_key in ('"prompt_ref"', '"context_ref"', '"result_ref"'):
            self.assertNotIn(legacy_key, sent)

    def _join_worker_readers(self, process: subprocess.Popen[str]) -> None:
        for thread in self._worker_reader_threads.get(id(process), ()):
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive(), f"worker pipe reader did not reach EOF: {thread.name}")

    def assert_failed_process_exit(self, process: subprocess.Popen[str]) -> None:
        process.wait(timeout=2)
        self._join_worker_readers(process)
        self.assertIsNotNone(process.returncode)
        self.assertNotEqual(process.returncode, 0)

    def staged_files(self) -> list[Path]:
        outbox = self.session / "outbox"
        return sorted(outbox.glob(".stage-*")) if outbox.is_dir() else []

    @staticmethod
    def frame(request_id: str, op: str, *, session_id: str = "worker-1", turn_id: str | None = None,
              body: dict[str, object] | None = None) -> dict[str, object]:
        """Wire-frame shape (v/type/id/op/session_id/optional turn_id/body) for worker requests."""
        return {"v": 1, "type": "request", "id": request_id, "op": op, "session_id": session_id,
                **({"turn_id": turn_id} if turn_id else {}), "body": body or {}}

    def initialize(self, process, output, body: dict[str, object]) -> list[dict[str, object]]:
        tools = [entry["name"] for entry in TOOL_SCHEMA_CONTRACT]
        system_prompt = "Kaizen compiled worker fixture"
        configuration = {
            "context_manifest_version": "kaizen-context-manifest-v1",
            "system_prompt_revision": hashlib.sha256(system_prompt.encode("utf-8")).hexdigest(),
            "tool_schema_contract": list(TOOL_SCHEMA_CONTRACT),
            "tool_schema_revision": hashlib.sha256(canonical_json_bytes(list(TOOL_SCHEMA_CONTRACT))).hexdigest(),
            "catalog_probe": "model" not in body,
            "permission_mode": "plan",
            "sdk": {
                "cwd": str(self.workspace),
                "system_prompt": system_prompt,
                "permission_mode": "dontAsk",
                "persist_session": False,
                "setting_sources": [],
                "settings": {"enableWorkflows": True, "workflowKeywordTriggerEnabled": False},
                "kaizen_tools": tools,
                "builtin_tools": ["Workflow"],
            },
            **body,
        }
        control_journal_ids = {}
        for key, operation in (("initialization_result", "initializationResult"),
                               ("mcp_server_status", "mcpServerStatus")):
            journal_id, response = self.put_journal(
                process, output, "control_request", {"op": operation},
            )
            self.assertTrue(response["ok"], response)
            control_journal_ids[key] = journal_id
        journal_id, response = self.put_journal(
            process, output, "query_configuration", configuration,
        )
        self.assertTrue(response["ok"], response)
        self.send(process, self.frame(
            "init-1", "initialize",
            body={"journal_id": journal_id, "control_journal_ids": control_journal_ids},
        ))
        values: list[dict[str, object]] = []
        while True:
            values.extend(self.receive(output))
            has_response = any(value.get("type") == "response" and value.get("id") == "init-1" for value in values)
            has_terminal = any(value.get("event") in {"initialized", "fatal"} for value in values)
            if has_response and has_terminal:
                return values
