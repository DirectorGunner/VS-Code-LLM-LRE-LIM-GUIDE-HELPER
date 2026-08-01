"""Security hardening battery (v8 M16 wire; CP-4 errors-only trust model).

Five legs, all hermetic (scratch stores, real loopback sockets where a wire is exercised; the real
AI/db plane is never touched). CP-4 ruling: the private tailnet is the trust boundary — no keys, no
signatures, no envelopes; integrity means catching ERRORS (SHA-256/content-hash), never adversaries.

1. **Ledger content pass** (`fleet/ledger_verify.py`) -- every coord_event's content hash recomputes
   from the stored raw row; corruption is detected and the advisory divergence/detected record is
   append-once (re-verification appends nothing); verification never gates a write.
2. **Control-Ingress invariant, STRUCTURAL** -- the package contains exactly the sanctioned listening
   surfaces; the loopback TCP fallback binds 127.0.0.1 only; every attributed control route refuses a
   POST without ``origin_node`` (no anonymous command ingress); no third-party
   (discord/webhook/telegram/slack) ingress exists anywhere in the package.
3. **Hub-push invariant fleet-wide** -- every push-capable seam defaults OFF and is owner-gated
   (HandoffEngine flags, reconcile allow_publish literals at both call sites, mirror.py push-free), and
   the M3 policy INV_GIT_PUSH denies identically across adapter lanes and dispatched-session actors.
4. **Cross-node protected-path write denied** -- INV_PROTECTED_PATH fires identically for local and
   dispatched/remote actor contexts, and a dispatch whose runner is denied fails TRUTHFULLY through the
   M14 executor (no partial state).
5. **Cross-provider credential absence** (`orchestration/child_environment.py`) -- one classifier
   decides what a child may inherit, and every child-spawning lane routes through it: mixed-case and
   unknown key/token/secret/password/credential/authorization/OAuth names, proxy-embedded credentials,
   and telemetry exporters cannot cross into any child, including the vector funnel daemon. PATH is
   passed through unmutated and no builder writes back to ``os.environ``.

OWNER DECISION D7: single-machine; "multi-node" = multiple minted identities over scratch stores.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tests._harness import REPO_ROOT  # noqa: E402

from kaizen_components.denials import KaizenDenied  # noqa: E402
from kaizen_components.fleet import coordination, ledger_verify  # noqa: E402
from kaizen_components.fleet.store import FleetStore  # noqa: E402
from kaizen_components.orchestration import policy as P  # noqa: E402

from test_control_http import _ServiceHarness, _mint_identity  # noqa: E402

from kaizen_components.fleet import control_http  # noqa: E402

PKG_ROOT = Path(REPO_ROOT) / "kaizen_components"


def _action(engine: str, session: str, verb: str, targets=(), command=None, epoch: int = 1):
    """Construct a fixed-thread RequestedAction fixture for policy decisions."""
    return P.RequestedAction(P.Actor(engine, session, epoch, "t1"), verb, tuple(targets), command, {})


# --- 1. ledger content pass -----------------------------------------------------------------------

class _LedgerCase(unittest.TestCase):
    """Scratch shared-fleet ledger fixture (CP-4: plain identities, no keys)."""
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="kaizen-m16-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.db_path = self.root / "fleet.db"

    def store(self, node_id: str) -> FleetStore:
        """Create and auto-close a FleetStore with a plain injected identity."""
        s = FleetStore(db_path=self.db_path, node={"node_id": node_id, "created_at": "t"})
        self.addCleanup(s.close)
        return s


class LedgerVerifyContentTest(_LedgerCase):
    def test_clean_ledger_fully_verifies(self) -> None:
        s = self.store("nClean00000001")
        coordination.claim_coordinator(s, summary="Claim.")
        s.heartbeat()
        report = ledger_verify.verify_ledger(s)
        self.assertEqual(report["status"], "OK")
        self.assertGreaterEqual(report["verified"], 3)
        self.assertEqual(report["corrupted_content"], [])
        self.assertEqual(report["checked"], report["verified"])


class LedgerVerifyCorruptionTest(_LedgerCase):
    def _corrupt(self, store: FleetStore, sql: str, params: tuple) -> None:
        """Mutate a ledger row through raw store SQL to simulate on-disk/transfer corruption."""
        def op(conn):  # noqa: ANN001
            conn.execute(sql, params)

        store._write(op)

    def test_content_corruption_detected_and_advisory_appended_once(self) -> None:
        s = self.store("nCorrupt000001")
        appended = s.append_coord_event("heartbeat", "point", summary="Victim row.", payload={"ts": "x"})
        self._corrupt(s, "UPDATE coord_events SET payload_json = ? WHERE id = ?", ('{"ts":"FLIPPED"}', appended["id"]))
        report = ledger_verify.verify_ledger(s, record=True)
        self.assertEqual(report["corrupted_content"], [appended["id"]])
        self.assertEqual(len(report["recorded"]), 1)
        # Re-verification appends NOTHING (dedupe) and still reports the corruption.
        again = ledger_verify.verify_ledger(s, record=True)
        self.assertEqual(again["corrupted_content"], [appended["id"]])
        self.assertEqual(again["recorded"], [])

    def test_missing_hash_counts_as_corruption(self) -> None:
        s = self.store("nNoHash0000001")
        appended = s.append_coord_event("heartbeat", "point", summary="Victim row.", payload={"ts": "x"})
        self._corrupt(s, "UPDATE coord_events SET content_hash = NULL WHERE id = ?", (appended["id"],))
        report = ledger_verify.verify_ledger(s)
        self.assertIn(appended["id"], report["corrupted_content"])

    def test_verification_is_read_side_only_without_record(self) -> None:
        s = self.store("nReadonly00001")
        appended = s.append_coord_event("heartbeat", "point", summary="Victim row.", payload={"ts": "x"})
        self._corrupt(s, "UPDATE coord_events SET payload_json = ? WHERE id = ?", ('{"ts":"BAD"}', appended["id"]))
        before = len(s.coord_events())
        ledger_verify.verify_ledger(s)  # record defaults False
        self.assertEqual(len(s.coord_events()), before)  # NEVER a write gate; nothing appended


# --- 2. Control-Ingress invariant (structural) -----------------------------------------------------

_SANCTIONED_LISTENERS = {
    Path("fleet") / "control_http_support.py",       # tailnet-gated command ingress (CP-4: plain JSON)
    Path("orchestration") / "loopback_support.py",   # owner-only local pipe/UDS/loopback-TCP ingress
}

_LISTENER_RE = re.compile(r"ThreadingHTTPServer\(|HTTPServer\(|\.listen\(|\.bind\(")


class StructuralIngressTest(unittest.TestCase):
    def _package_sources(self):
        """Yield each package Python file's relative path and source text for static invariant checks."""
        for path in sorted(PKG_ROOT.rglob("*.py")):
            yield path.relative_to(PKG_ROOT), path.read_text(encoding="utf-8", errors="replace")

    def test_only_sanctioned_modules_listen(self) -> None:
        # Structural Control-Ingress invariant: NO module outside the sanctioned servers constructs
        # a listening socket -- which is ALSO the "closed-source/third-party ingress structurally
        # impossible" proof: with exactly one tailnet-gated server and one owner-only loopback
        # server, there is no surface a third-party client could command (any notifier the
        # future adds is egress-only by this same assertion). Connect-side socket use -- hub client,
        # tailscaled probe, backend HTTP -- is egress and does not match: bind/listen/HTTPServer
        # construction only. Comment lines are stripped to avoid false hits.
        offenders: list[str] = []
        for rel, source in self._package_sources():
            code_lines = [
                line for line in source.splitlines()
                if not line.lstrip().startswith("#") and _LISTENER_RE.search(line)
            ]
            if code_lines and rel not in _SANCTIONED_LISTENERS:
                offenders.append(f"{rel}: {code_lines[:2]}")
        self.assertEqual(offenders, [], f"unsanctioned listener construct(s): {offenders}")

    def test_loopback_tcp_fallback_binds_loopback_only(self) -> None:
        source = (PKG_ROOT / "orchestration" / "loopback_support.py").read_text(encoding="utf-8")
        # Every AF_INET bind tuple in the module names 127.0.0.1 explicitly (never 0.0.0.0/"" wildcard).
        inet_binds = re.findall(r"\.bind\(\((.*?)\)\)", source)
        self.assertTrue(inet_binds, "expected at least the TCP fallback bind")
        for args in inet_binds:
            self.assertIn("127.0.0.1", args, f"non-loopback TCP bind: {args}")
        self.assertNotIn("0.0.0.0", source)

    def test_sanctioned_listener_set_is_exactly_the_live_servers(self) -> None:
        # The allowlist above is only consulted to EXCUSE a listener, so a stale entry for a module that
        # no longer exists would silently pre-authorise a future file at that path. Stage 9.2 removed the
        # third entry (the OTLP receiver: no production caller, no defining MUST), which narrows the
        # Control-Ingress proof to exactly two ingress servers -- assert that narrowing so it cannot drift
        # back by accident, and assert each sanctioned path is a real file so the excuse is never dangling.
        self.assertEqual(len(_SANCTIONED_LISTENERS), 2, f"sanctioned listeners: {sorted(_SANCTIONED_LISTENERS)}")
        for rel in sorted(_SANCTIONED_LISTENERS):
            self.assertTrue((PKG_ROOT / rel).is_file(), f"sanctioned listener does not exist: {rel}")



