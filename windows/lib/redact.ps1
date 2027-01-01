# Takes private things out of a report. When in doubt it takes out too much.
# mac/lib/redact.pl has the same rules, so change both.

# Names of this user, this PC and the git identity. Get-PrivateWords only reads them, to remove them.
function Get-PrivateWords {
    $ErrorActionPreference = 'Continue'   # 5.1 would stop on any error text from git
    $w = @($env:USERNAME, $env:COMPUTERNAME, $env:USERDOMAIN, $env:USERDNSDOMAIN, $env:USER, $env:LOGNAME)
    if ($env:USERPROFILE) { $w += Split-Path -Leaf $env:USERPROFILE }
    if (Get-Command git -CommandType Application -ErrorAction SilentlyContinue) {
        $w += & git config --global user.name 2>$null
        $w += & git config --global user.email 2>$null
    }
    # Common words here would only make the report unreadable.
    @($w | Where-Object { $_ -and $_.Length -ge 2 -and $_ -notin 'user', 'users', 'admin', 'administrator', 'windows', 'workgroup', 'hermes', 'default', 'public' } |
            Select-Object -Unique | Sort-Object Length -Descending)
}

function Protect-Text([string]$Text, [string[]]$Words) {
    $o = [Text.RegularExpressions.RegexOptions]'IgnoreCase'
    $rules = @(
        @('(?s)-----BEGIN [A-Z ]*(KEY|CERTIFICATE)[A-Z ]*-----.*?(-----END [A-Z ]*-----|\z)', '<key>'),
        # user:password@host, and everything after ? in a link
        @('(?<=://)[^/\s@]+@', '<login>@'),
        @('(https?://[^\s?"''<>]+)\?[^\s"''<>]+', '$1?<query>'),
        @('[A-Z0-9._%+-]+@[A-Z0-9-]+(\.[A-Z0-9-]+)+', '<email>'),
        # home folders in any style, also inside JSON with doubled backslashes
        @('([A-Z]:|/mnt/[a-z]|/[a-z])?([\\/]+)(Users|home)([\\/]+)(?!<)[^\\/\r\n"''<>|:*?]+', '$1$2$3$4<user>'),
        @('OneDrive - [^\\/\r\n"''<>|]+', 'OneDrive - <org>'),
        # known kinds of keys
        @('\b(sk|pk|rk)[-_][A-Z0-9_-]{8,}', '<key>'),
        @('\b(gh[a-z]_|github_pat_|glpat-|xox[a-z]-|xapp-|hf_|AKIA|ASIA|AIza|ya29\.|npm_|pypi-|nvapi-|gsk_|xai-|tvly-|fc-)[A-Z0-9_.-]{8,}', '<key>'),
        @('\beyJ[A-Z0-9_-]+\.[A-Z0-9_.-]+', '<key>'),
        @('\b\d{6,}:[A-Z0-9_-]{30,}', '<key>'),
        @('\b(Bearer|Basic)\s+[A-Z0-9+/_.=~-]{6,}', '$1 <key>'),
        # anything called key, token, secret, password and so on, with its value
        @('((?:"|'')?[A-Z0-9_.-]*(?:api[-_]?key|access[-_]?key|private[-_]?key|_key|token|secret|passw(?:or)?d|passphrase|credential|cookie|authorization)[A-Z0-9_-]*(?:"|'')?\s*[:=]\s*)(?:"[^"\r\n]*"|''[^''\r\n]*''|[^\s,;]+)', '$1<secret>'),
        @('S-1-5-21(-\d+)+', '<sid>'),
        @('\b(?:[0-9A-F]{2}[:-]){5}[0-9A-F]{2}\b', '<mac>'),
        @('\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b', '<ip>'),
        @('(?<![\w.])\+\d[\d ()-]{7,}\d', '<phone>'),
        # any other long random looking text
        @('(?<![A-Z0-9])(?=[A-Z0-9+_=-]*\d)(?=[A-Z0-9+_=-]*[A-Z])[A-Z0-9+_=-]{32,}', '<long-id>')
    )
    $Text = $Text.Normalize()   # an accent can be stored in two ways
    foreach ($word in ($Words | Where-Object { $_ } | ForEach-Object { $_.Normalize() })) {
        # Letters and digits next to it mean it is part of another word. Very short names are still removed on their own.
        $Text = [regex]::Replace($Text, "(?<![\p{L}\p{N}])$([regex]::Escape($word))(?![\p{L}\p{N}])", '<private>', $o)
    }
    foreach ($r in $rules) { $Text = [regex]::Replace($Text, $r[0], $r[1], $o) }
    $Text
}
