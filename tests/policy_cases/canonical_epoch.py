"""Static test mixins for policy."""

from __future__ import annotations

from tests._policy_target_support import (
    P,
    Path,
    SCRATCH_PROTECTED,
    SCRATCH_PROTECTED_FORMS,
    act,
    engine,
    ntpath,
    os,
    rule,
)
class CanonicalizationTestPart1:
    def test_six_forms_of_one_path_canonicalize_identically(self):
        forms = [
            "C:\\x\\y",
            "c:/x/y",
            "\\\\?\\C:\\x\\y",
            "\\\\?\\c:\\x\\y",
            "/mnt/c/x/y",
            "C:\\X\\Y",  # case folds
        ]
        canon = {P.canonicalize_path(f) for f in forms}
        self.assertEqual(len(canon), 1, canon)
        self.assertEqual(canon.pop(), "c:\\x\\y")

    def test_unc_long_and_plain_forms_match(self):
        a = P.canonicalize_path("\\\\srv\\share\\x")
        b = P.canonicalize_path("\\\\?\\UNC\\srv\\share\\x")
        self.assertEqual(a, b)
        self.assertEqual(a, "\\\\srv\\share\\x")

    def test_posix_case_is_preserved(self):
        # A pure POSIX absolute path (not /mnt/<letter>) is case-sensitive: keep case.
        self.assertEqual(P.canonicalize_path("/etc/Passwd"), "/etc/Passwd")
        self.assertNotEqual(P.canonicalize_path("/etc/Passwd"), P.canonicalize_path("/etc/passwd"))

    def test_boundary_aware_prefix(self):
        p = P.canonicalize_path("c:\\foo")
        self.assertTrue(P.prefix_match(P.canonicalize_path("c:\\foo\\bar"), p))
        self.assertTrue(P.prefix_match(P.canonicalize_path("c:\\foo"), p))  # equal
        self.assertFalse(P.prefix_match(P.canonicalize_path("c:\\foobar"), p))  # NOT a child

    def test_relative_resolves_against_cwd(self):
        a = act("file_write", targets=("sub\\f.txt",), cwd="c:\\base")
        canon = a.canonical_targets()
        self.assertEqual(canon, ("c:\\base\\sub\\f.txt",))

    def test_relative_without_cwd_is_noncanonical_and_never_matches_allow(self):
        # No cwd -> stays non-canonical; a path_prefix allow over c:\base cannot match it.
        eng = engine(rules=[rule("allow", "file_write", "path_prefix", "c:\\base")])
        d = eng.decide(act("file_write", targets=("sub\\f.txt",)), 1)
        self.assertEqual(d.result, "ask")  # unmatched -> default ask (never allow)

