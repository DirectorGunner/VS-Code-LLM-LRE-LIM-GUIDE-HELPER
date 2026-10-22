# Durable directory-link escape fixture

One shared harmless file lives at `$DEVROOT/test/file_symlink_escape/test_outside_repo.md`. Each checkout uses `tests/fixtures/file_symlink_escape/OUTSIDE`, an ignored directory link to `$DEVROOT/test/file_symlink_escape`. Windows uses a directory junction; Linux/macOS uses a directory symlink. The tested path is `OUTSIDE/test_outside_repo.md`. Both objects persist between test runs. Other repositories can link to the same shared directory.

Run the explicit setup command once from the repository root. It creates only missing objects, validates existing objects without rewriting them, and refuses conflicting content or link targets.

```powershell
$env:PYTHONIOENCODING = 'utf-8'
& "$env:DEVROOT/Python/venvs/kaizen/Scripts/python.exe" setup/provision-test-fixtures.py
```

```sh
PYTHONIOENCODING=utf-8 "$DEVROOT/Python/venvs/kaizen/bin/python" setup/provision-test-fixtures.py
```

Add `--check` to validate without creating objects. Setup runs with ordinary permissions. It does not invoke UAC or change Developer Mode, privileges, PATH or trust settings. Subsequent tests only consume the existing directory link.

`tests.records.test_design_specs.DurableFileBoundaryChecks` calls the production file-admission routine and verifies rejection before any file-content read through the linked parent. It needs no database, temporary file, temporary link or cleanup. If setup has not provisioned either object, the test reports a skip with the setup command; incorrect existing objects fail. The separate metadata classification test in `tests.knowledge_graph.test_inputs.ReparseClassification` needs no filesystem fixture. This fixture establishes directory-link containment coverage; it does not exercise an actual Windows file symbolic link.
