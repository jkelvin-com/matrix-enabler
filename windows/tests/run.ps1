# Tests on a copy of this folder with made-up user folders. Your real setup is never touched:
# the registry and process calls are replaced by tests/fake-platform.ps1.
# Runs on Windows, and with PowerShell 7 on a Mac or Linux.
# Optional: $env:HERMES_SRC = path of a hermes-agent git checkout also tests waveform-fix on a copy of one file.
$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $PSScriptRoot
$Shell = (Get-Process -Id $PID).Path
$T = Join-Path ([IO.Path]::GetTempPath()) "matrix-enabler-test-$PID"
$script:Pass = 0; $script:Bad = 0
$Saved = @{}
foreach ($n in 'USERPROFILE', 'LOCALAPPDATA', 'HERMES_HOME', 'MATRIX_ENABLER_HOME', 'MATRIX_ENABLER_FAKE', 'OS', 'PATH', 'USERNAME', 'COMPUTERNAME') {
    $Saved[$n] = [Environment]::GetEnvironmentVariable($n)
}

function Test-That([string]$What, [scriptblock]$Check) {
    $good = $false; $why = ''
    try { $good = [bool](& $Check | Select-Object -Last 1) } catch { $why = " ($($_.Exception.Message))" }
    if ($good) { $script:Pass++; "ok   $What" } else { $script:Bad++; "FAIL $What$why" }
}
function Invoke-Script([string]$Name) {
    $ErrorActionPreference = 'Continue'
    $script:Out = (& $Shell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Copy $Name) @args 2>&1 | Out-String)
    $LASTEXITCODE -eq 0
}
# Every file and folder with its bytes, without our own folder.
function Get-Snapshot {
    (Get-ChildItem -LiteralPath $U -Recurse -Force | Where-Object { $_.FullName -notmatch '[\\/]\.matrix-enabler([\\/]|$)' } | Sort-Object FullName | ForEach-Object {
        if ($_.PSIsContainer) { $_.FullName } else { "$($_.FullName) $([Convert]::ToBase64String([IO.File]::ReadAllBytes($_.FullName)))" }
    }) -join "`n"
}
function Write-File([string]$Path, [string]$Text, $Encoding = (New-Object Text.UTF8Encoding $false)) {
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $Path)); [IO.File]::WriteAllText($Path, $Text, $Encoding)
}
$Accent = [string][char]0xE9
$RichJson = "// my settings`r`n{`r`n    /* `"launchMode`": `"no`" */`r`n    `"`$schema`": `"https://aka.ms/terminal-profiles-schema`",`r`n    `"defaultProfile`": `"{61c54bbd-c2c6-5271-96e7-009a87ff44bf}`", // mine`r`n    `"profiles`": { `"defaults`": { `"launchMode`": `"x`" }, `"list`": [ { `"name`": `"caf$Accent }`" }, ] },`r`n    `"theme`": `"dark`"`r`n}`r`n"

# rich: settings of its own. bare: almost nothing. The folder name has a space and an accent on purpose.
function New-Fixture([string]$Name, [string]$Kind) {
    $script:U = Join-Path $T "$Name/Zo$Accent Tester"
    $env:USERPROFILE = $U; $env:LOCALAPPDATA = Join-Path $U 'AppData/Local'; $env:MATRIX_ENABLER_FAKE = $U
    $script:Json = Join-Path $env:LOCALAPPDATA 'Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/settings.json'
    $script:Json2 = Join-Path $env:LOCALAPPDATA 'Microsoft/Windows Terminal/settings.json'
    $script:Prof = Join-Path $U 'Documents/WindowsPowerShell/Microsoft.PowerShell_profile.ps1'
    $script:Prof7 = Join-Path $U 'Documents/PowerShell/Microsoft.PowerShell_profile.ps1'
    $script:Plug = Join-Path $env:LOCALAPPDATA 'hermes/desktop-plugins/expand-running-tasks/plugin.js'
    [void][IO.Directory]::CreateDirectory((Join-Path $env:LOCALAPPDATA 'hermes/hermes-agent'))
    if ($Kind -eq 'rich') {
        Write-File $Json $RichJson
        Write-File $Json2 '{"launchMode":"maximized"}' (New-Object Text.UTF8Encoding $true)
        Write-File $Prof "`$a = 'caf$Accent'`r`n# no newline at the end" ([Text.Encoding]::GetEncoding(28591))
        Write-File $Prof7 "# utf-16 $Accent`r`n" ([Text.Encoding]::Unicode)
        Write-File $Plug '// mine'
        Write-File (Join-Path $env:LOCALAPPDATA 'Microsoft/Windows Terminal/Fragments/matrix-enabler/hermes-cyberpunk.json') '{}'
    } else { Write-File $Json '{}' }
    if ($env:HERMES_SRC) {
        $f = 'apps/desktop/src/app/chat/composer/hooks/use-voice-conversation.ts'; $to = Join-Path $env:LOCALAPPDATA 'hermes/hermes-agent'
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent (Join-Path $to $f)))
        Write-File (Join-Path $to $f) (((& git -C $env:HERMES_SRC show "HEAD:$f") -join "`n") + "`n")
        & git -C $to init -q
    }
}
# Settings with comments and spare commas, read the way Windows Terminal does.
function Read-Loose([string]$Path) {
    $x = [IO.File]::ReadAllText($Path)
    $x = [regex]::Replace($x, '("(?:[^"\\]|\\.)*")|//[^\r\n]*|/\*[\s\S]*?\*/', '$1')
    [regex]::Replace($x, ',(\s*[}\]])', '$1') | ConvertFrom-Json
}

