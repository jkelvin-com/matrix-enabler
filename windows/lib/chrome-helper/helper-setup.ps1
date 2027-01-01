# Shared by chrome-bar-close and chrome-auto-allow. One small helper runs for both,
# and it only does the jobs whose modules are installed.

$ChromeModules = 'chrome-bar-close', 'chrome-auto-allow'
$HelperDir = Join-Path $MeHome 'chrome'
$Launcher = Join-Path $HelperDir 'start.js'
$HelperSource = Join-Path $Root 'lib/chrome-helper'
$HelperFiles = 'helper.ps1', 'match.cs', 'watch.cs'

function Get-StartupCommand { "wscript.exe //B //E:JScript `"$Launcher`"" }

# Windows Script Host starts the helper with no window at all. It finds its own folder, so this stays plain ASCII.
function Get-LauncherText([string[]]$Jobs) {
    $flags = ''
    if ($Jobs -contains 'chrome-bar-close') { $flags += ' -CloseBar' }
    if ($Jobs -contains 'chrome-auto-allow') { $flags += ' -Allow' }
    @"
// Starts the Matrix Enabler Chrome helper without a window.
var dir = WScript.ScriptFullName.replace(/[^\\]+$/, '');
new ActiveXObject('WScript.Shell').Run('powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + dir + 'helper.ps1"$flags', 0, false);
"@
}
function Test-HelperFiles([string[]]$Jobs) {
    (Test-Path -LiteralPath $Launcher) -and [IO.File]::ReadAllText($Launcher) -ceq (Get-LauncherText $Jobs) -and
    (Get-Startup) -ceq (Get-StartupCommand) -and
    -not ($HelperFiles | Where-Object { -not (Test-SameFile (Join-Path $HelperSource $_) (Join-Path $HelperDir $_)) })
}
function Get-ChromeJobs { @($ChromeModules | Where-Object { Test-Installed $_ }) }

function Test-ChromeModule([string]$Name) { (Test-Installed $Name) -and (Test-HelperFiles (Get-ChromeJobs)) -and (Test-HelperRunning) }

function Install-ChromeModule([string]$Name) {
    if (Test-ChromeModule $Name) { Write-Line "${Name}: already installed"; return }
    if ($DryRun) { Write-Line "${Name}: would add $HelperDir and start it when you sign in"; return }
    Stop-Helper
    New-Folder $HelperDir
    New-Folder (Get-ModuleState $Name)
    foreach ($f in $HelperFiles) { Copy-Content (Join-Path $HelperSource $f) (Join-Path $HelperDir $f) }
    [IO.File]::WriteAllText($Launcher, (Get-LauncherText (Get-ChromeJobs)))
    Set-Startup (Get-StartupCommand)
    Start-Helper $Launcher
    for ($n = 0; $n -lt 60 -and -not (Test-HelperRunning); $n++) { Start-Sleep -Milliseconds 250 }
    if (-not (Test-HelperRunning)) { throw "the helper did not start. Look in $(Join-Path $HelperDir 'helper.log')." }
    Write-Line "${Name}: installed and running"
}

function Uninstall-ChromeModule([string]$Name) {
    Stop-Helper
    Remove-ModuleState $Name
    $jobs = @(Get-ChromeJobs)
    if ($jobs) {
        # The other module still needs the helper: start it again without this job.
        [IO.File]::WriteAllText($Launcher, (Get-LauncherText $jobs))
        Start-Helper $Launcher
    } else {
        Remove-Startup
        if (Test-Path -LiteralPath $HelperDir) { Remove-Item -LiteralPath $HelperDir -Recurse -Force }
    }
    Write-Line "${Name}: removed"
}