class HardDenyTestPart1:
    def test_git_push_via_git_verb(self):
        d = engine().decide(act("git", targets=("push", "origin", "main")), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_GIT_PUSH)

    def test_git_push_via_every_exec_string_variant(self):
        variants = [
            "git push",
            "git push origin main",
            "git -C repo push",
            "cd x && git push",
            "echo safe; git push --force",
            "D:\\tools\\git.exe push",  # full path, basename match (posix-shlex mangles -> raw split hits)
        ]
        for cmd in variants:
            d = engine().decide(act("exec", command=cmd), 1)
            self.assertEqual(d.result, "deny", cmd)
            self.assertEqual(d.invariant_id, P.INV_GIT_PUSH, cmd)

    def test_documented_over_deny_echo_git_push(self):
        # Conservative over-deny is accepted by design (documented in policy.py).
        d = engine().decide(act("exec", command="echo git push"), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_GIT_PUSH)

    def test_git_non_push_is_not_hard_denied(self):
        d = engine().decide(act("git", targets=("status",)), 1)
        self.assertNotEqual(d.result, "deny")

    def test_protected_path_file_write_denied_in_every_form(self):
        eng = engine(protected=[SCRATCH_PROTECTED])
        for form in SCRATCH_PROTECTED_FORMS:
            d = eng.decide(act("file_write", targets=(form,)), 1)
            self.assertEqual(d.result, "deny", form)
            self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH, form)

    def test_protected_boundary_sibling_is_not_denied(self):
        eng = engine(protected=[SCRATCH_PROTECTED])
        d = eng.decide(act("file_write", targets=("c:\\kaizen-scratch\\protected-sibling\\x",)), 1)
        self.assertNotEqual(d.result, "deny")

    def test_exec_redirect_into_protected_denied(self):
        eng = engine(protected=[SCRATCH_PROTECTED])
        for cmd in (
            "echo hi > c:\\kaizen-scratch\\protected\\x",
            "echo hi >> c:\\kaizen-scratch\\protected\\x",
        ):
            d = eng.decide(act("exec", command=cmd), 1)
            self.assertEqual(d.result, "deny", cmd)
            self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH, cmd)

    def test_exec_mutator_token_plus_protected_denied(self):
        eng = engine(protected=[SCRATCH_PROTECTED])
        d = eng.decide(act("exec", command="rm -rf c:\\kaizen-scratch\\protected\\x"), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

    def test_relative_file_write_under_protected_cwd_denied(self):
        # H2.0: a relative file_write target resolves against action.cwd; a protected cwd denies.
        eng = engine(protected=[SCRATCH_PROTECTED])
        d = eng.decide(act("file_write", targets=("child.txt",), cwd=SCRATCH_PROTECTED), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

    def test_relative_shell_redirect_under_protected_cwd_denied(self):
        # H2.0: a relative shell redirect (echo x > child.txt) resolves against cwd for the write-evidence
        # scan; a protected cwd denies. Pre-fix, _command_write_hits ignored cwd and this fell to ask.
        eng = engine(protected=[SCRATCH_PROTECTED])
        d = eng.decide(act("exec", command="echo x > child.txt", cwd=SCRATCH_PROTECTED), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

    def test_relative_shell_mutator_pathlike_under_protected_cwd_denied(self):
        # A mutator token (rm) with a relative PATH-LIKE token (has a separator, so the write-evidence
        # scan treats it as a path) resolves against cwd. A bare filename with no separator stays outside
        # the mutator path-token heuristic (pre-existing, unchanged) -- the redirect case above covers the
        # plan's named gap.
        eng = engine(protected=[SCRATCH_PROTECTED])
        d = eng.decide(act("exec", command="rm sub/child.txt", cwd=SCRATCH_PROTECTED), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

    def test_same_relative_write_under_nonprotected_cwd_is_not_denied(self):
        # Identical relative redirect under a NON-protected cwd behaves as before (not a hard-deny).
        eng = engine(protected=[SCRATCH_PROTECTED])
        d = eng.decide(act("exec", command="echo x > child.txt", cwd="c:\\somewhere\\else"), 1)
        self.assertNotEqual(d.result, "deny")

    def test_absolute_shell_redirect_unaffected_by_cwd_threading(self):
        # An absolute redirect into a protected path still denies regardless of cwd (behavior unchanged).
        eng = engine(protected=[SCRATCH_PROTECTED])
        d = eng.decide(
            act("exec", command="echo x > c:\\kaizen-scratch\\protected\\y", cwd="c:\\unrelated"), 1
        )
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

    def test_bare_protected_mention_without_write_evidence_falls_through(self):
        # A read of a protected path (no redirect, no mutator token) is NOT a hard-deny; default ask.
        eng = engine(protected=[SCRATCH_PROTECTED])
        d = eng.decide(act("exec", command="type c:\\kaizen-scratch\\protected\\x"), 1)
        self.assertEqual(d.result, "ask")

    def test_vendor_global_config_writes_denied(self):
        claude = os.path.expanduser("~/.claude/settings.json")
        codex = os.path.expanduser("~/.codex/config.toml")
        eng = engine()  # default vendor paths = the two expanduser files
        targets = [claude, codex]
        if os.name == "nt":
            targets.append("\\\\?\\" + claude.replace("/", "\\"))
        for target in targets:
            d = eng.decide(act("file_write", targets=(target,)), 1)
            self.assertEqual(d.result, "deny", target)
            self.assertEqual(d.invariant_id, P.INV_VENDOR_CONFIG, target)

    def test_non_removable_exact_allow_rule_still_denies_git_push(self):
        # An exact_command allow rule matching `git push origin main` must STILL deny (deny > allow;
        # the invariant is non-overridable).
        eng = engine(rules=[rule("allow", "exec", "exact_command", "git push origin main")])
        d = eng.decide(act("exec", command="git push origin main"), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_GIT_PUSH)

    def test_non_removable_path_prefix_allow_still_denies_protected_write(self):
        eng = engine(
            protected=[SCRATCH_PROTECTED],
            rules=[rule("allow", "file_write", "path_prefix", SCRATCH_PROTECTED)],
        )
        d = eng.decide(act("file_write", targets=(SCRATCH_PROTECTED + "\\x",)), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

class ShippedProtectedFloorTestPart1:

    def test_os_root_write_denied_on_ruleless_engine(self):
        eng = engine()  # no protected paths, no rules -- only the shipped floor
        for target in ("c:\\windows\\system32\\evil.dll", "C:\\Program Files\\app\\x.exe",
                       "c:\\programdata\\x", "/etc/passwd", "/usr/bin/x"):
            d = eng.decide(act("file_write", targets=(target,)), 1)
            self.assertEqual(d.result, "deny", target)
            self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH, target)

    def test_startup_folder_write_denied(self):
        floor = P.shipped_protected_paths()
        eng = engine()
        if os.name == "nt":
            # The per-user Startup folder is an auto-run vector; writes under it hard-deny.
            startup = next((p for p in floor if "startup" in p), None)
            self.assertIsNotNone(startup, floor)
            d = eng.decide(act("file_write", targets=(startup + "\\evil.lnk",)), 1)
            self.assertEqual(d.result, "deny")
            self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)
        elif os.name == "posix":
            # POSIX protects the deliberate shell-startup file floor, not a Windows Startup folder.
            for name in (".bashrc", ".profile", ".zshrc", ".bash_profile", ".zprofile"):
                target = P.canonicalize_path(str(Path.home() / name))
                self.assertIn(target, floor)
                d = eng.decide(act("file_write", targets=(target,)), 1)
                self.assertEqual(d.result, "deny", target)
                self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH, target)

    def test_scratch_temp_write_is_not_caught_by_shipped_floor(self):
        # A write under a %TEMP%-style scratch dir must NOT be a hard-deny (tests use scratch temp roots).
        import tempfile
        eng = engine()
        target = ntpath.join(tempfile.gettempdir(), "kaizen-scratch", "x.txt")
        d = eng.decide(act("file_write", targets=(target,)), 1)
        self.assertNotEqual(d.result, "deny", target)

    def test_generic_appdata_not_caught_by_floor(self):
        # A generic AppData write (not the Startup folder, not a profile file) is not floor-protected.
        appdata = os.environ.get("APPDATA")
        if not appdata:
            self.skipTest("no APPDATA")
        eng = engine()
        d = eng.decide(act("file_write", targets=(ntpath.join(appdata, "SomeApp", "settings.ini"),)), 1)
        self.assertNotEqual(d.result, "deny")

    def test_db_allow_rule_cannot_override_the_floor(self):
        # A path_prefix allow rule over an OS root is powerless -- INV_PROTECTED_PATH sits above every rule.
        eng = engine(rules=[rule("allow", "file_write", "path_prefix", "c:\\windows")])
        d = eng.decide(act("file_write", targets=("c:\\windows\\system32\\x.dll",)), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.invariant_id, P.INV_PROTECTED_PATH)

class RuleLatticeTestPart1:
    def test_exact_command_allow_allows_with_rule_id(self):
        r = rule("allow", "exec", "exact_command", "npm run build", rid="r_build")
        eng = engine(rules=[r])
        d = eng.decide(act("exec", command="npm run build"), 1)
        self.assertEqual(d.result, "allow")
        self.assertEqual(d.rule_id, "r_build")

    def test_same_command_without_rule_is_ask(self):
        d = engine().decide(act("exec", command="npm run build"), 1)
        self.assertEqual(d.result, "ask")

    def test_deny_rule_beats_allow_rule(self):
        eng = engine(rules=[
            rule("allow", "exec", "exact_command", "do it", rid="r_allow"),
            rule("deny", "exec", "exact_command", "do it", rid="r_deny"),
        ])
        d = eng.decide(act("exec", command="do it"), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.rule_id, "r_deny")

    def test_ask_rule_beats_allow_rule(self):
        # H2.0 precedence fix: deny > ASK > allow. An action matching BOTH an ask and an allow rule now
        # ASKS (fail-safe to human review), where the pre-fix order (deny > allow > ask) wrongly allowed.
        eng = engine(rules=[
            rule("allow", "exec", "exact_command", "do it", rid="r_allow"),
            rule("ask", "exec", "exact_command", "do it", rid="r_ask"),
        ])
        d = eng.decide(act("exec", command="do it"), 1)
        self.assertEqual(d.result, "ask")
        self.assertEqual(d.rule_id, "r_ask")

    def test_ask_via_path_prefix_beats_file_write_allow(self):
        # An ask path_prefix rule outranks an allow path_prefix rule over the same file_write target.
        eng = engine(rules=[
            rule("allow", "file_write", "path_prefix", "c:\\ws", rid="r_allow"),
            rule("ask", "file_write", "path_prefix", "c:\\ws", rid="r_ask"),
        ])
        d = eng.decide(act("file_write", targets=("c:\\ws\\out.txt",)), 1)
        self.assertEqual(d.result, "ask")
        self.assertEqual(d.rule_id, "r_ask")

    def test_deny_still_beats_both_ask_and_allow(self):
        eng = engine(rules=[
            rule("allow", "exec", "exact_command", "do it", rid="r_allow"),
            rule("ask", "exec", "exact_command", "do it", rid="r_ask"),
            rule("deny", "exec", "exact_command", "do it", rid="r_deny"),
        ])
        d = eng.decide(act("exec", command="do it"), 1)
        self.assertEqual(d.result, "deny")
        self.assertEqual(d.rule_id, "r_deny")

    def test_allow_still_wins_when_no_ask_or_deny_matches(self):
        # Precedence change must not regress the plain allow path: an allow with no competing ask/deny
        # still allows.
        eng = engine(rules=[rule("allow", "exec", "exact_command", "do it", rid="r_allow")])
        d = eng.decide(act("exec", command="do it"), 1)
        self.assertEqual(d.result, "allow")
        self.assertEqual(d.rule_id, "r_allow")

    def test_suppress_allow_still_blocks_allow_under_new_order(self):
        # A stale non-mutating action with a matching allow rule (and no ask/deny) must still degrade to
        # ask -- the allow lattice stays suppressed regardless of the ask-before-allow reordering.
        eng = engine(rules=[rule("allow", "file_read", "path_prefix", "c:\\ok", rid="r_read")])
        d = eng.decide(act("file_read", targets=("c:\\ok\\f",), epoch=0), 1)
        self.assertEqual(d.result, "ask")

    def test_disabled_rule_is_ignored(self):
        eng = engine(rules=[rule("allow", "exec", "exact_command", "risky", enabled=False)])
        d = eng.decide(act("exec", command="risky"), 1)
        self.assertEqual(d.result, "ask")  # disabled -> unmatched -> default ask

    def test_engine_scoped_rule_matches_only_its_engine(self):
        # Distinct threads per engine (a thread belongs to one engine; the dedupe key is
        # (thread, epoch, normal-form), so same-thread cross-engine would collide by design).
        eng = engine(rules=[rule("allow", "exec", "exact_command", "cmd x", engine="codex", rid="r_codex")])
        d_codex = eng.decide(act("exec", command="cmd x", engine="codex", thread="codex-thread"), 1)
        self.assertEqual(d_codex.result, "allow")
        d_claude = eng.decide(act("exec", command="cmd x", engine="claude", thread="claude-thread"), 1)
        self.assertEqual(d_claude.result, "ask")  # engine mismatch -> rule does not apply

    def test_null_engine_rule_matches_any_engine(self):
        eng = engine(rules=[rule("allow", "exec", "exact_command", "cmd y", engine=None)])
        self.assertEqual(eng.decide(act("exec", command="cmd y", engine="codex", thread="ct"), 1).result, "allow")
        self.assertEqual(eng.decide(act("exec", command="cmd y", engine="claude", thread="lt"), 1).result, "allow")

    def test_path_prefix_allow_never_allows_an_exec_command(self):
        # A path_prefix allow rule must NOT widen an opaque shell command (only exact_command can).
        eng = engine(rules=[rule("allow", "exec", "path_prefix", "c:\\workspace")])
        d = eng.decide(act("exec", command="do c:\\workspace\\thing"), 1)
        self.assertEqual(d.result, "ask")  # not allowed via path_prefix

    def test_path_prefix_allow_allows_a_file_write_target(self):
        eng = engine(rules=[rule("allow", "file_write", "path_prefix", "c:\\workspace", rid="r_ws")])
        d = eng.decide(act("file_write", targets=("c:\\workspace\\out.txt",)), 1)
        self.assertEqual(d.result, "allow")
        self.assertEqual(d.rule_id, "r_ws")

    def test_verb_any_rule_matches_every_verb(self):
        eng = engine(rules=[rule("deny", "any", "path_prefix", "c:\\nogo", rid="r_any")])
        self.assertEqual(eng.decide(act("file_read", targets=("c:\\nogo\\x",)), 1).result, "deny")
        self.assertEqual(eng.decide(act("file_write", targets=("c:\\nogo\\y",)), 1).result, "deny")

class StaleEpochTestPart1:
    def test_mutating_verbs_deny_off_stale_epoch(self):
        eng = engine()
        for verb, kwargs in (
            ("file_write", {"targets": ("c:\\ok\\f",)}),
            ("git", {"targets": ("commit",)}),
            ("exec", {"command": "echo hi"}),
            ("spawn", {"command": "run tool"}),
            ("net", {"targets": ("https://example.com",)}),
        ):
            d = eng.decide(act(verb, epoch=0, **kwargs), 1)  # actor epoch 0 != current 1
            self.assertEqual(d.result, "deny", verb)
            self.assertEqual(d.invariant_id, P.INV_STALE_EPOCH, verb)

    def test_non_mutating_stale_asks_never_allows(self):
        eng = engine(rules=[rule("allow", "file_read", "path_prefix", "c:\\ok", rid="r_read")])
        # Even with a matching allow rule, a stale non-mutating action degrades to ask (never allow).
        d = eng.decide(act("file_read", targets=("c:\\ok\\f",), epoch=0), 1)
        self.assertEqual(d.result, "ask")
