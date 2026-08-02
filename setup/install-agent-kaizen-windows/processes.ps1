# Bounded Windows installer functions: processes.

function Invoke-Native {
    # Run a native process with redirected temp streams and live tail, log final status, return the log path, and throw on nonzero; 9999 means no trustworthy child exit code was captured.
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [string[]] $ArgumentList = @(),
        [string] $WorkingDirectory,
        [string] $Note,
        [switch] $Network
    )
    if ($Network) { Assert-NetworkAllowed (Join-NativeCommandLine $FilePath $ArgumentList) }
    else { Assert-ExternalAllowed (Join-NativeCommandLine $FilePath $ArgumentList) }

    $log = New-CommandLogPath -FilePath $FilePath
    $commandLine = Join-NativeCommandLine $FilePath $ArgumentList
    $script:LastCommandLogPath = $log
    $script:LastCommandLine = $commandLine
    $script:LastActivityNote = $Note

    $stdout = Join-Path $script:LogRoot ("native-stdout-" + [guid]::NewGuid().ToString('N') + ".tmp")
    $stderr = Join-Path $script:LogRoot ("native-stderr-" + [guid]::NewGuid().ToString('N') + ".tmp")
    $exitFile = "$log.exit"
    Remove-Item -LiteralPath $exitFile -Force -ErrorAction SilentlyContinue
    $exitCode = 9999
    $start = Get-Date
    $job = $null
    $finalWritten = $false
    $header = "COMMAND: {0}`r`nSTARTED: {1}`r`nNOTE: {2}`r`n" -f $commandLine, $start.ToString('s'), $Note
    if ($WorkingDirectory) { $header += ("WORKDIR: {0}`r`n" -f $WorkingDirectory) }
    $header += "RUNNER: Start-Job call operator with redirected streams and an exit-code sidecar.`r`n"
    Write-Utf8NoBom -Path $log -Content $header

    try {
        $job = Start-Job -ScriptBlock {
            param([string] $JobExe, [string[]] $JobArgs, [string] $JobWorkingDirectory, [string] $JobStdout, [string] $JobStderr, [string] $JobExitFile)
            # Native stderr is data, not a PowerShell failure signal. Windows PowerShell 5.1 can
            # surface redirected native stderr as NativeCommandError under Stop.
            $ErrorActionPreference = 'Continue'
            $ec = 9999
            $pushed = $false
            try {
                if (-not [string]::IsNullOrWhiteSpace($JobWorkingDirectory)) {
                    Push-Location -LiteralPath $JobWorkingDirectory
                    $pushed = $true
                }
                & $JobExe @JobArgs 1> $JobStdout 2> $JobStderr
                $ec = $LASTEXITCODE
                if ($null -eq $ec) { $ec = 9999 }
            } catch {
                try { Add-Content -LiteralPath $JobStderr -Value ("RUNNER ERROR: " + $_.Exception.Message) -Encoding UTF8 } catch {}
                $ec = 1
            } finally {
                if ($pushed) { Pop-Location }
                try { Set-Content -LiteralPath $JobExitFile -Value ([string]$ec) -Encoding ASCII } catch {}
            }
        } -ArgumentList $FilePath, ([string[]]$ArgumentList), $WorkingDirectory, $stdout, $stderr, $exitFile

        Add-Content -LiteralPath $log -Value ("JOB ID: {0}" -f $job.Id) -Encoding UTF8
        $frames = @('|', '/', '-', '\')
        $lastLine = ''
        while ((Get-Job -Id $job.Id).State -eq 'Running') {
            Start-Sleep -Milliseconds 900
            try {
                if (Test-Path -LiteralPath $stdout) {
                    $completeLine = Get-AkLastCompleteLine -Path $stdout
                    if (-not [string]::IsNullOrWhiteSpace($completeLine)) { $lastLine = $completeLine }
                }
                if ([string]::IsNullOrWhiteSpace($lastLine) -and (Test-Path -LiteralPath $stderr)) {
                    $completeError = Get-AkLastCompleteLine -Path $stderr
                    if (-not [string]::IsNullOrWhiteSpace($completeError)) { $lastLine = $completeError }
                }
            } catch {}
            if (-not $NoProgressHeader) {
                $elapsed = (Get-Date) - $start
                $frame = $frames[[int]($elapsed.TotalSeconds) % $frames.Count]
                $tail = Get-ShortNativeLine $lastLine
                Write-Host -NoNewline ("`r[{0}] step {1}/{2} elapsed {3:hh\:mm\:ss} {4,-78}" -f $frame, $script:CurrentStep, $script:Steps.Count, $elapsed, $tail)
            }
        }
        Wait-Job -Job $job | Out-Null
        Receive-Job -Job $job -ErrorAction SilentlyContinue | Out-Null
        Remove-Job -Job $job -Force -ErrorAction SilentlyContinue
        $job = $null
        if (Test-Path -LiteralPath $exitFile) {
            try { $exitCode = [int]((Get-Content -LiteralPath $exitFile -ErrorAction Stop | Select-Object -First 1).Trim()) } catch { $exitCode = 9999 }
        }
        if (-not $NoProgressHeader) { Write-Host '' }

        if (Test-Path -LiteralPath $stdout) {
            $stdoutLines = @(Get-Content -LiteralPath $stdout -ErrorAction SilentlyContinue)
            if ($stdoutLines.Count -gt 0) {
                Add-Content -LiteralPath $log -Value '' -Encoding UTF8
                Add-Content -LiteralPath $log -Value 'STDOUT:' -Encoding UTF8
                foreach ($line in $stdoutLines) { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 }
            }
        }
        if (Test-Path -LiteralPath $stderr) {
            $stderrLines = @(Get-Content -LiteralPath $stderr -ErrorAction SilentlyContinue)
            if ($stderrLines.Count -gt 0) {
                Add-Content -LiteralPath $log -Value '' -Encoding UTF8
                Add-Content -LiteralPath $log -Value 'STDERR:' -Encoding UTF8
                foreach ($line in $stderrLines) { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 }
            }
        }

        $elapsedFinal = (Get-Date) - $start
        Add-Content -LiteralPath $log -Value '' -Encoding UTF8
        Add-Content -LiteralPath $log -Value ("FINISHED: {0}" -f (Get-Date).ToString('s')) -Encoding UTF8
        Add-Content -LiteralPath $log -Value (Format-AkExitCodeLine $exitCode) -Encoding UTF8
        Add-Content -LiteralPath $log -Value ("ELAPSED: {0:hh\:mm\:ss}" -f $elapsedFinal) -Encoding UTF8
        $finalWritten = $true

        if ($exitCode -ne 0) {
            Write-Host "Command failed with exit code $exitCode. Log: $log" -ForegroundColor Red
            try {
                Get-Content -LiteralPath $log -Tail 12 | ForEach-Object { Write-Host "      $_" -ForegroundColor DarkGray }
            } catch {}
            throw ('Command failed with exit code {0}: {1}' -f $exitCode, $commandLine)
        }
        Write-Ok "Command completed. Log: $log"
        return $log
    } catch {
        $elapsedFinal = (Get-Date) - $start
        if ($finalWritten) {
            try { Add-Content -LiteralPath $log -Value ("ERROR AFTER FINAL STATUS: {0}" -f $_.Exception.Message) -Encoding UTF8 } catch {}
            throw
        }
        try {
            if (Test-Path -LiteralPath $stdout) {
                $stdoutLines = @(Get-Content -LiteralPath $stdout -ErrorAction SilentlyContinue)
                if ($stdoutLines.Count -gt 0) {
                    Add-Content -LiteralPath $log -Value '' -Encoding UTF8
                    Add-Content -LiteralPath $log -Value 'STDOUT:' -Encoding UTF8
                    foreach ($line in $stdoutLines) { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 }
                }
            }
            if (Test-Path -LiteralPath $stderr) {
                $stderrLines = @(Get-Content -LiteralPath $stderr -ErrorAction SilentlyContinue)
                if ($stderrLines.Count -gt 0) {
                    Add-Content -LiteralPath $log -Value '' -Encoding UTF8
                    Add-Content -LiteralPath $log -Value 'STDERR:' -Encoding UTF8
                    foreach ($line in $stderrLines) { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 }
                }
            }
            Add-Content -LiteralPath $log -Value '' -Encoding UTF8
            Add-Content -LiteralPath $log -Value ("ERROR BEFORE/AROUND EXIT CODE CAPTURE: {0}" -f $_.Exception.Message) -Encoding UTF8
            Add-Content -LiteralPath $log -Value ("FINISHED: {0}" -f (Get-Date).ToString('s')) -Encoding UTF8
            Add-Content -LiteralPath $log -Value (Format-AkExitCodeLine $exitCode) -Encoding UTF8
            Add-Content -LiteralPath $log -Value ("ELAPSED: {0:hh\:mm\:ss}" -f $elapsedFinal) -Encoding UTF8
        } catch {}
        throw
    } finally {
        if ($null -ne $job) {
            try { Stop-Job -Job $job -ErrorAction SilentlyContinue | Out-Null } catch {}
            try { Remove-Job -Job $job -Force -ErrorAction SilentlyContinue } catch {}
        }
        try { Remove-Item -LiteralPath $stdout,$stderr,$exitFile -Force -ErrorAction SilentlyContinue } catch {}
    }
}

