"""Case bodies for the K1 scan's funnel lifecycle (plan task 3.3).

A subpackage, not a root ``test_*.py``: root modules are lane-owned by ``tests/lane_manifest.py``,
which globs the root only. The mixin here is bound to ``unittest.TestCase`` in ``tests/test_schema``
so it runs in the ``core`` lane, matching the ``tests/integrity_cases`` split task 3.1 already used
there. The real-daemon half of this task's proof lives in ``tests/test_vector_funnel_lifecycle``
(``slow``), because it needs a spawned process.
"""
