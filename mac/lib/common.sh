# shellcheck shell=bash disable=SC2034
# Shared helpers for install.sh and uninstall.sh. Works with the bash 3.2 that macOS ships.

VERSION="3.6.9.4"
ALL_MODULES="terminal-look full-screen voice-auto-on echo-cancel tasks-open waveform-fix chrome-bar-close chrome-auto-allow auto-resume passwords-coded"
DEFAULT_MODULES="terminal-look voice-auto-on echo-cancel tasks-open chrome-bar-close chrome-auto-allow"

ME_HOME="${MATRIX_ENABLER_HOME:-$HOME/.matrix-enabler}"
HERMES_DIR="${HERMES_HOME:-$HOME/.hermes}"
ZSHRC="${ZDOTDIR:-$HOME}/.zshrc"
STATE="$ME_HOME/state"
BACKUPS="$ME_HOME/backups/$(date +%Y%m%d-%H%M%S)-$$"
DRY=0

say()  { printf '%s\n' "$*"; }
warn() { printf 'Note: %s\n' "$*" >&2; }
die()  { printf 'Error: %s\n' "$*" >&2; exit 1; }
dry()  { [ "$DRY" -eq 1 ]; }

is_module() { case " $ALL_MODULES " in *" $1 "*) return 0 ;; esac; return 1; }

describe() {
  case "$1" in
    terminal-look) echo "green on black Terminal profile that starts Hermes" ;;
    full-screen)   echo "optional, Terminal opens in full screen" ;;
    voice-auto-on) echo "hermes starts with voice mode on" ;;
    echo-cancel)   echo "talk over spoken replies, and stop listening when you stop talking" ;;
    tasks-open)    echo "running tasks list opens by itself in the desktop app" ;;
    waveform-fix)  echo "optional, changes the Hermes app source" ;;
    chrome-bar-close)  echo "closes Chrome's automated test software bar" ;;
    chrome-auto-allow) echo "clicks Allow on Chrome's remote debugging box (read the warning)" ;;
    auto-resume)   echo "optional, continues jobs a usage limit stopped (spends your usage)" ;;
    passwords-coded) echo "optional, types the iCloud Passwords code in Chrome (read the warning)" ;;
  esac
}

load_module() {
  MODULE="$1"
  MOD_DIR="$ROOT/modules/$1"
  MOD_STATE="$STATE/$1"
  # shellcheck source=/dev/null
  . "$MOD_DIR/module.sh"
}

installed() { [ -d "$STATE/$1" ]; }

# Copy a file into this run's backup folder, keeping its full path.
backup() {
  [ -e "$1" ] || return 0
  mkdir -p "$BACKUPS$(dirname "$1")"
  chmod 700 "$ME_HOME"
  # Keep the first copy taken in a run: that is the one from before any change.
  [ -e "$BACKUPS$1" ] || cp -pL "$1" "$BACKUPS$1"
}

# mkdir -p that remembers which folders it made, deepest last.
make_dir() {
  local d="$1" list=""
  while [ ! -d "$d" ]; do list="$d
$list"; d="$(dirname "$d")"; done
  mkdir -p "$1"
  printf '%s' "$list" >> "$MOD_STATE/dirs"
}

