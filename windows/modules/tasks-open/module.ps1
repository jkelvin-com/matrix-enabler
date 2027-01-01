# A Hermes desktop plugin. The app loads it by itself within a few seconds.

$Plugin = Join-Path $HermesDir 'desktop-plugins/expand-running-tasks/plugin.js'
$Source = Join-Path $ModDir 'plugin.js'

function Test-Part { Test-SameFile $Source $Plugin }

function Install-Part {
    if (Test-Part) { Write-Line 'tasks-open: already installed'; return }
    if ($DryRun) { Write-Line "tasks-open: would add $Plugin"; return }
    Install-OwnFile 'tasks-open' $Source $Plugin
    Write-Line 'tasks-open: installed'
}

function Uninstall-Part {
    Remove-OwnFile 'tasks-open' $Plugin
    Remove-TrackedFolder 'tasks-open'
    Remove-ModuleState 'tasks-open'
    Write-Line 'tasks-open: removed'
}
