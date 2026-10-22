"""Bounded ToolGateway implementation fragment."""

from __future__ import annotations

from typing import Any, Sequence, TYPE_CHECKING

from kaizen_components.json_text import json_text
from kaizen_components.language_text import word
from ..tool_gateway_support import (
    LIST_FILES,
    LIST_MAX_DEPTH,
    LIST_MAX_ENTRIES,
    LIST_MAX_SCANNED,
    PROCESS_DEFAULT_TIMEOUT_MS,
    PROCESS_MAX_ARGS,
    PROCESS_MAX_ARG_BYTES,
    PROCESS_MAX_COMMAND_BYTES,
    PROCESS_MAX_OUTPUT_BYTES,
    PROCESS_MAX_TIMEOUT_MS,
    RUN_PROCESS,
    SEARCH_MAX_FILES,
    SEARCH_MAX_FILE_BYTES,
    SEARCH_MAX_PREVIEW_CODEPOINTS,
    SEARCH_MAX_QUERY_BYTES,
    SEARCH_MAX_RESULTS,
    SEARCH_MAX_TOTAL_BYTES,
    SEARCH_TEXT,
    STRUCTURED_OUTPUT_MAX_BYTES,
    Mapping,
    Path,
    ToolGatewayError,
    _BoundedOutput,
    _REGEX_TIMEOUT_SECONDS,
    _REGEX_WORKER,
    children,
    deque,
    fnmatch,
    json,
    os,
    policy,
    re,
    subprocess,
    sys,
    threading,
    ToolContext,
)

if TYPE_CHECKING:
    from kaizen_components.orchestration.tool_gateway_shared import ToolGatewayShared
else:
    ToolGatewayShared = object


