# Native setup text is data; importing this file never invokes an installer.
$script:AkLanguageInitialized = $false
$script:AkLanguageRoot = Join-Path $PSScriptRoot 'languages'
$script:AkLanguagePack = 'english'
$script:AkLanguageReference = @{}
$script:AkLanguageWords = @{}
$script:AkFailureDisplay = @{}
$script:AkSkipDisplay = @{}

function ConvertFrom-AkLanguageValue {
    param([string]$Value)
    $result = New-Object System.Text.StringBuilder
    for ($i = 0; $i -lt $Value.Length; $i++) {
        $character = $Value[$i]
        if ($character -ne '\') { [void]$result.Append($character); continue }
        $i++
        if ($i -ge $Value.Length) { throw 'AK_LANGUAGE_ESCAPE' }
        switch ($Value[$i]) {
            '\' { [void]$result.Append('\') }
            'n' { [void]$result.Append("`n") }
            'r' { [void]$result.Append("`r") }
            't' { [void]$result.Append("`t") }
            default { throw 'AK_LANGUAGE_ESCAPE' }
        }
    }
    return $result.ToString()
}

function Get-AkLanguageFields {
    param([string]$Template)
    $fields = New-Object 'System.Collections.Generic.List[int]'
    for ($i = 0; $i -lt $Template.Length; $i++) {
        $character = $Template[$i]
        if ($character -ne '{' -and $character -ne '}') { continue }
        if ($i + 1 -lt $Template.Length -and $Template[$i + 1] -eq $character) { $i++; continue }
        if ($character -eq '}') { throw 'AK_LANGUAGE_TEMPLATE' }
        $end = $Template.IndexOf('}', $i + 1)
        if ($end -lt 0) { throw 'AK_LANGUAGE_TEMPLATE' }
        $field = $Template.Substring($i + 1, $end - $i - 1)
        if ($field -notmatch '^(0|[1-9][0-9]?)$' -or [int]$field -gt 63) { throw 'AK_LANGUAGE_TEMPLATE' }
        if (-not $fields.Contains([int]$field)) { $fields.Add([int]$field) }
        $i = $end
    }
    return @($fields | Sort-Object)
}

function Read-AkLanguagePack {
    param([string]$Language)
    if ($Language -cnotmatch '^[a-z][a-z0-9_]*$') { throw 'AK_LANGUAGE_NAME' }
    $root = [System.IO.Path]::GetFullPath($script:AkLanguageRoot)
    $directory = [System.IO.Path]::GetFullPath((Join-Path $root $Language))
    if (-not $directory.StartsWith($root.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'AK_LANGUAGE_PATH'
    }
    foreach ($component in @($root, $directory)) {
        $item = Get-Item -LiteralPath $component -Force -ErrorAction Stop
        if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'AK_LANGUAGE_PATH' }
    }
    $result = @{}
    $utf8 = New-Object System.Text.UTF8Encoding($false, $true)
    foreach ($topic in @('selectors_arguments', 'choices', 'help')) {
        $path = Join-Path $directory ($Language + '_' + $topic + '.tsv')
        $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
        if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'AK_LANGUAGE_PATH' }
        $contents = $utf8.GetString([IO.File]::ReadAllBytes($path)).Replace("`r`n", "`n")
        $expected = '# kaizen-language-pack {"kind":"language_pack","language":"' + $Language + '","schema_version":1,"role":"messages"}'
        $rows = $contents.Split("`n")
        if ($rows[0] -cne $expected) { throw 'AK_LANGUAGE_METADATA' }
        foreach ($line in $rows[1..($rows.Length - 1)]) {
            if ($line.Length -eq 0) { continue }
            $separator = $line.IndexOf("`t")
            if ($separator -le 0 -or $line.IndexOf("`t", $separator + 1) -ge 0) { throw 'AK_LANGUAGE_ROW' }
            $key = $line.Substring(0, $separator)
            if ($key -cnotmatch '^[a-z][a-z0-9_.-]*$' -or $result.ContainsKey($key)) { throw 'AK_LANGUAGE_KEY' }
            $value = ConvertFrom-AkLanguageValue $line.Substring($separator + 1)
            $null = Get-AkLanguageFields $value
            $result[$key] = $value
        }
    }
    return $result
}

