"""SupervisorCodexHooksPart implementation fragment."""

from __future__ import annotations

from ..supervisor_core import (
    CLAUDE_LOCAL_SETTINGS_REL,
    CODEX_HOOK_SHIM_REL,
    CODEX_OBSERVE_HOOK_EVENTS,
    CODEX_PROJECT_HOOKS_REL,
    KaizenDenied,
    Mapping,
    json,
    sys,
)


class SupervisorCodexHooksPart:
    def repo_root_work_handoff_dir(self) -> Path:
        """The shadow-handoff patch-artifact directory under the runtime dir (gitignored)."""
        return self.runtime_dir / "handoff-artifacts"

    # --- M-CLAUDE (M5b) hooked-governor control ops -------------------------------------------

    def _handle_hooks(self, op: str, args: dict[str, Any]) -> dict[str, Any]:
        """Route a hooks/* loopback op. install/verify/remove manage the workspace .claude/
        settings.local.json; decide routes policy hooks; record ingests observed lifecycle hooks. Structured
        denials, never a traceback (a handler error must not kill the accept loop)."""
        try:
            provider = str(args.get("provider") or "claude")
            if provider not in ("claude", "codex"):
                return {
                    "status": "DENIED", "code": "DENIED_HOOKS_PROVIDER_INVALID",
                    "required_action": "provider must be claude|codex",
                }
            if op == "hooks/install":
                return self._codex_hooks_install() if provider == "codex" else self._hooks_install(args)
            if op == "hooks/verify":
                return self._codex_hooks_verify() if provider == "codex" else self._hooks_verify()
            if op == "hooks/remove":
                return self._codex_hooks_remove() if provider == "codex" else self._hooks_remove()
            if op == "hooks/decide":
                if provider == "codex":
                    return {
                        "status": "DENIED", "code": "DENIED_CODEX_OBSERVE_DECISION",
                        "required_action": "Codex Observe hooks record lifecycle only; use session/policy-check for governed decisions",
                    }
                return self._hooks_decide(args)
            if op == "hooks/record":
                return self._codex_hooks_record(args) if provider == "codex" else self._hooks_record(args)
        except KaizenDenied as denied:
            return denied.payload()
        except Exception as error:  # noqa: BLE001 -- a hooks op error must not kill the accept loop
            return {"status": "ERROR", "code": "ERROR_HOOKS_OP", "op": op, "message": str(error)}
        return {"status": "DENIED", "code": "DENIED_HOOKS_UNKNOWN_OP", "op": op,
                "required_action": "use hooks/install|hooks/verify|hooks/remove|hooks/decide|hooks/record"}

    def _claude_settings_path(self) -> Path:
        """Return a physically workspace-contained non-symlink local settings path."""

        root = self.workspace_root.resolve()
        path = self.workspace_root.joinpath(*CLAUDE_LOCAL_SETTINGS_REL)
        try:
            resolved = path.resolve(strict=False)
            resolved.relative_to(root)
        except (OSError, ValueError) as error:
            raise KaizenDenied(
                "DENIED_HOOKS_SETTINGS_PATH",
                {
                    "path": str(path),
                    "required_action": ".claude/settings.local.json must resolve inside the workspace",
                },
                exit_code=2,
            ) from error
        if path.is_symlink() or path.parent.is_symlink():
            raise KaizenDenied(
                "DENIED_HOOKS_SETTINGS_PATH",
                {
                    "path": str(path),
                    "required_action": "replace symlinked hook settings with a physical workspace-local file",
                },
                exit_code=2,
            )
        return path

    def _codex_hooks_path(self) -> Path:
        """Return a physically workspace-contained non-symlink project hook path."""

        root = self.workspace_root.resolve()
        path = self.workspace_root.joinpath(*CODEX_PROJECT_HOOKS_REL)
        try:
            resolved = path.resolve(strict=False)
            resolved.relative_to(root)
        except (OSError, ValueError) as error:
            raise KaizenDenied(
                "DENIED_CODEX_HOOKS_PATH",
                {
                    "path": str(path),
                    "required_action": ".codex/hooks.json must resolve inside the workspace root",
                },
                exit_code=2,
            ) from error
        if path.is_symlink() or path.parent.is_symlink():
            raise KaizenDenied(
                "DENIED_CODEX_HOOKS_PATH",
                {
                    "path": str(path),
                    "required_action": "replace symlinked Codex hooks with a physical workspace-local file",
                },
                exit_code=2,
            )
        return path

    def _codex_hook_shim_command(self) -> str:
        """Return the exact command whose shape identifies Agent Kaizen's neutral Observe handler."""

        shim = self.repo_root.joinpath(*CODEX_HOOK_SHIM_REL)
        return f'"{sys.executable}" "{shim}" --agent-kaizen-observe-v1'

    def _codex_observe_hook_group(self) -> dict[str, Any]:
        command = self._codex_hook_shim_command()
        return {
            "matcher": "*",
            "hooks": [{
                "type": "command",
                "command": command,
                "commandWindows": command,
                "timeout": 300,
                "statusMessage": "Recording Agent Kaizen Codex lifecycle",
            }],
        }

    def _codex_owned_hook_group(self, value: Any) -> bool:
        """Identify Agent Kaizen ownership by the exact neutral Observe command on both platforms."""

        if not isinstance(value, Mapping):
            return False
        handlers = value.get("hooks")
        if not isinstance(handlers, list) or len(handlers) != 1 \
                or not isinstance(handlers[0], Mapping):
            return False
        handler = handlers[0]
        command = self._codex_hook_shim_command()
        return handler.get("type") == "command" \
            and handler.get("command") == command \
            and handler.get("commandWindows") == command

    def _load_codex_hooks(self, path: Path) -> dict[str, Any]:
        """Load a project hooks file strictly so install/remove never overwrite malformed user config."""

        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise KaizenDenied(
                "DENIED_CODEX_HOOKS_MALFORMED",
                {
                    "path": str(path),
                    "required_action": "repair .codex/hooks.json before installing Agent Kaizen Observe hooks",
                },
                exit_code=2,
            ) from error
        if not isinstance(data, dict):
            raise KaizenDenied(
                "DENIED_CODEX_HOOKS_MALFORMED",
                {
                    "path": str(path),
                    "required_action": ".codex/hooks.json must contain one JSON object",
                },
                exit_code=2,
            )
        hooks = data.get("hooks")
        if hooks is not None and not isinstance(hooks, dict):
            raise KaizenDenied(
                "DENIED_CODEX_HOOKS_MALFORMED",
                {
                    "path": str(path),
                    "required_action": ".codex/hooks.json hooks must be one JSON object",
                },
                exit_code=2,
            )
        if isinstance(hooks, dict):
            malformed = [
                event for event in CODEX_OBSERVE_HOOK_EVENTS
                if event in hooks and not isinstance(hooks[event], list)
            ]
            if malformed:
                raise KaizenDenied(
                    "DENIED_CODEX_HOOKS_MALFORMED",
                    {
                        "path": str(path),
                        "events": malformed,
                        "required_action": "repair non-list Codex hook event entries before install/remove",
                    },
                    exit_code=2,
                )
        return data

    @staticmethod
    def _codex_trust_disclosure() -> dict[str, Any]:
        return {
            "trust_attested": False,
            "trust_state": "not_attested",
            "required_user_action": "Review and trust the project hook definitions with /hooks in Codex.",
        }

    def _codex_hooks_install(self) -> dict[str, Any]:
        """Merge neutral Observe commands without custom matcher fields or user-hook replacement."""

        path = self._codex_hooks_path()
        if self._is_git_tracked(path):
            return {
                "status": "DENIED", "code": "DENIED_CODEX_HOOKS_TRACKED",
                "path": str(path),
                "required_action": ".codex/hooks.json is git-tracked; untrack it before installing local Observe hooks",
            }
        settings = self._load_codex_hooks(path)
        hooks = settings.get("hooks")
        if not isinstance(hooks, dict):
            hooks = {}
        desired = self._codex_observe_hook_group()
        current = all(
            [
                entry for entry in hooks.get(event, [])
                if self._codex_owned_hook_group(entry)
            ] == [desired]
            for event in CODEX_OBSERVE_HOOK_EVENTS
        )
        if current:
            return {
                "status": "OK", "installed": True, "skipped": True, "path": str(path),
                "events": list(CODEX_OBSERVE_HOOK_EVENTS), **self._codex_trust_disclosure(),
            }
        for event in CODEX_OBSERVE_HOOK_EVENTS:
            entries = [
                entry for entry in hooks.get(event, [])
                if not self._codex_owned_hook_group(entry)
            ]
            hooks[event] = [*entries, desired]
        settings["hooks"] = hooks
        if self._codex_hooks_path() != path:
            raise KaizenDenied(
                "DENIED_CODEX_HOOKS_PATH",
                {"required_action": "Codex hooks path changed before write"},
                exit_code=2,
            )
        self._write_settings_atomic(path, settings)
        self.log(f"Codex Observe hooks configured -> {path}")
        return {
            "status": "OK", "installed": True, "skipped": False, "path": str(path),
            "events": list(CODEX_OBSERVE_HOOK_EVENTS), **self._codex_trust_disclosure(),
        }

    def _codex_hooks_verify(self) -> dict[str, Any]:
        """Verify only the exact Agent Kaizen handler shape; Codex trust remains intentionally unknown."""

        path = self._codex_hooks_path()
        settings = self._load_codex_hooks(path)
        hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
        desired = self._codex_observe_hook_group()
        events = {
            event: [
                entry for entry in hooks.get(event, [])
                if self._codex_owned_hook_group(entry)
            ] == [desired]
            for event in CODEX_OBSERVE_HOOK_EVENTS
        }
        shim = self.repo_root.joinpath(*CODEX_HOOK_SHIM_REL)
        return {
            "status": "OK",
            "installed": all(events.values()),
            "events": events,
            "path": str(path),
            "exists": path.is_file(),
            "shim_present": shim.is_file(),
            "capture_scope": "partial_lifecycle_only",
            "surface_attribution": "unavailable",
            **self._tracking_verification(path),
            **self._codex_trust_disclosure(),
        }

    def _codex_hooks_remove(self) -> dict[str, Any]:
        """Remove only exact Agent Kaizen Observe groups and preserve every other project hook."""

        path = self._codex_hooks_path()
        if not path.is_file():
            return {
                "status": "OK", "removed": False, "path": str(path),
                **self._codex_trust_disclosure(),
            }
        if self._is_git_tracked(path):
            return {
                "status": "DENIED", "code": "DENIED_CODEX_HOOKS_TRACKED",
                "path": str(path),
                "required_action": ".codex/hooks.json is git-tracked; untrack it before removing local Observe hooks",
            }
        settings = self._load_codex_hooks(path)
        hooks = settings.get("hooks")
        if not isinstance(hooks, dict):
            return {
                "status": "OK", "removed": False, "path": str(path),
                **self._codex_trust_disclosure(),
            }
        removed = False
        for event in CODEX_OBSERVE_HOOK_EVENTS:
            entries = hooks.get(event)
            if not isinstance(entries, list):
                continue
            kept = [entry for entry in entries if not self._codex_owned_hook_group(entry)]
            removed = removed or len(kept) != len(entries)
            if kept:
                hooks[event] = kept
            else:
                hooks.pop(event, None)
        if hooks:
            settings["hooks"] = hooks
        else:
            settings.pop("hooks", None)
        if self._codex_hooks_path() != path:
            raise KaizenDenied(
                "DENIED_CODEX_HOOKS_PATH",
                {"required_action": "Codex hooks path changed before write"},
                exit_code=2,
            )
        self._write_settings_atomic(path, settings)
        self.log(f"Codex Observe hooks removed -> {path} (removed={removed})")
        return {
            "status": "OK", "removed": removed, "path": str(path),
            **self._codex_trust_disclosure(),
        }

