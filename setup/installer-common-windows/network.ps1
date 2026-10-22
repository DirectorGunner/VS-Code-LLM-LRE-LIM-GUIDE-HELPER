# Shared bounded download implementation.

function Get-AkFileSha256 {
    # Keep hashing available even when Windows PowerShell inherits a module path that omits
    # Get-FileHash. The .NET cryptography API is part of the PowerShell 5.1 runtime contract.
    param([Parameter(Mandatory=$true)][string]$Path)
    $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::Read)
    try {
        $hasher = [System.Security.Cryptography.SHA256]::Create()
        if ($null -eq $hasher) { throw (New-AkLanguageError -Key 'common.network.message_001') }
        try {
            return ([System.BitConverter]::ToString($hasher.ComputeHash($stream))).Replace('-', '').ToLowerInvariant()
        } finally {
            $hasher.Dispose()
        }
    } finally {
        $stream.Dispose()
    }
}

function Invoke-AkDownload {
    # Stream through a partial file, validate supplied length/hash and server length, then atomically promote; cached files are reused unless Force.
    param(
        [Parameter(Mandatory=$true)][string]$Uri,
        [Parameter(Mandatory=$true)][string]$OutFile,
        [string]$ExpectedSha256,
        [Nullable[Int64]]$ExpectedLength,
        [switch]$Force
    )
    if (-not [string]::IsNullOrWhiteSpace($ExpectedSha256) -and $ExpectedSha256 -notmatch '^[0-9a-fA-F]{64}$') {
        throw (New-AkLanguageError -Key 'common.network.message_002')
    }
    if ((Test-Path -LiteralPath $OutFile) -and (-not $Force)) {
        $existing = Get-Item -LiteralPath $OutFile -ErrorAction Stop
        if ($null -ne $ExpectedLength -and $existing.Length -ne [int64]$ExpectedLength) {
            throw (New-AkLanguageError -Key 'common.network.message_003' -Values @("${OutFile}"; "$ExpectedLength"; "$($existing.Length)"))
        }
        if (-not [string]::IsNullOrWhiteSpace($ExpectedSha256)) {
            $existingHash = Get-AkFileSha256 -Path $OutFile
            if ($existingHash -ine $ExpectedSha256) { throw (New-AkLanguageError -Key 'common.network.message_004' -Values @("${OutFile}")) }
        }
        Write-Host ((Get-AkWord -Key 'common.network.message_005') -f $OutFile) -ForegroundColor Green
        return
    }
    Assert-AkNetworkAllowed $Uri
    $parent = Split-Path -Parent $OutFile
    if (-not [string]::IsNullOrWhiteSpace($parent)) { New-AkDirectory $parent }
    $partial = "$OutFile.partial"
    if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial -Force -ErrorAction SilentlyContinue }
    $log = Get-AkCommandLogPath 'download'
    Add-Content -LiteralPath $log -Value ("DOWNLOAD: {0}" -f $Uri) -Encoding UTF8
    Add-Content -LiteralPath $log -Value ("OUTFILE: {0}" -f $OutFile) -Encoding UTF8

    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}
    $request = [System.Net.HttpWebRequest]::Create($Uri)
    $request.UserAgent = 'Agent-Kaizen-Installer'
    $request.Timeout = 120000
    $request.ReadWriteTimeout = 120000
    $response = $null
    $inStream = $null
    $outStream = $null
    $downloadComplete = $false
    try {
        $response = $request.GetResponse()
        $total = [int64]$response.ContentLength
        if ($total -lt 0) { $total = 0 }
        $inStream = $response.GetResponseStream()
        $outStream = [System.IO.File]::Open($partial, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
        $buffer = New-Object byte[] 1048576
        [int64]$readTotal = 0
        $start = Get-Date
        $lastPaint = Get-Date
        while (($n = $inStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
            $outStream.Write($buffer, 0, $n)
            $readTotal += $n
            $now = Get-Date
            if (($now - $lastPaint).TotalMilliseconds -ge 500) {
                $elapsed = $now - $start
                $rate = if ($elapsed.TotalSeconds -gt 0) { [int64]($readTotal / $elapsed.TotalSeconds) } else { [int64]0 }
                if ($total -gt 0) {
                    $remaining = $total - $readTotal
                    $pct = [int][Math]::Floor(($readTotal / [double]$total) * 100)
                    $eta = if ($rate -gt 0) { [TimeSpan]::FromSeconds($remaining / [double]$rate) } else { [TimeSpan]::Zero }
                    $note = ('Downloaded {0} / {1} ({2}%), {3}/s, ETA {4}' -f (Format-AkBytes $readTotal), (Format-AkBytes $total), $pct, (Format-AkBytes $rate), $eta.ToString('hh\:mm\:ss'))
                } else {
                    $note = ((Get-AkWord -Key 'common.network.extra_002') -f (Format-AkBytes $readTotal), (Format-AkBytes $rate))
                }
                Add-Content -LiteralPath $log -Value $note -Encoding UTF8
                Write-AkCommandDashboard -Display ("Download $Uri") -LogPath $log -Elapsed $elapsed -Spinner '>' -Status 'RUNNING' -Note $note
                $lastPaint = $now
            }
        }
        if ($total -gt 0 -and $readTotal -ne $total) {
            throw (New-AkLanguageError -Key 'common.network.message_006' -Values @("${Uri}"; "$total"; "$readTotal"))
        }
        $downloadComplete = $true
    } finally {
        if ($null -ne $outStream) { $outStream.Dispose() }
        if ($null -ne $inStream) { $inStream.Dispose() }
        if ($null -ne $response) { $response.Dispose() }
        if (-not $downloadComplete) { Remove-Item -LiteralPath $partial -Force -ErrorAction SilentlyContinue }
    }
    try {
        $download = Get-Item -LiteralPath $partial -ErrorAction Stop
        if ($null -ne $ExpectedLength -and $download.Length -ne [int64]$ExpectedLength) {
            throw (New-AkLanguageError -Key 'common.network.message_007' -Values @("${Uri}"; "$ExpectedLength"; "$($download.Length)"))
        }
        if (-not [string]::IsNullOrWhiteSpace($ExpectedSha256)) {
            $observedHash = Get-AkFileSha256 -Path $partial
            if ($observedHash -ine $ExpectedSha256) { throw (New-AkLanguageError -Key 'common.network.message_008' -Values @("${Uri}")) }
        }
        Move-Item -LiteralPath $partial -Destination $OutFile -Force
    } catch {
        Remove-Item -LiteralPath $partial -Force -ErrorAction SilentlyContinue
        throw
    }
    Add-Content -LiteralPath $log -Value ("FINISHED: {0}" -f (Get-Date).ToString('s')) -Encoding UTF8
    Write-AkCommandDashboard -Display ("Download $Uri") -LogPath $log -Elapsed ([TimeSpan]::Zero) -Spinner '*' -Status 'COMPLETE' -Note ('Saved {0}' -f $OutFile)
}
