"""Verified database restore: K4's read-only planning half and its apply half (plan tasks 2.2, 2.3).

Kept out of ``database_lifecycle`` so restore planning remains independently exercisable against a
throwaway tree. Every module here imports side-effect-free leaves at module scope, every entry point
takes its roots as arguments, and the rescue snapshot dependency is deferred to its write boundary.
"""

from . import apply, backup_root, planning, process_absence, rescue, staging, verification

__all__ = ["apply", "backup_root", "planning", "process_absence", "rescue", "staging",
           "verification"]
