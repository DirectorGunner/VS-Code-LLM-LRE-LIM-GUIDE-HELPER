"""Schema-difference classification cases, bound to ``tests/test_schema`` (plan task 3.9).

A subpackage rather than a root ``tests/test_*.py`` module: ``tests/lane_manifest.py`` globs root test
modules only and raises on any it does not own, so a new root module would break every lane for every
concurrent agent. ``tests/recovery_drill_cases/`` established the pattern in Stage 2.
"""
