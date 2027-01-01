# Patches one source file of the Hermes desktop app (NousResearch/hermes-agent issue 181173).

$Src = Join-Path $HermesDir 'hermes-agent'
$Patch = Join-Path $ModDir 'waveform-181173.patch'
$Target = Join-Path $Src 'apps/desktop/src/app/chat/composer/hooks/use-voice-conversation.ts'

function Invoke-GitApply {
    if (-not (Get-Command git -CommandType Application -ErrorAction SilentlyContinue)) {
        throw 'git was not found on PATH. Install Git for Windows, open a new window and run this again.'
    }
    # Windows PowerShell 5.1 turns git's error text into an exception when Stop is set.
    $ErrorActionPreference = 'Continue'
    & git -C $Src apply @args $Patch 2>$null | Out-Null
    $LASTEXITCODE -eq 0
}
function Get-PatchState {
    if (Invoke-GitApply --reverse --check) { 'applied' } elseif (Invoke-GitApply --check) { 'clean' } else { 'conflict' }
}

function Test-Part { (Test-Path -LiteralPath $Target) -and (Get-PatchState) -eq 'applied' }

function Install-Part {
    if (-not (Test-Path -LiteralPath $Target)) { throw "no Hermes source at $Src. The Store version of Hermes has none, so this module is not for it." }
    switch (Get-PatchState) {
        'applied' { Write-Line 'waveform-fix: already applied'; return }
        'conflict' { throw 'this Hermes version has different code (maybe already fixed). Nothing was touched.' }
    }
    if ($DryRun) { Write-Line "waveform-fix: would patch $Target"; return }
    Backup-File $Target
    if (-not (Invoke-GitApply)) { throw 'git could not apply the patch.' }
    New-Folder (Get-ModuleState 'waveform-fix')
    Write-Line 'waveform-fix: source patched. To build it, run: hermes desktop --build-only'
    Write-Note 'this changes the Hermes app source. A Hermes update may drop it; run this again if so.'
}

function Uninstall-Part {
    if (Test-Path -LiteralPath $Target) {
        switch (Get-PatchState) {
            'applied' {
                Backup-File $Target
                if (-not (Invoke-GitApply --reverse)) { throw 'git could not take the patch out.' }
                Write-Line 'waveform-fix: source restored. To rebuild, run: hermes desktop --build-only'
            }
            'clean' { Write-Line 'waveform-fix: a Hermes update had already removed it' }
            'conflict' { throw "the code has changed since, so it was left alone. The original is in $(Join-Path $MeHome 'backups')." }
        }
    } else { Write-Line 'waveform-fix: Hermes source is gone, nothing to undo' }
    Remove-ModuleState 'waveform-fix'
}
