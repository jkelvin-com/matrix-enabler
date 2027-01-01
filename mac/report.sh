#!/bin/bash
# Collects one plain text bug report. It sends nothing.
#   ./report.sh             make the report, show it, then choose what to do with it
#   ./report.sh --no-menu   only make and show it (for an AI helper or a script)
# Extra remarks: write them in ~/.matrix-enabler/tester-notes.txt
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib/common.sh
. "$ROOT/lib/common.sh"
EMAIL="bug-matrix@jkelvin.com"
ISSUES="https://github.com/jkelvin-com/matrix-enabler/issues/new"
TITLE="Matrix Enabler Mac bug report"
HINT="$TITLE:

(paste the report here with Cmd+V)"
MENU=1
case "${1:-}" in
  "") ;;
  --no-menu) MENU=0 ;;
  -h|--help) echo "Usage: ./report.sh [--no-menu]"; exit 0 ;;
  *) die "unknown option $1" ;;
esac
check_system

# Without Apple's Command Line Tools, git would only open an install window.
has_git() { xcode-select -p >/dev/null 2>&1 && command -v git >/dev/null 2>&1; }
# Only the lines of our two plugins. They hold no words that were said. Microphone names are left out.
voice_lines() {
  local l
  l="$(grep -Eh ' voice-(endpoint|echo-guard): ' "$HERMES_DIR/logs/agent.log" 2>/dev/null | grep -v 'now using' | tail -n 40 || true)"
  echo "${l:-(none)}"
}
last_lines() { if [ -s "$1" ]; then tail -n "$2" "$1"; else echo "(none)"; fi; }

# Names of this user, this Mac and the git identity. They are only read to remove them.
private_words() {
  printf '%s\n' "${USER:-}" "${LOGNAME:-}" "$(basename "$HOME")"
  id -un; id -F
  scutil --get ComputerName; scutil --get LocalHostName; hostname -s
  if has_git; then git config --global user.name; git config --global user.email; fi
  true
}

fixes() {
  local repo f
  repo="$(dirname "$ROOT")"
  if [ ! -e "$repo/.git" ] || ! has_git; then echo "Not a git copy, so changes could not be listed."; return 0; fi
  echo "Compared with commit $(git -C "$repo" rev-parse --short HEAD)"
  git -C "$repo" diff --no-color --no-ext-diff HEAD
  git -C "$repo" ls-files -z --others --exclude-standard | while IFS= read -r -d '' f; do
    (cd "$repo" && git diff --no-color --no-ext-diff --no-index -- /dev/null "$f") || true
  done
}

report_text() {
  local m chrome="/Applications/Google Chrome.app/Contents/Info.plist"
  echo "MATRIX ENABLER FOR MAC: BUG REPORT"
  echo "Version: $VERSION"
  echo "Made: $(date '+%Y-%m-%d %H:%M')"
  printf '\n== Versions ==\n'
  echo "macOS: $(sw_vers -productVersion) ($(sw_vers -buildVersion)), $(uname -m)"
  echo "Shell: ${SHELL:-unknown}"
  echo "Chrome: $(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$chrome" 2>/dev/null || echo 'not found')"
  # No input for hermes, or it would take the answers meant for the menu.
  echo "Hermes: $(hermes --version 2>/dev/null </dev/null || echo 'could not be read')"
  printf '\n== Modules ==\n'
  for m in $ALL_MODULES; do
    if installed "$m"; then echo "$m: installed"
    else echo "$m: not installed"; fi
  done
  printf '\n== Tester notes ==\n'
  last_lines "$ME_HOME/tester-notes.txt" 200
  printf '\n== Chrome helper log, last 40 lines ==\n'
  last_lines "$ME_HOME/chrome/helper.log" 40
  printf '\n== Passwords helper log, last 20 lines ==\n'
  last_lines "$ME_HOME/passwords-coded/helper.log" 20
  printf '\n== Voice plugin lines in the Hermes log, last 40 ==\n'
  voice_lines
  printf '\n== Changes made to the scripts ==\n'
  fixes 2>&1 || true
  printf '\n== End of report ==\n'
}

url_encode() { perl -0777 -pe 's/\r?\n/\r\n/g; s/([^A-Za-z0-9_.~-])/sprintf("%%%02X", ord($1))/ge'; }
mail_link() { printf 'mailto:%s?subject=%s&body=%s' "$EMAIL" "$(printf '%s' "$TITLE" | url_encode)" "$(printf '%s' "$1" | url_encode)"; }

umask 077
mkdir -p "$ME_HOME"
WORDS="$(private_words 2>/dev/null)"
REPORT="$(report_text | ME_WORDS="$WORDS" perl "$ROOT/lib/redact.pl")"
printf '%s\n' "$REPORT" > "$ME_HOME/report.txt"

say "$REPORT"
say ""
say "This is the whole report. It is saved as report.txt in the .matrix-enabler folder of your home folder."
say "Nothing was sent. Names, home folders, emails, keys and tokens were taken out, but a script can miss something."
[ "$MENU" -eq 1 ] || exit 0

printf 'Please read all of it. If something private is left, stop here. Type yes to go on: '
read -r answer || true
if [ "$answer" != yes ]; then say "Stopped. Nothing was sent."; exit 0; fi
say ""
say "  1) Open an email draft to $EMAIL"
say "  2) Copy the report as plain text"
say "  3) Open a GitHub issue draft (issues are public)"
say "  q) Nothing"
say ""
say "A draft is only a draft: you read it and you press send."
printf 'Choice: '
read -r pick || true
case "$pick" in 1|2|3) ;; *) say "Nothing was sent."; exit 0 ;; esac

printf '%s\n' "$REPORT" | LC_ALL=en_US.UTF-8 pbcopy
say "The report is on the clipboard."
link=""
if [ "$pick" = 1 ]; then
  link="$(mail_link "$REPORT")"
  if [ "${#link}" -gt 2000 ]; then   # mail apps cut long links
    say "It is too long to put in the draft by itself. Paste it into the email with Cmd+V."
    link="$(mail_link "$HINT")"
  fi
elif [ "$pick" = 3 ]; then
  # Never the report itself in a web link: those end up in browser history.
  say "Paste it into the issue with Cmd+V."
  link="$ISSUES?title=$(printf '%s' "$TITLE" | url_encode)&body=$(printf '%s' "$HINT" | url_encode)"
fi
if [ -n "$link" ] && ! open "$link"; then
  say "No draft could be opened. Paste the report into an email to $EMAIL yourself."
fi
say "Nothing was sent."
