"""Operational guidance translates while retained evidence and opaque inputs remain canonical."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


class OperationMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denied(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        return caught.exception

    def test_contract_input_denial_keeps_english_and_uses_spanish_flag(self):
        from kaizen_components.verify.contract_lint import contract_lint

        english = self.denied(contract_lint, SimpleNamespace())
        self.assertEqual(english.code, "DENIED_CONTRACT_TEXT_REQUIRED")
        self.assertEqual(english.exit_code, 2)
        self.assertEqual(english.fields, {"required_action":
            "name body or path in the --input_json payload, carrying the contract text to lint"})
        with catalogue.using_language("spanish"):
            spanish = self.denied(contract_lint, SimpleNamespace())
        self.assertEqual(spanish.code, english.code)
        self.assertIn("--entrada_json", spanish.fields["required_action"])
        self.assertIn("texto del contrato", spanish.fields["required_action"])

    def test_contract_findings_stay_canonical_while_runtime_note_changes(self):
        from kaizen_components.verify.contract_lint import contract_lint

        args = SimpleNamespace(body="In order to act, state the next step.")
        english = contract_lint(args)
        with catalogue.using_language("spanish"):
            spanish = contract_lint(args)
        self.assertEqual({key: value for key, value in english.items() if key != "note"},
                         {key: value for key, value in spanish.items() if key != "note"})
        self.assertEqual(english["reasons"], ["1 filler/wordy/colloquial phrase(s)"])
        self.assertIn("revisión determinista", spanish["note"])

    def test_pii_missing_input_denies_before_backend_or_record_write(self):
        from kaizen_components import backends
        from kaizen_components.verify import pii_scan

        with catalogue.using_language("spanish"), patch.object(backends, "get_pii_backend") as backend, \
                patch.object(pii_scan, "write_tx") as writer:
            denied = self.denied(pii_scan.pii_scan, SimpleNamespace())
        self.assertEqual(denied.code, "DENIED_PII_TEXT_REQUIRED")
        self.assertIn("prompt, body o path", denied.fields["required_action"])
        backend.assert_not_called()
        writer.assert_not_called()

    def test_audit_default_resolves_when_created_and_keeps_canonical_exception(self):
        from kaizen_components.verify.code_line_audit_scan import AuditError

        english = AuditError("canonical audit evidence")
        with catalogue.using_language("spanish"):
            spanish = AuditError("canonical audit evidence")
        self.assertTrue(english.uses_default_action)
        self.assertTrue(spanish.uses_default_action)
        self.assertEqual(english.required_action, "name one file or directory below the workspace root")
        self.assertEqual(spanish.required_action, "indica un archivo o una carpeta dentro de la raíz del espacio de trabajo")
        self.assertEqual(str(english), str(spanish))
        self.assertEqual(english.args, ("canonical audit evidence",))

    def test_default_recovery_route_survives_language_switch(self):
        from kaizen_components.verify.code_audit.command import _incomplete_action
        from kaizen_components.verify.code_line_audit_scan import AuditError

        original = AuditError("canonical audit evidence")
        with catalogue.using_language("spanish"):
            action = _incomplete_action(original)
        self.assertIn("corrige el problema indicado", action)
        self.assertIn("verificar auditoría analizar", action)
        self.assertNotEqual(action, original.required_action)

    def test_custom_recovery_and_upstream_cause_remain_exact(self):
        from kaizen_components.verify.code_audit.command import _incomplete_action
        from kaizen_components.verify.code_line_audit_scan import AuditError

        opaque = "Owner bytes: título {name} --limit 7"
        explicit = AuditError("canonical", required_action=opaque)
        wrapper = RuntimeError("canonical wrapper")
        wrapper.__cause__ = KaizenDenied("DENIED_OWNER", {"required_action": opaque}, exit_code=2)
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language):
                self.assertFalse(explicit.uses_default_action)
                self.assertEqual(_incomplete_action(explicit), opaque)
                self.assertEqual(_incomplete_action(wrapper), opaque)

    def test_audit_class_import_never_resolves_configured_wording(self):
        from kaizen_components import language_text

        source = Path(catalogue.__file__).resolve().parents[2] / "verify/code_line_audit_scan.py"
        name = "kaizen_components._operation_audit_fixture"
        spec = importlib.util.spec_from_file_location(name, source)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {name: module}), patch.object(sys, "dont_write_bytecode", True), \
                patch.object(language_text, "word", side_effect=AssertionError("import-time lookup")):
            spec.loader.exec_module(module)
        self.assertEqual(module.AuditError.DEFAULT_ACTION, "operation.verify.audit.default_action")

    def test_audit_failure_record_receives_canonical_message(self):
        from kaizen_components.verify.code_audit import command
        from kaizen_components.verify.code_line_audit_scan import AuditError

        canonical = "source root fixture is unavailable: Owner título {x}"
        run = SimpleNamespace(run_id="run_fixture")
        with catalogue.using_language("spanish"), patch.object(command, "_workspace", return_value=Path.cwd()), \
                patch.object(command, "_devroot", return_value=Path.cwd()), \
                patch.object(command, "_target_paths", return_value=()), \
                patch.object(command, "begin_run", return_value=run), \
                patch.object(command, "load_audit_limits", side_effect=AuditError(canonical)), \
                patch.object(command, "mark_incomplete") as recorded:
            denied = self.denied(command._run_audit, SimpleNamespace())
        recorded.assert_called_once_with(run, "DENIED_CODE_AUDIT_INCOMPLETE", canonical)
        self.assertEqual(denied.fields["message"], canonical)
        self.assertIn("corrige el problema indicado", denied.fields["required_action"])

    def test_audit_limits_preserve_canonical_reason_and_translate_recovery(self):
        from kaizen_components.verify.code_audit.settings import audit_limits_from_values
        from kaizen_components.verify.code_line_audit_scan import AuditError

        with catalogue.using_language("spanish"), self.assertRaises(AuditError) as caught:
            audit_limits_from_values({}, "a" * 64)
        self.assertEqual(str(caught.exception), "configuration.toml cannot supply the audit limits: "
                         "code_file.target_code_line_count is None, not a positive integer")
        self.assertIn("corrige la declaración en configuration.toml", caught.exception.required_action)
        self.assertFalse(caught.exception.uses_default_action)

    def test_reviewer_configuration_keeps_stored_diagnostic_canonical(self):
        from kaizen_components.verify.code_audit.reviewer import _base_url, CONFIGURATION_DENIAL
        from kaizen_components.verify.code_line_audit_scan import AuditError

        with catalogue.using_language("spanish"), self.assertRaises(AuditError) as caught:
            _base_url("llama_cpp", "http://127.0.0.1:9000")
        self.assertEqual(caught.exception.code, CONFIGURATION_DENIAL)
        self.assertIn("base_url is not admitted with runtime llama_cpp", str(caught.exception))
        self.assertEqual(caught.exception.required_action,
                         "corrige la sección [code_audit.filename_review] de configuration.toml")

    def test_reviewer_runtime_list_capture_remains_canonical(self):
        from kaizen_components import configuration_settings
        from kaizen_components.verify.code_audit import reviewer
        from kaizen_components.verify.code_line_audit_scan import AuditError

        read = SimpleNamespace(raw=b"fixture", parsed={"schema_version": 1, "code_audit": {
            "filename_review": {"runtime": reviewer.IN_PROCESS_RUNTIME_ID}}})
        with catalogue.using_language("spanish"), patch.object(configuration_settings, "document", return_value=read), \
                self.assertRaises(AuditError) as caught:
            reviewer._configuration(limits=Mock())
        self.assertIn(", ".join(reviewer.SERVED_RUNTIME_IDS), caught.exception.required_action)
        self.assertTrue(caught.exception.required_action.startswith("selecciona uno de los entornos con servidor"))

    def test_finding_limit_formats_bound_and_preserves_machine_envelope(self):
        from kaizen_components.verify.code_audit import store

        english = self.denied(store.findings_read, limit=0)
        self.assertEqual(english.fields, {"limit": 0, "required_action": "pass --limit from 1 through 500"})
        with catalogue.using_language("spanish"):
            spanish = self.denied(store.findings_read, limit=0)
        self.assertEqual(spanish.code, "DENIED_CODE_AUDIT_FINDINGS_LIMIT")
        self.assertEqual(spanish.fields["limit"], 0)
        self.assertIn("entre 1 y 500", spanish.fields["required_action"])

    def test_stored_findings_pass_through_without_retranslation(self):
        from kaizen_components.verify.code_audit import store

        opaque = "Retained finding: título {x} --tokens"
        conn = Mock()
        conn.execute.side_effect = [Mock(fetchone=Mock(return_value=("run_fixture", "complete", "fixed"))),
                                    Mock(fetchone=Mock(return_value=(1,))),
                                    Mock(fetchall=Mock(return_value=[
                                        ("f_fixture", "code-line-count", "SHOULD", "owner.py", None,
                                         "672", "500", opaque, "a" * 64, "fixed")]))]
        with catalogue.using_language("spanish"), patch.object(store, "read_retry", side_effect=lambda operation: operation(conn)):
            result = store.findings_read(run_id="run_fixture")
        self.assertEqual(result["findings"][0]["message"], opaque)
        self.assertEqual(result["findings"][0]["observed"], 672)
        self.assertEqual(result["findings"][0]["severity"], "SHOULD")

    def test_configuration_missing_record_preserves_anchor_and_translates_route(self):
        from kaizen_components import db
        from kaizen_components.manage.configuration_service import _configuration_return

        anchor = "owner.opaque_{key}"
        with catalogue.using_language("spanish"), patch.object(db, "fetch_one", return_value=None), \
                patch.object(db, "fetch_all", return_value=[]):
            denied = self.denied(_configuration_return, None, anchor)
        self.assertEqual(denied.code, "DENIED_RECORD_NOT_FOUND")
        self.assertEqual(denied.exit_code, 1)
        self.assertEqual(denied.fields["id"], anchor)
        self.assertIn("gestionar configuración buscar", denied.fields["required_action"])

    def test_report_rejects_speculation_before_generator_with_translated_route(self):
        from kaizen_components.manage import report_service, reports

        with catalogue.using_language("spanish"), patch.object(report_service, "_payload", return_value={"hypotheses": ["owner text"]}), \
                patch.object(reports, "make_report") as generate:
            denied = self.denied(report_service._report, None, "create", {})
        self.assertEqual(denied.code, "DENIED_REPORT_SPECULATION")
        self.assertEqual(denied.fields["fields"], ["hypotheses"])
        self.assertIn("mejorar retrospectiva crear", denied.fields["required_action"])
        generate.assert_not_called()

    def test_report_choices_and_filter_capture_keep_canonical_values(self):
        from kaizen_components.manage.reports import _kind, _filters, REPORT_MAP

        with catalogue.using_language("spanish"):
            kind = self.denied(_kind, {"kind": "owner_unknown"})
            filtered = self.denied(_filters, {"severity": "MUST"}, "task", "tasks")
        self.assertEqual(kind.fields["allowed"], list(REPORT_MAP))
        self.assertEqual(kind.fields["kind"], "owner_unknown")
        self.assertEqual(filtered.fields, {"field": "severity", "kind": "task",
                         "required_action": "severity filtra únicamente el tipo evidence"})

    def test_lab_choice_preserves_field_and_allowed_values(self):
        from kaizen_components.improve.lab import _require_choice

        with catalogue.using_language("spanish"):
            denied = self.denied(_require_choice, "owner_value", "priority", ["critical", "high"])
        self.assertEqual(denied.fields, {"field": "priority", "allowed": ["critical", "high"],
                         "required_action": "vuelve a enviar priority con uno de los valores permitidos"})

    def test_retrospective_list_validation_preserves_valid_owner_content(self):
        from kaizen_components.improve.retrospective_records import _developed

        owner = "Owner bytes: título {field} --id"
        with catalogue.using_language("spanish"):
            denied = self.denied(_developed, {"hypotheses": [""]}, "hypotheses")
            value = _developed({"hypotheses": [owner]}, "hypotheses")
        self.assertEqual(denied.code, "DENIED_RETROSPECTIVE_LIST_INVALID")
        self.assertIn("hypotheses como una lista", denied.fields["required_action"])
        self.assertEqual(value, [owner])

    def test_harness_empty_note_changes_without_probing_or_mutating_identity(self):
        from kaizen_components import db
        from kaizen_components.manage import harness_registry

        with catalogue.using_language("spanish"), patch.object(db, "fetch_all", return_value=[]), \
                patch.object(harness_registry, "_probe") as probe:
            result = harness_registry.list_harnesses(None, 10)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["harnesses"], [])
        self.assertTrue(result["note"].startswith("el registro está vacío"))
        probe.assert_not_called()
        self.assertEqual([item["id"] for item in harness_registry._IDENTITIES], ["kaizen", "claude-code", "codex"])

    def test_harness_install_paths_are_stored_and_shown_in_their_forms(self):
        from kaizen_components import db, paths
        from kaizen_components.manage import harness_registry

        devroot = paths.TOOL_ROOT.parent
        inside, outside = devroot / "node" / "codex.cmd", Path(paths.TOOL_ROOT.anchor) / "elsewhere" / "claude.exe"
        identities = {identity["id"]: identity for identity in harness_registry._IDENTITIES}
        with patch.object(paths, "named_folders", return_value=[(paths.TOOL_ROOT, "KAIZEN"), (devroot, "DEVROOT")]), \
                patch.object(harness_registry.shutil, "which", side_effect=[str(inside), str(outside)]), \
                patch.object(harness_registry, "_probe_version", return_value=None):
            stored = harness_registry._probe(identities["codex"])["install_path"]
            kept = harness_registry._probe(identities["claude-code"])["install_path"]
            self.assertEqual(stored, "$DEVROOT/node/codex.cmd")
            self.assertEqual(kept, str(outside))
            rows = [(identity, "external", None, identity, "both", None, "installed", None, value, None, "t", "t", "h")
                    for identity, value in (("codex", stored), ("claude-code", kept))]
            with patch.object(db, "fetch_all", return_value=rows):
                shown = {item["id"]: item["install_path"] for item in harness_registry.list_harnesses(None, 10)["harnesses"]}
        self.assertEqual(shown, {"codex": "$DEVROOT/node/codex.cmd", "claude-code": "claude.exe"})

    def test_cited_path_missing_or_padded_fails_before_resolver(self):
        from kaizen_components import artifact_records

        for value in (None, "", " kaizen.py"):
            with self.subTest(value=value), catalogue.using_language("spanish"), \
                    patch.object(artifact_records, "resolve_user_path") as resolve:
                denied = self.denied(artifact_records.cited_file, value, field="path")
            self.assertEqual(denied.fields, {"field": "path", "expected": "una ruta del repositorio",
                                             "required_action": "cita cada archivo de evidencia por su ruta en el repositorio"})
            resolve.assert_not_called()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.verify.contract_lint", "kaizen_components.verify.pii_scan",
                 "kaizen_components.verify.code_line_audit_scan", "kaizen_components.verify.code_audit.command",
                 "kaizen_components.verify.code_audit.settings", "kaizen_components.verify.code_audit.reviewer",
                 "kaizen_components.verify.code_audit.store", "kaizen_components.manage.configuration_service",
                 "kaizen_components.manage.report_service", "kaizen_components.manage.reports",
                 "kaizen_components.manage.harness_registry", "kaizen_components.artifact_records",
                 "kaizen_components.improve.lab", "kaizen_components.improve.retrospective_records"],
}
