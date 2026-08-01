"""Proof modules for plan task 6.1 — the funnel's typed read operations (ARC-064).

A subpackage rather than a root ``tests/test_*.py`` module because ``tests/lane_manifest.py`` is a
shared registry that validates at import: an unregistered root module breaks every lane for every
concurrent agent. ``tests/test_code_vectors_scope.py`` composes these so they run in the core lane.
"""
