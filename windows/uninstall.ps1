# Removes Matrix Enabler modules and puts back what was there before.
#   .\uninstall.ps1                 everything that is installed
#   .\uninstall.ps1 full-screen     one module
param(
    [Parameter(Position = 0, ValueFromRemainingArguments = $true)][string[]]$Modules = @(),
    [switch]$All,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Failed = $false
. (Join-Path $Root 'lib/common.ps1')
. (Join-Path $Root 'lib/platform.ps1')

try {
    $chosen = @(Resolve-Names $Modules)
    if ($All -or -not $chosen) { $chosen = $AllModules }
    Assert-System
    if ($DryRun) { Write-Host 'Dry run: nothing will be changed.' }
    $chosen = @($chosen | Where-Object { Test-Installed $_ })
    if (-not $chosen) { Write-Host 'Nothing to remove.'; exit 0 }
    Write-InstallLog "--- uninstall: $($chosen -join ' ')"
    foreach ($m in $chosen) {
        if ($DryRun) { Write-Host "${m}: would be removed and the old setup put back" }
        else { Invoke-Module 'Uninstall' $m }
    }
    if (-not $DryRun) {
        if ((Test-Path -LiteralPath $StateDir) -and -not (Get-ChildItem -LiteralPath $StateDir -Force)) { Remove-Item -LiteralPath $StateDir }
        Write-Host "Backups and the log are kept in $MeHome. Delete that folder when you no longer need it."
    }
} catch {
    Write-Host "Error: $($_.Exception.Message)" -ForegroundColor Red
    Write-InstallLog "ERROR: $($_ | Out-String)$($_.ScriptStackTrace)"
    exit 1
}
exit [int]$Failed
