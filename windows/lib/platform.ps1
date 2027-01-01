# The few calls that only exist on Windows. The tests swap this file for a fake one.

$RunKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$RunName = 'MatrixEnablerChrome'

function Test-Admin {
    $me = New-Object Security.Principal.WindowsPrincipal ([Security.Principal.WindowsIdentity]::GetCurrent())
    $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}
function Get-DocumentsFolder { [Environment]::GetFolderPath('MyDocuments') }
function Get-WindowsText {
    $v = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    "$([Environment]::OSVersion.Version) build $($v.CurrentBuild).$($v.UBR) $($v.DisplayVersion), $env:PROCESSOR_ARCHITECTURE"
}
function Get-TerminalText {
    $p = Get-AppxPackage -Name 'Microsoft.WindowsTerminal*' -ErrorAction SilentlyContinue
    if ($p) { ($p | ForEach-Object { "$($_.Name) $($_.Version)" }) -join ', ' } else { 'not found as a Store app' }
}
function Get-ChromeText {
    foreach ($root in 'HKCU:', 'HKLM:') {
        $exe = (Get-ItemProperty "$root\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe" -ErrorAction SilentlyContinue).'(default)'
        if ($exe -and (Test-Path -LiteralPath $exe)) { return (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion }
    }
    'not found'
}

function Open-Link([string]$Url) { Start-Process $Url }
function Set-CopiedText([string]$Text) { Set-Clipboard -Value $Text }

# Starting at sign-in: one value under the current user's Run key. No administrator rights needed.
function Get-Startup { (Get-ItemProperty $RunKey -ErrorAction SilentlyContinue).$RunName }
function Set-Startup([string]$Command) {
    if (-not (Test-Path $RunKey)) { [void](New-Item $RunKey -Force) }
    Set-ItemProperty $RunKey -Name $RunName -Value $Command
}
function Remove-Startup { Remove-ItemProperty $RunKey -Name $RunName -ErrorAction SilentlyContinue }

function Test-HelperRunning {
    $m = $null
    if ([Threading.Mutex]::TryOpenExisting('Local\matrix-enabler-chrome', [ref]$m)) { $m.Dispose(); return $true }
    $false
}
function Start-Helper([string]$Launcher) {
    Start-Process (Join-Path $env:SystemRoot 'System32\wscript.exe') -ArgumentList '//B', '//E:JScript', "`"$Launcher`""
}
# Asks the helper to stop and waits for it.
function Stop-Helper {
    if (-not (Test-HelperRunning)) { return }
    $e = $null
    if ([Threading.EventWaitHandle]::TryOpenExisting('Local\matrix-enabler-chrome-stop', [ref]$e)) { [void]$e.Set(); $e.Dispose() }
    for ($n = 0; $n -lt 40 -and (Test-HelperRunning); $n++) { Start-Sleep -Milliseconds 250 }
    if (Test-HelperRunning) { throw 'the Chrome helper did not stop. Sign out and in, then run this again.' }
}
