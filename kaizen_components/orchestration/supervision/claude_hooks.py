"""SupervisorClaudeHooksPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    HOOK_SHIM_REL,
    KaizenDenied,
    Mapping,
    json,
    os,
    secrets,
    shutil,
    subprocess,
    sys,
)


class SupervisorClaudeHooksPart:
    def _hook_shim_command(self, mode: str) -> str:
        """The hook command line written into settings.local.json. Uses THIS interpreter + the
        repo-relative shim path so the entry is portable and self-locating (the shim adds the repo root
        to sys.path itself)."""
        shim = self.repo_root.joinpath(*HOOK_SHIM_REL)
        return f'"{sys.executable}" "{shim}" --mode {mode} --event'

    @staticmethod
    def _claude_observe_disclosure() -> dict[str, Any]:
        return {
            "capture_scope": "partial_lifecycle_only",
            "surface_attribution": "unavailable",
            "transient_reasoning_capture": "unavailable",
            "excluded_events": {
                "Setup": "bootstrap can run before the capture plane exists",
                "FileChanged": "a matcher defines a literal watch list and cannot safely mean every file",
                "WorktreeCreate": "registration replaces Claude's default worktree creation",
            },
        }

    def _desired_hooks_block(self, mode: str) -> dict[str, Any]:
        """Return the passive lifecycle set plus the two existing policy gates."""
        from .. import hooked

        base = self._hook_shim_command(mode)
        def entry(event: str) -> dict[str, Any]:
            value: dict[str, Any] = {
                "hooks": [{
                    "type": "command",
                    "command": f"{base} {event}",
                    "timeout": 300,
                }],
            }
            if event not in hooked.NO_MATCHER_EVENTS:
                value["matcher"] = "*"
            return value
        return {event: [entry(event)] for event in hooked.HOOK_EVENTS}

    def _is_git_tracked(self, path: Path) -> bool:
        """Prove tracked or untracked; refuse mutation when git cannot establish either state."""
        git = shutil.which("git")
        if not git:
            raise KaizenDenied(
                "DENIED_HOOKS_TRACKING_UNPROVEN",
                {"required_action": "make git available before changing local hook settings"},
                exit_code=2,
            )
        try:
            rel = path.resolve().relative_to(self.workspace_root.resolve())
        except ValueError as error:
            raise KaizenDenied(
                "DENIED_HOOKS_TRACKING_UNPROVEN",
                {
                    "path": str(path),
                    "required_action": "hook settings must resolve inside the workspace before mutation",
                },
                exit_code=2,
            ) from error
        try:
            proc = subprocess.run(
                [git, "ls-files", "--error-unmatch", "--", str(rel)],
                cwd=str(self.workspace_root), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=15,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise KaizenDenied(
                "DENIED_HOOKS_TRACKING_UNPROVEN",
                {"required_action": "restore bounded git status checks before changing hook settings"},
                exit_code=2,
            ) from error
        if proc.returncode == 0:
            return True
        if proc.returncode == 1:
            return False
        raise KaizenDenied(
            "DENIED_HOOKS_TRACKING_UNPROVEN",
            {
                "git_exit_code": proc.returncode,
                "required_action": "repair the workspace git state before changing hook settings",
            },
            exit_code=2,
        )

    def _tracking_verification(self, path: Path) -> dict[str, Any]:
        """Return read-only tracking state without treating an unknown proof as a verify failure."""

        try:
            tracked = self._is_git_tracked(path)
        except KaizenDenied as denied:
            if denied.code != "DENIED_HOOKS_TRACKING_UNPROVEN":
                raise
            return {
                "tracked": None,
                "tracking_state": "unknown",
                "tracking_code": denied.code,
            }
        return {
            "tracked": tracked,
            "tracking_state": "tracked" if tracked else "untracked",
            "tracking_code": "TRACKING_PROVEN",
        }

    def _load_settings(self, path: Path) -> dict[str, Any]:
        """Load settings strictly so install/remove never rewrite malformed user configuration."""
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as error:
            raise KaizenDenied(
                "DENIED_HOOKS_SETTINGS_MALFORMED",
                {
                    "path": str(path),
                    "required_action": "repair .claude/settings.local.json before changing Agent Kaizen hooks",
                },
                exit_code=2,
            ) from error
        if not isinstance(data, dict):
            raise KaizenDenied(
                "DENIED_HOOKS_SETTINGS_MALFORMED",
                {
                    "path": str(path),
                    "required_action": ".claude/settings.local.json must contain one JSON object",
                },
                exit_code=2,
            )
        hooks = data.get("hooks")
        if hooks is not None and not isinstance(hooks, dict):
            raise KaizenDenied(
                "DENIED_HOOKS_SETTINGS_MALFORMED",
                {
                    "path": str(path),
                    "required_action": ".claude/settings.local.json hooks must contain one JSON object",
                },
                exit_code=2,
            )
        if isinstance(hooks, dict):
            from .. import hooked

            malformed = [
                event for event in hooked.HOOK_EVENTS
                if event in hooks and not isinstance(hooks[event], list)
            ]
            if malformed:
                raise KaizenDenied(
                    "DENIED_HOOKS_SETTINGS_MALFORMED",
                    {
                        "path": str(path),
                        "events": malformed,
                        "required_action": "repair non-list Claude hook event entries before install/remove",
                    },
                    exit_code=2,
                )
        return data

    def _owned_hook_mode(self, event: str, entry: Any) -> str | None:
        """Identify Agent Kaizen ownership only by the exact current shim command and arguments."""

        if not isinstance(entry, Mapping):
            return None
        handlers = entry.get("hooks")
        if not isinstance(handlers, list) or len(handlers) != 1 or not isinstance(handlers[0], Mapping):
            return None
        handler = handlers[0]
        if handler.get("type") != "command":
            return None
        command = handler.get("command")
        from .. import hooked

        for mode in hooked.MODES:
            if command == f"{self._hook_shim_command(mode)} {event}":
                return mode
        return None

    def _hooks_current_match_desired(self, settings: dict[str, Any], desired: dict[str, Any]) -> bool:
        """Warm-check exact command-owned entries while ignoring unrelated user hooks."""
        hooks = settings.get("hooks")
        if not isinstance(hooks, dict):
            return False
        for event, want in desired.items():
            entries = hooks.get(event)
            if not isinstance(entries, list):
                return False
            ours = [entry for entry in entries if self._owned_hook_mode(event, entry) is not None]
            if ours != want:
                return False
        return True

    def _marker_owned_mode(self, settings: dict[str, Any]) -> str | None:
        """Return one consistent mode from exact current shim command ownership."""
        from .. import hooked

        hooks = settings.get("hooks")
        if not isinstance(hooks, dict):
            return None
        modes: set[str] = set()
        marker_seen = False
        for event in hooked.HOOK_EVENTS:
            entries = hooks.get(event)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                mode = self._owned_hook_mode(event, entry)
                if mode is None:
                    continue
                marker_seen = True
                modes.add(mode)
        return next(iter(modes)) if marker_seen and len(modes) == 1 else None

    @staticmethod
    def _write_settings_atomic(path: Path, settings: dict[str, Any]) -> None:
        """Write newline-normalized JSON to an exclusive same-directory temp, fsync it, and atomically os.replace the workspace-local settings file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(settings, indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

    def _hooks_install(self, args: dict[str, Any]) -> dict[str, Any]:
        """Install (idempotent, validate-and-skip-warm). REFUSES if settings.local.json is git-tracked
        (never writes a committed file). On a WARM re-run whose hooks already match, does NO write and
        reports skipped=True. Otherwise replaces only exact command-owned Agent Kaizen entries."""
        from ..modes import parse_session_mode

        # The session_mode gate: install only makes sense in a hooked session. `mode` here is the
        # governor enforcement mode (strict/observe); the session_mode 'hooked' is the record-plane mode.
        mode = str(args.get("mode") or "hooked-strict")
        if mode not in ("hooked-strict", "hooked-observe"):
            return {"status": "DENIED", "code": "DENIED_HOOKS_MODE_INVALID",
                    "required_action": "mode must be hooked-strict|hooked-observe"}
        _ = parse_session_mode("hooked")  # assert the reserved session mode parses (M0 seam)

        path = self._claude_settings_path()
        if self._is_git_tracked(path):
            return {"status": "DENIED", "code": "DENIED_HOOKS_SETTINGS_TRACKED",
                    "path": str(path),
                    "required_action": ".claude/settings.local.json is git-tracked; untrack it (it must stay local/uncommitted) before installing governor hooks"}

        desired = self._desired_hooks_block(mode)
        settings = self._load_settings(path)
        if path.is_file() and self._hooks_current_match_desired(settings, desired):
            # Warm re-run: already correct. Do no work (idempotent skip-warm).
            return {
                "status": "OK", "installed": True, "skipped": True, "mode": mode,
                "path": str(path), **self._claude_observe_disclosure(),
            }

        hooks = settings.get("hooks")
        if not isinstance(hooks, dict):
            hooks = {}
        # Replace only exact command-owned entries; unrelated hooks retain their order and content.
        for event, block in desired.items():
            entries = hooks.get(event)
            kept = (
                [entry for entry in entries
                 if self._owned_hook_mode(event, entry) is None]
                if isinstance(entries, list) else []
            )
            hooks[event] = kept + block
        settings["hooks"] = hooks
        if self._claude_settings_path() != path:
            raise KaizenDenied(
                "DENIED_HOOKS_SETTINGS_PATH",
                {"required_action": "hook settings path changed before write"},
                exit_code=2,
            )
        self._write_settings_atomic(path, settings)
        self.log(f"hooks installed (mode={mode}) -> {path}")
        return {
            "status": "OK", "installed": True, "skipped": False, "mode": mode,
            "path": str(path), **self._claude_observe_disclosure(),
        }

    def _hooks_verify(self) -> dict[str, Any]:
        """Report exact command-owned state, tracking proof, and shim presence."""
        from .. import hooked

        path = self._claude_settings_path()
        settings = self._load_settings(path)
        hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
        owned = {}
        for event in hooked.HOOK_EVENTS:
            entries = hooks.get(event) if isinstance(hooks, dict) else None
            owned[event] = bool(
                isinstance(entries, list)
                and any(self._owned_hook_mode(event, entry) is not None for entry in entries)
            )
        mode = self._marker_owned_mode(settings)
        desired = self._desired_hooks_block(mode) if mode else {}
        events_current = {}
        for event in hooked.HOOK_EVENTS:
            entries = hooks.get(event) if isinstance(hooks, dict) else None
            ours = (
                [entry for entry in entries
                 if self._owned_hook_mode(event, entry) is not None]
                if isinstance(entries, list) else []
            )
            events_current[event] = bool(mode and ours == desired.get(event))
        installed = all(events_current.values())
        shim = self.repo_root.joinpath(*HOOK_SHIM_REL)
        return {
            "status": "OK",
            "installed": installed,
            "events": events_current,
            "markers": owned,
            "mode": mode,
            "stale": any(owned.values()) and not installed,
            "path": str(path),
            "exists": path.is_file(),
            "shim_present": shim.is_file(),
            **self._tracking_verification(path),
            **self._claude_observe_disclosure(),
        }

    def _hooks_remove(self) -> dict[str, Any]:
        """Remove only exact command-owned hook entries and preserve every unrelated user value."""
        from .. import hooked

        path = self._claude_settings_path()
        if not path.is_file():
            return {"status": "OK", "removed": False, "reason": "no settings.local.json", "path": str(path)}
        if self._is_git_tracked(path):
            return {"status": "DENIED", "code": "DENIED_HOOKS_SETTINGS_TRACKED",
                    "path": str(path),
                    "required_action": ".claude/settings.local.json is git-tracked; untrack it before the governor edits it"}
        settings = self._load_settings(path)
        hooks = settings.get("hooks")
        if not isinstance(hooks, dict):
            return {"status": "OK", "removed": False, "reason": "no hooks block", "path": str(path)}
        removed_any = False
        for event in hooked.HOOK_EVENTS:
            entries = hooks.get(event)
            if not isinstance(entries, list):
                continue
            kept = [entry for entry in entries if self._owned_hook_mode(event, entry) is None]
            if len(kept) != len(entries):
                removed_any = True
            if kept:
                hooks[event] = kept
            else:
                hooks.pop(event, None)
        if not hooks:
            settings.pop("hooks", None)
        else:
            settings["hooks"] = hooks
        if self._claude_settings_path() != path:
            raise KaizenDenied(
                "DENIED_HOOKS_SETTINGS_PATH",
                {"required_action": "hook settings path changed before write"},
                exit_code=2,
            )
        self._write_settings_atomic(path, settings)
        self.log(f"hooks removed -> {path} (removed_any={removed_any})")
        return {"status": "OK", "removed": removed_any, "path": str(path)}

    def _hooks_decide(self, args: dict[str, Any]) -> dict[str, Any]:
        """Route a live hook payload (the shim's loopback call) through the policy engine. PreToolUse ⇒
        build a RequestedAction and return the Decision fields; UserPromptSubmit ⇒ run the @-ref/prompt
        guard and return {block, reason}. Fails CLOSED-friendly: no policy engine ⇒ DENIED_POLICY_NOT_LOADED
        (the shim treats that as unreachable and blocks in strict). The epoch passed to decide is the
        payload's epoch when present, else 0 (the daemon holds no per-session epoch fence off-fleet).

        Legacy in-process callers retain best-effort ledger enrichment. Exact-byte shim callers require
        provider-I/O commit before a successful policy response."""
        from .. import hooked

        payload = args.get("payload")
        if not isinstance(payload, dict):
            return {"status": "DENIED", "code": "DENIED_HOOKS_PAYLOAD_REQUIRED",
                    "required_action": "hooks/decide needs a payload object"}
        hook_event_name = str(args.get("hook_event_name") or payload.get("hook_event_name") or "")
        if hook_event_name not in hooked.DECISION_EVENTS:
            return {"status": "DENIED", "code": "DENIED_HOOK_EVENT_INVALID",
                    "hook_event_name": hook_event_name,
                    "required_action": "hooks/decide accepts PreToolUse|UserPromptSubmit"}
        try:
            attested = self._attest_precommitted_hook(
                args,
                payload,
                provider="claude",
                transport_id="claude-hook",
                capture_kinds=hooked.OBSERVE_CAPTURE_KINDS,
                gap_reason="claude_hook_partial_shared_unattributed",
            )
            hook_exact = None if attested is not None else self._hook_exact_payload(args, payload)
        except KaizenDenied as denied:
            return denied.payload()
        if self.policy is None:
            return {
                "status": "DENIED",
                "code": "DENIED_POLICY_NOT_LOADED",
                "capture_recorded": attested is not None,
                "required_action": "the daemon has no policy engine loaded",
            }
        try:
            epoch = int(payload.get("epoch"))
        except (TypeError, ValueError):
            epoch = 0
        if hook_event_name == hooked.USER_PROMPT_SUBMIT:
            cwd = payload.get("cwd")
            block, reason = hooked.guard_prompt(
                str(payload.get("prompt") or ""), engine=self.policy, cwd=str(cwd) if cwd else None
            )
            response = {"status": "OK", "hook_event_name": hook_event_name, "block": block, "reason": reason}
        else:
            # Default to the PreToolUse path (the perm-relevant gate).
            action = hooked.action_from_pretooluse(payload, engine="claude", epoch=epoch)
            decision = self.policy.decide(action, current_epoch=epoch)
            response = {
                "status": "OK",
                "hook_event_name": hook_event_name or hooked.PRE_TOOL_USE,
                "result": decision.result,
                "reason": decision.reason,
                "dedupe_key": decision.dedupe_key,
                "rule_id": decision.rule_id,
                "invariant_id": decision.invariant_id,
            }
        if attested is not None:
            capture, ack = attested
            try:
                self._record_observed_policy_point(
                    str(ack["agent_run_id"]),
                    payload,
                    response,
                    source_event_id=f"claude-policy-{self._hook_digest(capture['occurrence_ingress_event_id'])}",
                )
            except Exception as error:  # noqa: BLE001 -- exact capture is already authoritative
                self.log(f"hook policy enrichment failed: {type(error).__name__}")
            response["capture_recorded"] = True
            return response
        capture = (
            self._record_hook_decision(payload, response)
            if hook_exact is None
            else self._record_hook_decision(payload, response, hook_exact=hook_exact)
        )
        if hook_exact is not None:
            response["capture_recorded"] = capture.get("recorded") is True
        return response