try {
    $Copy = Join-Path $T 'copy/windows'
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $Copy))
    Copy-Item -LiteralPath $Here -Destination $Copy -Recurse
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'fake-platform.ps1') -Destination (Join-Path $Copy 'lib/platform.ps1') -Force
    $env:OS = 'Windows_NT'; $env:HERMES_HOME = $null; $env:MATRIX_ENABLER_HOME = $null
    $env:USERNAME = 'zoetester'; $env:COMPUTERNAME = 'ZOE-LAPTOP'

    # --- the files themselves
    Test-That 'every script parses and is plain ASCII' {
        $n = 0
        foreach ($f in Get-ChildItem -LiteralPath $Here -Recurse -Include *.ps1, *.psd1, *.cs) {
            if ([IO.File]::ReadAllText($f.FullName) -match '[^\x00-\x7F]') { throw "$($f.Name) is not ASCII" }
            if ($f.Extension -eq '.cs') { continue }
            $e = $null; [void][Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$null, [ref]$e)
            if ($e) { throw "$($f.Name): $($e[0].Message)" }
            $n++
        }
        $n -gt 10
    }
    Test-That 'fragment.json is valid and complete' {
        $j = [IO.File]::ReadAllText((Join-Path $Here 'modules/terminal-look/fragment.json')) | ConvertFrom-Json
        $colors = @($j.schemes[0].PSObject.Properties | Where-Object { $_.Value -match '^#[0-9A-F]{6}$' })
        $j.profiles[0].colorScheme -eq $j.schemes[0].name -and $colors.Count -eq 20
    }
    Test-That 'chrome: matches only the bar X and the box Allow' {
        Add-Type -Path (Join-Path $Here 'lib/chrome-helper/match.cs'), (Join-Path $PSScriptRoot 'match-test.cs')
        $r = [MatchTest]::Run(); if ($r) { throw ($r -join ', ') }; $true
    }
    Test-That 'voice: typeahead.cs compiles' { Add-Type -Path (Join-Path $Here 'modules/voice-auto-on/typeahead.cs'); $true }

    # --- install, repeat, uninstall
    $mods = 'terminal-look', 'full-screen', 'voice-auto-on', 'tasks-open', 'chrome-bar-close', 'chrome-auto-allow'
    if ($env:HERMES_SRC) { $mods += 'waveform-fix' }
    foreach ($kind in 'rich', 'bare') {
        foreach ($m in $mods) {
            New-Fixture "$kind-$m" $kind; $before = Get-Snapshot
            Test-That "$kind ${m}: dry run changes nothing" { (Invoke-Script 'install.ps1' $m -DryRun) -and $Out -match 'would' -and (Get-Snapshot) -ceq $before -and -not (Test-Path (Join-Path $U '.matrix-enabler')) }
            Test-That "$kind ${m}: installs" { (Invoke-Script 'install.ps1' $m) -and (Get-Snapshot) -cne $before }
            $one = Get-Snapshot
            Test-That "$kind ${m}: second run changes nothing" { (Invoke-Script 'install.ps1' $m) -and $Out -match 'already' -and (Get-Snapshot) -ceq $one }
            Test-That "$kind ${m}: uninstall restores everything" { (Invoke-Script 'uninstall.ps1') -and (Get-Snapshot) -ceq $before }
        }
        New-Fixture "$kind-all" $kind; $before = Get-Snapshot
        Test-That "$kind all: installs, settings still valid" {
            $ok = Invoke-Script 'install.ps1' ($mods -join ',')
            $j = Read-Loose $Json
            $f = Read-Loose (Join-Path $env:LOCALAPPDATA 'Microsoft/Windows Terminal/Fragments/matrix-enabler/hermes-cyberpunk.json')
            $ok -and $j.launchMode -eq 'fullscreen' -and $j.defaultProfile -eq $f.profiles[0].guid -and $f.profiles[0].commandline -match '-Command "hermes -c; if \(\$LASTEXITCODE\) \{ hermes \}"$' -and $j.initialCols -eq 111 -and $j.initialRows -eq 39
        }
        Test-That "$kind all: uninstall in mixed order restores everything" {
            (Invoke-Script 'uninstall.ps1' 'chrome-bar-close' 'terminal-look') -and (Invoke-Script 'uninstall.ps1' 'voice-auto-on') -and
            (Invoke-Script 'uninstall.ps1') -and (Get-Snapshot) -ceq $before -and -not (Test-Path (Join-Path $U '.matrix-enabler/state'))
        }
    }

    New-Fixture 'edits' 'rich'
    Test-That 'later user edits survive an uninstall' {
        [void](Invoke-Script 'install.ps1' 'full-screen' -All)
        [IO.File]::AppendAllText($Prof, "Set-Alias later ls`n")
        [IO.File]::WriteAllText($Json, [IO.File]::ReadAllText($Json).Replace('"fullscreen"', '"focus"').Replace('"dark"', '"light"'))
        $ok = Invoke-Script 'uninstall.ps1'
        $j = Read-Loose $Json; $p = [IO.File]::ReadAllText($Prof)
        $ok -and $j.launchMode -eq 'focus' -and $j.theme -eq 'light' -and $j.defaultProfile -match '^\{61c5' -and $p -match 'later' -and $p -notmatch 'matrix-enabler'
    }
    New-Fixture 'upgrade' 'rich'; $before = Get-Snapshot
    $mode = { (Read-Loose $Json).launchMode }; $asked = Join-Path $U '.matrix-enabler/state/full-screen/asked'
    Test-That 'upgrade: the old automatic full screen is removed' {
        # Installs from before v3.6.9.2 have no "asked" file.
        [void](Invoke-Script 'install.ps1' 'full-screen'); Remove-Item -LiteralPath $asked; $old = Get-Snapshot
        $dry = (Invoke-Script 'install.ps1' -All -DryRun) -and $Out -match 'full-screen: would be removed' -and (Get-Snapshot) -ceq $old
        $dry -and (Invoke-Script 'install.ps1' -All) -and -not (& $mode) -and -not (Test-Path -LiteralPath (Split-Path -Parent $asked))
    }
    Test-That 'upgrade: uninstall restores everything' { (Invoke-Script 'uninstall.ps1') -and (Get-Snapshot) -ceq $before }
    Test-That 'upgrade: full-screen stays when asked for' {
        [void](Invoke-Script 'install.ps1' 'full-screen'); Remove-Item -LiteralPath $asked
        (Invoke-Script 'install.ps1' 'full-screen' -All) -and (& $mode) -eq 'fullscreen' -and (Invoke-Script 'install.ps1' -All) -and (& $mode) -eq 'fullscreen'
    }
    Test-That 'profile command: a new chat only when there is no earlier one' {
        New-Fixture 'start' 'bare'; [void](Invoke-Script 'install.ps1' 'terminal-look')
        $f = Read-Loose (Join-Path $env:LOCALAPPDATA 'Microsoft/Windows Terminal/Fragments/matrix-enabler/hermes-cyberpunk.json')
        $start = [regex]::Match($f.profiles[0].commandline, '-Command "(.*)"$').Groups[1].Value
        $bin = Join-Path $U 'bin'; $env:PATH = $bin + [IO.Path]::PathSeparator + $Saved['PATH']
        $x = foreach ($code in 1, 0) {
            Write-File (Join-Path $bin 'hermes.ps1') "Write-Output `"ARGS[`$args]`"; if (`$args) { exit $code }; exit 0"
            (& $Shell -NoProfile -ExecutionPolicy Bypass -Command $start) -join ''
        }
        $env:PATH = $Saved['PATH']
        $x[0] -ceq 'ARGS[-c]ARGS[]' -and $x[1] -ceq 'ARGS[-c]'
    }
    New-Fixture 'broken' 'bare'; Write-File $Json '{ "a": [1, '; $before = Get-Snapshot
    Test-That 'broken settings.json is left alone and reported' { -not (Invoke-Script 'install.ps1' 'full-screen') -and $Out -match 'left alone' -and (Get-Snapshot) -ceq $before }
    New-Fixture 'noterminal' 'bare'; Remove-Item -LiteralPath $Json; $before = Get-Snapshot
    Test-That 'no Windows Terminal: says so, changes nothing' { -not (Invoke-Script 'install.ps1' 'terminal-look,full-screen') -and $Out -match 'open it once' -and (Get-Snapshot) -ceq $before }
    New-Fixture 'alias' 'bare'; foreach ($p in $Prof, $Prof7) { Write-File $p 'Set-Alias hermes foo' }; $before = Get-Snapshot
    Test-That 'own hermes alias: skipped' { (Invoke-Script 'install.ps1' 'voice-auto-on') -and $Out -match 'already has its own' -and (Get-Snapshot) -ceq $before }

    # --- chrome jobs
    New-Fixture 'chrome' 'bare'; $before = Get-Snapshot
    $jobs = { [regex]::Match([IO.File]::ReadAllText((Join-Path $U 'running')), 'helper\.ps1"(.*?)'',').Groups[1].Value.Trim() }
    Test-That 'chrome: bar module alone never allows, no warning' { (Invoke-Script 'install.ps1' 'chrome-bar-close') -and (& $jobs) -ceq '-CloseBar' -and $Out -notmatch 'WARNING' }
    Test-That 'chrome: auto-allow warns and is added' { (Invoke-Script 'install.ps1' 'chrome-auto-allow') -and (& $jobs) -ceq '-CloseBar -Allow' -and $Out -match 'Any program on this PC could then control Chrome' -and $Out -match 'uninstall.ps1 chrome-auto-allow' }
    Test-That 'chrome: removing auto-allow keeps the bar module' { (Invoke-Script 'uninstall.ps1' 'chrome-auto-allow') -and (& $jobs) -ceq '-CloseBar' }
    Test-That 'chrome: nothing is left after both' { (Invoke-Script 'uninstall.ps1') -and (Get-Snapshot) -ceq $before -and -not (Test-Path (Join-Path $U '.matrix-enabler/chrome')) }

    # --- flags
    New-Fixture 'flags' 'bare'
    Test-That '-All leaves out full-screen and waveform-fix, has auto-allow with its warning' { (Invoke-Script 'install.ps1' -All -DryRun) -and $Out -notmatch 'waveform|full-screen' -and $Out -match 'chrome-auto-allow: would' -and $Out -match 'WARNING' }
    Test-That '-NoChromeAutoAllow leaves it out' { (Invoke-Script 'install.ps1' -All -NoChromeAutoAllow -DryRun) -and $Out -match 'chrome-bar-close: would' -and $Out -notmatch 'auto-allow|WARNING' }
    Test-That 'echo-cancel says it is not available' { (Invoke-Script 'install.ps1' 'echo-cancel') -and $Out -match 'not available on Windows' }
    Test-That 'menu: installs what was picked' {
        $x = '3 5' | & $Shell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Copy 'install.ps1') -DryRun | Out-String
        $x -match 'voice-auto-on: would' -and $x -match 'tasks-open: would' -and $x -notmatch 'terminal-look: would'
    }
    Test-That 'unknown module fails' { -not (Invoke-Script 'install.ps1' 'nope') }
    Remove-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'hermes') -Recurse -Force
    $env:PATH = $T
    Test-That 'stops when Hermes is missing' { -not (Invoke-Script 'install.ps1' -All) -and $Out -match 'was not found' }
    $env:PATH = $Saved['PATH']

    # --- when voice is typed
    . (Join-Path $Here 'modules/voice-auto-on/voice-auto-on.ps1')
    Test-That 'voice: only for a chat, not for subcommands' {
        $yes = @(), @('-c'), @('--continue'), @('-c', 'latest'), @('-r', '20270101_ab12'), @('--resume=My chat')
        $no = @('doctor'), @('-c', 'doctor'), @('-r'), @('--version'), @('-z', 'hi'), @('-r', '-x'), @('-c', 'My chat', '--tui')
        foreach ($a in $yes) { if (-not (Test-MatrixEnablerVoice $a)) { throw "no: $a" } }
        foreach ($a in $no) { if (Test-MatrixEnablerVoice $a) { throw "yes: $a" } }
        $true
    }
    Test-That 'voice: arguments and exit code pass through the profile block' {
        New-Fixture 'voice' 'bare'
        [void](Invoke-Script 'install.ps1' 'voice-auto-on')
        $bin = Join-Path $U 'bin'
        Write-File (Join-Path $bin 'hermes.ps1') 'Write-Output "ARGS[$($args -join "|")]"; exit 7'
        $env:PATH = $bin + [IO.Path]::PathSeparator + $Saved['PATH']
        $x = & $Shell -NoProfile -ExecutionPolicy Bypass -Command ". '$Prof'; hermes -c 'my chat' --x=1; `"CODE`$LASTEXITCODE`"" | Out-String
        $env:PATH = $Saved['PATH']
        $x -match 'ARGS\[-c\|my chat\|--x=1\]' -and $x -match 'CODE7'
    }

    # --- report
    New-Fixture 'report' 'bare'
    Test-That 'report: redacted, complete, shows fixes, sends nothing' {
        [void](Invoke-Script 'install.ps1' 'tasks-open')
        $hex = 'a1b2c3d4' * 5
        $secrets = @("C:\Users\Zoe Tester\x.txt", 'C:\\Users\\Zoe Tester\\y', ('/c/Use' + 'rs/ztest/z'), ('zoe.t' + '@example.com'), ('sk-' + 'ant-abc123DEF456ghi789'), ('ghp' + '_abcdefghij0123456789'),
            'OPENAI_API_KEY=hunter2hunter', '"password": "open sesame"', 'Authorization: Bearer abc.def.ghi', "id $hex", 'on ZOE-LAPTOP as zoetester', 'call +60 12-345 6789', 'https://bob:pw12@host/a?token=qq77', 'at 192.168.1.23')
        Write-File (Join-Path $U '.matrix-enabler/tester-notes.txt') ($secrets -join "`n")
        [IO.File]::AppendAllText((Join-Path $Copy 'modules/tasks-open/module.ps1'), "# fixed-by-tester`n")
        $ok = Invoke-Script 'report.ps1' -NoMenu
        $saved = [IO.File]::ReadAllText((Join-Path $U '.matrix-enabler/report.txt'))
        foreach ($leak in 'Zoe', 'ztest', 'example.com', 'abc123DEF', 'ghp_', 'hunter2', 'sesame', 'abc.def', $hex, 'LAPTOP', '345 6789', 'pw12', 'qq77', '192.168.1', "Zo$Accent") {
            if ($saved -match [regex]::Escape($leak) -or $Out -match [regex]::Escape($leak)) { throw "leaked: $leak" }
        }
        foreach ($want in 'Windows: 10.0.26100', 'tasks-open: ', 'full-screen: not installed', '\+# fixed-by-tester', '--- install: tasks-open', 'End of report') {
            if ($saved -notmatch $want) { throw "missing: $want" }
        }
        $ok -and $Out -match 'Nothing was sent'
    }
    Test-That 'contact.psd1 holds only the public contacts' {
        $c = Import-PowerShellDataFile (Join-Path $Here 'contact.psd1')
        $c.Count -eq 2 -and $c.Email -ceq 'bug-matrix@jkelvin.com' -and $c.Issues -ceq 'https://github.com/jkelvin-com/matrix-enabler/issues/new'
    }
    # Answers the menu. The fake platform writes the link and the clipboard to files instead.
    $choose = {
        foreach ($f in 'opened', 'copied') { Remove-Item -LiteralPath (Join-Path $U $f) -ErrorAction SilentlyContinue }
        $script:Out = $args | & $Shell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Copy 'report.ps1') | Out-String
        $script:Link, $script:Clip = foreach ($f in 'opened', 'copied') { $p = Join-Path $U $f; if (Test-Path -LiteralPath $p) { [IO.File]::ReadAllText($p) } else { '' } }
    }
    $mail = 'mailto:bug-matrix@jkelvin.com?subject=Matrix%20Enabler%20Windows%20bug%20report&body='
    New-Fixture 'send' 'bare'; $env:PATH = $T   # no hermes and no git, so the report is short
    Test-That 'report: nothing is opened or copied without a yes and a choice' {
        & $choose 'no'; $a = $Link + $Clip; & $choose 'yes' 'q'
        -not ($a + $Link + $Clip) -and $Out -match 'Nothing was sent\.\s*$'
    }
    Test-That 'report: a short one goes into the email draft' {
        & $choose 'yes' '1'
        $Link.StartsWith($mail) -and $Link.Length -le 2000 -and [Uri]::UnescapeDataString($Link.Substring($mail.Length)).Replace("`r`n", "`n") -ceq $Clip -and $Clip -match 'End of report' -and $Out -match 'Nothing was sent\.\s*$'
    }
    Write-File (Join-Path $U '.matrix-enabler/tester-notes.txt') ('it broke here. ' * 6000)
    Test-That 'report: a long one is copied, and the draft says to paste it' {
        & $choose 'yes' '1'
        $Link.StartsWith($mail) -and $Link -match 'paste%20the%20report' -and $Link -notmatch 'broke' -and $Clip -match 'it broke here' -and $Out -match 'too long' -and $Out -match 'Ctrl\+V'
    }
    Test-That 'report: copy only opens nothing' { & $choose 'yes' '2'; -not $Link -and $Clip -match 'it broke here' }
    Test-That 'report: the GitHub link never holds the report' { & $choose 'yes' '3'; $Link.StartsWith('https://github.com/jkelvin-com/matrix-enabler/issues/new?title=') -and $Link -notmatch 'broke' -and $Clip -match 'it broke here' }
    Write-File (Join-Path $U 'no-mail-app') ''
    Test-That 'report: without a mail app it gives the address' { & $choose 'yes' '1'; $Out -match 'email to bug-matrix@jkelvin\.com yourself' }
    $env:PATH = $Saved['PATH']
} finally {
    foreach ($n in $Saved.Keys) { [Environment]::SetEnvironmentVariable($n, $Saved[$n]) }
    if (Test-Path -LiteralPath $T) { Remove-Item -LiteralPath $T -Recurse -Force }
}
"$Pass passed, $Bad failed"
exit [int]($Bad -gt 0)
