"""Windows pyturso closed-connection handle reproduction, the acceptance criterion for P-04 (task 9.3).

``probe`` holds the deterministic experiments and a standalone verdict readout; ``qualification`` holds the
mountable ``...Part`` mixins. The lane registry never sees a subpackage, so this mounts into a registered root
module rather than adding one (``tests/lane_manifest.py:222-224`` raises on an unclassified root test module).

The host is ``tests/test_workspace_path_authority.py`` in the ``platform`` lane, which is the only lane CI
runs on Windows (``.github/workflows/tests.yml:38-40``) and therefore the only place this criterion can
execute rather than skip.
"""