class ToolGatewaySearchProcessPart(ToolGatewayShared):

    def _walk(self, root: Path, *, max_depth: int, scan_limit: int) -> tuple[list[Path], bool]:
        pending = deque([(root, 0)])
        found: list[Path] = []
        scanned = 0
        truncated = False
        while pending:
            directory, depth = pending.popleft()
            try:
                entries = sorted(directory.iterdir(), key=lambda item: (item.name.casefold(), item.name))
            except OSError:
                raise ToolGatewayError("DENIED_TOOL_READ_FAILED") from None
            for entry in entries:
                scanned += 1
                if scanned > scan_limit:
                    truncated = True
                    return found, truncated
                if self._is_reparse(entry):
                    raise ToolGatewayError("DENIED_TOOL_PATH_REPARSE")
                found.append(entry)
                if entry.is_dir() and depth < max_depth:
                    pending.append((entry, depth + 1))
        return found, truncated

    def _list_files(self, raw_args: Any, context: ToolContext) -> dict[str, Any]:
        args = self._mapping(raw_args)
        self._exact_keys(args, {"path", "glob", "max_depth", "max_entries"})
        relative, target = self._path(args.get("path", "."))
        if not target.is_dir():
            raise ToolGatewayError("DENIED_TOOL_PATH_INVALID")
        self._decision(self._action(context, "file_read", targets=(relative,), tool=LIST_FILES), context)
        max_depth = self._bounded_int(args.get("max_depth"), LIST_MAX_DEPTH, 0, LIST_MAX_DEPTH)
        max_entries = self._bounded_int(args.get("max_entries"), LIST_MAX_ENTRIES, 1, LIST_MAX_ENTRIES)
        pattern = args.get("glob")
        if pattern is not None and (not isinstance(pattern, str) or not pattern or len(pattern) > 1_024):
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        paths, scan_truncated = self._walk(target, max_depth=max_depth, scan_limit=LIST_MAX_SCANNED)
        entries: list[dict[str, Any]] = []
        for item in paths:
            item_relative = item.relative_to(self.workspace_root).as_posix()
            if pattern is not None and not fnmatch.fnmatchcase(item_relative, pattern):
                continue
            entry: dict[str, Any] = {"path": item_relative, "type": "directory" if item.is_dir() else "file"}
            if item.is_file():
                try:
                    entry["bytes"] = item.stat().st_size
                except OSError:
                    raise ToolGatewayError("DENIED_TOOL_READ_FAILED") from None
            entries.append(entry)
        entries.sort(key=lambda item: (str(item["path"]).casefold(), str(item["path"])))
        selected, output_truncated = self._bounded_items(entries, max_entries)
        truncated = scan_truncated or output_truncated
        return {"path": relative, "entries": selected, "truncated": truncated}

    def _search_text(self, raw_args: Any, context: ToolContext) -> dict[str, Any]:
        args = self._mapping(raw_args)
        self._exact_keys(
            args,
            {"query", "path", "mode", "glob", "case_sensitive", "max_results"},
            {"query"},
        )
        query = args["query"]
        if not isinstance(query, str) or not query or len(query.encode("utf-8")) > SEARCH_MAX_QUERY_BYTES:
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        mode = args.get("mode", "literal")
        case_sensitive = args.get("case_sensitive", False)
        if mode not in ("literal", "regex") or not isinstance(case_sensitive, bool):
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            expression = re.compile(re.escape(query) if mode == "literal" else query, flags)
        except re.error:
            raise ToolGatewayError("DENIED_TOOL_REGEX_INVALID") from None
        relative, target = self._path(args.get("path", "."))
        if not (target.is_dir() or target.is_file()):
            raise ToolGatewayError("DENIED_TOOL_PATH_INVALID")
        self._decision(self._action(context, "file_read", targets=(relative,), tool=SEARCH_TEXT), context)
        maximum = self._bounded_int(args.get("max_results"), SEARCH_MAX_RESULTS, 1, SEARCH_MAX_RESULTS)
        pattern = args.get("glob")
        if pattern is not None and (not isinstance(pattern, str) or not pattern or len(pattern) > 1_024):
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        if target.is_file():
            candidates, walk_truncated = [target], False
        else:
            walked, walk_truncated = self._walk(
                target, max_depth=LIST_MAX_DEPTH, scan_limit=LIST_MAX_SCANNED,
            )
            candidates = [item for item in walked if item.is_file()]
        candidates_with_paths = [
            (candidate, candidate.relative_to(self.workspace_root).as_posix())
            for candidate in candidates
        ]
        candidates_with_paths.sort(key=lambda item: (item[1].casefold(), item[1]))
        results: list[dict[str, Any]] = []
        bytes_scanned = 0
        files_scanned = 0
        skipped_binary = 0
        skipped_oversize = 0
        truncated = walk_truncated
        regex_documents: list[dict[str, str]] = []
        for candidate, rel in candidates_with_paths:
            if files_scanned >= SEARCH_MAX_FILES or len(results) >= maximum:
                truncated = True
                break
            if pattern is not None and not fnmatch.fnmatchcase(rel, pattern):
                continue
            try:
                size = candidate.stat().st_size
            except OSError:
                raise ToolGatewayError("DENIED_TOOL_READ_FAILED") from None
            if size > SEARCH_MAX_FILE_BYTES or bytes_scanned + size > SEARCH_MAX_TOTAL_BYTES:
                skipped_oversize += 1
                truncated = True
                continue
            try:
                content = candidate.read_bytes()
                text = self._text(content)
            except ToolGatewayError as error:
                if error.code != "DENIED_TOOL_BINARY":
                    raise
                skipped_binary += 1
                continue
            except OSError:
                raise ToolGatewayError("DENIED_TOOL_READ_FAILED") from None
            files_scanned += 1
            bytes_scanned += len(content)
            if mode == "regex":
                regex_documents.append({"path": rel, "text": text})
                continue
            for line_number, line in enumerate(text.splitlines(), start=1):
                match = expression.search(line)
                if match is None:
                    continue
                preview = line[:SEARCH_MAX_PREVIEW_CODEPOINTS]
                results.append({
                    "path": rel,
                    "line": line_number,
                    "column": match.start() + 1,
                    "preview": preview,
                })
                if len(results) >= maximum:
                    truncated = True
                    break
        if mode == "regex":
            results, regex_truncated = self._isolated_regex_search(
                query, case_sensitive=case_sensitive, documents=regex_documents, maximum=maximum,
            )
            truncated = truncated or regex_truncated
        selected, output_truncated = self._bounded_items(results, maximum)
        return {
            "path": relative,
            "mode": mode,
            "matches": selected,
            "truncated": truncated or output_truncated,
            "files_scanned": files_scanned,
            "bytes_scanned": bytes_scanned,
            "skipped_binary": skipped_binary,
            "skipped_oversize": skipped_oversize,
        }

    def _isolated_regex_search(
        self,
        query: str,
        *,
        case_sensitive: bool,
        documents: Sequence[Mapping[str, str]],
        maximum: int,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Security-critical isolation boundary: runs the user regex in a fresh `-I` isolated Python child with scrubbed env, DEVNULL stderr, bounded timeout; fail-closed on non-proven termination (DENIED_WORKSPACE_RECOVERY_REQUIRED), cancellation, timeout, nonzero exit, oversized/invalid JSON, or off-schema match rows. Returns validated (path,line,column,preview) rows + truncated flag."""
        payload = json_text({
                "query": query,
                "case_sensitive": case_sensitive,
                "documents": list(documents),
                "maximum": maximum,
            }, separators=(",", ":"))
        try:
            child = self._spawner(
                [sys.executable, "-I", "-c", _REGEX_WORKER],
                cwd=str(self.workspace_root),
                env=self._prepare_process_env(),
                stdin=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            raise ToolGatewayError(
                "ERROR_TOOL_REGEX_RUNTIME",
                fatal=True,
                status="ERROR",
                required_action=word('runtime.orchestration.required_action.stop_turn_inspect_isolated'),
            ) from None
        active = self._register_process(child)
        termination_proven = True
        timed_out = False
        stdout = ""
        try:
            stdout, _stderr = child.process.communicate(input=payload, timeout=_REGEX_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                child.kill_tree()
            except Exception:
                termination_proven = False
        except Exception:
            termination_proven = child.poll() is not None
        finally:
            if child.poll() is not None:
                try:
                    child.release()
                except Exception:
                    termination_proven = False
            else:
                termination_proven = False
            if termination_proven:
                self._close_process_streams(child)
            self._complete_process(active, termination_proven=termination_proven)
        if not termination_proven:
            raise ToolGatewayError(
                "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                fatal=True,
                required_action=word('runtime.orchestration.required_action.stop_turn_isolated_regex'),
            )
        if active.canceled.is_set():
            raise ToolGatewayError(
                "DENIED_TOOL_PROCESS_CANCELED",
                fatal=True,
                required_action=word('runtime.orchestration.required_action.stop_turn_tool_cancellation'),
            )
        if timed_out:
            raise ToolGatewayError(
                "DENIED_TOOL_REGEX_TIMEOUT",
                required_action=word('runtime.orchestration.required_action.use_literal_mode_simpler'),
            )
        if child.process.returncode != 0 or len(str(stdout).encode("utf-8")) > STRUCTURED_OUTPUT_MAX_BYTES * 2:
            raise ToolGatewayError("DENIED_TOOL_REGEX_INVALID")
        try:
            decoded = json.loads(str(stdout))
        except (TypeError, ValueError):
            raise ToolGatewayError("DENIED_TOOL_REGEX_INVALID") from None
        if not isinstance(decoded, Mapping) or not isinstance(decoded.get("matches"), list) \
                or not isinstance(decoded.get("truncated"), bool):
            raise ToolGatewayError("DENIED_TOOL_REGEX_INVALID")
        matches: list[dict[str, Any]] = []
        for item in decoded["matches"]:
            if not isinstance(item, Mapping) or set(item) != {"path", "line", "column", "preview"}:
                raise ToolGatewayError("DENIED_TOOL_REGEX_INVALID")
            if not isinstance(item["path"], str) or not isinstance(item["preview"], str) \
                    or not isinstance(item["line"], int) or not isinstance(item["column"], int):
                raise ToolGatewayError("DENIED_TOOL_REGEX_INVALID")
            matches.append(dict(item))
        return matches, bool(decoded["truncated"])

    # -- direct argv process ---------------------------------------------------------------

    def _prepare_process_env(self) -> dict[str, str]:
        """Create the private runtime directory beneath the data root and return the scrubbed child environment."""
        runtime = self.data_root / "runtime" / "orchestration" / "tool-runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        keep = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SystemDrive")
        base = {key: os.environ[key] for key in keep if key in os.environ}
        runtime_text = str(runtime)
        base.update({
            "HOME": runtime_text,
            "USERPROFILE": runtime_text,
            "APPDATA": runtime_text,
            "LOCALAPPDATA": runtime_text,
            "TEMP": runtime_text,
            "TMP": runtime_text,
            "TMPDIR": runtime_text,
            "SQLITE_TMPDIR": runtime_text,
            "XDG_CACHE_HOME": runtime_text,
            "PYTHONPYCACHEPREFIX": str(runtime / "pycache"),
            "NPM_CONFIG_CACHE": str(runtime / "npm-cache"),
            "NODE_REPL_HISTORY": str(runtime / "node_repl_history"),
        })
        return children.compose_child_env(base)

    def _run_process(self, raw_args: Any, context: ToolContext) -> dict[str, Any]:
        args = self._mapping(raw_args)
        self._exact_keys(args, {"executable", "argv", "cwd", "timeout_ms"}, {"executable"})
        executable = args["executable"]
        if not isinstance(executable, str) or not executable or "\x00" in executable \
                or len(executable.encode("utf-8")) > PROCESS_MAX_ARG_BYTES:
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        argv = args.get("argv", [])
        if not isinstance(argv, list) or len(argv) > PROCESS_MAX_ARGS \
                or any(not isinstance(item, str) or "\x00" in item
                       or len(item.encode("utf-8")) > PROCESS_MAX_ARG_BYTES for item in argv):
            raise ToolGatewayError("DENIED_TOOL_INPUT_INVALID")
        command = [executable, *argv]
        command_text = subprocess.list2cmdline(command)
        if len(command_text.encode("utf-8")) > PROCESS_MAX_COMMAND_BYTES:
            raise ToolGatewayError("DENIED_TOOL_TOO_LARGE")
        relative_cwd, cwd = self._path(args.get("cwd", "."))
        if not cwd.is_dir():
            raise ToolGatewayError("DENIED_TOOL_PATH_INVALID")
        timeout_ms = self._bounded_int(
            args.get("timeout_ms"), PROCESS_DEFAULT_TIMEOUT_MS, 1_000, PROCESS_MAX_TIMEOUT_MS,
        )
        action = self._action(
            context,
            "exec",
            targets=(relative_cwd,),
            command=command_text,
            tool=RUN_PROCESS,
        )
        decision = self._decision(action, context)
        if decision.result == policy.ASK:
            outcome = self._broker({
                "correlation_id": decision.correlation_hash,
                "request_type": "tool_approval",
                "summary": f"Run {Path(executable).name}",
                "body": {"tool": RUN_PROCESS, "executable": executable, "argv": list(argv),
                         "cwd": relative_cwd, "timeout_ms": timeout_ms},
            })
            self._broker_denial(outcome)
        self._mutation_denial(action)
        try:
            child = self._spawner(command, cwd=str(cwd), env=self._prepare_process_env())
        except Exception:
            raise ToolGatewayError(
                "ERROR_TOOL_PROCESS_SPAWN",
                fatal=True,
                status="ERROR",
                required_action=word('runtime.orchestration.required_action.stop_turn_inspect_process'),
            ) from None
        active = self._register_process(child)
        output = _BoundedOutput(PROCESS_MAX_OUTPUT_BYTES)
        drainers = [
            threading.Thread(
                target=output.drain,
                args=(child.process.stdout, "stdout"),
                name=f"kaizen-tool-stdout-{child.pid}",
                daemon=True,
            ),
            threading.Thread(
                target=output.drain,
                args=(child.process.stderr, "stderr"),
                name=f"kaizen-tool-stderr-{child.pid}",
                daemon=True,
            ),
        ]
        for drainer in drainers:
            drainer.start()
        timed_out = False
        termination_proven = True
        try:
            child.process.wait(timeout=timeout_ms / 1000.0)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                child.kill_tree()
            except Exception:
                termination_proven = False
        finally:
            if child.poll() is not None:
                try:
                    child.release()
                except Exception:
                    termination_proven = False
            else:
                termination_proven = False
            if termination_proven:
                for drainer in drainers:
                    drainer.join(timeout=1.0)
                if any(drainer.is_alive() for drainer in drainers):
                    termination_proven = False
                else:
                    self._close_process_streams(child)
            self._complete_process(active, termination_proven=termination_proven)
        if active.canceled.is_set():
            raise ToolGatewayError(
                "DENIED_TOOL_PROCESS_CANCELED" if termination_proven
                else "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                fatal=True,
                required_action=word('runtime.orchestration.required_action.stop_turn_governed_process'),
                details={"effects_unknown": True, "timed_out": False},
            )
        if timed_out or not termination_proven:
            raise ToolGatewayError(
                "DENIED_TOOL_PROCESS_TIMEOUT" if timed_out and termination_proven
                else "DENIED_WORKSPACE_RECOVERY_REQUIRED",
                fatal=True,
                required_action=word('runtime.orchestration.required_action.stop_turn_process_timed'),
                details={"effects_unknown": True, "timed_out": timed_out},
            )
        if output.failed:
            raise ToolGatewayError(
                "ERROR_TOOL_PROCESS_IO",
                fatal=True,
                status="ERROR",
                required_action=word('runtime.orchestration.required_action.stop_turn_inspect_process_output'),
                details={"effects_unknown": True, "timed_out": False},
            )
        exit_code = child.process.returncode
        return {
            "exit_code": int(exit_code) if isinstance(exit_code, int) else -1,
            "stdout": output.text("stdout"),
            "stderr": output.text("stderr"),
            "timed_out": False,
            "truncated": output.truncated,
            "effects_unknown": True,
            "policy_decision": decision.result,
        }

    # -- whole-request proposals -----------------------------------------------------------

