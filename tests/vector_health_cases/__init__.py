"""Task 3.8 cases: the derived-vector plane on the daemon status surface.

A subpackage rather than a root ``tests/test_*.py`` because ``tests/lane_manifest.py`` is
orchestrator-owned and validates at import: an unregistered root module fails every lane for every
concurrently running agent. ``root_test_modules()`` globs root ``test_*.py`` only, so these cases are
mounted on an already-registered ``core`` module instead (``tests/test_model_io.py``), following the
pattern ``tests/integrity_cases/`` and ``tests/integrity_recheck_cases/`` established.
"""