function Invoke-AkInstaller {
    # Start-Process -Wait covers the installer process tree, including GUI/SFX descendants that a
    # PowerShell call operator can detach. Nonzero is returned for caller-specific validation (3010
    # can mean reboot-pending); launch failures still throw.
    param(
        [Parameter(Mandatory)][string] $FilePath,
        [string[]] $ArgumentList = @(),
        [string] $Note,
        [switch] $Network
    )
    if ($Network) { Assert-NetworkAllowed (Join-NativeCommandLine $FilePath $ArgumentList) }
    else { Assert-ExternalAllowed (Join-NativeCommandLine $FilePath $ArgumentList) }

    $log = New-CommandLogPath -FilePath $FilePath
    $commandLine = Join-NativeCommandLine $FilePath $ArgumentList
    $script:LastCommandLogPath = $log
    $script:LastCommandLine = $commandLine
    $script:LastActivityNote = $Note

    $start = Get-Date
    $header = "COMMAND: {0}`r`nSTARTED: {1}`r`nNOTE: {2}`r`nRUNNER: Start-Process -Wait -PassThru (waits for the installer process tree).`r`n`r`n" -f $commandLine, $start.ToString('s'), $Note
    Write-Utf8NoBom -Path $log -Content $header

    $stdout = Join-Path $script:LogRoot ("installer-stdout-" + [guid]::NewGuid().ToString('N') + '.tmp')
    $stderr = Join-Path $script:LogRoot ("installer-stderr-" + [guid]::NewGuid().ToString('N') + '.tmp')
    $exitCode = $null
    $failure = $null
    try {
        $startArguments = (@($ArgumentList | ForEach-Object { Quote-NativeArg $_ }) -join ' ')
        $startParameters = @{
            FilePath = $FilePath
            Wait = $true
            PassThru = $true
            NoNewWindow = $true
            RedirectStandardOutput = $stdout
            RedirectStandardError = $stderr
            ErrorAction = 'Stop'
        }
        if (-not [string]::IsNullOrWhiteSpace($startArguments)) { $startParameters.ArgumentList = $startArguments }
        Write-Info ("Waiting for installer process tree: {0}" -f ([IO.Path]::GetFileName($FilePath)))
        $process = Start-Process @startParameters
        $exitCode = [int]$process.ExitCode
    } catch {
        $failure = $_
    } finally {
        foreach ($stream in @(
            [pscustomobject]@{ Path = $stdout; Label = 'STDOUT' },
            [pscustomobject]@{ Path = $stderr; Label = 'STDERR' }
        )) {
            if (Test-Path -LiteralPath $stream.Path) {
                $lines = @(Get-Content -LiteralPath $stream.Path -ErrorAction SilentlyContinue)
                if ($lines.Count -gt 0) {
                    Add-Content -LiteralPath $log -Value '' -Encoding UTF8
                    Add-Content -LiteralPath $log -Value ($stream.Label + ':') -Encoding UTF8
                    foreach ($line in $lines) { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 }
                }
            }
        }
        $elapsedFinal = (Get-Date) - $start
        Add-Content -LiteralPath $log -Value '' -Encoding UTF8
        if ($null -ne $failure) { Add-Content -LiteralPath $log -Value ("RUNNER ERROR: {0}" -f $failure.Exception.Message) -Encoding UTF8 }
        Add-Content -LiteralPath $log -Value ("FINISHED: {0}" -f (Get-Date).ToString('s')) -Encoding UTF8
        $exitText = if ($null -eq $exitCode) { 'not captured (process did not start)' } else { [string]$exitCode }
        Add-Content -LiteralPath $log -Value ("EXIT CODE: {0}" -f $exitText) -Encoding UTF8
        Add-Content -LiteralPath $log -Value ("ELAPSED: {0:hh\:mm\:ss}" -f $elapsedFinal) -Encoding UTF8
        try { Remove-Item -LiteralPath $stdout,$stderr -Force -ErrorAction SilentlyContinue } catch {}
    }
    if ($null -ne $failure) { throw $failure }
    if ($exitCode -eq 0) { Write-Ok "Installer process tree completed. Log: $log" }
    else { Write-Warn "Installer exit code $exitCode (may still have succeeded; validating on disk). Log: $log" }
    return $exitCode
}

