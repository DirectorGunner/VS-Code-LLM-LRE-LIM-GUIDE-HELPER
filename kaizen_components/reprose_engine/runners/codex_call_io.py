"""Hold exact Codex call files through execution, evidence retention, and cleanup."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Iterator
from uuid import uuid4

from kaizen_components.paths import shown_error
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.monitor.controller_publication_guard import GuardedDirectory
from codex_answer import AnswerEvidence
from codex_file_handles import CONTROL_FLOW, close_owned, create_call_file, same_object
from codex_windows_cleanup import WindowsRuntimeCleanupError, delete_owned_child


@dataclass(frozen=True, slots=True)
class CodexCallWorkspace:
    """Keep provider paths bound to the exact objects this call created."""

    directory: GuardedDirectory
    prompt_path: Path
    schema_path: Path
    answer_path: Path
    prompt_stream: BinaryIO
    answer_stream: BinaryIO
    answer_stat: object

    @contextmanager
    def prompt_reader(self) -> Iterator[BinaryIO]:
        self.directory.revalidated_identity()
        self.prompt_stream.seek(0)
        yield self.prompt_stream

    def answer_evidence(self, *, max_bytes: int) -> AnswerEvidence:
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native

        observed = None
        try:
            self.directory.revalidated_identity()
            before = native.binary_handle_stat(self.answer_stream)
            observed = before.st_size
            current = self.directory.entry_stat(self.answer_path.name)
            if not same_object(before, self.answer_stat) or not same_object(before, current):
                raise ControllerError("Codex answer no longer names the reserved file")
            if observed > max_bytes:
                return None, "oversized", f"final answer exceeds {max_bytes} bytes", observed, "stat-snapshot"
            self.answer_stream.seek(0)
            raw = self.answer_stream.read(max_bytes + 1)
            after = native.binary_handle_stat(self.answer_stream)
            if not native.matches_file_snapshot(after, before) or len(raw) != before.st_size:
                raise ControllerError("Codex answer changed while reading")
            if len(raw) > max_bytes:
                return None, "oversized", f"final answer exceeds {max_bytes} bytes", len(raw), "read-lower-bound"
            return raw, "retained", "", len(raw), "retained"
        except (ControllerError, OSError, RuntimeError) as error:
            return None, "unreadable", shown_error(error), observed, "stat-snapshot" if observed is not None else "unavailable"


def _close_files(files: list[BinaryIO], primary: BaseException | None) -> None:
    pending = primary
    for stream in reversed(files):
        try:
            close_owned(stream.close, pending)
        except BaseException as close:
            pending = close
    if pending is not None and pending is not primary:
        raise pending


@contextmanager
def held_codex_call(
    temporary: GuardedDirectory, *, prompt: str, schema: str
) -> Iterator[CodexCallWorkspace]:
    """Release each call directory after its exact answer/failure evidence is consumed."""

    temporary.revalidated_identity()
    if temporary._windows_handle is None:
        raise ControllerError("DENIED_CODEX_RUNTIME_ISOLATION: call paths require Windows no-delete leases")
    name = f"call-{uuid4().hex}"
    try:
        temporary.entry_stat(name)
    except FileNotFoundError:
        pass
    else:
        raise ControllerError("Codex call container already exists")
    expected = None
    primary = None
    try:
        with temporary.ensure_subdirectory(name) as directory:
            expected = temporary.entry_stat(name)
            files = []
            try:
                parent = directory._windows_handle
                assert parent is not None  # a child of a held Windows directory holds its own handle
                prompt_stream, _ = create_call_file(parent, "prompt.txt", prompt.encode("utf-8"))
                files.append(prompt_stream)
                schema_stream, _ = create_call_file(parent, "schema.json", schema.encode("ascii"))
                files.append(schema_stream)
                answer_stream, answer_stat = create_call_file(parent, "answer.json", b"", writable=True)
                files.append(answer_stream)
                yield CodexCallWorkspace(
                    directory, directory.path / "prompt.txt", directory.path / "schema.json",
                    directory.path / "answer.json", prompt_stream, answer_stream, answer_stat,
                )
                directory.revalidated_identity()
            except BaseException as error:
                primary = error
                raise
            finally:
                _close_files(files, primary)
    except BaseException as error:
        primary = error
        raise
    finally:
        if expected is not None and not getattr(primary, "cleanup_unproven", False):
            try:
                delete_owned_child(temporary._windows_handle, name, expected)
                temporary.revalidated_identity()
            except BaseException as cleanup:
                selected = primary if isinstance(primary, CONTROL_FLOW) else cleanup
                if isinstance(selected, CONTROL_FLOW):
                    setattr(selected, "cleanup_unproven", True)
                    selected.add_note(f"Codex call cleanup failed at {temporary.path / name}: {shown_error(cleanup)}")
                    raise selected
                raise WindowsRuntimeCleanupError(
                    f"Codex call cleanup failed at {temporary.path / name}: {shown_error(cleanup)}"
                ) from (primary if primary is not None else cleanup)


__all__ = ("CodexCallWorkspace", "held_codex_call")
