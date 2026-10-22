"""Focused checks for the endpoint probe's model list. Against a local stub server, the probe answers the
model ids the endpoint lists at <base_url>/models and whether the registered model is among them, and the
endpoint row stores both for the endpoint reads to return. An endpoint that does not answer the list keeps
its health and stores the list as unavailable, and a list without data is malformed. The probe's help states
the list."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from records_fixture import RecordsFixture
from kaizen_components import backend_registry
from kaizen_components.backends import ollama
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import help_text

ADVERTISED = ["stub-model", "other-model"]
LISTED = (200, {"object": "list", "data": [{"id": name, "object": "model"} for name in ADVERTISED]})


class _StubEndpoint(BaseHTTPRequestHandler):
    """An OpenAI-compatible endpoint: /v1/models gives its server's models_answer, and
    /v1/chat/completions answers one choice."""

    def do_GET(self):
        if self.path == "/v1/models":
            self._answer(*self.server.models_answer)
        else:
            self._answer(404, {"error": "not found"})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/v1/chat/completions":
            self._answer(200, {"choices": [{"message": {"role": "assistant", "content": "p"}}]})
        else:
            self._answer(404, {"error": "not found"})

    def _answer(self, status, body):
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        """The stub stays quiet."""


class EndpointProbeChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(backend_registry)
        self.addCleanup(self.fixture.close)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _StubEndpoint)
        self.server.models_answer = LISTED
        serving = threading.Thread(target=self.server.serve_forever, daemon=True)
        serving.start()
        self.addCleanup(serving.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def _probe(self, model):
        endpoint = backend_registry.add_endpoint({"base_url": self.base_url, "lanes": ["text"], "model": model})
        result = backend_registry.probe_endpoints(endpoint["id"])["results"][0]
        return result, backend_registry.endpoint_record(endpoint["id"])["record"]

    def test_the_probe_answers_the_advertised_models(self):
        result, record = self._probe("stub-model")
        self.assertEqual((result["health"], result["advertised_models"], result["model_advertised"]),
                         ("ok", ADVERTISED, True))
        self.assertEqual((record["health"], record["advertised_models"], record["model_advertised"]),
                         ("ok", ADVERTISED, True))
        listed = [row for row in backend_registry.list_endpoints() if row["id"] == record["id"]]
        self.assertEqual((listed[0]["advertised_models"], listed[0]["model_advertised"]), (ADVERTISED, True))

    def test_the_probe_reports_a_registered_model_the_endpoint_does_not_list(self):
        result, record = self._probe("absent-model")
        self.assertEqual((result["advertised_models"], result["model_advertised"]), (ADVERTISED, False))
        self.assertEqual((record["advertised_models"], record["model_advertised"]), (ADVERTISED, False))

    def test_an_unanswered_list_keeps_the_health_and_answers_the_list_unavailable(self):
        self.server.models_answer = (404, {"error": "not found"})
        result, record = self._probe("stub-model")
        self.assertEqual((result["health"], result["advertised_models"], result["model_advertised"]),
                         ("ok", None, None))
        self.assertEqual((record["health"], record["advertised_models"], record["model_advertised"]),
                         ("ok", None, None))

    def test_a_list_without_data_is_malformed(self):
        self.server.models_answer = (200, {"object": "list"})
        with self.assertRaises(KaizenDenied) as denied:
            ollama.advertised_models(self.base_url)
        self.assertEqual(denied.exception.code, "DENIED_BACKEND_MALFORMED")
        self.assertIn("required_action", denied.exception.fields)
        result, _record = self._probe("stub-model")
        self.assertEqual((result["health"], result["advertised_models"]), ("ok", None))


class EndpointProbeHelpChecks(unittest.TestCase):
    def test_the_probe_help_states_the_model_list(self):
        text = " ".join(help_text.render_leaf("manage", "model", "probe").split())
        self.assertIn("the model ids it lists at <base_url>/models", text)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.backend_registry",
        "kaizen_components.backends.ollama",
        "kaizen_components.denials",
        "kaizen_components.savmi.help_text",
    ],
    "effect": "database",
}



if __name__ == "__main__":
    unittest.main()