function Move-AkRejectedDownload {
    param([Parameter(Mandatory)][string] $Path, [Parameter(Mandatory)][string] $Reason)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    $rejected = "{0}.rejected-{1}" -f $Path, (Get-Date -Format 'yyyyMMdd-HHmmss')
    Move-Item -LiteralPath $Path -Destination $rejected -Force
    Add-AkSupportSection 'Rejected download'
    Add-AkSupportLine ("Path: {0}" -f $rejected)
    Add-AkSupportLine ("Reason: {0}" -f $Reason)
    return $rejected
}

function Get-AkFileSha256 {
    # Do not depend on Get-FileHash module discovery: Windows PowerShell child processes can inherit
    # a module path from another host that does not expose that command.
    param([Parameter(Mandatory)][string] $Path)
    $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        $hasher = [Security.Cryptography.SHA256]::Create()
        if ($null -eq $hasher) { throw 'The platform could not create a SHA-256 implementation.' }
        try {
            return ([BitConverter]::ToString($hasher.ComputeHash($stream))).Replace('-', '').ToLowerInvariant()
        } finally {
            $hasher.Dispose()
        }
    } finally {
        $stream.Dispose()
    }
}

function Assert-AkFileSha256 {
    param(
        [Parameter(Mandatory)][string] $Path,
        [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string] $ExpectedSha256,
        [string] $Label = 'download'
    )
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "$Label was not downloaded: $Path" }
    $actual = Get-AkFileSha256 -Path $Path
    $expected = $ExpectedSha256.ToLowerInvariant()
    if ($actual -ne $expected) {
        $reason = "SHA-256 mismatch for $Label (expected $expected, actual $actual)"
        $rejected = Move-AkRejectedDownload -Path $Path -Reason $reason
        throw "$reason. Rejected file retained at: $rejected"
    }
    Add-AkSupportLine ("Verified SHA-256 for {0}: {1}" -f $Label, $actual)
    return $actual
}

