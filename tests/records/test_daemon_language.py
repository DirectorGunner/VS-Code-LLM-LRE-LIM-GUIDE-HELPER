"""Localized daemon syntax preserves canonical transport without starting a runtime."""

from __future__ import annotations

import builtins
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unicodedata
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration import daemon_cli, daemon_language
from kaizen_components.savmi import catalogue, entrypoint, runner


OPAQUE = "sesión --ayuda --output_json aprobar ñ\n第二行"
CASES = (
    (["run", "--workspace-root", "D:/espacio ñ", "--exit-after-boot"],
     ["ejecutar", "--raíz-del-espacio", "D:/espacio ñ", "--exit-after-boot"], "run", {}),
    (["status"], ["estado"], "status", {}),
    (["steer", "--run", "R", "--session", "S", "--instruction", OPAQUE],
     ["orientar", "--ejecución", "R", "--sesión", "S", "--instrucción", OPAQUE],
     "steer", {"agent_run_id": "R", "session_id": "S", "instruction": OPAQUE}),
    (["approve", "--approval-id", "A", "--decision", "approve"],
     ["aprobar", "--id-de-aprobación", "A", "--decisión", "aprobar"],
     "approve", {"approval_id": "A", "decision": "approve"}),
    (["cancel", "--run", "R"], ["cancelar", "--ejecución", "R"], "cancel", {"agent_run_id": "R"}),
    (["attach", "--session", "S", "--expected-node", "N", "--expected-epoch", "4"],
     ["conectar", "--sesión", "S", "--nodo-esperado", "N", "--época-esperada", "4"],
     "attach", {"session_id": "S", "expected_owning_node": "N", "expected_node_epoch": 4}),
    (["dispatch-poll"], ["procesar-despacho"], "dispatch/poll", {}),
    (["orchestrate", "--task", "T", "--scope", "S"],
     ["orquestar", "--tarea", "T", "--alcance", "S"], "orchestrate", {"task": "T", "scope": "S"}),
    (["session", "capabilities", "--refresh"], ["sesión", "capacidades", "--actualizar"],
     "session/capabilities", {"refresh": True}),
    (["session", "start", "--engine", "local_llm", "--prompt", OPAQUE, "--model", "opaque/model",
      "--permission-mode", "full", "--auth-mode", "api-key", "--reasoning-effort", "opaque_effort",
      "--full-opt-in", "--max-turns", "3", "--approval-timeout", "2.5", "--workspace-root", "D:/ñ"],
     ["sesión", "iniciar", "--motor", "local_llm", "--consigna", OPAQUE, "--modelo", "opaque/model",
      "--modo-de-permisos", "completo", "--modo-de-autenticación", "clave-api",
      "--esfuerzo-de-razonamiento", "opaque_effort", "--confirmar-acceso-total", "--máximo-de-turnos", "3",
      "--espera-de-aprobación", "2.5", "--raíz-del-espacio", "D:/ñ"],
     "session/start", {"engine": "local_llm", "prompt": OPAQUE, "model": "opaque/model",
       "profile": {"permission_mode": "full", "auth_mode": "api-key", "reasoning_effort": "opaque_effort"},
       "full_opt_in": True, "max_turns": 3, "approval_timeout": 2.5, "workspace_root": "D:/ñ"}),
    (["session", "turn", "--run", "R", "--prompt", OPAQUE],
     ["sesión", "turno", "--ejecución", "R", "--consigna", OPAQUE],
     "session/turn", {"agent_run_id": "R", "prompt": OPAQUE}),
    (["session", "close", "--run", "R"], ["sesión", "cerrar", "--ejecución", "R"],
     "session/close", {"agent_run_id": "R"}),
    (["session", "list", "--controller", "externally_controlled", "--limit", "7"],
     ["sesión", "listar", "--controlador", "controlado_externamente", "--límite", "7"],
     "session/list", {"controller": "externally_controlled", "limit": 7}),
    (["session", "events", "--run", "R", "--since", "9", "--wait", "20", "--limit", "5"],
     ["sesión", "eventos", "--ejecución", "R", "--desde", "9", "--espera", "20", "--límite", "5"],
     "session/events", {"agent_run_id": "R", "since": 9, "wait": 20.0, "limit": 5}),
    (["session", "steer", "--run", "R", "--instruction", OPAQUE],
     ["sesión", "orientar", "--ejecución", "R", "--instrucción", OPAQUE],
     "session/steer", {"agent_run_id": "R", "instruction": OPAQUE}),
    (["session", "interrupt", "--run", "R"], ["sesión", "interrumpir", "--ejecución", "R"],
     "session/interrupt", {"agent_run_id": "R"}),
    (["session", "kill", "--run", "R"], ["sesión", "detener", "--ejecución", "R"],
     "session/kill", {"agent_run_id": "R"}),
)


class DaemonLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def _capture(self, argv, *, entry=False):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = (entrypoint.main if entry else daemon_cli.daemon_main)(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def _supervisor(self):
        fake = SimpleNamespace(query_status=Mock(return_value={"status": "OK"}),
                               run_daemon=Mock(return_value={"status": "OK"}),
                               send_control=Mock(return_value={"status": "OK"}))
        self.enterContext(patch.dict(sys.modules, {"kaizen_components.orchestration.supervisor": fake}))
        return fake

    def _forbid_supervisor_import(self):
        original = builtins.__import__

        def guarded(name, *args, **kwargs):
            if name == "supervisor" or name.endswith(".supervisor"):
                raise AssertionError("help or invalid input imported the runtime")
            return original(name, *args, **kwargs)

        return patch("builtins.__import__", side_effect=guarded)

    def test_all_seventeen_leaves_keep_canonical_namespaces_and_transport(self):
        self.assertEqual(len(CASES), 17)
        supervisor = self._supervisor()
        with catalogue.using_language("spanish"), patch.object(daemon_cli.os, "_exit") as hard_exit:
            for canonical, spanish, operation, expected in CASES:
                canonical = [*canonical, "--output_json"]
                translated = [*spanish, "--salida_json"]
                mixed = [canonical[0], *spanish[1:], "--output_json"]
                reference = vars(daemon_cli.build_daemon_parser().parse_args(canonical))
                for argv in (canonical, translated, mixed):
                    with self.subTest(operation=operation, argv=argv):
                        self.assertEqual(vars(daemon_cli.build_daemon_parser().parse_args(argv)), reference)
                        supervisor.query_status.reset_mock()
                        supervisor.run_daemon.reset_mock()
                        supervisor.send_control.reset_mock()
                        code, stdout, stderr = self._capture(argv)
                        self.assertEqual((code, stderr), (0, ""))
                        self.assertEqual(json.loads(stdout), {"status": "OK"})
                        if operation == "run":
                            supervisor.run_daemon.assert_called_once_with(
                                exit_after_boot=True, workspace_root=Path("D:/espacio ñ"), parent_watch=False, owner_pid=None)
                            supervisor.send_control.assert_not_called()
                        elif operation == "status":
                            supervisor.query_status.assert_called_once_with()
                            supervisor.send_control.assert_not_called()
                        else:
                            extra = {"timeout": 30.0} if operation == "session/events" else {}
                            supervisor.send_control.assert_called_once_with(op=operation, args=expected, **extra)
                            supervisor.run_daemon.assert_not_called()
            hard_exit.assert_not_called()

    def test_help_at_every_level_is_localized_json_and_never_imports_runtime(self):
        levels = [[], ["sesión"]]
        for _canonical, spanish, _operation, _expected in CASES:
            length = 2 if spanish[0] == "sesión" else 1
            levels.append(spanish[:length])
        with catalogue.using_language("spanish"), self._forbid_supervisor_import():
            for prefix in levels:
                with self.subTest(prefix=prefix):
                    code, stdout, stderr = self._capture([*prefix, "--ayuda", "--salida_json"])
                    self.assertEqual((code, stderr), (0, ""))
                    payload = json.loads(stdout)
                    self.assertEqual(payload["status"], "OK")
                    self.assertIn("uso: kaizen.py demonio", payload["message"])
                    self.assertIn("opciones:", payload["message"])
                    self.assertNotIn("--parent-watch", payload["message"])
                    self.assertNotIn("--exit-after-boot", payload["message"])
                    self.assertNotIn("show this help", payload["message"])
            for prefix, expected_code in (([], 0), (["sesión"], 2)):
                code, stdout, stderr = self._capture([*prefix, "--salida_json"])
                self.assertEqual((code, stderr), (expected_code, ""))
                self.assertIn("comandos:", json.loads(stdout)["message"])
            code, stdout, stderr = self._capture(["sesión", "iniciar", "-h"])
            self.assertEqual((code, stderr), (0, ""))
            self.assertIn("{planificar,preguntar,agente,completo}", stdout)

    def test_invalid_syntax_has_localized_recovery_and_raw_diagnostic(self):
        invalid = (["desconocido"], ["estado", "--desconocida"], ["sesión", "desconocido"],
                   ["sesión", "iniciar"], ["sesión", "listar", "--controlador", "invalid"],
                   ["sesión", "eventos", "--ejecución", "R", "--desde", "invalid"],
                   ["--salida"], ["estado", "--salida"], ["sesión", "--salida"],
                   ["sesión", "listar", "--lími", "1"])
        with catalogue.using_language("spanish"), self._forbid_supervisor_import():
            for argv in invalid:
                for output_flag in ("--output_json", "--salida_json"):
                    with self.subTest(argv=argv, output_flag=output_flag):
                        code, stdout, stderr = self._capture([*argv, output_flag])
                        self.assertEqual((code, stdout), (2, ""))
                        payload = json.loads(stderr)
                        self.assertEqual(payload["code"], "DENIED_DAEMON_USAGE")
                        self.assertEqual(payload["exit_code"], 2)
                        self.assertIn("no son válidos", payload["message"])
                        self.assertTrue(payload["diagnostic"])
                        self.assertIn("--ayuda", payload["required_action"])
                        self.assertIn("uso:", payload["usage"])

    def test_human_parser_errors_include_diagnostic_usage_and_recovery_without_runtime(self):
        supervisor = self._supervisor()
        cases = (("english", ["status", "--unknown-owned-flag"]),
                 ("spanish", ["estado", "--opción-desconocida"]))
        for language, argv in cases:
            with self.subTest(language=language), catalogue.using_language(language), self._forbid_supervisor_import():
                code, stdout, structured = self._capture([*argv, "--output_json"])
                self.assertEqual((code, stdout), (2, ""))
                payload = json.loads(structured)
                action_label = catalogue.word("output.required_action")
                code, stdout, stderr = self._capture(argv)
                self.assertEqual((code, stdout), (2, ""))
                self.assertIn(payload["code"] + ": " + payload["message"], stderr)
                self.assertIn(payload["diagnostic"], stderr)
                self.assertIn(argv[-1], stderr)
                self.assertIn(payload["usage"], stderr)
                self.assertIn(action_label + ": " + payload["required_action"], stderr)
                self.assertEqual(payload["message"], catalogue.word("daemon.error.message"))
                self.assertIn(catalogue.word("daemon.usage"), payload["usage"])
                self.assertIn(catalogue.surface_flag("--help"), payload["required_action"])
        supervisor.query_status.assert_not_called()
        supervisor.run_daemon.assert_not_called()
        supervisor.send_control.assert_not_called()

    def test_optional_denial_details_are_safe_and_json_fields_remain_unchanged(self):
        cases = ({"message": "owned message", "required_action": "owned next action"},
                 {"reason": "opaque reason", "diagnostic": "opaque diagnostic", "required_action": "retry"},
                 {"usage": "opaque usage", "required_action": "retry"},
                 {"diagnostic": None, "usage": None, "required_action": "retry"})
        for language in ("english", "spanish"):
            for fields in cases:
                denied = KaizenDenied("DENIED_DAEMON_USAGE", dict(fields), exit_code=2)
                with self.subTest(language=language, fields=fields), catalogue.using_language(language), \
                        self._forbid_supervisor_import(), patch.object(daemon_cli, "build_daemon_parser", side_effect=denied):
                    code, stdout, stderr = self._capture(["status"])
                    self.assertEqual((code, stdout), (2, ""))
                    self.assertIn("DENIED_DAEMON_USAGE", stderr)
                    self.assertNotIn("None", stderr)
                    for value in fields.values():
                        if value:
                            self.assertIn(value, stderr)
                    code, stdout, stderr = self._capture(["status", "--output_json"])
                    self.assertEqual((code, stdout), (2, ""))
                    self.assertEqual(json.loads(stderr), {"status": "DENIED", "code": "DENIED_DAEMON_USAGE", **fields, "exit_code": 2})
                    self.assertEqual(denied.fields, fields)

    def test_normalization_equal_forms_and_opaque_values(self):
        with catalogue.using_language("spanish"):
            argv = [unicodedata.normalize("NFD", "SESIÓN"), "INICIAR", "--MOTOR=local_llm",
                    "--CONSIGNA=" + OPAQUE, "--MODO-DE-PERMISOS=COMPLETO", "--MODO-DE-AUTENTICACIÓN=SUSCRIPCIÓN"]
            argv = [unicodedata.normalize("NFD", value) if not value.startswith("--CONSIGNA=") else value for value in argv]
            parsed = daemon_cli.build_daemon_parser().parse_args(argv)
            self.assertEqual((parsed.daemon_command, parsed.session_command), ("session", "start"))
            self.assertEqual(parsed.prompt, OPAQUE)
            self.assertEqual((parsed.engine, parsed.permission_mode, parsed.auth_mode), ("local_llm", "full", "subscription"))
            with patch.object(entrypoint, "_run_bridge", return_value=17) as bridge:
                self.assertEqual(entrypoint.main(["DEMONIO", "estado"]), 17)
                bridge.assert_called_once_with(["daemon", "estado"])

    def test_json_defaults_and_each_position_preserve_outer_true(self):
        supervisor = self._supervisor()
        with catalogue.using_language("spanish"):
            for argv in (["status"], ["estado"], ["sesión", "listar"]):
                parsed = daemon_cli.build_daemon_parser().parse_args(argv)
                self.assertIs(parsed.json, False)
                self.assertEqual(self._capture(argv)[0], 0)
            for argv in (["--salida_json", "sesión", "listar"],
                         ["sesión", "--salida_json", "listar"], ["sesión", "listar", "--salida_json"]):
                self.assertIs(daemon_cli.build_daemon_parser().parse_args(argv).json, True)
                code, stdout, stderr = self._capture(argv)
                self.assertEqual((code, stderr), (0, ""))
                self.assertEqual(json.loads(stdout), {"status": "OK"})
            self.assertTrue(supervisor.send_control.called)

    def test_each_finite_choice_resolves_to_its_wire_value(self):
        domains = (
            (["aprobar", "--id-de-aprobación", "A"], "--decisión", "decision",
             (("aprobar", "approve"), ("denegar", "deny"))),
            (["sesión", "iniciar", "--motor", "E", "--consigna", "P"], "--modo-de-permisos", "permission_mode",
             (("planificar", "plan"), ("preguntar", "ask"), ("agente", "agent"), ("completo", "full"))),
            (["sesión", "iniciar", "--motor", "E", "--consigna", "P"], "--modo-de-autenticación", "auth_mode",
             (("ninguna", "none"), ("suscripción", "subscription"), ("clave-api", "api-key"))),
            (["sesión", "listar"], "--controlador", "controller",
             (("controlado_por_kaizen", "kaizen_controlled"), ("controlado_externamente", "externally_controlled"))),
        )
        with catalogue.using_language("spanish"):
            for prefix, flag, destination, values in domains:
                for translated, canonical in values:
                    for value in (translated, canonical):
                        with self.subTest(domain=destination, value=value):
                            parsed = daemon_cli.build_daemon_parser().parse_args([*prefix, flag, value])
                            self.assertEqual(getattr(parsed, destination), canonical)

    def test_hidden_launch_seams_and_private_bridges_remain_canonical(self):
        supervisor = self._supervisor()
        with catalogue.using_language("spanish"), patch.object(daemon_cli.os, "_exit") as hard_exit:
            for parent_args, pid in ((["--parent-watch"], None), (["--parent-watch", "789"], 789)):
                supervisor.run_daemon.reset_mock()
                code, _stdout, stderr = self._capture(["ejecutar", "--exit-after-boot", *parent_args])
                self.assertEqual((code, stderr), (0, ""))
                supervisor.run_daemon.assert_called_once_with(
                    exit_after_boot=True, workspace_root=None, parent_watch=True, owner_pid=pid)
            hard_exit.assert_not_called()
            with patch.object(entrypoint, "_run_bridge", return_value=0) as bridge:
                for name in daemon_language.RESERVED_ROOTS:
                    argv = [name, "--output_json"]
                    self.assertEqual(entrypoint.main(argv), 0)
                    self.assertEqual(bridge.call_args.args, (argv,))

    def _mock_partial_pack(self, words):
        def imports(owner, language):
            name = f"{owner}.languages.{language}"
            if name == "kaizen_components.savmi.languages.daemon_fixture":
                return (words,)
            raise ModuleNotFoundError(name=name)

        return patch.object(catalogue, "load_parts", side_effect=imports)

    def test_domain_collisions_fall_back_to_english_words_and_the_command_runs(self):
        invalid = ({"daemon.root.daemon": "scope"}, {"daemon.root.daemon": "profile-store"},
                   {"family.scope": "daemon"}, {"daemon.command.run": "status"},
                   {"daemon.session.start": "turn"}, {"daemon.flag.prompt": "--engine"},
                   {"daemon.flag.workspace-root": "--parent-watch"}, {"daemon.flag.run": "--help"},
                   {"daemon.choice.permission_mode.full": "plan"}, {"daemon.flag.run": "run"})
        supervisor = self._supervisor()
        with patch.object(catalogue, "pack_name", return_value="daemon_fixture"):
            for words in invalid:
                with self.subTest(words=words), self._mock_partial_pack(words):
                    catalogue.forget()
                    supervisor.query_status.reset_mock()
                    code, stdout, stderr = self._capture(["daemon", "status", "--output_json"], entry=True)
                    self.assertEqual((code, stderr), (0, ""))
                    self.assertEqual(json.loads(stdout)["status"], "OK")
                    supervisor.query_status.assert_called_once()
                    # A warning names only a text the answer showed; the pack records every key that fell back.
                    [key] = words
                    self.assertEqual(catalogue._pack().fallbacks[key]["language"], "daemon_fixture")
                    self.assertEqual(catalogue.word(key), catalogue.ENGLISH_PACK[key])

    def test_a_text_that_fell_back_is_shown_in_the_answer_and_after_a_refusal(self):
        self._supervisor()
        words = {"daemon.root.daemon": "scope"}
        with patch.object(catalogue, "pack_name", return_value="daemon_fixture"), self._mock_partial_pack(words):
            catalogue.forget()
            code, stdout, stderr = self._capture(["daemon", "status", "--output_json"], entry=True)
            self.assertEqual((code, stderr), (0, ""))
            warnings = json.loads(stdout)["language_warnings"]
            self.assertIn(("daemon.root.daemon", "daemon_fixture"),
                          [(warning["key"], warning["language"]) for warning in warnings])
            catalogue.forget()
            code, stdout, stderr = self._capture(["daemon", "no-such-command"], entry=True)
            self.assertNotEqual(code, 0)
            self.assertIn("language_warnings:", stderr)
            self.assertIn("daemon.root.daemon", stderr[stderr.index("language_warnings:"):])

    def test_invalid_pack_on_regular_savmi_and_translated_root_is_typed(self):
        with patch.object(catalogue, "pack_name", return_value="../invalid"), \
                patch.object(runner, "_resolve_service") as dispatch, self._forbid_supervisor_import():
            for argv in (["scope", "plan", "search"], ["demonio", "estado"], ["daemon", "status"]):
                catalogue.forget()
                code, stdout, stderr = self._capture([*argv, "--output_json"], entry=True)
                self.assertEqual((code, stdout), (2, ""))
                self.assertEqual(json.loads(stderr)["code"], "DENIED_LANGUAGE_PACK_INVALID")
                code, stdout, stderr = self._capture(argv, entry=True)
                self.assertEqual((code, stdout), (2, ""))
                self.assertIn("DENIED_LANGUAGE_PACK_INVALID", stderr)
                self.assertNotIn("Traceback", stderr)
            dispatch.assert_not_called()

    def test_answer_file_opaque_content_and_localized_client_recovery(self):
        temporary = tempfile.TemporaryDirectory(prefix="daemon_language_", dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"])
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "respuestas ñ.json"
        answers = {"sesión": {"answers": [OPAQUE]}, "question id": ["approve", "denegar"]}
        path.write_text(json.dumps(answers, ensure_ascii=False), encoding="utf-8")
        supervisor = self._supervisor()
        with catalogue.using_language("spanish"):
            code, _stdout, stderr = self._capture(["aprobar", "--id-de-aprobación", "A", "--decisión", "denegar",
                "--archivo-json-de-respuestas", str(path), "--salida_json"])
            self.assertEqual((code, stderr), (0, ""))
            supervisor.send_control.assert_called_once_with(op="approve", args={"approval_id": "A", "decision": "deny", "answers": answers})
            for data in (b"[]", b"x" * (256 * 1024 + 1), b"{invalid"):
                path.write_bytes(data)
                supervisor.send_control.reset_mock()
                code, stdout, stderr = self._capture(["aprobar", "--id-de-aprobación", "A", "--decisión", "aprobar",
                    "--archivo-json-de-respuestas", str(path), "--salida_json"])
                self.assertEqual((code, stdout), (1, ""))
                payload = json.loads(stderr)
                self.assertEqual(payload["code"], "DENIED_USER_INPUT_ANSWERS_INVALID")
                self.assertIn("--archivo-json-de-respuestas", payload["required_action"])
                supervisor.send_control.assert_not_called()
            code, stdout, stderr = self._capture(["aprobar", "--decisión", "aprobar", "--salida_json"])
            self.assertEqual((code, stdout), (2, ""))
            payload = json.loads(stderr)
            self.assertEqual(payload["code"], "DENIED_APPROVE_FIELDS_REQUIRED")
            self.assertIn("--id-de-correlación", payload["required_action"])


    def test_supervisor_run_recovery_preserves_codes_and_shutdown(self):
        from kaizen_components.orchestration import supervisor as module

        root = str(Path.cwd())
        expected = {
            "english": ("--workspace-root must name one canonical absolute existing directory",
                        "--workspace-root must name one canonical absolute existing directory without redirects",
                        "a supervisor already owns this workspace; use daemon status"),
            "spanish": ("--raíz-del-espacio debe indicar un único directorio existente con una ruta absoluta canónica",
                        "--raíz-del-espacio debe indicar un único directorio existente con una ruta absoluta canónica sin redirecciones",
                        "un supervisor ya administra este espacio de trabajo; use demonio estado"),
        }
        for language, remedies in expected.items():
            for index, supplied in enumerate(("relative-owner-root", root, root)):
                for as_json in (False, True):
                    instance = Mock()
                    constructor = Mock(return_value=instance)
                    if index == 1:
                        constructor.side_effect = ValueError(OPAQUE)
                    if index == 2:
                        instance.boot.side_effect = module.SingleInstanceError(4321, OPAQUE)
                    expected_payload = {"status": "DENIED", "code": "DENIED_WORKSPACE_ROOT_INVALID",
                                        "required_action": remedies[index], "exit_code": 2}
                    if index == 2:
                        expected_payload.update(code="DENIED_DAEMON_ALREADY_RUNNING", pid=4321, nonce=OPAQUE)
                    with self.subTest(language=language, case=index, as_json=as_json), \
                            catalogue.using_language(language), patch.object(module, "Supervisor", constructor):
                        argv = ["run", "--workspace-root", supplied]
                        code, stdout, stderr = self._capture(argv + (["--output_json"] if as_json else []))
                        self.assertEqual((code, stdout), (2, ""))
                        if as_json:
                            self.assertEqual(json.loads(stderr), expected_payload)
                        else:
                            self.assertIn(expected_payload["code"], stderr)
                            self.assertIn(catalogue.word("output.required_action") + ": " + remedies[index], stderr)
                    if index == 0:
                        constructor.assert_not_called()
                    else:
                        constructor.assert_called_once_with(workspace_root=Path(supplied))
                    if index == 2:
                        instance.boot.assert_called_once_with()
                        instance.shutdown.assert_called_once_with()
                    else:
                        instance.boot.assert_not_called()
                        instance.shutdown.assert_not_called()
                    instance.run_forever.assert_not_called()

    def test_supervisor_token_authority_reason_reaches_human_control_errors(self):
        from kaizen_components.orchestration import supervisor as module

        expected = {"english": "control token path could not be proven",
                    "spanish": "no se pudo verificar la ruta del token de control"}
        for language, reason in expected.items():
            for operation, error in (("identity", module.WorkspacePathError(OPAQUE)),
                                     ("read", UnicodeDecodeError("utf-8", b"\xff", 0, 1, "owner diagnostic"))):
                for as_json in (False, True):
                    authority = Mock()
                    getattr(authority, operation).side_effect = error
                    with self.subTest(language=language, operation=operation, as_json=as_json), \
                            catalogue.using_language(language), \
                            patch.object(module, "WorkspacePathAuthority", return_value=authority), \
                            patch.object(module.loopback, "send_request") as send:
                        argv = ["steer", "--instruction", OPAQUE] + (["--output_json"] if as_json else [])
                        code, stdout, stderr = self._capture(argv)
                    self.assertEqual((code, stdout), (1, ""))
                    if as_json:
                        self.assertEqual(json.loads(stderr), {"status": "DENIED", "code": "DENIED_WORKSPACE_PATH_AUTHORITY",
                                                            "running": False, "reason": reason})
                    else:
                        self.assertEqual(stderr.strip(), "DENIED_WORKSPACE_PATH_AUTHORITY: " + reason)
                    send.assert_not_called()
                    authority.close.assert_called_once_with()

    def test_supervisor_json_only_reasons_and_upstream_responses_stay_exact(self):
        from kaizen_components.orchestration import supervisor as module

        root = Path.cwd()
        args = {"instruction": OPAQUE, "nested": {"reason": "control token path could not be proven"}}
        response = {"status": "DENIED", "code": "OWNER_CODE", "reason": "control token path could not be proven",
                    "required_action": "a supervisor already owns this workspace; use daemon status", "nested": args}
        for language in ("english", "spanish"):
            authority = Mock()
            authority.identity.return_value = None
            with catalogue.using_language(language), patch.object(module, "WorkspacePathAuthority", return_value=authority), \
                    patch.object(module.loopback, "send_request") as send:
                result = module.send_control(op="steer", args=args, repo_root=root)
            self.assertEqual(result, {"status": "OK", "running": False, "reason": "no control token (daemon not running)"
                                      if language == "english" else "sin token de control (el demonio no está en ejecución)"})
            authority.read.assert_not_called()
            authority.close.assert_called_once_with()
            send.assert_not_called()
            for failure in (None, OSError(OPAQUE)):
                authority = Mock()
                authority.read.return_value = SimpleNamespace(data=b"owner-token\n")
                with catalogue.using_language(language), patch.object(module, "WorkspacePathAuthority", return_value=authority), \
                        patch.object(module.loopback, "send_request", return_value=response, side_effect=failure) as send:
                    result = module.send_control(op="steer", args=args, repo_root=root, timeout=7.0)
                send.assert_called_once_with(root, root / "runtime" / "orchestration" / "runtime",
                                             {"op": "steer", "token": "owner-token", "args": args, "epoch": 0}, timeout=7.0)
                self.assertIs(send.call_args.args[2]["args"], args)
                authority.close.assert_called_once_with()
                if failure is None:
                    self.assertIs(result, response)
                    self.assertIs(result["nested"], args)
                else:
                    self.assertEqual(result, {"status": "OK", "running": False, "reason": ("daemon not reachable: " if language == "english" else "demonio no alcanzable: ") + str(failure)})

KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.orchestration.daemon_language",
                 "kaizen_components.orchestration.daemon_cli", "kaizen_components.savmi.entrypoint",
                 "kaizen_components.orchestration.supervisor"],
}


if __name__ == "__main__":
    unittest.main()
