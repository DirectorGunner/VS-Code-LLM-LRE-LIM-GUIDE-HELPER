"""Proof cases for plan task 5.3 — the shard-side maintenance watermark.

A subpackage rather than a root ``tests/test_*.py`` module because ``tests/lane_manifest.py`` is a
shared registry that validates at import: an unregistered root module would break every lane run.
``tests/test_code_vectors_scope.py`` (core lane) composes these cases the same way it already
composes ``tests/paged_enumeration_cases`` and ``tests/vector_atomicity_cases``.
"""