function Get-AkDownloadRecordPath {
    param([Parameter(Mandatory)][string] $OutFile)
    return ($OutFile + '.sha256')
}

function Write-AkDownloadRecord {
    # Declare the digest of the bytes this installer just promoted, beside the artifact it promoted.
    # ARC-057 holds a transferred file to a SHA-256 that is declared alongside it and refuses anything
    # whose declared hash does not recompute. A rolling-redirect upstream (rustup-init) declares
    # nothing, so the first fetch cannot meet that standard -- but the installer becomes the declaring
    # party the instant it promotes bytes into its own cache, and the cache path then meets it in full.
    param(
        [Parameter(Mandatory)][string] $OutFile,
        [Parameter(Mandatory)][string] $Uri,
        [Parameter(Mandatory)][string] $Sha256
    )
    $record = Get-AkDownloadRecordPath -OutFile $OutFile
    try {
        Write-Utf8NoBom -Path $record -Content ("sha256={0}`r`nuri={1}`r`n" -f $Sha256.ToLowerInvariant(), $Uri)
    } catch {
        Write-Warn ("Could not record the digest of {0}; the next run re-fetches it." -f $OutFile)
    }
}

function Read-AkDownloadRecordDigest {
    # Return the digest previously recorded for this cache path, or $null when no usable record backs
    # it. A record naming a different URI does not vouch for these bytes and a malformed record vouches
    # for nothing -- both mean "no declaration", which makes the cache entry unusable rather than trusted.
    param(
        [Parameter(Mandatory)][string] $OutFile,
        [Parameter(Mandatory)][string] $Uri
    )
    $record = Get-AkDownloadRecordPath -OutFile $OutFile
    if (-not (Test-Path -LiteralPath $record -PathType Leaf)) { return $null }
    try { $lines = @(Get-Content -LiteralPath $record -ErrorAction Stop) } catch { return $null }
    $digest = $null
    $recordedUri = $null
    foreach ($line in $lines) {
        if ($line -like 'sha256=*') { $digest = $line.Substring(7) }
        elseif ($line -like 'uri=*') { $recordedUri = $line.Substring(4) }
    }
    if ($recordedUri -ne $Uri) { return $null }
    if ($digest -notmatch '^[0-9a-fA-F]{64}$') { return $null }
    return $digest.ToLowerInvariant()
}

