# Collects how the Windows test went into one plain text report. It sends nothing.
#   .\report.ps1            make the report, show it, then choose what to do with it
#   .\report.ps1 -NoMenu    only make and show it (for an AI helper or a script)
# Extra remarks: write them in tester-notes.txt in the .matrix-enabler folder of your home folder.
param([switch]$NoMenu)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$DryRun = $true   # a report never writes to the install log
. (Join-Path $Root 'lib/common.ps1')
. (Join-Path $Root 'lib/platform.ps1')
. (Join-Path $Root 'lib/redact.ps1')

function Get-Safe([scriptblock]$Work) {
    $ErrorActionPreference = 'Continue'   # 5.1 would stop on any error text from a program
    try { $r = (& $Work | Out-String).Trim(); if ($r) { $r } else { '(nothing)' } } catch { "could not be read: $($_.Exception.Message)" }
}
function Get-Tail([string]$Path, [int]$Lines) {
    if (Test-Path -LiteralPath $Path) { (Get-Content -LiteralPath $Path -Tail $Lines -Encoding UTF8) -join "`n" } else { '(no such file)' }
}

function Get-Status([string]$Name) {
    if ($Name -eq 'echo-cancel') { return 'coming soon' }
    if (-not (Test-Installed $Name)) { return 'not installed' }
    try {
        $good = & {
            $ModDir = Join-Path $Root "modules/$Name"
            . (Join-Path $ModDir 'module.ps1')
            Test-Part
        }
        if ($good) { 'installed, files and settings in place' } else { 'INSTALLED BUT NOT IN PLACE' }
    } catch { "INSTALLED, CHECK FAILED: $($_.Exception.Message)" }
}

function Get-Fixes {
    if (-not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) { return 'git was not found, so changes could not be listed.' }
    $ErrorActionPreference = 'Continue'
    $repo = Split-Path -Parent $Root
    if (Test-Path -LiteralPath (Join-Path $repo '.git')) {
        "Compared with commit $(& git -C $repo rev-parse --short HEAD 2>$null)"
        & git -C $repo -c core.quotepath=off diff --no-color --no-ext-diff HEAD 2>$null
        foreach ($f in (& git -C $repo -c core.quotepath=off ls-files --others --exclude-standard 2>$null)) {
            Push-Location -LiteralPath $repo
            try { & git diff --no-color --no-ext-diff --no-index -- /dev/null $f 2>$null } finally { Pop-Location }
        }
    } elseif (Test-Path -LiteralPath (Join-Path $MeHome 'original')) {
        'Compared with the first version that ran on this PC'
        & git -c core.quotepath=off diff --no-color --no-ext-diff --no-index -- (Join-Path $MeHome 'original') $Root 2>$null
    } else { 'No first version was kept, so changes could not be listed.' }
}

function Get-ReportText {
    $notes = Join-Path $MeHome 'tester-notes.txt'
    @(
        'MATRIX ENABLER FOR WINDOWS: TEST REPORT'
        "Version: $Version"
        "Made: $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
        ''
        '== Versions =='
        "Windows: $(Get-Safe { Get-WindowsText })"
        "PowerShell: $($PSVersionTable.PSVersion) $($PSVersionTable.PSEdition), script policy $(Get-Safe { Get-ExecutionPolicy })"
        "Windows Terminal: $(Get-Safe { Get-TerminalText })"
        "Chrome: $(Get-Safe { Get-ChromeText })"
        "Hermes: $(Get-Safe { & (Get-Command hermes -CommandType Application, ExternalScript | Select-Object -First 1) --version 2>$null })"
        ''
        '== Modules =='
        foreach ($m in $AllModules) { "${m}: $(Get-Status $m)" }
        ''
        '== Tester notes =='
        if (Test-Path -LiteralPath $notes) { Get-Tail $notes 200 } else { '(none)' }
        ''
        '== Install log, last 120 lines =='
        Get-Tail $LogFile 120
        ''
        '== Chrome helper log, last 40 lines =='
        Get-Tail (Join-Path $MeHome 'chrome/helper.log') 40
        ''
        '== Fixes made to the scripts =='
        Get-Safe { Get-Fixes }
        ''
        '== End of report =='
    ) -join "`n"
}

function Open-Link([string]$Url) { Start-Process $Url }

$words = Get-PrivateWords
$report = Protect-Text (Get-ReportText) $words
New-Folder $MeHome
$file = Join-Path $MeHome 'report.txt'
[IO.File]::WriteAllText($file, $report.Replace("`n", [Environment]::NewLine), (New-Object Text.UTF8Encoding $true))

Write-Host $report
Write-Host ''
Write-Host 'This is the whole report. It is saved as report.txt in the .matrix-enabler folder of your home folder.' -ForegroundColor Green
Write-Host 'Nothing was sent. Names, home folders, emails, keys and tokens were taken out, but a script can miss something.'
if ($NoMenu) { exit 0 }

if ((Read-Host 'Please read all of it. If something private is left, stop here. Type yes to go on') -ne 'yes') {
    Write-Host 'Stopped. Nothing was sent.'; exit 0
}
$contact = Import-PowerShellDataFile -LiteralPath (Join-Path $Root 'contact.psd1')
# WhatsApp and email are offered only when contact.psd1 has an address for them.
$choices = @('1', '2')
Write-Host ''
Write-Host '  1) Copy the report as plain text'
Write-Host '  2) Copy it and open a GitHub issue draft (issues are public)'
if ($contact.WhatsApp) { $choices += '3'; Write-Host '  3) Copy it and open WhatsApp' }
if ($contact.Email) { $choices += '4'; Write-Host '  4) Copy it and open an email draft' }
Write-Host '  q) Nothing'
Write-Host ''
Write-Host 'The page or draft opens almost empty. You paste the report (Ctrl+V) and you press send.'
$pick = Read-Host 'Choice'
if ($pick -notin $choices) { Write-Host 'Nothing was sent.'; exit 0 }
Set-Clipboard -Value $report
Write-Host 'The report is on the clipboard.'
# The report itself is never put in a link: links end up in browser history, and long ones get cut.
$title = [Uri]::EscapeDataString('Matrix Enabler Windows test report')
$hint = [Uri]::EscapeDataString("Matrix Enabler Windows test report:`n`n(paste the report here with Ctrl+V)")
switch ($pick) {
    '2' { Open-Link "$($contact.Issues)?title=$title&body=$hint" }
    '3' { Open-Link "https://wa.me/$($contact.WhatsApp)?text=$hint" }
    '4' { Open-Link "mailto:$($contact.Email)?subject=$title&body=$hint" }
}
