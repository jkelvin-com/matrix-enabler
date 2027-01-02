# Shared helpers for install.ps1, uninstall.ps1 and report.ps1.
# Works in Windows PowerShell 5.1 and PowerShell 7. Keep every .ps1 file plain ASCII: 5.1 misreads anything else.

$Version = '3.6.9.7'
$AllModules = 'terminal-look', 'full-screen', 'voice-auto-on', 'echo-cancel', 'tasks-open', 'waveform-fix', 'chrome-bar-close', 'chrome-auto-allow'
$DefaultModules = 'terminal-look', 'voice-auto-on', 'tasks-open', 'chrome-bar-close', 'chrome-auto-allow'
$Describe = @{
    'terminal-look'     = 'green on black Windows Terminal profile that starts Hermes'
    'full-screen'       = 'optional, Windows Terminal opens in full screen'
    'voice-auto-on'     = 'hermes starts with voice mode on'
    'echo-cancel'       = 'not available on Windows, nothing to install'
    'tasks-open'        = 'running tasks list opens by itself in the desktop app'
    'waveform-fix'      = 'optional, changes the Hermes app source'
    'chrome-bar-close'  = "closes Chrome's automated test software bar"
    'chrome-auto-allow' = "clicks Allow on Chrome's remote debugging box (read the warning)"
}

$MeHome = if ($env:MATRIX_ENABLER_HOME) { $env:MATRIX_ENABLER_HOME } else { Join-Path $env:USERPROFILE '.matrix-enabler' }
$HermesDir = if ($env:HERMES_HOME) { $env:HERMES_HOME } else { Join-Path $env:LOCALAPPDATA 'hermes' }
$StateDir = Join-Path $MeHome 'state'
$LogFile = Join-Path $MeHome 'install.log'
$Backups = Join-Path (Join-Path $MeHome 'backups') ('{0:yyyyMMdd-HHmmss}-{1}' -f (Get-Date), $PID)
# Latin-1 maps every byte to one character and back, so a file keeps its exact bytes and its own encoding.
$Latin1 = [Text.Encoding]::GetEncoding(28591)

function Write-InstallLog([string]$Text) {
    if ($DryRun -or -not (Test-Path -LiteralPath $MeHome)) { return }
    [IO.File]::AppendAllText($LogFile, ('{0:yyyy-MM-dd HH:mm:ss} {1}{2}' -f (Get-Date), $Text, [Environment]::NewLine))
}
function Write-Line([string]$Text = '') { Write-Host $Text; Write-InstallLog $Text }
function Write-Note([string]$Text) { Write-Host "Note: $Text" -ForegroundColor Yellow; Write-InstallLog "Note: $Text" }

function Get-ModuleState([string]$Name) { Join-Path $StateDir $Name }
function Test-Installed([string]$Name) { Test-Path -LiteralPath (Get-ModuleState $Name) }
function New-Folder([string]$Path) { [void][IO.Directory]::CreateDirectory($Path) }

# Small facts a module needs for its uninstall.
function Save-State([string]$Name, $Data) {
    New-Folder (Get-ModuleState $Name)
    [IO.File]::WriteAllText((Join-Path (Get-ModuleState $Name) 'state.json'), (ConvertTo-Json -InputObject $Data -Depth 6))
}
function Read-State([string]$Name) {
    $file = Join-Path (Get-ModuleState $Name) 'state.json'
    if (Test-Path -LiteralPath $file) { [IO.File]::ReadAllText($file) | ConvertFrom-Json }
}

