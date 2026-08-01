"""Verified database restore: K4's read-only planning half and its apply half (plan tasks 2.2, 2.3).

Kept out of ``database_lifecycle`` on purpose. Importing that package runs
``queries_and_integrity`` and then ``db_support``, whose module scope calls ``ensure_runtime_dirs()``
-- which creates directories in the LIVE data plane and rebinds process-global ``TEMP``. Restore
planning has to be exercisable in process against a throwaway tree, so every module here imports
only side-effect-free leaves at module scope, every entry point takes its roots as arguments, and
the one reach back into ``database_lifecycle`` -- the rescue snapshot -- is deferred to call time.
"""

from . import apply, backup_root, planning, process_absence, rescue, staging, verification

__all__ = ["apply", "backup_root", "planning", "process_absence", "rescue", "staging",
           "verification"]
