"""Proof cases for plan task 7.1 — the Q12 no-start status projection table.

A subpackage rather than a root ``tests/test_*.py`` module because ``tests/lane_manifest.py`` is a
shared registry that validates at import: an unregistered root module breaks every lane for every
agent. These cases are mounted into already-registered core modules instead.
"""