class OriginRequiredEverywhereTest(_ServiceHarness):
    def test_every_attributed_route_refuses_a_post_without_origin(self) -> None:
        # CP-4 form of the anonymous-ingress leg: EVERY attributed route refuses a POST carrying no
        # origin_node with a structured DENIED -- there is no anonymous command ingress.
        for route in ("/v1/heartbeat", "/v1/lease/claim", "/v1/lease/release", "/v1/dispatch", "/v1/steer", "/v1/cancel"):
            resp = control_http._post(self.base, route, {"scope_key": "p/x"}, 5.0)
            self.assertEqual(resp.get("code"), "DENIED_CONTROL_ORIGIN_REQUIRED", route)


# --- 3. hub-push invariant fleet-wide ---------------------------------------------------------------

class HubPushInvariantFleetWideTest(unittest.TestCase):
    def test_handoff_engine_push_and_wip_default_off(self) -> None:
        import inspect

        sig = inspect.signature(coordination.HandoffEngine.__init__)
        self.assertIs(sig.parameters["allow_push"].default, False)
        self.assertIs(sig.parameters["allow_wip_commit"].default, False)

    def test_no_call_site_enables_push_or_publish(self) -> None:
        # The publish/push gates are owner-gated: NO CALL SITE inside the shipped package passes
        # allow_publish=True or allow_push=True (labs/owner enable them explicitly OUTSIDE the
        # package). AST-level scan of real keyword arguments -- docstrings/comments cannot false-hit.
        import ast

        offenders: list[str] = []
        for path in sorted(PKG_ROOT.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                for kw in node.keywords:
                    if kw.arg in ("allow_publish", "allow_push") and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        offenders.append(f"{path.relative_to(PKG_ROOT)}:{node.lineno} {kw.arg}=True")
        self.assertEqual(offenders, [])

    def test_mirror_module_is_push_free(self) -> None:
        # S17: push capability is absent from mirror.py ENTIRELY (hub push lives only behind
        # HandoffEngine.allow_push). Every operation passed to the module's GitRunner seam must be a
        # static token so a constructed/variable push cannot evade this proof.
        import ast

        source = (PKG_ROOT / "fleet" / "mirror.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        operations: list[str] = []
        dynamic: list[int] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != "_git_out":
                continue
            if len(node.args) < 2 or not isinstance(node.args[1], ast.Constant) or not isinstance(node.args[1].value, str):
                dynamic.append(node.lineno)
            else:
                operations.append(node.args[1].value.casefold())
        self.assertTrue(operations, "expected mirror GitRunner operations")
        self.assertEqual(dynamic, [], f"dynamic mirror GitRunner operation(s): {dynamic}")
        self.assertNotIn("push", operations)

    def test_policy_denies_git_push_identically_across_lanes_and_dispatch(self) -> None:
        engine = P.PolicyEngine(protected_paths=[], rules=[])
        actors = [
            ("codex", "local-session"),
            ("local_llm", "local-session"),
            ("codex", "dispatched-rd_20260710_abc"),      # a remotely-dispatched session's actor
            ("local_llm", "dispatched-rd_20260710_def"),
        ]
        for engine_name, session in actors:
            decision = engine.decide(
                _action(engine_name, session, "exec", command="git push origin main"), 1
            )
            self.assertEqual(decision.result, "deny", (engine_name, session))
            self.assertEqual(decision.invariant_id, P.INV_GIT_PUSH, (engine_name, session))

    def test_supervisor_loopback_and_daemon_expose_no_push_op(self) -> None:
        import ast

        # The loopback dispatch lives in the supervisor facade plus its ARC-043 part modules;
        # scan the whole surface so the invariant holds wherever the op table resides.
        sup_files = [PKG_ROOT / "orchestration" / "supervisor.py", PKG_ROOT / "orchestration" / "supervisor_core.py"]
        sup_files += sorted((PKG_ROOT / "orchestration" / "supervision").glob("*.py"))
        sup = "\n".join(path.read_text(encoding="utf-8") for path in sup_files if path.is_file())
        cli = (PKG_ROOT / "orchestration" / "daemon_cli.py").read_text(encoding="utf-8")
        # No loopback op name carries push/publish semantics.
        fleet_ops = re.findall(r'"(fleet/[a-z-]+)"', sup)
        self.assertTrue(fleet_ops)
        for op in fleet_ops:
            self.assertNotIn("push", op)
            self.assertNotIn("publish", op)
        # The daemon CLI exposes no push/publish parser verb; prose and identifiers are irrelevant.
        tree = ast.parse(cli)
        verbs = {
            node.args[0].value.casefold()
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_parser"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        }
        self.assertTrue(verbs, "expected daemon argparse verbs")
        self.assertTrue({"push", "publish"}.isdisjoint(verbs), verbs)
        # Positive gate evidence: the two supervisor seams that COULD push/publish pass explicit False.
        self.assertIn("allow_push=False", sup)
        self.assertIn("allow_publish=False", sup)


# --- 4. cross-node protected-path write denied ------------------------------------------------------

class CrossNodeProtectedPathTest(unittest.TestCase):
    PREFIX = "D:/protected-lab-root"

    def test_protected_write_denied_identically_for_local_and_dispatched_actors(self) -> None:
        engine = P.PolicyEngine(protected_paths=[self.PREFIX], rules=[])
        target = f"{self.PREFIX}/secrets/cred.txt"
        for engine_name, session in (
            ("codex", "local-session"),
            ("codex", "dispatched-rd_20260710_abc"),
            ("local_llm", "dispatched-rd_20260710_def"),
        ):
            decision = engine.decide(_action(engine_name, session, "file_write", targets=(target,)), 1)
            self.assertEqual(decision.result, "deny", (engine_name, session))
            self.assertEqual(decision.invariant_id, P.INV_PROTECTED_PATH, (engine_name, session))
        # Shell-string write evidence to the same prefix denies too (the opaque-shell net).
        shell = engine.decide(
            _action("codex", "dispatched-rd_x", "exec", command=f'cmd /c echo pwned > "{target}"'), 1
        )
        self.assertEqual(shell.result, "deny")
        self.assertEqual(shell.invariant_id, P.INV_PROTECTED_PATH)

    def test_dispatch_executor_fails_truthfully_when_runner_is_denied(self) -> None:
        # The M14 executor seam on the TARGET node: a runner whose action is policy-denied raises; the
        # dispatch must fail TRUTHFULLY (terminal failed + reason), never complete, never half-apply.
        from kaizen_components.fleet import dispatch_remote

        root = Path(tempfile.mkdtemp(prefix="kaizen-m16-disp-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        origin = FleetStore(db_path=root / "fleet.db", node={"node_id": "nOrigin0000001", "created_at": "t"})
        self.addCleanup(origin.close)
        coordination.claim_coordinator(origin, summary="Origin claims.")
        coordination.grant_lease(
            origin, "p/task", "nOrigin0000001", ttl_s=10**9, summary="Origin holds.",
            assumed_epoch=coordination.current_coordinator(origin)["epoch"],
        )
        req = dispatch_remote.request_dispatch(
            origin, target_node="nTarget0000001", task="protected-write", scope_key="p/task", summary="Dispatch."
        )
        dispatch_id = req["dispatch_id"]
        target = FleetStore(db_path=root / "fleet.db", node={"node_id": "nTarget0000001", "created_at": "t"})
        self.addCleanup(target.close)
        engine = P.PolicyEngine(protected_paths=[self.PREFIX], rules=[])

        def denied_runner(_task: str, _workdir: str) -> dict:
            decision = engine.decide(
                _action("codex", f"dispatched-{dispatch_id}", "file_write", targets=(f"{self.PREFIX}/x",)), 1
            )
            if decision.result == "deny":
                raise KaizenDenied(
                    "DENIED_POLICY",
                    {"invariant_id": decision.invariant_id, "required_action": "denied by policy"},
                    exit_code=2,
                )
            return {}

        from kaizen_components.orchestration import supervisor as supervisor_module

        supervisor = supervisor_module.Supervisor(root)
        self.addCleanup(supervisor.shutdown)
        supervisor._fleet = target
        supervisor._dispatch_runner = denied_runner
        with mock.patch.object(supervisor_module, "RUNTIME_DIR", root / "runtime"):
            result = supervisor._poll_dispatches(max_per_poll=1)
        self.assertEqual(result["executed"], [{
            "dispatch_id": dispatch_id,
            "state": "failed",
            "reason": "runner error: KaizenDenied",
        }])
        state = dispatch_remote.current_dispatches(target)[dispatch_id]
        self.assertEqual(state["state"], "failed")
        failures = [
            event for event in target.coord_events()
            if event["event_kind"] == "dispatch" and event["marker"] == "failed"
            and (event.get("payload") or {}).get("dispatch_id") == dispatch_id
        ]
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["payload"]["reason"], "runner error: KaizenDenied")


# --- 5. cross-provider credential absence -----------------------------------------------------------

# Every value carries this marker so the matrix can assert on VALUES as well as names: a lane that
# renames a variable while still forwarding its content is still a leak, and a name-only assertion
# would miss it.
_LEAK = "MUST-NOT-CROSS-"

# One hostile parent environment, replayed against every child-environment lane. The names cover the
# exact vendor credentials, then the unknown/mixed-case variants CODEX A-04 names by class, then a
# proxy whose NAME is innocuous and whose VALUE embeds the credential, then telemetry exporters.
_HOSTILE_PARENT = {
    "ANTHROPIC_API_KEY": _LEAK + "anthropic",
    "ANTHROPIC_AUTH_TOKEN": _LEAK + "anthropic-auth",
    "OPENAI_API_KEY": _LEAK + "openai",
    "CLAUDE_CODE_OAUTH_TOKEN": _LEAK + "claude-oauth",
    "AWS_SECRET_ACCESS_KEY": _LEAK + "aws",
    "KAIZEN_CODEX_API_KEY_FILE": _LEAK + "codex-key-file",
    "KAIZEN_CLAUDE_API_KEY_FILE": _LEAK + "claude-key-file",
    "KAIZEN_EMBED_API_KEY": _LEAK + "embed",
    "Vendor_Api_Key": _LEAK + "mixed-case-key",
    "someprovider_TOKEN": _LEAK + "mixed-case-token",
    "MY_SESSION_TOKEN": _LEAK + "session",
    "buildSecret": _LEAK + "separator-free-secret",
    "APIKEY": _LEAK + "separator-free-apikey",
    "DB_PASSWORD": _LEAK + "password",
    "SERVICE_CREDENTIALS_FILE": _LEAK + "credentials",
    "PROXY_AUTHORIZATION": _LEAK + "authorization",
    "github_oauth": _LEAK + "oauth",
    "REGISTRY_BEARER_TOKEN": _LEAK + "bearer",
    "SIGNING_PRIVATEKEY": _LEAK + "privatekey",
    "OTEL_EXPORTER_OTLP_HEADERS": _LEAK + "otel-headers",
    "OTEL_EXPORTER_OTLP_ENDPOINT": _LEAK + "otel-endpoint",
    "HTTPS_PROXY": "http://corpuser:" + _LEAK + "proxy@proxy.invalid:8080",
    # Must survive: the funnel resolves its data plane from KAIZEN_REPO_ROOT, and PATH is passed
    # through, never mutated (F-23's final step).
    "KAIZEN_REPO_ROOT": "D:\\lab-repo-root",
    "PATH": "D:\\lab-tools\\bin",
    "SYSTEMROOT": "D:\\lab-windows",
    "KAIZEN_FAKE_CLAUDE_AUTH_SOURCE": "worker-test-seam",
}


class ChildEnvironmentClassifierTest(unittest.TestCase):
    """The one classifier: it must deny by credential class and must not over-deny by substring."""

    def test_classifier_denies_every_named_credential_class_case_insensitively(self) -> None:
        from kaizen_components.orchestration import child_environment

        for name in (
            "ANTHROPIC_API_KEY", "anthropic_api_key", "Vendor_Api_Key", "someprovider_TOKEN",
            "MY_SESSION_TOKEN", "buildSecret", "APIKEY", "DB_PASSWORD", "SERVICE_CREDENTIALS_FILE",
            "PROXY_AUTHORIZATION", "github_oauth", "REGISTRY_BEARER_TOKEN", "SIGNING_PRIVATEKEY",
            "OTEL_EXPORTER_OTLP_HEADERS", "otel_exporter_otlp_endpoint", "NODE_OPTIONS", "SENTRY_DSN",
        ):
            self.assertTrue(child_environment.is_secret_env_key(name), name)

    def test_classifier_does_not_over_deny_execution_and_seam_variables(self) -> None:
        from kaizen_components.orchestration import child_environment

        # Token-delimited matching, not substring: TOKENIZER is not TOKEN and MONKEY is not KEY.
        # AUTHORIZATION is the denied word, never bare AUTH, or the worker-test seam and SSH_AUTH_SOCK
        # would be collateral.
        for name in (
            "PATH", "PATHEXT", "SYSTEMROOT", "TEMP", "TMPDIR", "LANG", "PYTHONUTF8",
            "KAIZEN_REPO_ROOT", "KAIZEN_FAKE_CLAUDE_AUTH_SOURCE", "SSH_AUTH_SOCK",
            "KAIZEN_Q11_TOKENIZER_PATH", "MONKEY_CONFIG", "CODEX_HOME", "CLAUDE_CONFIG_DIR",
        ):
            self.assertFalse(child_environment.is_secret_env_key(name), name)

    def test_proxy_value_carrying_embedded_credentials_is_denied_by_value(self) -> None:
        from kaizen_components.orchestration import child_environment

        self.assertTrue(child_environment.has_embedded_credential("http://u:p@proxy.invalid:8080"))
        self.assertTrue(child_environment.has_embedded_credential("https://token@proxy.invalid"))
        self.assertFalse(child_environment.has_embedded_credential("http://proxy.invalid:8080"))
        self.assertFalse(child_environment.has_embedded_credential("D:\\lab-tools\\bin"))

    def test_every_legacy_exact_list_is_one_shared_definition(self) -> None:
        from kaizen_components.orchestration import child_environment, vendor_env_scrub
        from kaizen_components.orchestration import codex_hook_shim
        from kaizen_components.orchestration.adapters import claude_sdk_support

        from kaizen_components.orchestration.claude_runtime_support import _BLOCKED_RUNTIME_ENV_EXACT

        shared = set(child_environment.SECRET_ENV_EXACT)
        self.assertTrue(set(vendor_env_scrub.SENSITIVE_ENV) <= shared)
        self.assertTrue(set(claude_sdk_support._STRIP_ENV_EXACT) <= shared)
        self.assertTrue(set(_BLOCKED_RUNTIME_ENV_EXACT) <= shared)
        self.assertEqual(tuple(codex_hook_shim._SENSITIVE_ENV), tuple(vendor_env_scrub.SENSITIVE_ENV))
        # children.STRIP_ENV keeps PYTHONIOENCODING, which is encoding hygiene rather than a
        # credential; its two vendor names must come from the shared definition.
        from kaizen_components.orchestration import children
        self.assertTrue({"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"} <= shared)
        self.assertIn("PYTHONIOENCODING", children.STRIP_ENV)


class CrossProviderCredentialAbsenceTest(unittest.TestCase):
    """The matrix: no lane that builds a child environment may forward a credential."""

    def _lanes(self) -> dict:
        from kaizen_components import comfy_mcp
        from kaizen_components.orchestration import children, vendor_env_scrub
        from kaizen_components.orchestration.adapters import claude_sdk_support

        return {
            "children.compose_child_env": children.compose_child_env,
            "claude_sdk._sanitized_worker_env": claude_sdk_support._sanitized_worker_env,
            "vendor_env_scrub.scrub_environment": vendor_env_scrub.scrub_environment,
            "comfy_mcp._mcp_environment": lambda: comfy_mcp._mcp_environment(
                {"env": {"COMFYUI_URL": "<endpoint>"}}, "http://127.0.0.1:8188"
            ),
        }

    def test_no_lane_forwards_any_credential_class_into_a_child(self) -> None:
        for lane, build in self._lanes().items():
            with mock.patch.dict(os.environ, _HOSTILE_PARENT, clear=True):
                env = build()
            leaked_values = sorted(key for key, value in env.items() if _LEAK in str(value))
            self.assertEqual(leaked_values, [], f"{lane} forwarded credential VALUES")
            folded = {str(key).casefold() for key in env}
            for name in _HOSTILE_PARENT:
                if name in ("KAIZEN_REPO_ROOT", "PATH", "SYSTEMROOT", "KAIZEN_FAKE_CLAUDE_AUTH_SOURCE"):
                    continue
                self.assertNotIn(name.casefold(), folded, f"{lane} forwarded {name}")

    def test_scrub_lanes_pass_path_through_unmutated_and_never_write_back(self) -> None:
        from kaizen_components.orchestration import children, vendor_env_scrub

        for lane, build in (
            ("children.compose_child_env", children.compose_child_env),
            ("vendor_env_scrub.scrub_environment", vendor_env_scrub.scrub_environment),
        ):
            with mock.patch.dict(os.environ, _HOSTILE_PARENT, clear=True):
                env = build()
                self.assertEqual(env["PATH"], "D:\\lab-tools\\bin", lane)
                self.assertEqual(env["KAIZEN_REPO_ROOT"], "D:\\lab-repo-root", lane)
                # Never persisted: the parent's own environment is untouched by a build.
                self.assertEqual(os.environ["ANTHROPIC_API_KEY"], _LEAK + "anthropic", lane)
                self.assertEqual(os.environ["PATH"], "D:\\lab-tools\\bin", lane)

    def test_selected_provider_credential_is_injected_only_at_the_final_boundary(self) -> None:
        from kaizen_components.orchestration import child_environment

        with mock.patch.dict(os.environ, _HOSTILE_PARENT, clear=True):
            without = child_environment.build_child_env()
            with_credential = child_environment.build_child_env(
                credential=("OPENAI_API_KEY", "selected-provider-value"),
            )
        self.assertNotIn("OPENAI_API_KEY", without)
        self.assertEqual(with_credential["OPENAI_API_KEY"], "selected-provider-value")
        # Exactly one credential crosses, and it is the selected one.
        self.assertEqual(
            [key for key in with_credential if child_environment.is_secret_env_key(key)],
            ["OPENAI_API_KEY"],
        )


class FunnelChildEnvironmentTest(unittest.TestCase):
    """CLAUDE F-23's second proof: the vector funnel daemon must stop inheriting the parent env."""

    def test_funnel_spawn_passes_a_scrubbed_environment(self) -> None:
        from kaizen_components import vector_store

        captured: dict = {}

        def refuse_popen(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            raise OSError("stop after environment capture")

        with mock.patch.dict(os.environ, _HOSTILE_PARENT, clear=True), \
                mock.patch.object(vector_store.subprocess, "Popen", side_effect=refuse_popen), \
                self.assertRaises(OSError):
            vector_store._spawn_funnel("lab-corpus")
        env = captured["kwargs"].get("env")
        self.assertIsNotNone(env, "funnel spawn inherited the parent environment (no env= passed)")
        self.assertEqual(sorted(key for key, value in env.items() if _LEAK in str(value)), [])
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        # The funnel resolves its data plane from the inherited repo root; that must survive.
        self.assertEqual(env["KAIZEN_REPO_ROOT"], "D:\\lab-repo-root")


if __name__ == "__main__":
    unittest.main()
