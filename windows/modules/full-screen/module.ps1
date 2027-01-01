# Sets Windows Terminal's own "launchMode" setting to full screen. Nothing runs in the background.

function Test-Part { Test-TerminalKey 'launchMode' '"fullscreen"' }

function Install-Part {
    if (-not (Get-TerminalSettings)) {
        throw 'no Windows Terminal settings were found. Install Windows Terminal, open it once, then run this again.'
    }
    if ((Test-Installed 'full-screen') -and (Test-Part)) { Write-Line 'full-screen: already installed'; return }
    if ($DryRun) { Write-Line "full-screen: would set launchMode to fullscreen in $((Get-TerminalSettings) -join ' and ')"; return }
    Set-TerminalKey 'full-screen' 'launchMode' '"fullscreen"'
    Write-Line 'full-screen: installed. F11 leaves full screen.'
}

function Uninstall-Part {
    Restore-TerminalKey 'full-screen'
    Remove-ModuleState 'full-screen'
    Write-Line 'full-screen: removed'
}
