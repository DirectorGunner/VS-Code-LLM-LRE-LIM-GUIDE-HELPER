"""Recovery drill matrix case mixins -- CODEX R-04's thirteen cases (plan task 2.4).

Composed into ``tests/test_db_backup.py``, which is already owned by ``SLOW_MODULES``
(``tests/lane_manifest.py:111``). Kept in a subpackage because ``lane_manifest.root_test_modules``
globs ``tests/test_*.py`` at the root only (``lane_manifest.py:186-188``), so nothing here can be
swept into the manifest's unclassified-module check and no shared registry has to be edited.
"""
