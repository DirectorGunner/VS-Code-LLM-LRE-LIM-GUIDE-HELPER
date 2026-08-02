"""Fake llama.cpp contract tests for Q11 filename-purpose labels."""

from __future__ import annotations

import json
import tempfile
import threading
import tomllib
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import ANY, patch

from tests._fixture_isolation import inherited_test_root

from kaizen_components.code_audit import reviewer
from kaizen_components.code_audit.source_projection import strip_comments
from kaizen_components.code_line_audit_scan import audit_file


REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = inherited_test_root()
FILENAME_GEN_PROMPT = tomllib.loads(
    (REPO_ROOT / "configuration.toml").read_text(encoding="utf-8")
)["code_audit"]["filename_review"]["filename_gen_prompt"]
ARC_060 = (
    '<ol><li id="ARC-060">A code file name and a directory name SHOULD stay at or below '
    "32 characters and MUST stay at or below 64 characters.</li></ol>"
)


class _Handler(BaseHTTPRequestHandler):
    requests: list[dict[str, object]] = []
    model_id = "purpose-review.gguf"
    response_status = 200
    response_content: object = "Code auditor"
    response_queue: list[object] = []

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def do_GET(self) -> None:
        if self.path != "/v1/models":
            self.send_error(404)
            return
        self._json(200, {"data": [{"id": self.model_id}]})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        self.requests.append(payload)
        if self.response_status != 200:
            self._json(self.response_status, {"error": "complete context refused"})
            return
        content = (
            self.response_queue.pop(0)
            if self.response_queue
            else self.response_content
        )
        self._json(200, {"choices": [{"message": {"content": content}}]})

    def _json(self, status: int, payload: object) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FilenameReviewerTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.devroot = Path(temporary.name)
        self.workspace = self.devroot / "project"
        self.workspace.mkdir()
        docs = self.workspace / "docs"
        docs.mkdir()
        (docs / "ARCHITECTURE_main.html").write_text(ARC_060, encoding="utf-8")
        self.source = self.workspace / "generic.py"
        self.source_text = (
            '"""copied module prose must not reach the model"""\n'
            "# comment-only sentinel\n"
            "PURPOSE_SENTINEL = '# string content remains'\n"
            "value = 1  # inline comment sentinel\n"
        )
        self.source.write_text(self.source_text, encoding="utf-8")
        self.record = audit_file(
            self.source,
            devroot=self.devroot,
            checked_at="2026-07-29T00:00:00+00:00",
        )
        _Handler.requests = []
        _Handler.response_status = 200
        _Handler.response_content = "Code auditor"
        _Handler.response_queue = []

    def _configure(
        self,
        model: str | None = _Handler.model_id,
        prompt: str = FILENAME_GEN_PROMPT,
    ) -> None:
        model_line = "" if model is None else f'model = "{model}"\n'
        (self.workspace / "configuration.toml").write_text(
            "schema_version = 1\n\n[code_audit.filename_review]\n"
            'runtime = "llama.cpp"\n'
            f"{model_line}"
            f"filename_gen_prompt = {json.dumps(prompt)}\n",
            encoding="utf-8",
        )

    def _serve(self) -> tuple[ThreadingHTTPServer, threading.Thread]:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        active = self.devroot / "llama.cpp" / "active.json"
        active.parent.mkdir(parents=True)
        active.write_text(
            json.dumps({
                "schema_version": 1,
                "runtime": "llama.cpp",
                "active": True,
                "base_url": f"http://127.0.0.1:{server.server_port}/v1",
            }),
            encoding="utf-8",
        )
        return server, thread

    def test_exact_prompt_comment_projection_and_sequential_requests(self) -> None:
        self._configure()
        self._serve()
        second_path = self.workspace / "another.py"
        second_text = '"""second docs"""\nSECOND_SENTINEL = True  # second comment\n'
        second_path.write_text(second_text, encoding="utf-8")
        second = audit_file(
            second_path,
            devroot=self.devroot,
            checked_at="2026-07-29T00:00:00+00:00",
        )
        _Handler.response_queue = ["Code auditor", "Secondary processor"]
        with patch.object(reviewer, "_cached", return_value=None):
            result = reviewer.review_names(
                (self.record, second),
                workspace=self.workspace,
                devroot=self.devroot,
            )

        self.assertEqual(result.state, "configured")
        self.assertEqual(len(_Handler.requests), 2)
        configuration = reviewer._configuration(self.workspace)
        expected_sources = (
            strip_comments(self.source_text, self.source),
            strip_comments(second_text, second_path),
        )
        expected_prompts = [
            FILENAME_GEN_PROMPT
            .replace("{arc_060_should}", str(configuration.name_should))
            .replace("<source>", source)
            for source in expected_sources
        ]
        self.assertEqual(
            [request["messages"] for request in _Handler.requests],
            [[{"role": "user", "content": prompt}] for prompt in expected_prompts],
        )
        self.assertTrue(all(request["temperature"] == 0 for request in _Handler.requests))
        self.assertTrue(all("response_format" not in request for request in _Handler.requests))
        self.assertNotIn("copied module prose", expected_prompts[0])
        self.assertNotIn("comment-only sentinel", expected_prompts[0])
        self.assertNotIn("inline comment sentinel", expected_prompts[0])
        self.assertIn("'# string content remains'", expected_prompts[0])
        self.assertNotIn("PATH:", expected_prompts[0])
        self.assertEqual(
            [row[4:7] for row in result.cache_rows],
            [
                ("Code auditor", "code_auditor.py", "mismatch"),
                ("Secondary processor", "secondary_processor.py", "mismatch"),
            ],
        )
        self.assertEqual([row[8] for row in result.cache_rows], [1, 1])
        self.assertEqual(
            [finding.finding_type for finding in result.findings],
            ["filename-purpose", "filename-purpose"],
        )

    def test_exact_filename_tokens_align_without_fuzzy_matching(self) -> None:
        aligned_path = self.workspace / "code_auditor.py"
        aligned_path.write_text("value = 1\n", encoding="utf-8")
        aligned = audit_file(
            aligned_path,
            devroot=self.devroot,
            checked_at="2026-07-29T00:00:00+00:00",
        )
        self._configure()
        self._serve()
        with patch.object(reviewer, "_cached", return_value=None):
            result = reviewer.review_names(
                (aligned,),
                workspace=self.workspace,
                devroot=self.devroot,
            )
        self.assertEqual(result.findings, ())
        self.assertEqual(result.cache_rows[0][4:7], ("Code auditor", "code_auditor.py", "aligned"))

    def test_invalid_labels_retry_twice_with_identical_prompt(self) -> None:
        self._configure()
        self._serve()
        _Handler.response_queue = ["single", "Bad label!", "Code auditor"]
        with patch.object(reviewer, "_cached", return_value=None):
            result = reviewer.review_names(
                (self.record,),
                workspace=self.workspace,
                devroot=self.devroot,
            )
        self.assertEqual(len(_Handler.requests), 3)
        self.assertEqual(
            [_Handler.requests[0]["messages"]] * 3,
            [request["messages"] for request in _Handler.requests],
        )
        self.assertEqual(result.cache_rows[0][4:7], ("Code auditor", "code_auditor.py", "mismatch"))
        self.assertEqual(result.cache_rows[0][8], 3)

    def test_three_invalid_labels_report_bounded_uncertain_failure(self) -> None:
        self._configure()
        self._serve()
        _Handler.response_queue = ["single", "Bad label!", "the auditor"]
        with patch.object(reviewer, "_cached", return_value=None):
            result = reviewer.review_names(
                (self.record,),
                workspace=self.workspace,
                devroot=self.devroot,
            )
        self.assertEqual(len(_Handler.requests), 3)
        self.assertEqual(result.cache_rows[0][4:7], ("", "", "uncertain"))
        self.assertEqual(result.cache_rows[0][8], 3)
        self.assertIn("3 identical attempts", result.cache_rows[0][7])
        self.assertEqual(
            [finding.finding_type for finding in result.findings],
            ["filename-purpose"],
        )
        self.assertEqual(result.findings[0].observed, "uncertain")

    def test_non_text_content_is_invalid_and_retried(self) -> None:
        self._configure()
        self._serve()
        _Handler.response_queue = [{"wrong": True}, "Code auditor"]
        with patch.object(reviewer, "_cached", return_value=None):
            result = reviewer.review_names(
                (self.record,),
                workspace=self.workspace,
                devroot=self.devroot,
            )
        self.assertEqual(len(_Handler.requests), 2)
        self.assertEqual(result.cache_rows[0][4], "Code auditor")
        self.assertEqual(result.cache_rows[0][8], 2)

    def test_cache_key_binds_path_content_model_and_review_contract(self) -> None:
        self._configure()
        self._serve()
        cached = ("Generic module", "generic.py", "aligned", "cached", 1)
        with patch.object(reviewer, "_cached", return_value=cached) as cache:
            result = reviewer.review_names(
                (self.record,),
                workspace=self.workspace,
                devroot=self.devroot,
            )
        cache.assert_called_once_with(
            "generic.py",
            self.record.content_sha256,
            _Handler.model_id,
            ANY,
        )
        contract_hash = cache.call_args.args[3]
        self.assertEqual(len(contract_hash), 64)
        self.assertEqual(_Handler.requests, [])
        self.assertEqual(result.findings, ())
        self.assertEqual(result.cache_rows, ())

    def test_context_refusal_is_uncertain_and_cacheable_without_truncation(self) -> None:
        self._configure()
        self._serve()
        _Handler.response_status = 413
        with patch.object(reviewer, "_cached", return_value=None):
            result = reviewer.review_names(
                (self.record,),
                workspace=self.workspace,
                devroot=self.devroot,
            )
        self.assertEqual(len(_Handler.requests), 1)
        self.assertEqual(result.cache_rows[0][4:7], ("", "", "uncertain"))
        self.assertEqual(result.cache_rows[0][8], 1)
        self.assertEqual(
            [finding.finding_type for finding in result.findings],
            ["filename-purpose"],
        )

    def test_timeout_stops_repeated_connection_attempts(self) -> None:
        self._configure()
        active = self.devroot / "llama.cpp" / "active.json"
        active.parent.mkdir(parents=True)
        active.write_text(
            json.dumps({
                "runtime": "llama.cpp",
                "active": True,
                "base_url": "http://127.0.0.1:8080/v1",
            }),
            encoding="utf-8",
        )
        calls = 0

        def request(_url: str, *, payload: object, timeout: float):
            nonlocal calls
            calls += 1
            if payload is None:
                return {"data": [{"id": _Handler.model_id}]}
            raise TimeoutError("bounded fake timeout")

        with (
            patch.object(reviewer, "_request_json", side_effect=request),
            patch.object(reviewer, "_cached", return_value=None),
        ):
            result = reviewer.review_names(
                (self.record, self.record),
                workspace=self.workspace,
                devroot=self.devroot,
            )
        self.assertEqual(calls, 2)
        self.assertEqual(
            [finding.finding_type for finding in result.findings],
            ["reviewer-unavailable"],
        )

    def test_configuration_requires_exact_prompt_key_and_placeholders(self) -> None:
        self._configure(prompt="missing source {arc_060_should}")
        with self.assertRaisesRegex(Exception, "<source> exactly once"):
            reviewer.review_names(
                (self.record,),
                workspace=self.workspace,
                devroot=self.devroot,
            )
        path = self.workspace / "configuration.toml"
        path.write_text(
            "schema_version = 1\n\n[code_audit.filename_review]\n"
            'runtime = "llama.cpp"\nmodel = "fixture"\n'
            'prompt = "generic keys are refused"\n',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(Exception, "unknown keys"):
            reviewer.review_names(
                (self.record,),
                workspace=self.workspace,
                devroot=self.devroot,
            )

    def test_unconfigured_or_unavailable_never_launches_or_checks_ollama(self) -> None:
        self._configure(model=None)
        unconfigured = reviewer.review_names(
            (self.record,),
            workspace=self.workspace,
            devroot=self.devroot,
        )
        self.assertEqual(unconfigured.state, "unconfigured")
        self._configure()
        active = self.devroot / "llama.cpp" / "active.json"
        active.parent.mkdir(parents=True)
        active.write_text(
            json.dumps({
                "runtime": "llama.cpp",
                "active": True,
                "base_url": "http://127.0.0.1:1/v1",
            }),
            encoding="utf-8",
        )
        unavailable = reviewer.review_names(
            (self.record,),
            workspace=self.workspace,
            devroot=self.devroot,
        )
        self.assertEqual(unavailable.state, "unavailable")
        source = Path(reviewer.__file__).read_text(encoding="utf-8").casefold()
        self.assertNotIn("subprocess", source)
        self.assertNotIn("ollama", source)


if __name__ == "__main__":
    unittest.main()