function Assert-AkLanguageDomains {
    param([hashtable]$Reference, [hashtable]$Selected)
    $names = @{}
    foreach ($key in $Reference.Keys) {
        if (-not ($key.StartsWith('alias.', [StringComparison]::Ordinal) -or $key.StartsWith('choice.', [StringComparison]::Ordinal))) {
            continue
        }
        $domain = $key.Substring(0, $key.LastIndexOf('.'))
        foreach ($value in @([string]$Reference[$key], [string]$Selected[$key])) {
            if ([string]::IsNullOrEmpty($value) -or $value -match '[\s=\\]' -or $value -match '[{}]') { throw 'AK_LANGUAGE_TOKEN' }
            $composed = $value.Normalize([Text.NormalizationForm]::FormC)
            if ($composed.Normalize([Text.NormalizationForm]::FormKC) -cne $composed) { throw 'AK_LANGUAGE_TOKEN' }
            $identity = $domain + ':' + $composed.ToLowerInvariant()
            if ($names.ContainsKey($identity) -and $names[$identity] -cne $key) { throw 'AK_LANGUAGE_COLLISION' }
            $names[$identity] = $key
        }
    }
}

function Initialize-AkLanguage {
    param([string]$LanguagePack)
    if ([string]::IsNullOrEmpty($LanguagePack)) { $LanguagePack = $env:AK_LANGUAGE_PACK }
    if ([string]::IsNullOrEmpty($LanguagePack)) { $LanguagePack = 'english' }
    $reference = Read-AkLanguagePack 'english'
    if ($reference.Count -eq 0) { throw 'AK_LANGUAGE_EMPTY' }
    $selected = if ($LanguagePack -ceq 'english') { $reference } else { Read-AkLanguagePack $LanguagePack }
    $merged = @{}
    foreach ($key in $reference.Keys) { $merged[$key] = $reference[$key] }
    foreach ($key in $selected.Keys) {
        if (-not $reference.ContainsKey($key)) { throw 'AK_LANGUAGE_UNKNOWN_KEY' }
        $expected = @(Get-AkLanguageFields $reference[$key]) -join ','
        $actual = @(Get-AkLanguageFields $selected[$key]) -join ','
        if ($expected -cne $actual) { throw 'AK_LANGUAGE_CAPTURES' }
        $merged[$key] = $selected[$key]
    }
    Assert-AkLanguageDomains -Reference $reference -Selected $merged
    $script:AkLanguageReference = $reference
    $script:AkLanguageWords = $merged
    $script:AkLanguagePack = $LanguagePack
    $script:AkLanguageInitialized = $true
}

function Get-AkWord {
    param([Parameter(Mandatory)][string]$Key, [object[]]$Values = @(), [switch]$Reference)
    if (-not $script:AkLanguageInitialized) { throw 'AK_LANGUAGE_NOT_INITIALIZED' }
    $words = if ($Reference) { $script:AkLanguageReference } else { $script:AkLanguageWords }
    if (-not $words.ContainsKey($Key)) { throw 'AK_LANGUAGE_MISSING_KEY' }
    $template = [string]$words[$Key]
    $captured = New-Object 'System.Collections.Generic.List[string]'
    foreach ($value in $Values) {
        if (Test-AkLanguageText $value) {
            $captured.Add((Get-AkWord -Key $value.Key -Values $value.Values -Reference:$Reference))
        } else {
            $captured.Add([string]$value)
        }
    }
    $result = New-Object System.Text.StringBuilder
    for ($i = 0; $i -lt $template.Length; $i++) {
        $character = $template[$i]
        if ($character -ne '{' -and $character -ne '}') { [void]$result.Append($character); continue }
        if ($i + 1 -lt $template.Length -and $template[$i + 1] -eq $character) {
            [void]$result.Append($character); $i++; continue
        }
        $end = $template.IndexOf('}', $i + 1)
        $field = [int]$template.Substring($i + 1, $end - $i - 1)
        if ($field -ge $captured.Count) { throw 'AK_LANGUAGE_CAPTURE_REQUIRED' }
        [void]$result.Append($captured[$field])
        $i = $end
    }
    return $result.ToString()
}

function Test-AkLanguageText {
    param([object]$Value)
    return ($null -ne $Value -and $Value.PSObject.TypeNames -contains 'AgentKaizen.InstallerText')
}

function New-AkLanguageText {
    param([Parameter(Mandatory)][string]$Key, [object[]]$Values = @())
    $captured = New-Object 'System.Collections.Generic.List[object]'
    foreach ($value in $Values) {
        if (Test-AkLanguageText $value) { $captured.Add($value) } else { $captured.Add([string]$value) }
    }
    $captured = @($captured.ToArray())
    $canonical = Get-AkWord -Key $Key -Values $captured -Reference
    $recipe = [pscustomobject]@{ Key = $Key; Values = $captured; Canonical = $canonical }
    $recipe.PSObject.TypeNames.Insert(0, 'AgentKaizen.InstallerText')
    return $recipe
}

function Get-AkCanonicalText {
    param([object]$Value)
    if (Test-AkLanguageText $Value) { return [string]$Value.Canonical }
    return [string]$Value
}