# Copy a file into this run's backup folder, keeping its full path. The first copy in a run wins.
function Backup-File([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $to = Join-Path $Backups ($Path -replace '^([A-Za-z]):', '$1' -replace '^[\\/]+', '')
    if (Test-Path -LiteralPath $to) { return }
    New-Folder (Split-Path -Parent $to)
    Copy-Item -LiteralPath $Path -Destination $to
}

# Make a folder and remember which parts are new, so an uninstall can take them away again.
function New-TrackedFolder([string]$Name, [string]$Path) {
    $made = @(); $d = $Path
    while ($d -and -not (Test-Path -LiteralPath $d)) { $made += $d; $d = Split-Path -Parent $d }
    if (-not $made) { return }
    New-Folder $Path
    New-Folder (Get-ModuleState $Name)
    [IO.File]::AppendAllLines((Join-Path (Get-ModuleState $Name) 'dirs'), [string[]]$made)
}
function Remove-TrackedFolder([string]$Name) {
    $file = Join-Path (Get-ModuleState $Name) 'dirs'
    if (-not (Test-Path -LiteralPath $file)) { return }
    foreach ($d in ([IO.File]::ReadAllLines($file) | Sort-Object Length -Descending)) {
        if ((Test-Path -LiteralPath $d) -and -not (Get-ChildItem -LiteralPath $d -Force)) { Remove-Item -LiteralPath $d }
    }
}
function Remove-ModuleState([string]$Name) {
    $dir = Get-ModuleState $Name
    if (Test-Path -LiteralPath $dir) { Remove-Item -LiteralPath $dir -Recurse -Force }
}

function Read-Exact([string]$Path) {
    $b = [IO.File]::ReadAllBytes($Path)
    if ($b.Length -ge 2 -and $b[0] -eq 0xFF -and $b[1] -eq 0xFE) { return [Text.Encoding]::Unicode.GetString($b) }
    $Latin1.GetString($b)
}
function Write-Exact([string]$Path, [string]$Text) {
    # A UTF-16 file was read with its byte order mark as the first character.
    if ($Text.Length -and [int]$Text[0] -eq 0xFEFF) { [IO.File]::WriteAllBytes($Path, [Text.Encoding]::Unicode.GetBytes($Text)) }
    else { [IO.File]::WriteAllBytes($Path, $Latin1.GetBytes($Text)) }
}
function Test-SameFile([string]$A, [string]$B) {
    (Test-Path -LiteralPath $A) -and (Test-Path -LiteralPath $B) -and
    [Convert]::ToBase64String([IO.File]::ReadAllBytes($A)) -ceq [Convert]::ToBase64String([IO.File]::ReadAllBytes($B))
}

# Copy only the content. Copy-Item would bring along the "downloaded from the internet" mark of an unzipped
# file, and PowerShell then refuses to run the copy.
function Copy-Content([string]$From, [string]$To) {
    if (Test-Path -LiteralPath $To) { Remove-Item -LiteralPath $To -Force }
    [IO.File]::WriteAllBytes($To, [IO.File]::ReadAllBytes($From))
}

# Put one of our files in place, keeping any file that was there. Undo with Remove-OwnFile.
function Install-OwnFile([string]$Name, [string]$From, [string]$To) {
    $first = -not (Test-Installed $Name)
    New-Folder (Get-ModuleState $Name)
    if ($first -and (Test-Path -LiteralPath $To)) { Copy-Item -LiteralPath $To -Destination (Join-Path (Get-ModuleState $Name) 'original') }
    New-TrackedFolder $Name (Split-Path -Parent $To)
    Backup-File $To
    Copy-Content $From $To
}
function Remove-OwnFile([string]$Name, [string]$To) {
    Backup-File $To
    $original = Join-Path (Get-ModuleState $Name) 'original'
    if (Test-Path -LiteralPath $original) { Copy-Item -LiteralPath $original -Destination $To -Force }
    elseif (Test-Path -LiteralPath $To) { Remove-Item -LiteralPath $To -Force }
}

# --- settings.json of Windows Terminal: JSON with comments. Only one key is touched, the rest stays byte for byte.

# Finds a top level key. Returns where it and its value are, plus the token before and after.
function Find-JsonKey([string]$Text, [string]$Key) {
    $tokens = @([regex]::Matches($Text, '"(?:[^"\\]|\\.)*"|//[^\r\n]*|/\*[\s\S]*?\*/|[{}\[\]:,]|[^\s{}\[\]:,"/]+') |
            Where-Object { $_.Value -notmatch '^/[/*]' })
    $depth = 0; $root = -1; $hit = $null
    for ($i = 0; $i -lt $tokens.Count; $i++) {
        $v = $tokens[$i].Value
        if ($v -eq '{' -or $v -eq '[') { if ($depth -eq 0) { $root = $i }; $depth++ }
        elseif ($v -eq '}' -or $v -eq ']') { $depth-- }
        elseif ($depth -eq 1 -and $v -ceq "`"$Key`"" -and $i + 2 -lt $tokens.Count -and $tokens[$i + 1].Value -eq ':') {
            $hit = @{ Before = $tokens[$i - 1]; Key = $tokens[$i]; Value = $tokens[$i + 2]; After = $tokens[$i + 3] }
        }
    }
    if ($root -lt 0 -or $depth -ne 0 -or $tokens[$root].Value -ne '{') { throw 'settings.json could not be read, so it was left alone.' }
    @{ Hit = $hit; Open = $tokens[$root]; Empty = ($tokens[$root + 1].Value -eq '}') }
}
function Get-JsonKey([string]$Text, [string]$Key) {
    $f = Find-JsonKey $Text $Key
    if ($f.Hit) { $f.Hit.Value.Value }
}
function Set-JsonKey([string]$Text, [string]$Key, [string]$Raw) {
    $f = Find-JsonKey $Text $Key
    if ($f.Hit) {
        if ($f.Hit.Value.Value -match '^[{\[]') { throw "'$Key' in settings.json has an unexpected value, so it was left alone." }
        return $Text.Remove($f.Hit.Value.Index, $f.Hit.Value.Length).Insert($f.Hit.Value.Index, $Raw)
    }
    $nl = if ($Text.Contains("`r`n")) { "`r`n" } else { "`n" }
    $comma = if ($f.Empty) { '' } else { ',' }
    $Text.Insert($f.Open.Index + 1, "$nl    `"$Key`": $Raw$comma")
}
function Remove-JsonKey([string]$Text, [string]$Key) {
    $h = (Find-JsonKey $Text $Key).Hit
    if (-not $h) { return $Text }
    $start = $h.Key.Index; $end = $h.Value.Index + $h.Value.Length
    # Take the white space in front, unless a comment stands there.
    $from = $h.Before.Index + $h.Before.Length
    $clean = $Text.Substring($from, $start - $from).Trim() -eq ''
    if ($h.Before.Value -eq ',' -and $clean -and $h.After.Value -ne ',') { $start = $h.Before.Index }
    elseif ($clean) { $start = $from }
    if ($h.After.Value -eq ',') { $end = $h.After.Index + 1 }
    $Text.Remove($start, $end - $start)
}

# Every settings.json of Windows Terminal on this PC: Store, Preview, and unpackaged.
function Get-TerminalSettings {
    $list = @(foreach ($p in 'Microsoft.WindowsTerminal_8wekyb3d8bbwe', 'Microsoft.WindowsTerminalPreview_8wekyb3d8bbwe') {
            Join-Path $env:LOCALAPPDATA "Packages/$p/LocalState/settings.json"
        })
    $list += Join-Path $env:LOCALAPPDATA 'Microsoft/Windows Terminal/settings.json'
    @($list | Where-Object { Test-Path -LiteralPath $_ })
}

# Set one key in each settings.json and remember the old values in the module's state.
function Set-TerminalKey([string]$Name, [string]$Key, [string]$Raw) {
    $old = @{}
    $state = Read-State $Name
    if ($state) { foreach ($p in $state.old.PSObject.Properties) { $old[$p.Name] = $p.Value } }
    foreach ($file in (Get-TerminalSettings)) {
        $text = Read-Exact $file
        $now = Get-JsonKey $text $Key
        if ($now -ceq $Raw) { if (-not $old.ContainsKey($file)) { $old[$file] = $Raw }; continue }
        $new = Set-JsonKey $text $Key $Raw
        if (-not $old.ContainsKey($file)) { $old[$file] = $now }
        Save-State $Name @{ key = $Key; raw = $Raw; old = $old }
        Backup-File $file
        Write-Exact $file $new
    }
    Save-State $Name @{ key = $Key; raw = $Raw; old = $old }
}
function Restore-TerminalKey([string]$Name) {
    $state = Read-State $Name
    if (-not $state) { return }
    foreach ($p in $state.old.PSObject.Properties) {
        if (-not (Test-Path -LiteralPath $p.Name)) { continue }
        $text = Read-Exact $p.Name
        # Leave it alone if you have since chosen something else.
        if ((Get-JsonKey $text $state.key) -cne $state.raw) { continue }
        $new = if ($null -eq $p.Value) { Remove-JsonKey $text $state.key } else { Set-JsonKey $text $state.key $p.Value }
        if ($new -cne $text) { Backup-File $p.Name; Write-Exact $p.Name $new }
    }
}
function Test-TerminalKey([string]$Key, [string]$Raw) {
    $files = @(Get-TerminalSettings)
    $files.Count -gt 0 -and -not ($files | Where-Object { (Get-JsonKey (Read-Exact $_) $Key) -cne $Raw })
}

# --- PowerShell profiles

function Get-ProfileFiles {
    $docs = Get-DocumentsFolder
    $list = @(Join-Path $docs 'WindowsPowerShell/Microsoft.PowerShell_profile.ps1')
    if ($PSVersionTable.PSEdition -eq 'Core' -or (Get-Command pwsh -CommandType Application -ErrorAction SilentlyContinue)) {
        $list += Join-Path $docs 'PowerShell/Microsoft.PowerShell_profile.ps1'
    }
    $list
}
function Remove-BlockText([string]$Text, [string]$Name) {
    $b = [regex]::Escape("# >>> matrix-enabler: $Name >>>"); $e = [regex]::Escape("# <<< matrix-enabler: $Name <<<")
    ([regex]"(?s)(\r?\n)?$b.*?$e(\r?\n)?").Replace($Text, '', 1)
}

# --- running modules

# One module failing must not stop the others.
function Invoke-Module([string]$Action, [string]$Name) {
    try {
        & {
            $ModDir = Join-Path $Root "modules/$Name"
            . (Join-Path $ModDir 'module.ps1')
            & "$Action-Part"
        }
    } catch {
        $script:Failed = $true
        Write-Note "$Name was not completed: $($_.Exception.Message)"
        Write-InstallLog "ERROR in ${Name}: $($_ | Out-String)$($_.ScriptStackTrace)"
    }
}

function Assert-System {
    if ($env:OS -ne 'Windows_NT') { throw 'This is the Windows version of Matrix Enabler. It needs Windows. For a Mac, use the mac folder.' }
    if (Test-Admin) { Write-Note 'this window has administrator rights. They are not needed: a normal window is better.' }
}
function Assert-Hermes {
    if (-not (Get-Command hermes -CommandType Application, ExternalScript -ErrorAction SilentlyContinue) -and
        -not (Test-Path -LiteralPath (Join-Path $HermesDir 'hermes-agent'))) {
        throw 'Hermes Agent was not found. Install it first: https://hermes-agent.nousresearch.com/docs/user-guide/windows-native'
    }
}

# Turns "a,b" or "a b" into checked module names, in the fixed order.
function Resolve-Names([string[]]$Names) {
    $want = @($Names | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ } | ForEach-Object { $_.TrimStart('-').ToLowerInvariant() })
    foreach ($n in $want) { if ($AllModules -notcontains $n) { throw "'$n' is not a module. Choose from: $($AllModules -join ', ')" } }
    @($AllModules | Where-Object { $want -contains $_ })
}
