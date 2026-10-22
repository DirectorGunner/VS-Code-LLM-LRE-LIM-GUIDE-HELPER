"""Session runtime guidance localizes without changing evidence or transaction ownership."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


class SessionMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denial(self, operation, *args, exit_code=2, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.exit_code, exit_code)
        return caught.exception

    def member(self, **changes):
        return {"provider": "codex", "native_session_id": "native_{original} --provider ñ",
                "verified_prefix_bytes": 17, "verified_prefix_sha256": "a" * 64, **changes}

    def group(self, **changes):
        return {"campaign_path": "/campaign/source", "title": "Owner {title}",
                "evidence_ref": "evidence --provider", "members": [self.member()], **changes}

    def test_session_id_validation_keeps_ids_counts_and_localized_flag(self):
        from kaizen_components.session_record_store import session_reads as kaizen
        from kaizen_components.session_import import session_reads as provider

        for module in (kaizen, provider):
            for language, flag, prefix in (("english", "--by_session_id", "name at least"),
                                           ("spanish", "--por_id_de_sesión", "indica al menos")):
                with self.subTest(module=module.__name__, language=language), catalogue.using_language(language):
                    missing = self.denial(module._session_ids, " , ")
                    limited = self.denial(module._session_ids, ",".join(str(i) for i in range(43)))
                    self.assertEqual(module._session_ids(" native_{text} --provider , sesión "),
                                     ["native_{text} --provider", "sesión"])
                self.assertEqual(missing.code, "DENIED_SESSION_ID_REQUIRED")
                self.assertTrue(missing.fields["required_action"].startswith(prefix))
                self.assertTrue(missing.fields["required_action"].endswith(flag))
                self.assertEqual(limited.fields["supplied"], 43)
                self.assertEqual(limited.fields["maximum"], 42)
                self.assertIn("42", limited.fields["required_action"])

    def test_session_state_guidance_preserves_both_canonical_state_domains(self):
        from kaizen_components.session_record_store import session_reads as kaizen
        from kaizen_components.session_import import session_reads as provider

        cases = ((kaizen, kaizen.check_kaizen_sessions, kaizen.search_kaizen_sessions, ["open", "closed", "canceled", "failed"]),
                 (provider, provider.check_provider_sessions, provider.search_provider_sessions, ["active", "sealed"]))
        for module, check, search, states in cases:
            with catalogue.using_language("spanish"), patch.object(module, "read_retry") as read:
                invalid_check = self.denial(check, {"in_state": "owner_{state}"})
                invalid_search = self.denial(search, {"search_text": "literal", "state": "owner_{state}"})
            self.assertEqual(invalid_check.fields, {"in_state": "owner_{state}", "allowed": states,
                "required_action": "indica uno de " + ", ".join(states) + " con --en_estado"})
            self.assertEqual(invalid_search.fields, {"state": "owner_{state}", "allowed": states,
                "required_action": "indica uno de " + ", ".join(states) + " con --estatus"})
            read.assert_not_called()

    def test_provider_denials_preserve_opaque_provider_value(self):
        from kaizen_components.session_import import imports, session_reads

        for operation in (imports._require_provider, session_reads._planes):
            for language, action in (("english", "name one of claude, codex with --provider"),
                                      ("spanish", "indica uno de claude, codex con --proveedor")):
                with catalogue.using_language(language):
                    denied = self.denial(operation, "vendor_{original} --provider")
                self.assertEqual(denied.fields, {"provider": "vendor_{original} --provider", "allowed": ["claude", "codex"],
                                                 "required_action": action})

    def test_recent_and_search_limits_refuse_before_reading(self):
        from kaizen_components.session_import import session_reads

        with catalogue.using_language("spanish"), patch.object(session_reads, "read_retry") as read:
            recent = self.denial(session_reads.check_provider_sessions, {"list_recent": "not-an-integer"})
            search = self.denial(session_reads.search_provider_sessions, {"search_text": "literal", "limit": 0})
        self.assertEqual(recent.fields, {"list_recent": "not-an-integer",
                                         "required_action": "proporciona un límite entero positivo de sesiones recientes"})
        self.assertEqual(search.fields, {"limit": 0, "required_action": "proporciona un límite entero positivo de resultados"})
        read.assert_not_called()

    def test_timeline_target_and_search_text_remedies_use_actual_spanish_flags(self):
        from kaizen_components.session_record_store import session_reads as kaizen
        from kaizen_components.session_import import session_reads as provider

        for module, check, search in ((kaizen, kaizen.check_kaizen_sessions, kaizen.search_kaizen_sessions),
                                      (provider, provider.check_provider_sessions, provider.search_provider_sessions)):
            connection = Mock()
            with catalogue.using_language("spanish"), patch.object(module, "read_retry", side_effect=lambda reader: reader(connection)):
                timeline = self.denial(check, {"timeline": True})
                text = self.denial(search, {"search_text": " "})
            self.assertEqual(timeline.fields["required_action"], "indica la sesión que se reconstruirá con --por_id_de_sesión")
            self.assertEqual(text.fields["required_action"], "indica el texto que se buscará con --consulta")
            connection.execute.assert_not_called()

    def test_lifecycle_restriction_translates_conjunction_but_not_states(self):
        from kaizen_components.session_record_store import session_reads

        for language, action in (
            ("english", "only the lifecycle opens a session and only a run failure fails one; set closed or canceled"),
            ("spanish", "solo el ciclo de vida abre una sesión y solo un fallo de ejecución la marca como fallida; establece closed o canceled"),
        ):
            with catalogue.using_language(language), patch.object(session_reads, "write_tx") as write:
                denied = self.denial(session_reads.mutate_kaizen_session, {"by_session_id": "native_fixture", "change_state": "failed"})
            self.assertEqual(denied.fields, {"change_state": "failed", "allowed": ["closed", "canceled"], "required_action": action})
            write.assert_not_called()

    def test_rating_guidance_and_successful_mutation_keep_canonical_bindings(self):
        from kaizen_components.session_record_store import session_reads

        bindings = []
        for language in ("english", "spanish"):
            connection = Mock()
            connection.execute.return_value.fetchone.return_value = (1,)
            with catalogue.using_language(language), patch.object(session_reads, "now", return_value="time_fixture"), \
                    patch.object(session_reads, "write_tx", side_effect=lambda operation: operation(connection, 0)):
                denied = self.denial(session_reads._rating, "owner_{rating}")
                result = session_reads.mutate_kaizen_session({"by_session_id": "native_fixture", "change_state": "closed", "change_rating": "clear"})
            self.assertEqual(denied.fields["allowed"], ["poor", "acceptable", "excellent", "clear"])
            self.assertIn("poor, acceptable, excellent", denied.fields["required_action"])
            self.assertIn("clear", denied.fields["required_action"])
            self.assertEqual(result["changed"], {"state": "closed", "user_rating": None, "user_rating_updated_at": None})
            self.assertEqual(connection.execute.call_args.args[1], ("closed", None, None, "native_fixture"))
            bindings.append(connection.execute.call_args_list)
        self.assertEqual(bindings[0], bindings[1])

    def test_search_results_and_user_query_do_not_translate(self):
        from kaizen_components.session_import import session_reads

        matches = [{"native_session_id": "native_{original}", "text": "Transcript --provider {keep} título", "source_sha256": "b" * 64}]
        original = copy.deepcopy(matches)
        connection = Mock()
        with catalogue.using_language("spanish"), patch.object(session_reads, "read_retry", side_effect=lambda reader: reader(connection)), \
                patch.object(session_reads, "search_retained", return_value=matches) as search:
            result = session_reads.search_provider_sessions({"search_text": " --provider {keep} ", "provider": "codex", "state": "active", "limit": 7})
        search.assert_called_once_with(connection, ["codex"], "--provider {keep}", None, "active", 7)
        self.assertEqual(result["matches"], original)
        self.assertEqual(result["search_text"], "--provider {keep}")
        self.assertEqual(result["providers"], ["codex"])

    def test_import_refusal_preserves_upstream_action_and_audits_before_fallback(self):
        from kaizen_components.session_import import imports

        for language, fallback in (("english", "inspect the transcript and resolve the reported source refusal"),
                                    ("spanish", "inspecciona la transcripción y resuelve el rechazo de la fuente informado")):
            for upstream in (None, "Upstream {action} --provider original"):
                events = []
                fields = {} if upstream is None else {"required_action": upstream}
                error = KaizenDenied("DENIED_SOURCE_FIXTURE", fields, exit_code=2)

                def failed_write(operation, **kwargs):
                    events.append("rolled_back")
                    raise error

                def audit(context, refusal):
                    events.append("audit")
                    self.assertIs(refusal, error)
                    self.assertEqual(refusal.fields.get("required_action"), upstream)

                with catalogue.using_language(language), patch.object(imports, "write_tx", side_effect=failed_write), \
                        patch.object(imports, "_audit_failure", side_effect=audit):
                    caught = self.denial(imports._write_import, Mock(), {}, ("codex",))
                self.assertIs(caught, error)
                self.assertEqual(events, ["rolled_back", "audit"])
                self.assertEqual(caught.fields["required_action"], upstream or fallback)

    def test_internal_import_failure_retains_cause_and_owned_rollback_guidance(self):
        from kaizen_components.session_import import imports

        cause = RuntimeError("Private exception --provider {unchanged}")
        with catalogue.using_language("spanish"), patch.object(imports, "write_tx", side_effect=cause), \
                patch.object(imports, "_audit_failure") as audit:
            error = self.denial(imports._write_import, Mock(), {}, ("codex",), exit_code=1)
        self.assertEqual(error.code, "DENIED_IMPORT_INTERNAL_ERROR")
        self.assertEqual(error.fields, {"error_type": "RuntimeError",
            "required_action": "inspecciona el fallo del importador o de la base de datos antes de reintentar; la transacción de importación se revirtió"})
        self.assertIs(error.__cause__, cause)
        self.assertEqual(str(cause), "Private exception --provider {unchanged}")
        audit.assert_called_once_with({}, error)

    def test_audit_failure_preserves_primary_and_forwarded_secondary_actions(self):
        from kaizen_components.session_import import imports

        for cause in (RuntimeError("opaque"), KaizenDenied("DENIED_AUDIT_FIXTURE", {"required_action": "Original {upstream} --provider"}, exit_code=2)):
            error = KaizenDenied("DENIED_SOURCE_FIXTURE", {"required_action": "Primary original"}, exit_code=2)
            with catalogue.using_language("spanish"), patch.object(imports, "write_tx", side_effect=cause):
                imports._audit_failure({"started": True, "provider": "codex"}, error)
            self.assertEqual(error.fields["required_action"], "Primary original")
            diagnostic = error.fields["audit_failure"]
            self.assertEqual(diagnostic["error_type"], type(cause).__name__)
            if isinstance(cause, KaizenDenied):
                self.assertEqual(diagnostic["required_action"], "Original {upstream} --provider")
                self.assertEqual(diagnostic["code"], "DENIED_AUDIT_FIXTURE")
            else:
                self.assertEqual(diagnostic["required_action"], "restaura el acceso a la base de datos; no se pudo registrar la importación fallida")

    def test_sweep_refusal_rolls_back_and_releases_before_auditing(self):
        from kaizen_components.session_import import imports

        for upstream in (None, "Preserved {reason} --provider"):
            events = []
            connection = Mock()
            connection.execute.side_effect = lambda sql: events.append(sql)
            error = KaizenDenied("DENIED_TRANSCRIPT_PREFIX_CHANGED", {} if upstream is None else {"required_action": upstream}, exit_code=2)
            row = {"id": "row_fixture", "native_session_id": "native_fixture", "transcript_path": "/unused/transcript"}

            def audit(conn, context, refusal):
                events.append("audit")
                self.assertIs(refusal, error)
                return {"id": "attempt_fixture"}

            with catalogue.using_language("spanish"), patch.object(imports, "_registered", return_value=[row]), \
                    patch.object(imports, "_import_one", side_effect=error), patch.object(imports, "_failure_attempt", side_effect=audit), \
                    patch.object(imports, "_write_import", side_effect=lambda operation, context, providers: operation(connection, 0)):
                result = imports.reconcile_sessions({"all": True, "provider": "codex"})
            self.assertEqual(events, ["SAVEPOINT provider_session_import", "ROLLBACK TO SAVEPOINT provider_session_import",
                                      "RELEASE SAVEPOINT provider_session_import", "audit"])
            self.assertEqual(result["refused"], [{"code": error.code, "session_id": "row_fixture", "native_session_id": "native_fixture",
                "attempt_id": "attempt_fixture", "required_action": upstream or "inspecciona la transcripción y resuelve el rechazo de la fuente informado"}])
            self.assertEqual(result["imported_rows"], 0)
            self.assertEqual(result["sessions"], [])

    def test_failure_audit_stores_code_and_source_digest_without_runtime_prose(self):
        from kaizen_components.session_import import imports

        context = {"provider": "codex", "native_session_id": "native_{id}", "data": b"opaque transcript bytes", "path": "/source"}
        original = copy.deepcopy(context)
        captures = []
        for language in ("english", "spanish"):
            with catalogue.using_language(language), patch.object(imports, "source_set_digest", return_value="c" * 64) as digest, \
                    patch.object(imports, "_record_attempt", return_value={"id": "audit_fixture"}) as record:
                error = KaizenDenied("DENIED_TRANSCRIPT_PREFIX_CHANGED", {"required_action": "Runtime " + language}, exit_code=2)
                imports._failure_attempt(None, context, error)
            captures.append(record.call_args.kwargs)
            self.assertEqual(digest.call_args.args[0:2], ("codex", "native_{id}"))
            self.assertEqual(digest.call_args.args[-1], b"opaque transcript bytes")
        self.assertEqual(captures[0], captures[1])
        self.assertEqual(captures[0]["diagnostic"], "DENIED_TRANSCRIPT_PREFIX_CHANGED")
        self.assertEqual(captures[0]["state"], "failed")
        self.assertEqual(captures[0]["result_class"], "conflict")
        self.assertEqual(captures[0]["digest"], "c" * 64)
        self.assertEqual(context, original)

    def test_provider_mismatch_preserves_repeated_capture_evaluation_and_transcript(self):
        from kaizen_components.session_import import imports

        events = []

        class Detected(str):
            def __format__(self, specification):
                events.append(specification)
                return str(self)

        detected = Detected("codex")
        data = b"unchanged transcript --provider {content}"
        context = {}
        connection = Mock()
        with catalogue.using_language("spanish"), patch.object(imports, "read_transcript", return_value=data), \
                patch.object(imports, "detect_provider", return_value=detected), patch.object(imports, "parse") as parse:
            error = self.denial(imports._import_source, connection, "claude", "/fixture", None, context)
        self.assertEqual(events, ["", ""])
        self.assertIs(error.fields["detected_provider"], detected)
        self.assertEqual(error.fields["required_action"], "esta transcripción se identifica como codex; regístrala con --proveedor codex o indica otro archivo")
        self.assertEqual(context, {"data": data})
        parse.assert_not_called()
        connection.execute.assert_not_called()

    def test_identity_change_keeps_prefix_verification_and_native_ids(self):
        from kaizen_components.session_import import imports

        data = b"native transcript"
        connection = Mock()
        with catalogue.using_language("spanish"), patch.object(imports, "read_transcript", return_value=data), \
                patch.object(imports, "_prior_prefix", return_value=(8, "d" * 64)), patch.object(imports, "verify_growth") as growth, \
                patch.object(imports, "detect_provider", return_value="codex"), \
                patch.object(imports, "parse", return_value=SimpleNamespace(native_session_id="new_{native}")):
            error = self.denial(imports._import_source, connection, "codex", "/fixture", "old_{native}", {})
        growth.assert_called_once_with(data, 8, "d" * 64, "old_{native}")
        self.assertEqual(error.fields["expected_identity"], "old_{native}")
        self.assertEqual(error.fields["observed_identity"], "new_{native}")
        self.assertEqual(error.fields["required_action"], "restaura la transcripción registrada; registra una sesión diferente en su propia ruta")
        connection.execute.assert_not_called()

    def test_campaign_contract_denials_translate_at_producers_before_any_operation(self):
        from kaizen_components.session_import import campaign_groups

        cases = ((self.group(members=[]), "members debe ser una lista no vacía y acotada"),
                 (self.group(members=[self.member(verified_prefix_bytes=True)]), "el proveedor del miembro o su prefijo verificado no es válido"),
                 (self.group(members=[self.member(), self.member()]), "miembro duplicado"),
                 (self.group(apply="true"), "apply debe ser un booleano"))
        for payload, reason in cases:
            original = copy.deepcopy(payload)
            with catalogue.using_language("spanish"), patch.object(campaign_groups, "read_retry") as read, \
                    patch.object(campaign_groups, "write_tx") as write, patch.object(campaign_groups, "relocate_sources") as relocate:
                error = self.denial(campaign_groups.group_sessions, payload)
            self.assertEqual(error.code, "DENIED_CAMPAIGN_GROUP")
            self.assertEqual(error.fields["reason"], reason)
            self.assertEqual(error.fields["required_action"], "corrige la evidencia de la ejecución de campaña o el prefijo del miembro; previsualiza la agrupación corregida antes de aplicarla")
            self.assertEqual(payload, original)
            read.assert_not_called()
            write.assert_not_called()
            relocate.assert_not_called()

    def test_campaign_prefix_refusal_preserves_source_identity_and_no_writes(self):
        from kaizen_components.session_import import campaign_groups

        member = self.member()
        original = copy.deepcopy(member)
        location = SimpleNamespace(row={"id": "row_fixture", "verified_prefix_bytes": 18, "verified_prefix_sha256": "b" * 64})
        for language, reason in (("english", "member prefix changed"), ("spanish", "el prefijo del miembro cambió")):
            connection = Mock()
            with catalogue.using_language(language), patch.object(campaign_groups, "groups_present", return_value=False), \
                    patch.object(campaign_groups, "resolve_source", return_value=location) as resolve:
                error = self.denial(campaign_groups._members, connection, [member], "group_fixture")
            self.assertEqual(error.fields["reason"], reason)
            self.assertEqual(error.fields["native_session_id"], original["native_session_id"])
            resolve.assert_called_once_with(connection, "codex", original["native_session_id"])
            connection.execute.assert_not_called()
            self.assertEqual(member, original)

    def test_campaign_denial_boundary_does_not_rewrite_its_caller_reason(self):
        from kaizen_components.session_import import campaign_groups

        reason = "Opaque caller {reason} --provider"
        with catalogue.using_language("spanish"):
            error = self.denial(campaign_groups._deny, reason, native_session_id="native_fixture")
        self.assertEqual(error.fields["reason"], reason)
        self.assertEqual(error.fields["native_session_id"], "native_fixture")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.session_record_store.session_reads", "kaizen_components.session_import.session_reads",
                 "kaizen_components.session_import.imports", "kaizen_components.session_import.campaign_groups"],
}
