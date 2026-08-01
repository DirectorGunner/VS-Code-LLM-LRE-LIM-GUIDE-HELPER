"""Static test mixins for hooked_governor."""

from __future__ import annotations

from tests._hooked_governor_support import (
    decide_via,
    engine,
    hooked,
    json,
    os,
    policy,
    pretool_payload,
    prompt_payload,
)
class PreToolUseMappingTestPart1:
    def test_allow_maps_to_permission_allow_exit0(self) -> None:
        # A path_prefix allow over the cwd prefix => file_write under it allows.
        eng = engine(rules=[{
            "id": "r_allow", "rule_type": "allow", "verb": "file_write",
            "match_kind": "path_prefix", "pattern": "C:/w", "engine": None, "enabled": True,
        }])
        payload = pretool_payload("Write", {"file_path": "C:/w/foo.txt"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_STRICT, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.ALLOW)
        self.assertEqual(out.exit_code, 0)
        body = json.loads(hooked.render(out))
        self.assertEqual(body["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_deny_invariant_git_push_exit2_in_strict(self) -> None:
        # A git push inside a Bash command hits INV_GIT_PUSH regardless of any DB rule.
        eng = engine()
        payload = pretool_payload("Bash", {"command": "git push origin main"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_STRICT, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.DENY)
        self.assertEqual(out.exit_code, 2)  # strict: block precedes the permission tool
        body = json.loads(hooked.render(out))
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("INV_GIT_PUSH", body["hookSpecificOutput"]["permissionDecisionReason"])

    def test_deny_in_observe_still_json_deny_but_exit0(self) -> None:
        # Observe is PASSIVE (H0): a live deny is COMPUTED (decision retained) but NOTHING is rendered
        # to Claude -- empty body, exit 0. The governor never emits a deny on the wire in observe mode.
        eng = engine()
        payload = pretool_payload("Bash", {"command": "git push origin main"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_OBSERVE, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.DENY)  # truth preserved for callers/tests
        self.assertEqual(out.exit_code, 0)
        self.assertEqual(hooked.render(out), "")  # emits nothing to Claude

    def test_deny_protected_path_write(self) -> None:
        eng = engine(protected=["C:/protected"])
        payload = pretool_payload("Write", {"file_path": "C:/protected/secret.txt"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_STRICT, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.DENY)
        body = json.loads(hooked.render(out))
        self.assertIn("INV_PROTECTED_PATH", body["hookSpecificOutput"]["permissionDecisionReason"])

    def test_unmatched_defaults_to_ask(self) -> None:
        eng = engine()
        payload = pretool_payload("Read", {"file_path": "C:/w/bar.txt"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_STRICT, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.ASK)
        self.assertEqual(out.exit_code, 0)
        body = json.loads(hooked.render(out))
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_bash_exact_command_allow(self) -> None:
        eng = engine(rules=[{
            "id": "r_ls", "rule_type": "allow", "verb": "exec",
            "match_kind": "exact_command", "pattern": "ls -la", "engine": None, "enabled": True,
        }])
        payload = pretool_payload("Bash", {"command": "ls -la"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_STRICT, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.ALLOW)

    def test_action_builder_maps_tools_to_verbs(self) -> None:
        # The verb mapping is what lets the invariants fire; assert it directly.
        a_write = hooked.action_from_pretooluse(pretool_payload("Write", {"file_path": "C:/w/a"}), engine="claude", epoch=0)
        self.assertEqual(a_write.verb, "file_write")
        self.assertEqual(a_write.targets, ("C:/w/a",))
        a_bash = hooked.action_from_pretooluse(pretool_payload("Bash", {"command": "echo hi"}), engine="claude", epoch=0)
        self.assertEqual(a_bash.verb, "exec")
        self.assertEqual(a_bash.command, "echo hi")
        a_read = hooked.action_from_pretooluse(pretool_payload("Read", {"file_path": "C:/w/a"}), engine="claude", epoch=0)
        self.assertEqual(a_read.verb, "file_read")
        a_task = hooked.action_from_pretooluse(pretool_payload("Task", {"prompt": "do x"}), engine="claude", epoch=0)
        self.assertEqual(a_task.verb, "spawn")

class FailClosedModeTestPart1:
    def test_strict_fail_closed_on_daemon_unreachable(self) -> None:
        def unreachable(_action):
            raise hooked.DaemonUnreachable("down")

        payload = pretool_payload("Write", {"file_path": "C:/w/x.txt"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_STRICT, decide_fn=unreachable)
        self.assertEqual(out.decision, policy.DENY)
        self.assertEqual(out.exit_code, 2)
        body = json.loads(hooked.render(out))
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_strict_fail_closed_on_arbitrary_error(self) -> None:
        # A governor bug (ANY exception) must not fail OPEN in strict mode.
        def boom(_action):
            raise RuntimeError("bug")

        payload = pretool_payload("Write", {"file_path": "C:/w/x.txt"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_STRICT, decide_fn=boom)
        self.assertEqual(out.exit_code, 2)
        self.assertEqual(out.decision, policy.DENY)

    def test_observe_pass_through_on_daemon_unreachable(self) -> None:
        def unreachable(_action):
            raise hooked.DaemonUnreachable("down")

        payload = pretool_payload("Write", {"file_path": "C:/w/x.txt"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_OBSERVE, decide_fn=unreachable)
        self.assertEqual(out.decision, "passthrough")
        self.assertEqual(out.exit_code, 0)
        self.assertEqual(hooked.render(out), "")  # empty body: governor abstains, never weakens Claude

class ObservePassiveTestPart1:

    def test_live_deny_pretooluse_renders_empty(self) -> None:
        eng = engine()  # INV_GIT_PUSH deny
        payload = pretool_payload("Bash", {"command": "git push origin main"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_OBSERVE, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.DENY)
        self.assertEqual(out.exit_code, 0)
        self.assertEqual(hooked.render(out), "")

    def test_live_ask_pretooluse_renders_empty(self) -> None:
        eng = engine()  # unmatched Read defaults to ask
        payload = pretool_payload("Read", {"file_path": "C:/w/bar.txt"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_OBSERVE, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.ASK)
        self.assertEqual(out.exit_code, 0)
        self.assertEqual(hooked.render(out), "")

    def test_live_allow_pretooluse_renders_empty(self) -> None:
        eng = engine(rules=[{
            "id": "r_allow", "rule_type": "allow", "verb": "file_write",
            "match_kind": "path_prefix", "pattern": "C:/w", "engine": None, "enabled": True,
        }])
        payload = pretool_payload("Write", {"file_path": "C:/w/foo.txt"})
        out = hooked.run_pretooluse(payload, mode=hooked.MODE_OBSERVE, decide_fn=decide_via(eng))
        self.assertEqual(out.decision, policy.ALLOW)
        self.assertEqual(out.exit_code, 0)
        self.assertEqual(hooked.render(out), "")

    def test_live_block_userpromptsubmit_renders_empty(self) -> None:
        eng = engine(protected=["C:/secret"])
        out = hooked.run_userpromptsubmit(
            prompt_payload("read @C:/secret/keys.txt now"), mode=hooked.MODE_OBSERVE, engine=eng
        )
        self.assertEqual(out.decision, "block")  # guard truth retained
        self.assertEqual(out.exit_code, 0)
        self.assertEqual(hooked.render(out), "")  # but nothing emitted to Claude

    def test_safe_lifecycle_registry_is_complete_and_policy_stays_bounded(self) -> None:
        expected = {
            "SessionStart", "UserPromptSubmit", "UserPromptExpansion", "PreToolUse",
            "PermissionRequest", "PermissionDenied", "PostToolUse", "PostToolUseFailure",
            "PostToolBatch", "Notification", "SubagentStart", "SubagentStop", "TaskCreated",
            "TaskCompleted", "Stop", "StopFailure", "TeammateIdle", "InstructionsLoaded",
            "ConfigChange", "CwdChanged", "PreCompact", "PostCompact", "Elicitation",
            "ElicitationResult", "SessionEnd", "WorktreeRemove",
        }
        self.assertEqual(set(hooked.HOOK_EVENTS), expected)
        self.assertEqual(set(hooked.OBSERVE_CAPTURE_KINDS), expected)
        self.assertEqual(set(hooked.DECISION_EVENTS), {"UserPromptSubmit", "PreToolUse"})
        self.assertEqual(
            set(hooked.EXCLUDED_OBSERVE_EVENTS),
            {"Setup", "FileChanged", "WorktreeCreate"},
        )

class UserPromptSubmitGuardTestPart1:
    def test_at_ref_to_protected_path_blocks(self) -> None:
        eng = engine(protected=["C:/secret"])
        out = hooked.run_userpromptsubmit(prompt_payload("read @C:/secret/keys.txt now"), mode=hooked.MODE_STRICT, engine=eng)
        self.assertEqual(out.decision, "block")
        self.assertEqual(out.exit_code, 2)
        body = json.loads(hooked.render(out))
        self.assertEqual(body["decision"], "block")
        self.assertIn("keys.txt", body["reason"])

    def test_at_ref_to_vendor_config_blocks(self) -> None:
        # A ~/.claude/settings.json vendor-config @-ref is blocked too.
        eng = policy.PolicyEngine([], [], [os.path.expanduser("~/.claude/settings.json")])
        ref = os.path.expanduser("~/.claude/settings.json").replace("\\", "/")
        out = hooked.run_userpromptsubmit(prompt_payload(f"show me @{ref}"), mode=hooked.MODE_STRICT, engine=eng)
        self.assertEqual(out.decision, "block")

    def test_prompt_without_protected_ref_passes(self) -> None:
        eng = engine(protected=["C:/secret"])
        out = hooked.run_userpromptsubmit(prompt_payload("hello, no refs here"), mode=hooked.MODE_STRICT, engine=eng)
        self.assertEqual(out.decision, "allow")
        self.assertEqual(out.exit_code, 0)
        self.assertEqual(hooked.render(out), "")

    def test_non_protected_at_ref_passes(self) -> None:
        # A bare @-ref to a NON-protected path is allowed (over-blocking every @ would break normal use).
        eng = engine(protected=["C:/secret"])
        out = hooked.run_userpromptsubmit(prompt_payload("read @C:/w/notes.md"), mode=hooked.MODE_STRICT, engine=eng)
        self.assertEqual(out.decision, "allow")

    def test_strict_fail_closed_when_no_engine(self) -> None:
        # A UserPromptSubmit with no obtainable engine fails closed in strict.
        out = hooked.run_userpromptsubmit(prompt_payload("anything"), mode=hooked.MODE_STRICT, engine=None)
        self.assertEqual(out.decision, "block")
        self.assertEqual(out.exit_code, 2)

    def test_observe_pass_through_when_no_engine(self) -> None:
        out = hooked.run_userpromptsubmit(prompt_payload("anything"), mode=hooked.MODE_OBSERVE, engine=None)
        self.assertEqual(out.decision, "passthrough")
        self.assertEqual(out.exit_code, 0)
