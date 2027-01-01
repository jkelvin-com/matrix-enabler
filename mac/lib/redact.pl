# Takes private things out of a report: stdin to stdout. When in doubt it takes out too much.
# The same rules as windows/lib/redact.ps1, so change both. Names to remove come in ME_WORDS, one per line.
use strict;
use warnings;
no warnings 'uninitialized';    # a group that did not match counts as empty
use Encode qw(decode encode);
use Unicode::Normalize qw(NFC);

local $/;
my $text = NFC(decode('UTF-8', scalar <STDIN>));
my %common = map { $_ => 1 } qw(user users admin administrator mac macbook localhost root hermes default public);
my %seen;
my @words = sort { length $b <=> length $a }
    grep { length $_ >= 2 && !$common{lc $_} && !$seen{$_}++ } split /\n/, NFC(decode('UTF-8', $ENV{ME_WORDS}));

# Letters and digits next to it mean it is part of another word.
$text =~ s/(?<![\p{L}\p{N}])\Q$_\E(?![\p{L}\p{N}])/<private>/gi for @words;

$text =~ s/-----BEGIN [A-Z ]*(KEY|CERTIFICATE)[A-Z ]*-----.*?(-----END [A-Z ]*-----|\z)/<key>/gsi;
# user:password@host, and everything after ? in a link
$text =~ s{(?<=://)[^/\s@]+@}{<login>@}gi;
$text =~ s{(https?://[^\s?"'<>]+)\?[^\s"'<>]+}{$1?<query>}gi;
$text =~ s/[A-Z0-9._%+-]+@[A-Z0-9-]+(\.[A-Z0-9-]+)+/<email>/gi;
# home folders in any style
$text =~ s{([A-Z]:|/mnt/[a-z]|/[a-z])?([\\/]+)(Users|home)([\\/]+)(?!<)[^\\/\r\n"'<>|:*?]+}{$1$2$3$4<user>}gi;
$text =~ s{OneDrive - [^\\/\r\n"'<>|]+}{OneDrive - <org>}gi;
# known kinds of keys
$text =~ s/\b(sk|pk|rk)[-_][A-Z0-9_-]{8,}/<key>/gi;
$text =~ s/\b(gh[a-z]_|github_pat_|glpat-|xox[a-z]-|xapp-|hf_|AKIA|ASIA|AIza|ya29\.|npm_|pypi-|nvapi-|gsk_|xai-|tvly-|fc-)[A-Z0-9_.-]{8,}/<key>/gi;
$text =~ s/\beyJ[A-Z0-9_-]+\.[A-Z0-9_.-]+/<key>/gi;
$text =~ s/\b\d{6,}:[A-Z0-9_-]{30,}/<key>/gi;
$text =~ s{\b(Bearer|Basic)\s+[A-Z0-9+/_.=~-]{6,}}{$1 <key>}gi;
# anything called key, token, secret, password and so on, with its value
$text =~ s/((?:"|')?[A-Z0-9_.-]*(?:api[-_]?key|access[-_]?key|private[-_]?key|_key|token|secret|passw(?:or)?d|passphrase|credential|cookie|authorization)[A-Z0-9_-]*(?:"|')?\s*[:=]\s*)(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;]+)/$1<secret>/gi;
$text =~ s/S-1-5-21(-\d+)+/<sid>/gi;
$text =~ s/\b(?:[0-9A-F]{2}[:-]){5}[0-9A-F]{2}\b/<mac>/gi;
$text =~ s/\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b/<ip>/g;
$text =~ s/(?<![\w.])\+\d[\d ()-]{7,}\d/<phone>/g;
# any other long random looking text
$text =~ s/(?<![A-Z0-9])(?=[A-Z0-9+_=-]*\d)(?=[A-Z0-9+_=-]*[A-Z])[A-Z0-9+_=-]{32,}/<long-id>/gi;

print encode('UTF-8', $text);
