# Interactive `hermes`, and resuming a chat with -c/--continue or -r/--resume, start with voice mode
# armed (press Ctrl+B once, then just talk). Skip once with: hermes.exe
# It types "/voice on" into this console window only, through the Windows console input queue.

function Test-MatrixEnablerVoice([string[]]$Arguments) {
    $n = $Arguments.Count
    if ($n -eq 0) { return $true }
    $first = $Arguments[0]; $val = ''
    if ($n -eq 1 -and $first -cin '-c', '--continue') { return $true }
    if ($n -eq 2 -and $first -cin '-c', '--continue', '-r', '--resume') { $val = $Arguments[1] }
    elseif ($n -eq 1 -and $first -cmatch '^--(continue|resume)=(.+)$') { $val = $Matches[2] }
    # One plain lowercase word could be a subcommand (hermes -c doctor): leave those alone.
    [bool]$val -and -not $val.StartsWith('-') -and ($val -ceq 'latest' -or $val -cmatch '[^a-z-]')
}

$MatrixEnablerTypeahead = Join-Path $PSScriptRoot 'typeahead.cs'

function hermes {
    $exe = Get-Command hermes -CommandType Application, ExternalScript -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $exe) { Write-Error 'hermes was not found on PATH.'; return }
    if ($MyInvocation.ExpectingInput) { $input | & $exe @args; return }
    $pass = @($args)
    # "hermes /voice on" is the same as bare hermes.
    if (($pass -join ' ') -ceq '/voice on') { $pass = @() }
    $typing = $null
    if ((Test-MatrixEnablerVoice $pass) -and -not [Console]::IsInputRedirected -and -not [Console]::IsOutputRedirected) {
        try {
            if (-not ('MatrixEnabler.Typeahead' -as [type])) { Add-Type -Path $MatrixEnablerTypeahead }
            $typing = [MatrixEnabler.Typeahead]::Start('/voice on')
        } catch { Write-Warning "voice-auto-on could not type for you, so type /voice on yourself. ($($_.Exception.Message))" }
    }
    try { & $exe @pass } finally { if ($typing) { $typing.Stop() } }
}
