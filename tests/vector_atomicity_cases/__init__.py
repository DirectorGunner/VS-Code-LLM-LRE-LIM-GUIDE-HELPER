"""Crash drills for code-vector shard writes (plan task 3.7).

A subpackage rather than a root ``tests/test_*.py`` module because ``tests/lane_manifest.py`` is a
shared registry owned by the orchestrator and validates at import: an unregistered root module
breaks every lane for every concurrent agent. ``tests/recovery_drill_cases/`` set the precedent.
The drills are composed into an already-registered core-lane module.
"""
