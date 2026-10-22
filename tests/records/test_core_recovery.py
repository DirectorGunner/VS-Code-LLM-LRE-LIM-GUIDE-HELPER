"""Core recovery prose is bilingual while opaque diagnostics and lifecycle behavior stay exact."""
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


class CoreRecoveryChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denied(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        return caught.exception

    def test_endpoint_recovery_preserves_endpoint_and_environment_identity(self):
        from kaizen_components import backends

        for language, absolute, secure in (
                ("english", "configure one absolute", "use https://"),
                ("spanish", "configura un único punto", "usa https://")):
            with self.subTest(language=language), catalogue.using_language(language), \
                    patch.dict(backends.os.environ, {"KAIZEN_ALLOW_INSECURE_HTTP": "0"}):
                invalid = self.denied(backends._assert_endpoint_transport_safe, "owner:{ñ}", "OPAQUE_ENV")
                insecure = self.denied(backends._assert_endpoint_transport_safe, "http://owner.invalid/{ñ}", "OPAQUE_ENV")
            self.assertEqual(invalid.fields["env_var"], "OPAQUE_ENV")
            self.assertEqual(insecure.fields["endpoint"], "http://owner.invalid/{ñ}")
            self.assertTrue(invalid.fields["required_action"].startswith(absolute))
            self.assertTrue(insecure.fields["required_action"].startswith(secure))
            self.assertIn("KAIZEN_ALLOW_INSECURE_HTTP=1", insecure.fields["required_action"])

    def test_public_nonstream_http_errors_preserve_provider_bytes_and_codes(self):
        from kaizen_components.backends.openai_compat import OpenAICompatClient
        from kaizen_components.backends.openai_compatibility import embeddings

        client = OpenAICompatClient("http://127.0.0.1:9000/v1")
        for language, fragment in (("english", "check the model name"), ("spanish", "verifica el nombre")):
            opaque = "provider {exact} ñ --help"
            upstream = HTTPError(client.base_url, 400, "opaque status", {}, io.BytesIO(opaque.encode("utf-8")))
            with self.subTest(language=language), catalogue.using_language(language), \
                    patch.object(embeddings, "http_open", side_effect=upstream) as opened:
                error = self.denied(client.chat, [{"role": "user", "content": "owner {prompt}"}], "owner-model")
            self.assertEqual((error.code, error.exit_code), ("DENIED_BACKEND_HTTP", 2))
            self.assertEqual(error.fields["reason"], opaque)
            self.assertEqual(error.fields["http_status"], 400)
            self.assertEqual(error.fields["path"], "/chat/completions")
            self.assertIn(fragment, error.fields["required_action"])
            self.assertIn(b'"model": "owner-model"', opened.call_args.args[0].data)

    def test_public_transport_recovery_keeps_original_exception_as_cause(self):
        from kaizen_components.backends.openai_compat import OpenAICompatClient
        from kaizen_components.backends.openai_compatibility import embeddings

        upstream = OSError("opaque {transport} ñ")
        with catalogue.using_language("spanish"), patch.object(embeddings, "http_open", side_effect=upstream):
            error = self.denied(OpenAICompatClient("http://127.0.0.1/v1").chat, [], "opaque-model")
        self.assertIs(error.__cause__, upstream)
        self.assertEqual(error.fields["reason"], str(upstream))
        self.assertIn("inicia el servidor", error.fields["required_action"])
        self.assertIn("KAIZEN_EMBED_BASE_URL / KAIZEN_LLM_BASE_URL", error.fields["required_action"])

    def test_runtime_path_and_install_recovery_do_not_launch_or_rewrite_paths(self):
        from kaizen_components import comfy_runtime as module

        home = paths.TOOL_ROOT / "work" / "owner {ñ}"
        with catalogue.using_language("spanish"), patch.dict(module.os.environ, {"DEVROOT": "", "KAIZEN_COMFYUI_HOME": ""}), \
                patch.object(module.subprocess, "Popen") as spawn:
            root = self.denied(module._runtime_home)
            missing = module._missing_denial(home)
        spawn.assert_not_called()
        self.assertEqual(root.code, "DENIED_DEVROOT_UNDECLARED")
        self.assertIn("declara DEVROOT", root.fields["required_action"])
        self.assertEqual(missing.fields["runtime_home"], "work/owner {ñ}")
        for retained in ("setup\\install-comfyui.ps1 -Gpu", "setup/install-comfyui.sh --gpu", "RTX 5080", "cu128+"):
            self.assertIn(retained, missing.fields["required_action"])

    def test_runtime_existing_process_uses_active_public_stop_command(self):
        from kaizen_components import comfy_runtime as module

        for language, command in (("english", "manage runtime stop"), ("spanish", "gestionar entorno_de_ejecución detener")):
            with self.subTest(language=language), catalogue.using_language(language), \
                    patch.object(module, "_runtime_home", return_value=Path("work")), \
                    patch.object(module.Path, "is_file", return_value=True), \
                    patch.object(module, "_read_pidfile", return_value={"pid": 12345}), \
                    patch.object(module, "_runtime_endpoint", return_value=("localhost", "http://localhost:8188", 8188)), \
                    patch.object(module, "_pid_alive", return_value=True), patch.object(module.subprocess, "Popen") as spawn, \
                    patch.object(module, "_write_pidfile") as write:
                error = self.denied(module.runtime_start, {})
            spawn.assert_not_called()
            write.assert_not_called()
            self.assertEqual(error.fields["pid"], 12345)
            self.assertIn("`" + command + "`", error.fields["required_action"])

    def test_runtime_stop_timeout_retains_pidfile_and_only_uses_mock_signal(self):
        from kaizen_components import comfy_runtime as module

        pidfile = Mock()
        with catalogue.using_language("spanish"), patch.object(module, "_PIDFILE", pidfile), \
                patch.object(module, "_read_pidfile", return_value={"pid": 12345}), \
                patch.object(module, "_pid_alive", return_value=True), patch.object(module.os, "kill") as signal, \
                patch.object(module.time, "monotonic", side_effect=[0, 20]), patch.object(module.time, "sleep") as sleep:
            error = self.denied(module.runtime_stop, {})
        signal.assert_called_once_with(12345, module.signal.SIGTERM)
        pidfile.unlink.assert_not_called()
        sleep.assert_not_called()
        self.assertEqual(error.code, "DENIED_RUNTIME_STOP_TIMEOUT")
        self.assertIn("Se conservó el archivo PID", error.fields["required_action"])

    def test_workflow_input_recovery_localizes_fields_without_network(self):
        from kaizen_components.comfyui_workflows import workflow_run as module

        with catalogue.using_language("spanish"), patch.object(module, "http_request") as network:
            endpoint = self.denied(module._require_loopback, "https://owner.invalid/{ñ}")
            timeout = self.denied(module._timeout_arg, {"timeout": 0}, "timeout", 5)
            missing = self.denied(module._load_workflow, {})
            unavailable = module._backend_unreachable("http://127.0.0.1/{ñ}", OSError("owner {exact}"))
        network.assert_not_called()
        self.assertEqual(endpoint.fields["endpoint"], "https://owner.invalid/{ñ}")
        self.assertEqual(timeout.fields["field"], "timeout")
        self.assertEqual(missing.fields["field"], "path")
        self.assertIn("campo ruta", missing.fields["required_action"])
        self.assertIn("campo punto_de_conexión", unavailable.fields["required_action"])
        self.assertEqual(unavailable.fields["reason"], "owner {exact}")

    def test_workflow_json_and_asset_errors_keep_source_paths_and_asset_names(self):
        from kaizen_components.comfyui_workflows import workflow_run as module

        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="core-recovery-")
        self.addCleanup(temporary.cleanup)
        source = Path(temporary.name).resolve() / "owner {ñ}.json"
        with catalogue.using_language("spanish"), patch.object(module, "resolve_user_path", return_value=source):
            source.write_text("{", encoding="utf-8")
            invalid = self.denied(module._load_workflow, {"path": "owner"})
            source.write_text("[]", encoding="utf-8")
            shape = self.denied(module._load_workflow, {"path": "owner"})
        self.assertEqual(invalid.fields["path"], paths.shown_path(source))
        self.assertTrue(invalid.fields["path"].endswith("/owner {ñ}.json"))
        self.assertIn("proporciona JSON válido", invalid.fields["required_action"])
        self.assertIn("'prompt'", shape.fields["required_action"])
        node = {"1": {"class_type": "OwnerNode", "inputs": {"ckpt_name": "owner-{ñ}.bin"}}}
        with catalogue.using_language("spanish"), patch.object(module, "fetch_object_info", return_value={}) as fetch:
            unknown = self.denied(module.validate_workflow, "http://localhost", node)
            fetch.return_value = {"OwnerNode": {"input": {"required": {"ckpt_name": [["present.bin"]]}}}}
            asset = self.denied(module.validate_workflow, "http://localhost", node)
        self.assertEqual(unknown.fields["unknown_class_types"], ["OwnerNode"])
        self.assertEqual(asset.fields["missing_assets"][0]["asset"], "owner-{ñ}.bin")
        self.assertIn("aprobación del propietario", asset.fields["required_action"])

    def test_retry_exhaustion_preserves_error_history_and_connection_cleanup(self):
        from kaizen_components import db_retry as module

        connections = [Mock(), Mock()]
        upstream = RuntimeError("database busy: owner {ñ}")
        with catalogue.using_language("spanish"), patch.object(module, "ATTEMPTS", 2), \
                patch.object(module.time, "sleep") as sleep, patch.object(module.time, "monotonic", side_effect=[1, 2]):
            error = self.denied(module.with_retry, Mock(side_effect=connections), Mock(side_effect=upstream))
        self.assertEqual(error.fields["errors"], [str(upstream)] * 2)
        self.assertIs(error.__cause__, upstream)
        self.assertIn("no reescribas el esquema", error.fields["required_action"])
        self.assertEqual(sleep.call_count, 1)
        for connection in connections:
            connection.close.assert_called_once()
            self.assertEqual([call.args[0] for call in connection.execute.call_args_list], ["BEGIN IMMEDIATE", "ROLLBACK"])

    def test_vector_recovery_preserves_corpus_and_private_operation(self):
        from kaizen_components import db, vector_registry, vector_store

        with catalogue.using_language("spanish"), patch.object(db, "fetch_one", return_value=None):
            absent = self.denied(vector_registry.corpus_row, "owner-{ñ}")
        self.assertEqual(absent.fields["corpus_id"], "owner-{ñ}")
        self.assertEqual(absent.fields["required_action"], "registra primero el corpus en vector_corpora")
        with catalogue.using_language("spanish"), patch.object(vector_store, "_send", side_effect=ConnectionError("opaque")), \
                patch.object(vector_store, "_spawn_funnel") as spawn, \
                patch.object(vector_store.time, "monotonic", side_effect=[0, 20]), patch.object(vector_store.time, "sleep") as sleep:
            unavailable = self.denied(vector_store.request, "owner-{ñ}", "vector/build-prepare", {"schema": 1})
        spawn.assert_called_once_with("owner-{ñ}")
        sleep.assert_not_called()
        self.assertEqual(unavailable.fields["op"], "vector/build-prepare")
        self.assertEqual(unavailable.exit_code, 1)
        self.assertIn("runtime/orchestration/vector/<corpus>/", unavailable.fields["required_action"])
        self.assertIn("$DEVROOT/PROJECTS/Kaizen_<project folder name>", unavailable.fields["required_action"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.backends", "kaizen_components.backends.openai_compatibility.embeddings",
                 "kaizen_components.comfy_runtime", "kaizen_components.comfyui_workflows.workflow_run",
                 "kaizen_components.db_retry", "kaizen_components.vector_registry", "kaizen_components.vector_store"],
}
