"""Plan task 7.2 — the routine Q12 status read answers from the control projection, never a funnel.

A subpackage rather than a root ``tests/test_*.py`` module: ``tests/lane_manifest.py`` is a shared
registry that validates at import, so an unregistered root module would break every lane run for
every concurrent agent. These cases are mounted on ``tests/test_code_vectors_scope.py`` (core).
"""
