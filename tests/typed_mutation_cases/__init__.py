"""Plan task 6.2's proof: every funnel MUTATION is a typed operation, and nothing carries SQL.

A subpackage rather than a root ``tests/test_*.py`` module because ``tests/lane_manifest.py`` is a
shared orchestrator-owned registry that validates at import: an unregistered root test module breaks
every lane run for every concurrent agent. ``tests/test_code_vectors_scope.py`` mounts these parts
into the core lane, the same way it mounts the 6.1 read cases and the 3.7 atomicity drills.
"""
