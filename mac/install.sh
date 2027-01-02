#!/bin/bash
# Matrix Enabler installer. Pick modules from the menu or with flags.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib/common.sh
. "$ROOT/lib/common.sh"

usage() {
  say "Matrix Enabler v$VERSION for Mac"
  cat <<'E'
Usage: ./install.sh [--dry-run] [module flags]

With no module flags you get a menu.

  --terminal-look   green on black Terminal profile that starts Hermes
  --full-screen     optional: Terminal opens in full screen
  --voice-auto-on   hermes starts with voice mode on
  --echo-cancel     talk over spoken replies without them cutting themselves off,
                    and stop listening when you stop talking
  --no-hermes-voice-isolation  switches off Hermes voice isolation, the part of
                    echo-cancel that lets only a voice cut a spoken reply, not
                    road, wind or rain noise. It is on by default.
  --hermes-voice-isolation     switches it on again
  --tasks-open      running tasks list opens by itself in the desktop app
  --waveform-fix    optional: patches the Hermes app source
  --chrome-bar-close    closes Chrome's "automated test software" bar
  --chrome-auto-allow   clicks Allow on Chrome's "Allow remote debugging?" box.
                        Any program on this Mac could then control Chrome and
                        the accounts signed in to it.
  --no-chrome-auto-allow  leave that one out
  --auto-resume     optional: when a usage limit renews, continues the jobs it
                    stopped. This spends your own usage.
  --passwords-coded  optional: types the iCloud Passwords code into Chrome's
                    pop-up. Anything that can open that pop-up then gets past
                    Apple's check.
  --auto-handoff    optional, experimental: writes a handoff and carries on in a
                    fresh chat. Only when you type /handoff-now, until you
                    switch on that it moves by itself at 45 percent context.
  --mac-alarm       optional: the Mac rings and calls you until you press Space
  --eleven-voice    optional: an ElevenLabs voice for spoken replies, with a
                    louder setting. Needs your own key and uses your credits.
  --subagent-names  optional: helper sessions get short names with model and
                    effort
  --all             everything except full-screen, waveform-fix and the ones from
                    auto-resume down
  --dry-run         show what would change, change nothing
  --help            this text
E
}

menu() {
  local m n=0 picks p mark ans
  say "Matrix Enabler v$VERSION for Mac: choose modules"
  for m in $ALL_MODULES; do
    n=$((n + 1)); mark=""
    if installed "$m"; then mark=" [installed]"; fi
    say "  $n) $m: $(describe "$m")$mark"
  done
  printf 'Numbers with spaces (example: 1 3), Enter or a for all except 2, 6 and 9 to 14, q to quit: '
  read -r picks || picks=q
  [ -n "$picks" ] || picks=a
  for p in $picks; do
    case "$p" in
      a|A) CHOSEN="$CHOSEN $DEFAULT_MODULES" ;;
      q|Q) exit 0 ;;
      [1-9]|1[0-4])
        n=0
        for m in $ALL_MODULES; do
          n=$((n + 1))
          [ "$n" = "$p" ] || continue
          if [ "$m" = waveform-fix ]; then
            printf 'waveform-fix edits the Hermes app source, and a Hermes update may drop it. Continue? [y/N] '
            read -r ans || ans=n
            case "$ans" in y|Y|yes) ;; *) continue ;; esac
          fi
          if [ "$m" = passwords-coded ]; then
            printf 'passwords-coded gets past the check Apple makes before Chrome may use your saved passwords. Continue? [y/N] '
            read -r ans || ans=n
            case "$ans" in y|Y|yes) ;; *) continue ;; esac
          fi
          CHOSEN="$CHOSEN $m"
        done ;;
      *) die "'$p' is not a choice." ;;
    esac
  done
}

CHOSEN=""
ISOLATION=""
NO_ALLOW=0
FAILED=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --all) CHOSEN="$CHOSEN $DEFAULT_MODULES" ;;
    --no-chrome-auto-allow) NO_ALLOW=1 ;;
    --hermes-voice-isolation|--road-mode) ISOLATION=on; CHOSEN="$CHOSEN echo-cancel" ;;   # road-mode: its first name
    --no-hermes-voice-isolation|--no-road-mode) ISOLATION=off ;;
    -h|--help) usage; exit 0 ;;
    --*) is_module "${1#--}" || { usage >&2; die "unknown option $1"; }
         CHOSEN="$CHOSEN ${1#--}" ;;
    *) usage >&2; die "unknown option $1" ;;
  esac
  shift
done

check_system
check_hermes
if [ "$ISOLATION" = off ]; then
  if installed echo-cancel; then CHOSEN="$CHOSEN echo-cancel"
  elif [ -z "$CHOSEN" ]; then say "echo-cancel is not installed, so there is no Hermes voice isolation to switch off."; exit 0; fi
fi
if [ -z "$CHOSEN" ]; then
  [ -t 0 ] || { usage >&2; die "no modules chosen."; }
  menu
fi
if [ "$NO_ALLOW" -eq 1 ]; then
  CHOSEN="${CHOSEN//chrome-auto-allow/}"
fi
[ -n "${CHOSEN// /}" ] || { say "Nothing chosen."; exit 0; }
if dry; then say "Dry run: nothing will be changed."; fi

# Before v3.6.9.2 full-screen was in the default set. Take it away, unless it was asked for by name.
case " $CHOSEN " in
  *" full-screen "*) ;;
  *) if installed full-screen && [ ! -e "$STATE/full-screen/asked" ]; then
       say "full-screen: no longer in the default set. Keep it with --full-screen."
       if dry; then say "full-screen: would be removed"; else run_module uninstall full-screen; fi
     fi ;;
esac

for m in $ALL_MODULES; do
  case " $CHOSEN " in *" $m "*) run_module install "$m" ;; esac
done

case " $CHOSEN " in *" full-screen "*) if ! dry && installed full-screen; then : > "$STATE/full-screen/asked"; fi ;; esac

if ! dry && [ -d "$BACKUPS" ]; then say "Backups: $BACKUPS"; fi
if ! dry; then say "Undo any time with ./uninstall.sh"; fi
exit "$FAILED"
