"""Static test mixins for installer_windows_repairs."""

from __future__ import annotations

from tests.installer_repairs.support import (
    _function_body,
    re,
)
class InstallerRepairStaticTestPart2:

    def test_master_configuration_is_written_inline_to_the_extension_contract(self) -> None:
        # The retired setup\project_mode.py plan/apply ceremony is inlined: the master descriptor is
        # written natively as exactly {version:1, masterProject:"$DEVROOT/<forward-slash relative>"}
        # to <DEVROOT>\agent-kaizen-setup\kaizen-extension.json via Write-Utf8IfChanged, no Python.
        writer = _function_body(self.payload, "Write-AkMasterConfiguration")
        self.assertRegex(writer, r"version\s*=\s*1\b")  # JSON NUMBER, not a quoted string
        self.assertIn("'$DEVROOT/'", writer)  # unexpanded literal token
        self.assertIn("Join-Path $script:DevRoot 'agent-kaizen-setup\\kaizen-extension.json'", writer)
        self.assertIn("Write-Utf8IfChanged", writer)
        self.assertIn(".Replace('\\', '/')", writer)  # forward-slash relative tail
        # No Python, no plan/apply hash ceremony inside the inline writer.
        for banned in ("Invoke-AkLoggedPython", "plan_sha256", "--confirm-plan", "Assert-ExternalAllowed"):
            self.assertNotIn(banned, writer, banned)
        # Both call sites use the inline writer with the master repo as the master.
        step_workspace = _function_body(self.payload, "Step-Workspace")
        self.assertIn("Write-AkMasterConfiguration -Master $script:RepoPath", step_workspace)
        duplication = _function_body(self.payload, "Invoke-AkDuplication")
        self.assertIn("Write-AkMasterConfiguration -Master $src", duplication)

    def test_duplication_places_the_extension_natively_by_link_or_identity_renamed_copy(self) -> None:
        # Native placement classifies ownership, stages copied bytes, quarantines the moved link, and commits with an exclusive same-parent rename.
        place = _function_body(self.payload, "Place-AkExtension")
        self.assertIn("New-AkLink -Target $srcExt -LinkPath $dstExt", place)
        self.assertIn("New-AkExtensionCopyStage", place)
        self.assertGreaterEqual(place.count("Resolve-AkDuplicationPlan"), 2)
        self.assertIn("Commit-AkExtensionStage", place)
        self.assertIn("Move-AkExtensionLinkToQuarantine", place)
        self.assertIn("retained inactive exact master link", place)
        self.assertNotIn("Move-Item", place)
        self.assertNotIn("Remove-AkExactLink", self.payload)
        self.assertNotIn("Remove-AkExtensionLinkQuarantine", self.payload)
        self.assertIn("RECOVERY REQUIRED", place)
        stage = _function_body(self.payload, "New-AkExtensionCopyStage")
        self.assertIn("$pkg.publisher = $publisher", stage)
        self.assertIn("$pkg.name = $name", stage)
        self.assertIn("$pkg.displayName = $DisplayName", stage)
        self.assertRegex(stage, r"ConvertTo-Json\s+-Depth\s+100")
        self.assertRegex(stage, r"'\.git'.*'__pycache__'.*'node_modules'.*'out'")
        self.assertIn("'*.vsix'", stage)
        copy_line = next(
            (line for line in stage.splitlines() if "Copy-Item" in line and "$SourceExtension '*'" in line),
            "",
        )
        self.assertTrue(copy_line, "New-AkExtensionCopyStage copy line not found")
        self.assertIn("Copy-Item -Path (Join-Path $SourceExtension '*')", copy_line)
        self.assertNotIn("Copy-Item -LiteralPath", copy_line)
        self.assertRegex(
            stage,
            r"Get-ChildItem -LiteralPath \$stage -Recurse -Force -Directory[^\n]*\$excludes -contains \$_\.Name",
        )
        resolver = _function_body(self.payload, "Resolve-AkDuplicationPlan")
        self.assertIn("DENY_COPY_TO_LINK", resolver)
        self.assertIn("Copied extension display name collides", resolver)
        self.assertIn("Copied extension ID collides", resolver)
        self.assertIn("Get-ChildItem -LiteralPath $devRoot -Directory", resolver)
        commit = _function_body(self.payload, "Commit-AkExtensionStage")
        self.assertIn("[IO.Directory]::Move($Stage, $Destination)", commit)
        quarantine = _function_body(self.payload, "Move-AkExtensionLinkToQuarantine")
        self.assertLess(quarantine.index("[IO.Directory]::Move($fullLink, $quarantine)"), quarantine.index("Test-AkExactLink -LinkPath $quarantine"))
        self.assertNotIn(".Delete()", quarantine)
        discovery = _function_body(self.payload, "Get-AkExistingProject")
        self.assertIn("Get-ChildItem -LiteralPath $script:DevRoot -Directory -Force", discovery)
        self.assertIn("Multiple eligible Agent Kaizen master projects", discovery)
        # No .agent-kaizen-project.json marker is written (nothing reads it).
        self.assertNotIn(".agent-kaizen-project.json", self.payload)
        # Duplication calls native placement, not the retired plan/apply helper.
        duplication = _function_body(self.payload, "Invoke-AkDuplication")
        self.assertIn("Place-AkExtension -Master $src -Target $tgt", duplication)

    def test_step_repo_reuse_skip_has_no_project_mode_helper_dependency(self) -> None:
        # The .cmd no longer depends on any repo file, so the stale-tree warning that probed
        # setup\project_mode.py is gone; the no-update reuse branch skips without a repo-file check.
        step_repo = _function_body(self.payload, "Step-Repo")
        reuse = step_repo.index("if (-not $UpdateExisting -and -not $Ref) {")
        skip = step_repo.index("Set-AkStepSkipped", reuse)
        reuse_block = step_repo[reuse:skip]
        self.assertNotIn("project_mode.py", reuse_block)
        self.assertNotIn("predates this installer", reuse_block)
        self.assertNotIn("Invoke-Native", reuse_block)

    def test_previously_leaking_native_validation_call_sites_consume_the_return_value(self) -> None:
        # D5: Invoke-AkStep runs bodies via `& $Body`, so an unconsumed Invoke-Native return-string
        # leaks into the step's output stream. The two proven leaks (Python and venv validation) and
        # every other non-piped call site now pipe the return to Out-Null. Every `Invoke-Native
        # -FilePath` line that is not assigned/piped-elsewhere must end with `| Out-Null`.
        python_step = _function_body(self.payload, "Ensure-Python")
        self.assertRegex(
            python_step,
            r"Invoke-Native -FilePath \$python -ArgumentList @\('-c', 'import sys,venv;[^\n]*\|\s*Out-Null",
        )
        venv_step = _function_body(self.payload, "Step-Venv")
        self.assertRegex(
            venv_step,
            r"Invoke-Native -FilePath \$script:VenvPython -ArgumentList @\('-c', 'import sys; print\(sys\.executable\)'\)[^\n]*\|\s*Out-Null",
        )
        # Sweep the whole payload: an `Invoke-Native -FilePath ...` statement leaves its return
        # unconsumed unless it pipes anywhere or is captured by an assignment (`$x = Invoke-Native
        # ...`). Every call site must consume the return; there are no allowances.
        leaking: list[str] = []
        for line in self.payload.splitlines():
            stripped = line.strip()
            if not stripped.startswith("Invoke-Native -FilePath"):
                continue
            if "|" in line or re.match(r"\$[A-Za-z_][A-Za-z0-9_]*\s*=", stripped):
                continue
            leaking.append(stripped)
        self.assertEqual(
            leaking,
            [],
            "Invoke-Native return values leak into the step output stream (must pipe to Out-Null or "
            f"be assigned): {leaking}",
        )