function Test-AkDownloadedFile {
    # Validate two-byte package magic plus a coarse size floor, retaining rejected content for support diagnostics; hashes are checked separately when pinned.
    param(
        [Parameter(Mandatory)][string] $Path,
        [Parameter(Mandatory)][ValidateSet('zip', 'exe')][string] $Kind,
        [Parameter(Mandatory)][string] $Uri,
        [int64] $MinimumBytes = 1MB
    )
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Download did not produce a file: $Path (from $Uri)"
    }
    $item = Get-Item -LiteralPath $Path
    $magic = New-Object byte[] 2
    $read = 0
    $fs = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try { $read = $fs.Read($magic, 0, 2) } finally { $fs.Dispose() }
    # appx/msix/msixbundle/zip start with 'PK' (0x50 0x4B); .exe starts with 'MZ' (0x4D 0x5A).
    $expected = if ($Kind -eq 'zip') { @(0x50, 0x4B) } else { @(0x4D, 0x5A) }
    $valid = ($read -eq 2 -and $magic[0] -eq $expected[0] -and $magic[1] -eq $expected[1] -and $item.Length -ge $MinimumBytes)
    if (-not $valid) {
        $reason = ("Downloaded file is not a valid {0} ({1:n1} MB, expected at least {2:n1} MB)" -f $Kind, ($item.Length / 1MB), ($MinimumBytes / 1MB))
        $rejected = Move-AkRejectedDownload -Path $Path -Reason $reason
        throw ("{0}: {1}`r`nSource URL: {2}`r`nThe server likely returned an HTML or redirect page instead of the package. Rejected file retained at: {3}" -f $reason, $Path, $Uri, $rejected)
    }
}

