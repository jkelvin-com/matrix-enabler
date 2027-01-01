# A PowerShell function around hermes that types "/voice on" for you at start.

$VoiceFile = Join-Path $MeHome 'voice/voice-auto-on.ps1'
$Sources = 'voice-auto-on.ps1', 'typeahead.cs'

function Get-Block {
    # Written with a variable, because Windows PowerShell 5.1 misreads a user name with accents in a plain file.
    $path = if ($env:MATRIX_ENABLER_HOME) { "'$($VoiceFile.Replace("'", "''"))'" } else { '"$env:USERPROFILE/.matrix-enabler/voice/voice-auto-on.ps1"' }
    "# >>> matrix-enabler: voice-auto-on >>>`nif (Test-Path -LiteralPath $path) { . $path }`n# <<< matrix-enabler: voice-auto-on <<<"
}
function Test-OwnHermes([string]$Text) {
    $Text -match '(?im)^\s*(function\s+(global:)?hermes\b|(set|new)-alias\s+(-name\s+)?[''"]?hermes\b|sal\s+[''"]?hermes\b)'
}
function Get-Targets {
    foreach ($f in (Get-ProfileFiles)) {
        if ((Test-Path -LiteralPath $f) -and (Test-OwnHermes (Remove-BlockText (Read-Exact $f) 'voice-auto-on'))) {
            Write-Note "voice-auto-on: $f already has its own hermes function or alias, so it was skipped."
        } else { $f }
    }
}
function Test-HasBlock([string]$File) { (Test-Path -LiteralPath $File) -and (Read-Exact $File).Contains((Get-Block)) }
function Test-Sources {
    -not ($Sources | Where-Object { -not (Test-SameFile (Join-Path $ModDir $_) (Join-Path (Split-Path -Parent $VoiceFile) $_)) })
}

function Test-Part {
    # A profile with its own hermes function is left out on purpose.
    $mine = @(Get-Targets 6>$null)
    (Test-Sources) -and $mine.Count -gt 0 -and -not ($mine | Where-Object { -not (Test-HasBlock $_) })
}

function Install-Part {
    $targets = @(Get-Targets)
    if (-not $targets) { return }
    if ((Test-Installed 'voice-auto-on') -and (Test-Sources) -and -not ($targets | Where-Object { -not (Test-HasBlock $_) })) {
        Write-Line 'voice-auto-on: already installed'; return
    }
    if ($DryRun) { Write-Line "voice-auto-on: would add a block at the end of $($targets -join ' and ')"; return }
    New-Folder (Get-ModuleState 'voice-auto-on')
    New-Folder (Split-Path -Parent $VoiceFile)
    foreach ($s in $Sources) { Copy-Content (Join-Path $ModDir $s) (Join-Path (Split-Path -Parent $VoiceFile) $s) }
    $created = @(); $state = Read-State 'voice-auto-on'
    if ($state) { $created = @($state.created) }
    foreach ($f in $targets) {
        if (-not (Test-Path -LiteralPath $f)) {
            New-TrackedFolder 'voice-auto-on' (Split-Path -Parent $f)
            $created += $f
            Save-State 'voice-auto-on' @{ created = $created }
            [IO.File]::WriteAllText($f, '')
        }
        Backup-File $f
        Write-Exact $f ((Remove-BlockText (Read-Exact $f) 'voice-auto-on') + "`n" + (Get-Block) + "`n")
    }
    Save-State 'voice-auto-on' @{ created = $created }
    Write-Line 'voice-auto-on: installed. Open a new window and run hermes.'
    if ((Get-ExecutionPolicy) -in 'Restricted', 'AllSigned') {
        Write-Note 'voice-auto-on: this PC does not load PowerShell profiles. The Hermes window from terminal-look does. For other windows run: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned'
    }
}

function Uninstall-Part {
    $created = @((Read-State 'voice-auto-on').created)
    foreach ($f in (Get-ProfileFiles)) {
        if (-not (Test-Path -LiteralPath $f)) { continue }
        $text = Read-Exact $f; $new = Remove-BlockText $text 'voice-auto-on'
        if ($new -cne $text) { Backup-File $f; Write-Exact $f $new }
        if ($created -contains $f -and (Get-Item -LiteralPath $f).Length -eq 0) { Remove-Item -LiteralPath $f }
    }
    $dir = Split-Path -Parent $VoiceFile
    if (Test-Path -LiteralPath $dir) { Remove-Item -LiteralPath $dir -Recurse -Force }
    Remove-TrackedFolder 'voice-auto-on'
    Remove-ModuleState 'voice-auto-on'
    Write-Line 'voice-auto-on: removed. Windows that are open now keep it until you close them.'
}
