# Matrix Enabler Chrome helper. Each job is off unless its switch is given:
#   -CloseBar   closes the "Chrome is being controlled by automated test software" bar
#   -Allow      clicks Allow on the "Allow remote debugging?" box
#   -Check      looks once for both, presses nothing, prints what it found and the cost
param([switch]$CloseBar, [switch]$Allow, [switch]$Check)
$ErrorActionPreference = 'Stop'
$log = Join-Path $PSScriptRoot 'helper.log'
try {
    Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase
    $refs = [Windows.Automation.AutomationElement], [Windows.Automation.ControlType], [Windows.Rect], [Uri] | ForEach-Object { $_.Assembly.Location }
    Add-Type -Path (Join-Path $PSScriptRoot 'match.cs'), (Join-Path $PSScriptRoot 'watch.cs') -ReferencedAssemblies $refs
    if ($Check) { [MatrixEnabler.Watch]::Check(); return }
    [MatrixEnabler.Watch]::Run([bool]$CloseBar, [bool]$Allow, $log)
} catch {
    if ($Check) { throw }
    [IO.File]::AppendAllText($log, "ERROR $($_ | Out-String)")
    exit 1
}