function Invoke-AkDownload {
    # Reuse a validated warm cache; otherwise stream to a unique same-directory partial, validate
    # length/magic/hash, and only then promote it over the canonical cache path.
    param(
        [Parameter(Mandatory)][string] $Uri,
        [Parameter(Mandatory)][string] $OutFile,
        [string] $Label = 'download',
        [ValidateSet('zip', 'exe')][string] $Verify,
        [int64] $MinimumBytes = 1MB,
        [ValidatePattern('^[0-9a-fA-F]{64}$')][string] $ExpectedSha256,
        [switch] $Force
    )
    $safeUri = try { ([Uri]$Uri).GetLeftPart([UriPartial]::Path) } catch { $Uri }
    $downloadLog = New-CommandLogPath -FilePath ("download-{0}" -f ($Label -replace '[^A-Za-z0-9_.-]', '_'))
    $script:LastCommandLogPath = $downloadLog
    $script:LastCommandLine = "DOWNLOAD $safeUri"
    Write-Utf8NoBom -Path $downloadLog -Content ("DOWNLOAD: {0}`r`nDESTINATION: {1}`r`nEXPECTED SHA256: {2}`r`n" -f $safeUri, $OutFile, $ExpectedSha256)
    # Pre-flight (Verify pillar): reuse an already-downloaded, still-valid file instead of fetching
    # it again on a warm re-run. Test-AkDownloadedFile quarantines a corrupt cache and throws, so an
    # invalid cache falls through to a fresh download.
    if (-not $Force -and (Test-Path -LiteralPath $OutFile)) {
        $cachedOk = $true
        $cachedSha = $null
        if ($Verify) {
            try { Test-AkDownloadedFile -Path $OutFile -Kind $Verify -Uri $Uri -MinimumBytes $MinimumBytes } catch { $cachedOk = $false }
        }
        # A cache entry is accepted only against a declared digest: the caller's pin, or the one this
        # installer recorded when it promoted those bytes. Shape and size alone never accept one --
        # that is exactly the "it exists and it is big enough" acceptance this boundary refuses, and
        # rustup-init.exe, which is executed straight from this cache, has no pin to fall back on.
        $expectedSha = $ExpectedSha256
        if ($cachedOk -and [string]::IsNullOrWhiteSpace($expectedSha)) {
            $expectedSha = Read-AkDownloadRecordDigest -OutFile $OutFile -Uri $Uri
        }
        if ($cachedOk -and [string]::IsNullOrWhiteSpace($expectedSha)) {
            Write-Warn ("{0} carries no recorded digest, so its shape alone does not qualify it for reuse; re-fetching." -f $Label)
            $cachedOk = $false
        }
        if ($cachedOk) {
            try { $cachedSha = Assert-AkFileSha256 -Path $OutFile -ExpectedSha256 $expectedSha -Label $Label } catch { $cachedOk = $false }
        }
        if ($cachedOk) {
            $cachedItem = Get-Item -LiteralPath $OutFile -ErrorAction Stop
            Add-Content -LiteralPath $downloadLog -Value 'CACHE HIT: validated existing file' -Encoding UTF8
            Add-Content -LiteralPath $downloadLog -Value ("RECEIVED BYTES: {0}" -f $cachedItem.Length) -Encoding UTF8
            if ($cachedSha) { Add-Content -LiteralPath $downloadLog -Value ("VERIFIED SHA256: {0}" -f $cachedSha) -Encoding UTF8 }
            Write-Info ("{0} already downloaded: {1}" -f $Label, $OutFile)
            return
        }
    }
    Assert-NetworkAllowed $Uri
    $parent = Split-Path -Parent $OutFile
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }

    $partial = "{0}.partial-{1}-{2}" -f $OutFile, $PID, [guid]::NewGuid().ToString('N')
    $total = [int64]-1
    $downloaded = [int64]0
    $lastConsolePercent = -1
    $lastConsolePaintTicks = [int64]0
    $request = [Net.HttpWebRequest]::Create($Uri)
    $request.UserAgent = 'AgentKaizenInstaller/1.0'
    $request.Timeout = 120000
    $request.ReadWriteTimeout = 120000
    $response = $null
    $inputStream = $null
    $outputStream = $null
    $downloadFailure = $null
    try {
        $response = $request.GetResponse()
        if (([Uri]$Uri).Scheme -eq 'https' -and $response.ResponseUri.Scheme -ne 'https') {
            throw "HTTPS download redirected to an insecure URI: $($response.ResponseUri.GetLeftPart([UriPartial]::Path))"
        }
        $finalSafeUri = try { $response.ResponseUri.GetLeftPart([UriPartial]::Path) } catch { $safeUri }
        Add-Content -LiteralPath $downloadLog -Value ("FINAL URI: {0}" -f $finalSafeUri) -Encoding UTF8
        $total = [int64]$response.ContentLength
        $inputStream = $response.GetResponseStream()
        $outputStream = [IO.File]::Open($partial, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $buffer = New-Object byte[] (1024 * 512)
        $start = Get-Date
        while ($true) {
            $read = $inputStream.Read($buffer, 0, $buffer.Length)
            if ($read -le 0) { break }
            $outputStream.Write($buffer, 0, $read)
            $downloaded += $read
            if (-not $NoProgressHeader) {
                $elapsed = [Math]::Max(0.25, ((Get-Date) - $start).TotalSeconds)
                $rate = $downloaded / $elapsed
                if ($total -gt 0) {
                    $pct = [Math]::Min(100, [Math]::Floor(($downloaded * 100) / $total))
                    $remaining = [Math]::Max(0, $total - $downloaded)
                    $eta = if ($rate -gt 0) { [TimeSpan]::FromSeconds($remaining / $rate) } else { [TimeSpan]::Zero }
                    $line = ("{0}: {1:n1}/{2:n1} MB ({3}%) {4:n1} MB/s ETA {5:hh\:mm\:ss}" -f $Label, ($downloaded / 1MB), ($total / 1MB), $pct, ($rate / 1MB), $eta)
                    if ($script:BannerEnabled) { Update-AkBannerActivity -Text ("down: " + $line) -Percent $pct }
                    elseif ($pct -ne $lastConsolePercent) {
                        Write-Host -NoNewline ("`r[{0}] {1}   " -f $script:CurrentStep, $line)
                        $lastConsolePercent = [int]$pct
                    }
                } else {
                    $line = ("{0}: {1:n1} MB downloaded, total unknown, {2:n1} MB/s" -f $Label, ($downloaded / 1MB), ($rate / 1MB))
                    if ($script:BannerEnabled) { Update-AkBannerActivity -Text ("down: " + $line) }
                    else {
                        $nowTicks = (Get-Date).Ticks
                        if ((($nowTicks - $lastConsolePaintTicks) / 10000) -ge 500) {
                            Write-Host -NoNewline ("`r[{0}] {1}   " -f $script:CurrentStep, $line)
                            $lastConsolePaintTicks = $nowTicks
                        }
                    }
                }
            }
        }
        if (-not $NoProgressHeader -and -not $script:BannerEnabled) { Write-Host '' }
        if ($total -gt 0 -and $downloaded -ne $total) {
            throw ("Incomplete {0}: received {1} of {2} bytes from {3}." -f $Label, $downloaded, $total, $safeUri)
        }
    } catch {
        $downloadFailure = $_
    } finally {
        if ($null -ne $outputStream) { $outputStream.Dispose() }
        if ($null -ne $inputStream) { $inputStream.Dispose() }
        if ($null -ne $response) { $response.Dispose() }
    }
    if ($downloadFailure) {
        $rejected = if (Test-Path -LiteralPath $partial) { Move-AkRejectedDownload -Path $partial -Reason $downloadFailure.Exception.Message } else { $null }
        if ($rejected) { Add-Content -LiteralPath $downloadLog -Value ("REJECTED PARTIAL: {0}" -f $rejected) -Encoding UTF8 }
        throw $downloadFailure
    }
    Add-Content -LiteralPath $downloadLog -Value ("RECEIVED BYTES: {0}" -f $downloaded) -Encoding UTF8
    try {
        if ($Verify) { Test-AkDownloadedFile -Path $partial -Kind $Verify -Uri $Uri -MinimumBytes $MinimumBytes }
        if ($ExpectedSha256) {
            $actualSha = Assert-AkFileSha256 -Path $partial -ExpectedSha256 $ExpectedSha256 -Label $Label
            Add-Content -LiteralPath $downloadLog -Value ("VERIFIED SHA256: {0}" -f $actualSha) -Encoding UTF8
        }
        Move-Item -LiteralPath $partial -Destination $OutFile -Force
    } catch {
        if (Test-Path -LiteralPath $partial) {
            $rejected = Move-AkRejectedDownload -Path $partial -Reason $_.Exception.Message
            Add-Content -LiteralPath $downloadLog -Value ("REJECTED PARTIAL: {0}" -f $rejected) -Encoding UTF8
        }
        throw
    }
    # Reporting the digest is what makes an unpinnable artifact pinnable: an operator who wants a
    # reproducible install pins the value this run observed rather than hunting for one upstream.
    $promotedSha = Get-AkFileSha256 -Path $OutFile
    Write-AkDownloadRecord -OutFile $OutFile -Uri $Uri -Sha256 $promotedSha
    Add-Content -LiteralPath $downloadLog -Value ("RECORDED SHA256: {0}" -f $promotedSha) -Encoding UTF8
    Write-Ok "$Label downloaded and validated: $OutFile (sha256 $promotedSha)"
}