# Remove folders made by make_dir, only if they are empty. A folder still in use is
# handed to the other installed modules, so the last one out removes it.
drop_dirs() {
  local d other
  [ -f "$MOD_STATE/dirs" ] || return 0
  sort -r "$MOD_STATE/dirs" | while IFS= read -r d; do
    if [ -z "$d" ] || rmdir "$d" 2>/dev/null || [ ! -d "$d" ]; then continue; fi
    for other in "$STATE"/*/; do
      if [ "$other" != "$MOD_STATE/" ] && [ -d "$other" ]; then printf '%s\n' "$d" >> "${other}dirs"; fi
    done
  done
}

block_begin() { printf '# >>> matrix-enabler: %s >>>' "$1"; }
block_end()   { printf '# <<< matrix-enabler: %s <<<' "$1"; }

# Print .zshrc without one of our blocks, byte for byte as it was before.
without_block() {
  [ -f "$ZSHRC" ] || return 0
  # shellcheck disable=SC2016
  B="$(block_begin "$1")" E="$(block_end "$1")" WHERE="$2" perl -0777 -pe '
    my $lead = $ENV{WHERE} eq "bottom" ? qr/\n?/ : qr//;
    s/$lead^\Q$ENV{B}\E\n.*?^\Q$ENV{E}\E\n?//ms;
  ' "$ZSHRC"
}

# add_block NAME top|bottom FILE
add_block() {
  local tmp
  tmp="$(mktemp)"
  if [ ! -e "$ZSHRC" ]; then
    mkdir -p "$STATE"
    : > "$STATE/zshrc-created"
    : > "$ZSHRC"
  fi
  if [ "$2" = top ]; then
    { block_begin "$1"; echo; cat "$3"; block_end "$1"; echo; without_block "$1" "$2"; } > "$tmp"
  else
    { without_block "$1" "$2"; echo; block_begin "$1"; echo; cat "$3"; block_end "$1"; echo; } > "$tmp"
  fi
  write_zshrc "$tmp"
}

remove_block() {
  local tmp
  [ -f "$ZSHRC" ] || return 0
  tmp="$(mktemp)"
  without_block "$1" "$2" > "$tmp"
  write_zshrc "$tmp"
  if [ -e "$STATE/zshrc-created" ] && [ ! -s "$ZSHRC" ]; then
    rm -f "$ZSHRC" "$STATE/zshrc-created"
  fi
}

# Write in place, so a linked .zshrc stays a link and keeps its permissions.
write_zshrc() {
  if ! cmp -s "$1" "$ZSHRC"; then
    backup "$ZSHRC"
    cat "$1" > "$ZSHRC"
  fi
  rm -f "$1"
}

# For the modules with a small Swift program. It is built on this Mac, and the same source is not
# built twice, because macOS asks for a permission again after a new build.
need_swift() {
  # Without the tools, plain swiftc only opens an Apple install window, so check first.
  if xcode-select -p >/dev/null 2>&1 && command -v swiftc >/dev/null 2>&1; then return 0; fi
  warn "$MODULE: needs Apple's Command Line Tools. Run: xcode-select --install"
  return 1
}
need_macos() {
  if [ "$(sw_vers -productVersion | cut -d. -f1)" -ge "$1" ]; then return 0; fi
  warn "$MODULE: needs macOS $1 or newer."
  return 1
}
source_sum() { cat "$@" | shasum -a 256 | cut -d ' ' -f 1; }
# built BINARY SOURCE...
built() {
  local bin="$1"; shift
  [ -x "$bin" ] && [ "$(cat "$bin.sum" 2>/dev/null)" = "$(source_sum "$@")" ]
}
# build_swift BINARY SOURCE...
build_swift() {
  local tmp bin="$1"; shift
  if built "$bin" "$@"; then return 0; fi
  tmp="$(mktemp -d)"
  if ! swiftc -O -o "$tmp/out" "$@"; then
    rm -rf "$tmp"; warn "$MODULE: the helper did not build."; return 1
  fi
  mkdir -p "$(dirname "$bin")"
  mv -f "$tmp/out" "$bin"
  source_sum "$@" > "$bin.sum"
  rm -rf "$tmp"
}

xml_escape() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

# agent_stop LABEL, agent_start LABEL PLIST
agent_stop() { launchctl bootout "gui/$(id -u)/$1" 2>/dev/null || true; }
agent_start() {
  local n
  agent_stop "$1"
  for n in 1 2 3 4 5; do   # the old one can take a moment to stop
    if launchctl bootstrap "gui/$(id -u)" "$2" 2>/dev/null; then return 0; fi
    sleep "$n"
  done
  warn "$MODULE: the helper will start the next time you log in."
}

warn_if_not_zsh() {
  case "${SHELL:-}" in */zsh) ;; *) warn "this module works in zsh, and your login shell is ${SHELL:-unknown}." ;; esac
}

check_system() {
  [ "$(uname -s)" = Darwin ] || die "this is the Mac version. For Windows, use the windows folder."
  [ "$(id -u)" -ne 0 ] || die "run this as your normal user, without sudo."
}

check_hermes() {
  command -v hermes >/dev/null 2>&1 || [ -d "$HERMES_DIR/hermes-agent" ] ||
    die "Hermes Agent was not found. Install it first: https://hermes-agent.nousresearch.com/docs/"
}

# Run one module action in its own shell, so one failure does not stop the rest.
run_module() {
  local rc
  set +e
  ( set -e; load_module "$2"; "module_$1" )
  rc=$?
  set -e
  if [ "$rc" -ne 0 ]; then
    warn "$2 was not completed."
    FAILED=1
  fi
}
