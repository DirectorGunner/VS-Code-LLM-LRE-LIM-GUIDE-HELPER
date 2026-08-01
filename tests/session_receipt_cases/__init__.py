"""Plan task 7.3 test parts, mounted into already-registered core lane modules.

A subpackage rather than a root ``tests/test_*.py`` because ``tests/lane_manifest.py`` globs root test
modules only and validates at import: an unregistered root module would break every lane run for every
concurrent agent. The parts here are mounted by ``tests/test_schema.py`` and ``tests/test_session_reads.py``.
"""