function Get-AkDisplayText {
    param([object]$Value)
    if (Test-AkLanguageText $Value) { return (Get-AkWord -Key $Value.Key -Values $Value.Values) }
    return [string]$Value
}

function Get-AkRetainedText {
    param([object]$Value, [AllowEmptyString()][string]$Canonical)
    if ((Test-AkLanguageText $Value) -and $Value.Canonical -ceq $Canonical) {
        return (Get-AkDisplayText $Value)
    }
    return $Canonical
}

function Get-AkDeclaredText {
    param([string]$Key, [AllowEmptyString()][string]$Canonical)
    if ($Key -and (Get-AkWord -Key $Key -Reference) -ceq $Canonical) { return (Get-AkWord -Key $Key) }
    return $Canonical
}

function New-AkLanguageError {
    param([Parameter(Mandatory)][string]$Key, [object[]]$Values = @())
    $recipe = New-AkLanguageText -Key $Key -Values $Values
    $errorValue = New-Object System.Management.Automation.RuntimeException($recipe.Canonical)
    $errorValue.Data['AkLanguageRecipe'] = $recipe
    $shown = Get-AkDisplayText $recipe
    $errorValue.ErrorRecord.ErrorDetails = New-Object System.Management.Automation.ErrorDetails($shown)
    return $errorValue
}

function Get-AkErrorText {
    param([Parameter(Mandatory)][Exception]$Exception)
    $canonical = $Exception.Message
    $recipe = $Exception.Data['AkLanguageRecipe']
    if ((Test-AkLanguageText $recipe) -and $recipe.Canonical -ceq $canonical) {
        try { return (Get-AkDisplayText $recipe) } catch { return $canonical }
    }
    return $canonical
}

function Get-AkExceptionText {
    param([Parameter(Mandatory)][Exception]$Exception, [AllowEmptyString()][string]$Canonical)
    $recipe = $Exception.Data['AkLanguageRecipe']
    if ((Test-AkLanguageText $recipe) -and $recipe.Canonical -ceq $Canonical) { return $recipe }
    return $Canonical
}

function Get-AkPlanReasonText {
    param([Parameter(Mandatory)][object]$Plan)
    $field = $Plan.PSObject.Properties['ReasonText']
    if ($null -ne $field -and (Test-AkLanguageText $field.Value) -and $field.Value.Canonical -ceq [string]$Plan.Reason) {
        return $field.Value
    }
    return [string]$Plan.Reason
}

function Resolve-AkLanguageChoice {
    param([string]$Domain, [string]$Value)
    $prefix = 'choice.' + $Domain + '.'
    foreach ($key in $script:AkLanguageReference.Keys) {
        if (-not $key.StartsWith($prefix, [StringComparison]::Ordinal)) { continue }
        if ($Value -ieq $script:AkLanguageReference[$key] -or $Value -ieq $script:AkLanguageWords[$key]) {
            return [string]$script:AkLanguageReference[$key]
        }
    }
    return $Value
}

function Test-AkYesAnswer {
    param([string]$Value)
    foreach ($key in @('choice.confirm.long', 'choice.confirm.short', 'choice.confirm_accent.long')) {
        if ($Value -ieq $script:AkLanguageReference[$key] -or $Value -ieq $script:AkLanguageWords[$key]) { return $true }
    }
    return $false
}

function Get-AkStepText {
    param([object[]]$Steps, [string]$Id, [string]$Canonical)
    foreach ($step in $Steps) {
        if ([string]$step.Id -cne $Id) { continue }
        $declared = $step.PSObject.Properties['DisplayKey']
        if ($null -ne $declared -and [string]$step.Name -ceq $Canonical) {
            return (Get-AkWord -Key ([string]$declared.Value))
        }
        break
    }
    return $Canonical
}

function Get-AkStatusText {
    param([string]$Status)
    switch -CaseSensitive ($Status) {
        'OK' { return (Get-AkWord -Key 'common.status.ok') }
        'FAILED' { return (Get-AkWord -Key 'common.status.failed') }
        'SKIPPED' { return (Get-AkWord -Key 'common.status.skipped') }
        'PARTIAL' { return (Get-AkWord -Key 'common.status.partial') }
        'PLAN' { return (Get-AkWord -Key 'common.status.plan') }
        'SELFTEST' { return (Get-AkWord -Key 'common.status.selftest') }
        'RUNNING' { return (Get-AkWord -Key 'common.status.running') }
        'working' { return (Get-AkWord -Key 'common.status.working') }
        'starting' { return (Get-AkWord -Key 'common.status.starting') }
        default { return $Status }
    }
}
