"""Static test mixins for installer_windows_repairs."""

from __future__ import annotations

from tests.installer_repairs.support import (
    INSTALLER_COMMON,
    README,
    REQUIREMENTS,
    _function_body,
    _installer_text,
    _payload,
    launcher_text,
    re,
)
class InstallerRepairStaticTestPart1:
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = _installer_text()
        cls.payload = _payload(cls.text)

    def test_pyturso_distribution_uses_turso_import_package(self) -> None:
        requirements = REQUIREMENTS.read_text(encoding="utf-8")
        self.assertRegex(requirements, r"(?m)^pyturso==[^\s]+$")
        self.assertIn("import turso", self.payload)
        self.assertNotRegex(self.payload, r"['\"]import pyturso(?:[;\s'\"])")

    def test_dependency_readiness_checks_exact_metadata_and_runtime_imports(self) -> None:
        readiness = _function_body(self.payload, "Test-AkPythonDependenciesReady")
        self.assertIn("importlib.metadata", readiness)
        self.assertRegex(readiness, r"m\.version\(")
        self.assertIn("partition(chr(61)*2)", readiness)
        for import_name in ("nacl", "turso", "typing_extensions"):
            self.assertRegex(readiness, rf"\b{re.escape(import_name)}\b")

    def test_managed_git_and_gh_modes_are_separate_and_default_managed(self) -> None:
        self.assertRegex(
            self.payload,
            r"(?s)\[ValidateSet\(\s*'managed'\s*,\s*'external'\s*\)\]\s*"
            r"\[string\]\s*\$GitMode\s*=\s*'managed'",
        )
        self.assertRegex(
            self.payload,
            r"(?s)\[ValidateSet\(\s*'managed'\s*,\s*'external'\s*,\s*'skip'\s*\)\]\s*"
            r"\[string\]\s*\$GhMode\s*=\s*'managed'",
        )
        self.assertIn("[string] $GitPath", self.payload)
        self.assertIn("[string] $GhPath", self.payload)
        self.assertRegex(self.payload, r"Join-Path\s+\$script:DevRoot\s+'Git'")
        self.assertRegex(self.payload, r"Join-Path\s+\$script:DevRoot\s+'GitHubCLI'")
        self.assertIn("function Ensure-Gh", self.payload)
        self.assertRegex(self.payload, r"Invoke-Ak(?:Optional)?Step\s+-Id\s+'gh'.*?Ensure-Gh")
        self.assertIn("Test-AkManagedGitReady -Path $managed", _function_body(self.payload, "Resolve-GitExe"))
        self.assertIn("Test-AkManagedGhReady -Path $managed", _function_body(self.payload, "Ensure-Gh"))

    def test_managed_archives_validate_staged_executables_before_promotion(self) -> None:
        git_install = _function_body(self.payload, "Install-GitDirect")
        staged_git = git_install.index("$stagedGit = Join-Path $stage 'cmd\\git.exe'")
        validate_git = git_install.index("-FilePath $stagedGit", staged_git)
        promote_git = git_install.index(
            "Move-AkManagedRootIntoPlace -StagedRoot $stage -Destination $script:GitRoot",
            validate_git,
        )
        self.assertLess(staged_git, validate_git)
        self.assertLess(validate_git, promote_git)

        # The gh Windows zip layout varies by release, so the wrapper-directory-only staging
        # sequence was replaced with layout-agnostic resolution: probe the flat root, the
        # gh_<version>_windows_<arch> wrapper, then exactly one top-level dir under $stage whose
        # bin\gh.exe exists; every candidate is contained under $stage, and gh is validated at the
        # resolved $archiveRoot before Move-AkManagedRootIntoPlace promotes it.
        gh_install = _function_body(self.payload, "Ensure-Gh")
        # The old hardcoded wrapper-dir assignment must be gone; $archiveRoot is now resolved, not
        # composed as a fixed Join-Path.
        self.assertNotIn('$archiveRoot = Join-Path $stage ("gh_{0}_windows_{1}"', gh_install)

        expand = gh_install.index("Expand-Archive -LiteralPath $zip -DestinationPath $stage")
        # The wrapper directory is composed under $stage (containment) and $archiveRoot is resolved
        # AFTER extraction, initialized empty, then filled by layout probes.
        wrapper_root = gh_install.index(
            '$wrapperRoot = Join-Path $stage ("gh_{0}_windows_{1}"',
            expand,
        )
        resolve_start = gh_install.index("$archiveRoot = $null", wrapper_root)
        self.assertLess(expand, wrapper_root)
        self.assertLess(wrapper_root, resolve_start)

        # Flat layout: bin\gh.exe directly under $stage promotes $stage itself.
        flat_probe = gh_install.index(
            "if (Test-Path -LiteralPath (Join-Path $stage 'bin\\gh.exe') -PathType Leaf) {",
            resolve_start,
        )
        flat_assign = gh_install.index("$archiveRoot = $stage", flat_probe)
        # Wrapper layout: gh_<version>_windows_<arch>\bin\gh.exe promotes that wrapper dir, which is
        # itself Join-Path'd under $stage so the WorkRoot containment check still holds.
        wrapper_probe = gh_install.index(
            "(Join-Path $wrapperRoot 'bin\\gh.exe')",
            flat_assign,
        )
        wrapper_assign = gh_install.index("$archiveRoot = $wrapperRoot", wrapper_probe)
        # Fallback: exactly one top-level directory under $stage whose bin\gh.exe exists.
        single_dir_probe = gh_install.index(
            "Get-ChildItem -LiteralPath $stage -Directory",
            wrapper_assign,
        )
        single_dir_assign = gh_install.index(
            "if ($topDirs.Count -eq 1) { $archiveRoot = $topDirs[0].FullName }",
            single_dir_probe,
        )
        # An unrecognized layout throws an error that names $stage's top-level entries.
        unresolved = gh_install.index(
            "did not produce bin\\gh.exe in any recognized layout under $stage",
            single_dir_assign,
        )
        for earlier, later in (
            (resolve_start, flat_probe),
            (flat_probe, flat_assign),
            (flat_assign, wrapper_probe),
            (wrapper_probe, wrapper_assign),
            (wrapper_assign, single_dir_assign),
            (single_dir_assign, unresolved),
        ):
            self.assertLess(earlier, later)

        # gh is validated (staged --version + pinned-version acceptance) at the resolved archive
        # root BEFORE promotion, and the promoted root is exactly the resolved $archiveRoot.
        staged_gh = gh_install.index("$stagedGh = Join-Path $archiveRoot 'bin\\gh.exe'", unresolved)
        validate_gh = gh_install.index("-FilePath $stagedGh", staged_gh)
        version_gh = gh_install.index("Test-AkManagedGhReady -Path $stagedGh", validate_gh)
        promote_gh = gh_install.index(
            "Move-AkManagedRootIntoPlace -StagedRoot $archiveRoot -Destination $script:GhRoot",
            version_gh,
        )
        self.assertLess(unresolved, staged_gh)
        self.assertLess(staged_gh, validate_gh)
        self.assertLess(validate_gh, version_gh)
        self.assertLess(version_gh, promote_gh)

        promotion = _function_body(self.payload, "Move-AkManagedRootIntoPlace")
        self.assertIn("Test-AkPathUnder -Path $StagedRoot -Parent $script:WorkRoot", promotion)
        self.assertIn("Test-AkPathUnder -Path $Destination -Parent $script:DevRoot", promotion)
        backup = promotion.index("Move-Item -LiteralPath $Destination -Destination $backup")
        promote = promotion.index("Move-Item -LiteralPath $StagedRoot -Destination $Destination", backup)
        rollback = promotion.index("Move-Item -LiteralPath $backup -Destination $Destination", promote)
        self.assertLess(backup, promote)
        self.assertLess(promote, rollback)

    def test_downloads_validate_unique_partial_before_atomic_promotion(self) -> None:
        download = _function_body(self.payload, "Invoke-AkDownload")
        create_partial = download.index('"{0}.partial-{1}-{2}"')
        open_partial = download.index("[IO.FileMode]::CreateNew", create_partial)
        verify_partial = download.index("Test-AkDownloadedFile -Path $partial", open_partial)
        hash_partial = download.index("Assert-AkFileSha256 -Path $partial", verify_partial)
        promote = download.index("Move-Item -LiteralPath $partial -Destination $OutFile -Force", hash_partial)
        self.assertLess(create_partial, open_partial)
        self.assertLess(open_partial, verify_partial)
        self.assertLess(verify_partial, hash_partial)
        self.assertLess(hash_partial, promote)
        self.assertNotIn("[IO.File]::Open($OutFile", download)

    def test_final_state_records_complete_partial_and_failed_outcomes(self) -> None:
        state = _function_body(self.payload, "Save-AkState")
        self.assertIn("status = $script:FinalStatus", state)
        main = self.payload[self.payload.find("\n$akExitCode = 0"):]
        partial = main.index("$script:FinalStatus = 'PARTIAL'")
        complete = main.index("$script:FinalStatus = 'COMPLETE'", partial)
        save_after_outcome = main.index("Save-AkState", complete)
        failed = main.index("$script:FinalStatus = 'FAILED'", save_after_outcome)
        failed_save = main.index("Save-AkState", failed)
        self.assertLess(partial, complete)
        self.assertLess(complete, save_after_outcome)
        self.assertLess(failed, failed_save)

    def test_interactive_launcher_uses_one_marked_elevated_powershell_child(self) -> None:
        launcher, payload = launcher_text(), self.payload
        self.assertRegex(payload, r"\[switch\]\s*\$AkElevatedChild")
        elevation = payload[payload.index("$automationMode ="):payload.index("# -ProjectName")]
        self.assertRegex(
            elevation,
            r"if\s*\(\s*-not\s+\$automationMode\s+-and\s+-not\s+\$AkElevatedChild\s*\)",
        )
        self.assertIn("-AkElevatedChild", elevation)
        self.assertRegex(elevation, r"Start-Process\b.*?-Verb\s+RunAs\b.*?-Wait\s+-PassThru")
        self.assertRegex(elevation, r"exit\s+\$\w+\.ExitCode")
        self.assertIn("Administrator: Agent Kaizen Setup - Windows PowerShell", payload)

        inline_start = launcher.index("\n:RunInline")
        elevated_start = launcher.index("\n:RunElevated", inline_start)
        inline = launcher[inline_start:elevated_start]
        self.assertIn('powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%AK_PAYLOAD%"', inline)
        self.assertNotIn("RunAs", inline)
        self.assertLess(
            launcher.index('if "%AK_INLINE%"=="1" goto :RunInline'),
            launcher.index("goto :RunElevated"),
        )

    def test_intro_precedes_devroot_question_and_explains_tool_distinctions(self) -> None:
        introduction = _function_body(self.payload, "Write-AkIntroduction")
        introduction_call = self.payload.index("{ Write-AkIntroduction }")
        devroot_question = self.payload.index("$script:DevRoot = Resolve-AkDevRoot")
        self.assertLess(introduction_call, devroot_question)
        for term in ("Agent Kaizen", "DEVROOT", "managed"):
            self.assertIn(term, introduction)
        for term in ("GitHub CLI", "GitHub Desktop"):
            self.assertIn(term, self.payload)

    def test_optional_tools_use_keep_going_wrapper_and_partial_failure_exit(self) -> None:
        main = self.payload[self.payload.find("\n$akExitCode = 0"):]
        for step_id in ("dotnet", "cmake", "node", "claude-runtime", "vscode"):
            self.assertIn(f"Invoke-AkOptionalStep -Id '{step_id}'", main)
        self.assertIn("$script:OptionalFailures", self.payload)
        self.assertIn("PARTIAL", main)
        self.assertRegex(main, r"(?s)OptionalFailures[^\n]*Count\s*-gt\s*0.*?\$akExitCode\s*=\s*1")

    def test_skill_index_preview_uses_cross_version_actionless_shape(self) -> None:
        skills = _function_body(self.payload, "Invoke-AkSkillsInto")
        self.assertRegex(
            skills,
            r"@\(\$builder,\s*'index',\s*\$indexRoot,\s*'--mirror',\s*\$indexMirror\)",
        )
        self.assertNotRegex(skills, r"@\(\$builder,\s*'index',\s*'plan'")

    def test_dotnet_download_is_bound_to_repository_pinned_hash(self) -> None:
        self.assertRegex(
            self.payload,
            r"\$script:PinnedDotNetInstallScriptSha256\s*=\s*'[0-9a-fA-F]{64}'",
        )
        ensure_dotnet = _function_body(self.payload, "Ensure-DotNet")
        self.assertRegex(
            ensure_dotnet,
            r"-ExpectedSha256\s+\$script:PinnedDotNetInstallScriptSha256",
        )

    def test_console_native_job_runners_use_nonzero_missing_exit_sentinel(self) -> None:
        common = INSTALLER_COMMON.read_text(encoding="utf-8")
        bodies = (
            _function_body(self.payload, "Invoke-Native"),
            _function_body(common, "Invoke-AkNative"),
        )
        for body in bodies:
            with self.subTest(function=body.splitlines()[0]):
                self.assertNotRegex(body, r"\$null\s*-eq\s*\$ec\)\s*\{\s*\$ec\s*=\s*0")
                self.assertRegex(body, r"\$null\s*-eq\s*\$ec\)\s*\{\s*\$ec\s*=\s*9999")

    def test_installer_runner_waits_for_process_tree_and_reads_process_exit_code(self) -> None:
        installer = _function_body(self.payload, "Invoke-AkInstaller")
        self.assertRegex(installer, r"(?s)\$startParameters\s*=\s*@\{.*?Wait\s*=\s*\$true.*?PassThru\s*=\s*\$true")
        self.assertRegex(installer, r"Start-Process\s+@startParameters")
        self.assertRegex(installer, r"\$\w+\.ExitCode")
        for stale in ("Start-Job", "$LASTEXITCODE", "$exitFile", "SENTINEL EXIT CODE", "sidecar"):
            self.assertNotIn(stale, installer)
        self.assertIn("EXIT CODE:", installer)

    def test_self_extracting_installers_route_through_process_tree_runner_with_explicit_exit_handling(self) -> None:
        def assert_route(function_name: str, executable_variable: str) -> None:
            body = _function_body(self.payload, function_name)
            route = re.search(
                rf"\$(?P<exit>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*Invoke-AkInstaller\s+"
                rf"-FilePath\s+\${re.escape(executable_variable)}\b",
                body,
            )
            self.assertIsNotNone(route, f"{function_name} must assign the Invoke-AkInstaller exit code")
            exit_name = route.group("exit") if route else "missingExitCode"
            after = body[route.end():] if route else ""
            self.assertRegex(
                after,
                rf"(?s)if\s*\([^)]*\${re.escape(exit_name)}\b[^)]*\)",
                f"{function_name} must explicitly branch on the installer exit code",
            )
            self.assertNotRegex(body, rf"Invoke-Native\s+-FilePath\s+\${re.escape(executable_variable)}\b")

        assert_route("Install-GitDirect", "archive")
        git_install = _function_body(self.payload, "Install-GitDirect")
        self.assertRegex(git_install, r"(?s)if\s*\([^)]*\$[A-Za-z_][A-Za-z0-9_]*\s+-ne\s+0[^)]*\).*?throw")
        assert_route("Ensure-BuildTools", "bootstrapper")
        assert_route("Ensure-WindowsAppRuntime18", "installer")
        runtime_install = _function_body(self.payload, "Ensure-WindowsAppRuntime18")
        self.assertIn("if ($runtimeExitCode -notin @(0, 3010))", runtime_install)

    def test_shared_native_job_cleanup_is_guaranteed_by_finally(self) -> None:
        common = INSTALLER_COMMON.read_text(encoding="utf-8")
        native = _function_body(common, "Invoke-AkNative")
        finally_index = native.find("finally {")
        self.assertGreaterEqual(finally_index, 0, "Invoke-AkNative must clean its background job in finally")
        cleanup_body = native[finally_index:]
        self.assertIn("Stop-Job", cleanup_body)
        self.assertIn("Remove-Job", cleanup_body)
        self.assertRegex(cleanup_body, r"Remove-Item\s+-LiteralPath\s+\$exitFile")

    def test_warm_download_cache_writes_complete_validation_log_before_return(self) -> None:
        download = _function_body(self.payload, "Invoke-AkDownload")
        warm_start = download.index("if (-not $Force -and (Test-Path -LiteralPath $OutFile))")
        network_start = download.index("Assert-NetworkAllowed $Uri", warm_start)
        warm = download[warm_start:network_start]
        return_index = warm.rindex("return")
        for token in (
            "CACHE HIT: validated existing file",
            "RECEIVED BYTES:",
            "VERIFIED SHA256:",
        ):
            self.assertIn(token, warm)
            self.assertLess(warm.index(token), return_index)

    def test_download_progress_fallback_is_bounded(self) -> None:
        download = _function_body(self.payload, "Invoke-AkDownload")
        loop = download[download.index("while ($true)"):download.index("if (-not $NoProgressHeader -and -not $script:BannerEnabled)")]
        known_start = loop.index("if ($total -gt 0)")
        unknown_start = loop.index("\n                } else {", known_start)
        known = loop[known_start:unknown_start]
        unknown = loop[unknown_start:]
        self.assertRegex(
            known,
            r"(?s)(?:\$pct\s+-ne\s+\$[A-Za-z_][A-Za-z0-9_]*|\$[A-Za-z_][A-Za-z0-9_]*PctChanged).*?Write-Host\s+-NoNewline",
        )
        self.assertRegex(
            unknown,
            r"(?s)(?:TotalMilliseconds|\$[A-Za-z_][A-Za-z0-9_]*Ticks\s*-\s*\$[A-Za-z_][A-Za-z0-9_]*Ticks).*?-ge\s+\d+.*?Write-Host\s+-NoNewline",
        )

    def test_duplicate_live_plan_is_confirmed_before_devroot_mutation(self) -> None:
        main = self.payload[self.payload.find("\n$akExitCode = 0"):]
        resolve = main.index("Resolve-AkProjectMode")
        duplicate_branch = main.index("if ($script:DuplicateMode)", resolve)
        confirm = main.index("Confirm-AkInstallPlan", duplicate_branch)
        devroot_step = main.index("Invoke-AkStep -Id 'devroot'", confirm)
        self.assertLess(resolve, duplicate_branch)
        self.assertLess(duplicate_branch, confirm)
        self.assertLess(confirm, devroot_step)
        plan = _function_body(self.payload, "Show-AkPlan")
        self.assertIn("apply only after explicit confirmation", plan)
        self.assertNotIn("confirmed hash", plan)
        confirmation = _function_body(self.payload, "Confirm-AkInstallPlan")
        self.assertIn("Non-interactive duplication apply requires explicit -AssumeYes", confirmation)

    def test_generated_devshell_templates_do_not_hardcode_amd64(self) -> None:
        generated_artifact_functions = "\n".join(
            (
                _function_body(self.payload, "Write-AkWorkspaceArtifacts"),
                _function_body(self.payload, "Step-Workspace"),
            )
        )
        self.assertNotRegex(
            generated_artifact_functions,
            r"(?i)-Arch\s+amd64\s+-HostArch\s+amd64",
        )

    def test_generated_workspace_refreshes_terminal_process_path_without_persistence(self) -> None:
        start = self.payload.index("$WorkspaceJson = @'")
        end = self.payload.index("\n'@", start)
        workspace = self.payload[start:end]
        machine = "$akMachinePath=[Environment]::GetEnvironmentVariable('Path','Machine')"
        user = "$akUserPath=[Environment]::GetEnvironmentVariable('Path','User')"
        process = "$env:Path=(@($akMachinePath,$akUserPath)"
        for token in (machine, user, process):
            self.assertIn(token, workspace)
        self.assertNotIn("SetEnvironmentVariable('Path'", workspace)
        self.assertLess(workspace.index(process), workspace.index("__AK_DEVSHELL_PREFIX__"))
        self.assertLess(workspace.index(process), workspace.index("$pythonActivate="))

    def test_installer_bundle_has_no_installer_common_dependency(self) -> None:
        self.assertNotRegex(self.payload, r"(?i)installer-common\.ps1")

    def test_readme_quickstart_names_managed_portablegit_and_gh(self) -> None:
        readme = README.read_text(encoding="utf-8")
        start = readme.index("### Quickstart")
        end = readme.index("\n### ", start + 1)
        quickstart = readme[start:end]
        self.assertIn("managed PortableGit", quickstart)
        self.assertRegex(quickstart, r"managed (?:`)?gh(?:`)?")
        self.assertNotRegex(quickstart, r"(?i)git-scm")

    def test_failure_copy_does_not_claim_nothing_changed_or_unqualified_safe_rerun(self) -> None:
        main = self.payload[self.payload.find("\n$akExitCode = 0"):]
        self.assertNotIn("Nothing was force-overwritten", main)
        self.assertNotIn("installer is safe to repeat", main)

    def test_native_runner_header_has_no_unconditional_sentinel_and_footer_annotates_only_9999(self) -> None:
        # The log header must not print an unconditional "SENTINEL EXIT CODE: 9999" line (it made
        # every successful run look like the child exit code was untrustworthy). Instead a footer
        # helper annotates 9999 as the sentinel and prints every other code plainly.
        formatter = _function_body(self.payload, "Format-AkExitCodeLine")
        self.assertRegex(formatter, r"if\s*\(\s*\$ExitCode\s*-eq\s*9999\s*\)")
        self.assertIn(
            "EXIT CODE: 9999 (sentinel: no trustworthy child exit code was captured)",
            formatter,
        )
        self.assertIn('return ("EXIT CODE: {0}" -f $ExitCode)', formatter)

        native = _function_body(self.payload, "Invoke-Native")
        header_start = native.index('$header = "COMMAND:')
        header_end = native.index("Write-Utf8NoBom -Path $log -Content $header", header_start)
        header = native[header_start:header_end]
        # No unconditional sentinel line anywhere in the header block, and no bare literal footer that
        # would bypass the conditional annotation.
        self.assertNotIn("SENTINEL EXIT CODE", header)
        self.assertNotIn("SENTINEL EXIT CODE", native)
        # Every EXIT CODE footer line in Invoke-Native routes through the conditional formatter.
        self.assertNotRegex(native, r'Add-Content\b[^\n]*Value\s+\("EXIT CODE:')
        self.assertGreaterEqual(
            len(re.findall(r"Format-AkExitCodeLine\s+\$exitCode", native)),
            2,
            "both the success and error footers must annotate the exit code",
        )
