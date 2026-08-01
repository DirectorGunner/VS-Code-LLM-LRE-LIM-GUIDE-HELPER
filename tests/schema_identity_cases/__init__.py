"""Schema-identity cases, bound to ``tests/test_schema`` (plan task 4.1).

A subpackage rather than a root ``tests/test_*.py`` module: ``tests/lane_manifest.py`` globs root test
modules only and raises on any it does not own, so a new root module would break every lane for every
concurrent agent. ``tests/schema_difference_cases/`` established the pattern for this file in Stage 3.
"""
