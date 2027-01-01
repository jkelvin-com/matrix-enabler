# Matrix Enabler installer for Windows (beta). Pick modules from the menu or by name.
param(
    [Parameter(Position = 0, ValueFromRemainingArguments = $true)][string[]]$Modules = @(),
    [switch]$All,
    [switch]$NoChromeAutoAllow,
    [switch]$DryRun,
    [switch]$Help
)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Failed = $false
. (Join-Path $Root 'lib/common.ps1')
. (Join-Path $Root 'lib/platform.ps1')

function Show-Usage {
    Write-Host "Matrix Enabler v$Version for Windows (beta)"
    Write-Host @'
Usage: .\install.ps1 [module names] [-All] [-NoChromeAutoAllow] [-DryRun]

With no module names you get a menu.

  terminal-look       green on black Windows Terminal profile that starts Hermes
  full-screen         optional: Windows Terminal opens in full screen
  voice-auto-on       hermes starts with voice mode on
  echo-cancel         not available on Windows
  tasks-open          running tasks list opens by itself in the desktop app
  waveform-fix        optional: patches the Hermes app source
  chrome-bar-close    closes Chrome's "automated test software" bar
  chrome-auto-allow   clicks Allow on Chrome's "Allow remote debugging?" box.
                      Any program on this PC could then control Chrome and
                      the accounts signed in to it.

  -All                everything except full-screen and waveform-fix
  -NoChromeAutoAllow  leave chrome-auto-allow out
  -DryRun             show what would change, change nothing
'@
}

function Read-Menu {
    Write-Host "Matrix Enabler v$Version for Windows (beta): choose modules"
    $n = 0
    foreach ($m in $AllModules) {
        $n++
        $mark = if (Test-Installed $m) { ' [installed]' } else { '' }
        Write-Host "  $n) ${m}: $($Describe[$m])$mark"
    }
    $picks = Read-Host 'Numbers with spaces (example: 1 3), Enter or a for all except 2 and 6, q to quit'
    if (-not $picks.Trim()) { $picks = 'a' }
    foreach ($p in ($picks.Trim() -split '[,\s]+')) {
        if ($p -eq 'q') { exit 0 }
        elseif ($p -eq 'a') { $DefaultModules }
        elseif ($p -match '^[1-8]$') {
            $m = $AllModules[[int]$p - 1]
            if ($m -eq 'waveform-fix' -and
                (Read-Host 'waveform-fix edits the Hermes app source, and a Hermes update may drop it. Continue? [y/N]') -notmatch '^(y|yes)$') { continue }
            $m
        } else { throw "'$p' is not a choice." }
    }
}

# Without git there is nothing to compare a tester's fixes with, so keep a copy of the first version that ran.
function Save-Baseline {
    $to = Join-Path $MeHome 'original'
    if ((Test-Path -LiteralPath $to) -or (Test-Path -LiteralPath (Join-Path (Split-Path -Parent $Root) '.git'))) { return }
    New-Folder $MeHome
    Copy-Item -LiteralPath $Root -Destination $to -Recurse
}

try {
    if ($Help) { Show-Usage; exit 0 }
    $chosen = @(Resolve-Names $Modules)
    if ($All) { $chosen += $DefaultModules }
    Assert-System
    Assert-Hermes
    if (-not $chosen) { $chosen = @(Read-Menu) }
    if ($NoChromeAutoAllow) { $chosen = @($chosen | Where-Object { $_ -ne 'chrome-auto-allow' }) }
    if (-not $chosen) { Write-Host 'Nothing chosen.'; exit 0 }

    if ($DryRun) { Write-Host 'Dry run: nothing will be changed.' }
    else { New-Folder $MeHome; Save-Baseline; Write-InstallLog "--- install: $($chosen -join ' ')" }
    # Before v3.6.9.2 full-screen was in the default set. Take it away, unless it was asked for by name.
    $asked = Join-Path (Get-ModuleState 'full-screen') 'asked'
    if ($chosen -notcontains 'full-screen' -and (Test-Installed 'full-screen') -and -not (Test-Path -LiteralPath $asked)) {
        Write-Line 'full-screen: no longer in the default set. Keep it with: .\install.ps1 full-screen'
        if ($DryRun) { Write-Line 'full-screen: would be removed' } else { Invoke-Module 'Uninstall' 'full-screen' }
    }
    foreach ($m in $AllModules) { if ($chosen -contains $m) { Invoke-Module 'Install' $m } }
    if (-not $DryRun -and $chosen -contains 'full-screen' -and (Test-Installed 'full-screen')) { [IO.File]::WriteAllText($asked, '') }

    if (-not $DryRun) {
        if (Test-Path -LiteralPath $Backups) { Write-Host "Backups: $Backups" }
        Write-Host 'Undo any time with .\uninstall.ps1'
        Write-Host 'This Windows version is a beta. Please tell us how it went: .\report.ps1 (it sends nothing by itself)'
    }
} catch {
    Write-Host "Error: $($_.Exception.Message)" -ForegroundColor Red
    Write-InstallLog "ERROR: $($_ | Out-String)$($_.ScriptStackTrace)"
    exit 1
}
exit [int]$Failed
