"""Paged shard-id enumeration proofs (plan task 3.6).

A subpackage rather than a root ``test_*.py`` module because ``tests/lane_manifest.py`` is a shared
registry that validates at import: an unregistered root module breaks every lane for every caller.
The classes here are bound into already-registered root modules — the transport-level bound into
``tests/test_loopback_transport`` (platform), the end-to-end enumeration into
``tests/test_code_vectors_scope`` (core).
"""
