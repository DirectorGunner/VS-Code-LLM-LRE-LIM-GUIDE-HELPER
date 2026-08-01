"""Case bodies for the partitioned integrity report's descriptor contract.

A subpackage, not a root ``test_*.py``: root modules are lane-owned by ``tests/lane_manifest.py``,
which globs the root only. The mixins here are bound to ``unittest.TestCase`` in ``tests/test_schema``
so they run in the ``core`` lane, matching the ``tests/db_recovery`` split already used there.
"""
