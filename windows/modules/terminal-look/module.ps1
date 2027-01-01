# Adds the "Hermes Cyberpunk" profile to Windows Terminal as a JSON fragment and makes it the default.

$Guid = '"{70f7ddae-4339-5fbb-8e51-c92fc8113203}"'
$Fragment = Join-Path $env:LOCALAPPDATA 'Microsoft/Windows Terminal/Fragments/matrix-enabler/hermes-cyberpunk.json'
# Windows Terminal has one window size for all profiles, in settings.json. Each key keeps its own state folder.
$Size = [ordered]@{ initialCols = '111'; initialRows = '39' }

# The window opens the same PowerShell that ran the installer. RemoteSigned counts for that window only:
# without it a fresh Windows does not load the profile that voice-auto-on needs.
function Get-FragmentText {
    $exe = if ($PSVersionTable.PSEdition -eq 'Core') { 'pwsh.exe' } else { 'powershell.exe' }
    # Continue the last chat. With no earlier chat hermes -c stops with an error, so start a new one.
    # (Windows PowerShell 5.1 has no ||.)
    $Start = 'hermes -c; if ($LASTEXITCODE) { hermes }'
    [IO.File]::ReadAllText((Join-Path $ModDir 'fragment.json')).Replace('@COMMANDLINE@', "$exe -NoLogo -NoExit -ExecutionPolicy RemoteSigned -Command \`"$Start\`"")
}

function Test-Part {
    (Test-Path -LiteralPath $Fragment) -and [IO.File]::ReadAllText($Fragment) -match 'Hermes Cyberpunk' -and (Test-TerminalKey 'defaultProfile' $Guid) -and
    -not ($Size.Keys | Where-Object { -not (Test-TerminalKey $_ $Size[$_]) })
}

function Install-Part {
    if (-not (Get-TerminalSettings)) {
        throw 'no Windows Terminal settings were found. Install Windows Terminal, open it once, then run this again.'
    }
    if ((Test-Installed 'terminal-look') -and (Test-Part) -and [IO.File]::ReadAllText($Fragment) -ceq (Get-FragmentText)) {
        Write-Line 'terminal-look: already installed'; return
    }
    if ($DryRun) { Write-Line "terminal-look: would add $Fragment and make 'Hermes Cyberpunk' the default profile, with windows of 111 x 39"; return }
    $tmp = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($tmp, (Get-FragmentText))
        Install-OwnFile 'terminal-look' $tmp $Fragment
    } finally { Remove-Item -LiteralPath $tmp }
    Set-TerminalKey 'terminal-look' 'defaultProfile' $Guid
    foreach ($k in $Size.Keys) { Set-TerminalKey "terminal-look/$k" $k $Size[$k] }
    Write-Line 'terminal-look: installed. Close every Windows Terminal window and open it again.'
}

function Uninstall-Part {
    foreach ($k in $Size.Keys) { Restore-TerminalKey "terminal-look/$k" }
    Restore-TerminalKey 'terminal-look'
    Remove-OwnFile 'terminal-look' $Fragment
    Remove-TrackedFolder 'terminal-look'
    Remove-ModuleState 'terminal-look'
    Write-Line 'terminal-look: removed. Close every Windows Terminal window and open it again.'
}
