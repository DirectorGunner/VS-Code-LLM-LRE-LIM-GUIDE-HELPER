"""Own one controller-call scratch directory through provider and file cleanup."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
from uuid import uuid4

from kaizen_components.paths import shown_error
from ..monitor.contained_io import same_identity
from ..monitor.controller_publication_guard import held_directory_guard
from .controller_decisions import ControllerDecisionError


@contextmanager
def call_workspace(root: Path, *, delete_windows_child):
    """Remove only this call's guarded scratch after provider absence is established."""
    name = "controller-" + uuid4().hex
    with held_directory_guard(root, ()) as campaign:
        with campaign.ensure_subdirectory("process") as process:
            with process.ensure_subdirectory("scratch") as parent:
                expected = None
                primary = None
                try:
                    with parent.ensure_subdirectory(name) as scratch:
                        expected = parent.entry_stat(name)
                        yield scratch.path
                except BaseException as exc:
                    primary = exc
                    raise
                finally:
                    if expected is not None and not getattr(primary, "cleanup_unproven", False):
                        try:
                            parent.revalidated_identity()
                            if parent._windows_handle is not None:
                                delete_windows_child(parent._windows_handle, name, expected)
                            else:
                                current = parent.entry_stat(name)
                                if not same_identity(current, expected):
                                    raise ControllerDecisionError("controller scratch identity changed")
                                os.rmdir(name, dir_fd=parent._directory_fd)
                            try:
                                parent.entry_stat(name)
                            except FileNotFoundError:
                                pass
                            else:
                                raise ControllerDecisionError("controller scratch remains after cleanup")
                        except BaseException as cleanup:
                            error = ControllerDecisionError(f"controller scratch cleanup is unproven: {shown_error(cleanup)}")
                            setattr(error, "cleanup_unproven", True)
                            if primary is not None:
                                error.add_note(f"controller also failed: {type(primary).__name__}: {primary}")
                            if isinstance(primary, (KeyboardInterrupt, SystemExit)):
                                setattr(primary, "cleanup_unproven", True)
                                primary.add_note(str(error))
                                raise primary
                            raise error from cleanup
