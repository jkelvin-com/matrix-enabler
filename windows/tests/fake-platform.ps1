# Stands in for lib/platform.ps1 in the tests: no registry, no processes, no real folders.
$Fake = $env:MATRIX_ENABLER_FAKE
function Test-Admin { $false }
function Get-DocumentsFolder { Join-Path $env:USERPROFILE 'Documents' }
function Get-WindowsText { '10.0.26100 build 26100.1 24H2, AMD64' }
function Get-TerminalText { 'Microsoft.WindowsTerminal 1.22.0.0' }
function Get-ChromeText { '143.0.0.0' }
function Open-Link([string]$Url) { if (Test-Path (Join-Path $Fake 'no-mail-app')) { throw 'no app' }; [IO.File]::WriteAllText((Join-Path $Fake 'opened'), $Url) }
function Set-CopiedText([string]$Text) { [IO.File]::WriteAllText((Join-Path $Fake 'copied'), $Text) }
function Get-Startup { $f = Join-Path $Fake 'startup'; if (Test-Path $f) { [IO.File]::ReadAllText($f) } }
function Set-Startup([string]$Command) { [IO.File]::WriteAllText((Join-Path $Fake 'startup'), $Command) }
function Remove-Startup { Remove-Item (Join-Path $Fake 'startup') -ErrorAction SilentlyContinue }
function Test-HelperRunning { Test-Path (Join-Path $Fake 'running') }
function Start-Helper([string]$Launcher) { Copy-Item $Launcher (Join-Path $Fake 'running') }
function Stop-Helper { Remove-Item (Join-Path $Fake 'running') -ErrorAction SilentlyContinue }
