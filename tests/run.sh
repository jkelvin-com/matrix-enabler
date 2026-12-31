#!/bin/bash
# Tests in a throwaway HOME with fake Terminal settings. Your real setup is never touched:
# launchctl and hermes are stubs, and the defaults stub refuses anything but the fake file.
# Optional: HERMES_SRC=/path/to/hermes-agent also tests waveform-fix on a copy of one file.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$(cd "$(mktemp -d)" && pwd -P)"
trap 'rm -rf "$T"' EXIT
PASS=0; BAD=0
ok()  { if [ "$2" -eq 0 ]; then PASS=$((PASS + 1)); echo "ok   $1"; else BAD=$((BAD + 1)); echo "FAIL $1"; fi; }

mkdir "$T/bin"
cat > "$T/bin/defaults" <<E
#!/bin/bash
case "\$2" in "$T"/*) exec /usr/bin/defaults "\$@" ;; *) echo "BLOCKED defaults \$*" >> "$T/blocked"; exit 99 ;; esac
E
printf '#!/bin/bash\necho "$*" >> "%s/launchctl.log"\n' "$T" > "$T/bin/launchctl"
printf '#!/bin/bash\necho "ARGS[$*]"\n' > "$T/bin/hermes"
chmod +x "$T"/bin/*
export PATH="$T/bin:/usr/bin:/bin:/usr/sbin:/sbin" SHELL=/bin/zsh
unset ZDOTDIR HERMES_HOME MATRIX_ENABLER_HOME

prefs() { /usr/bin/defaults export "$MATRIX_ENABLER_TERMINAL_DOMAIN" - ; }
snap()  { prefs > "$T/$1.prefs"; rm -rf "$T/$1.home"; cp -Rp "$HOME" "$T/$1.home"; rm -rf "$T/$1.home/.matrix-enabler"; }
same()  { cmp -s "$T/$1.prefs" "$T/$2.prefs" && diff -r "$T/$1.home" "$T/$2.home" >/dev/null &&
          [ "$(cd "$T/$1.home" && find . -exec stat -f '%N %Sp' {} + | sort)" = "$(cd "$T/$2.home" && find . -exec stat -f '%N %Sp' {} + | sort)" ]; }

# fresh NAME KIND: "rich" has settings of its own, "bare" has almost nothing.
fresh() {
  export HOME="$T/$1/home dir"
  export MATRIX_ENABLER_TERMINAL_DOMAIN="$T/$1/fake.terminal.plist"
  mkdir -p "$HOME/.hermes/hermes-agent"
  if [ "$2" = rich ]; then
    mkdir -p "$HOME/Library/LaunchAgents" "$HOME/.hermes/desktop-plugins/expand-running-tasks"
    printf 'export A=1\n# no newline at the end' > "$HOME/.zshrc"; chmod 600 "$HOME/.zshrc"
    echo '// mine' > "$HOME/.hermes/desktop-plugins/expand-running-tasks/plugin.js"
    /usr/bin/defaults write "$MATRIX_ENABLER_TERMINAL_DOMAIN" "Window Settings" '{Basic={name=Basic;}; "Hermes Cyberpunk"={name=Mine; columnCount=80;};}'
    /usr/bin/defaults write "$MATRIX_ENABLER_TERMINAL_DOMAIN" "Default Window Settings" Basic
    /usr/bin/defaults write "$MATRIX_ENABLER_TERMINAL_DOMAIN" "Startup Window Settings" Basic
  fi
  /usr/bin/defaults write "$MATRIX_ENABLER_TERMINAL_DOMAIN" Other -int 7
  if [ -n "${HERMES_SRC:-}" ]; then
    local f=apps/desktop/src/app/chat/composer/hooks/use-voice-conversation.ts
    mkdir -p "$HOME/.hermes/hermes-agent/$(dirname $f)"
    git -C "$HERMES_SRC" show "HEAD:$f" > "$HOME/.hermes/hermes-agent/$f"
    git -C "$HOME/.hermes/hermes-agent" init -q
  fi
}

MODS="terminal-look full-screen voice-auto-on tasks-open"
if [ -n "${HERMES_SRC:-}" ]; then MODS="$MODS waveform-fix"; fi

for kind in rich bare; do
  for m in $MODS; do
    fresh "$kind-$m" $kind; snap before
    "$ROOT/install.sh" "--$m" --dry-run >/dev/null; r=$?
    [ ! -e "$HOME/.matrix-enabler" ] || r=1
    snap dry; same before dry || r=1;        ok "$kind $m: dry run changes nothing" $r
    "$ROOT/install.sh" "--$m" >/dev/null; r=$?
    snap one; ! same before one || r=1;      ok "$kind $m: installs" $r
    "$ROOT/install.sh" "--$m" >/dev/null; r=$?
    snap two; same one two || r=1;           ok "$kind $m: second run changes nothing" $r
    "$ROOT/uninstall.sh" >/dev/null; r=$?
    snap after; same before after || r=1;    ok "$kind $m: uninstall restores everything" $r
  done
  fresh "$kind-all" $kind; snap before
  # shellcheck disable=SC2046,SC2086
  "$ROOT/install.sh" $(printf -- '--%s ' $MODS) >/dev/null; r=$?
  zsh -n "$HOME/.zshrc" || r=1
  plutil -lint -s "$HOME/Library/LaunchAgents/"*.plist || r=1
  [ "$(/usr/bin/defaults read "$MATRIX_ENABLER_TERMINAL_DOMAIN" "Default Window Settings")" = "Hermes Cyberpunk" ] || r=1
  ok "$kind all: installs, valid zsh and plist" $r
  B=/usr/libexec/PlistBuddy P="Hermes Cyberpunk"
  prefs > "$T/now.plist"
  $B -x -c "Print ':Window Settings:$P'" "$T/now.plist" > "$T/a"
  $B -x -c Print "$ROOT/modules/terminal-look/$P.terminal" > "$T/b"
  cmp -s "$T/a" "$T/b"; ok "$kind all: profile lands exactly as shipped" $?
  # Remove in a different order from the install.
  r=0
  for m in voice-auto-on terminal-look; do "$ROOT/uninstall.sh" "--$m" >/dev/null || r=1; done
  "$ROOT/uninstall.sh" >/dev/null || r=1
  snap after; same before after || r=1;      ok "$kind all: uninstall in mixed order restores everything" $r
done

# Later edits by the user must survive an uninstall.
fresh edits rich
"$ROOT/install.sh" --all >/dev/null
echo 'alias later=ls' >> "$HOME/.zshrc"
/usr/bin/defaults write "$MATRIX_ENABLER_TERMINAL_DOMAIN" "Default Window Settings" Pro
"$ROOT/uninstall.sh" >/dev/null; r=$?
grep -q 'alias later' "$HOME/.zshrc" && ! grep -q matrix-enabler "$HOME/.zshrc" || r=1
[ "$(/usr/bin/defaults read "$MATRIX_ENABLER_TERMINAL_DOMAIN" "Default Window Settings")" = Pro ] || r=1
ok "later user edits survive uninstall" $r

# In a real pseudo-terminal: voice is typed ahead for a chat, not for subcommands, and the menu works.
pty() { perl -e 'alarm 20; exec @ARGV' script -q /dev/null "$@" < <(sleep 6) 2>&1 | tr -d '\r'; }
fresh voice bare
"$ROOT/install.sh" --voice-auto-on >/dev/null
# shellcheck disable=SC2016
printf '#!/bin/bash\nread -r -t 2 x; echo "ARGS[$*] TYPED[$x]"\n' > "$T/bin/hermes"
say_voice() { pty /bin/zsh -fc "source \"\$HOME/.zshrc\"; $1"; }
say_voice "hermes" | grep -F 'ARGS[] TYPED[/voice on]' >/dev/null; ok "voice: typed for hermes" $?
say_voice "hermes /voice on" | grep -F 'ARGS[] TYPED[/voice on]' >/dev/null; ok "voice: hermes /voice on is the same" $?
say_voice "hermes -c" | grep -F 'ARGS[-c] TYPED[/voice on]' >/dev/null; ok "voice: typed for hermes -c" $?
say_voice "hermes doctor" | grep -F 'ARGS[doctor] TYPED[]' >/dev/null; ok "voice: not typed for hermes doctor" $?
fresh menu bare
# shellcheck disable=SC2016
R="$ROOT" pty /bin/zsh -fc '/usr/bin/perl -e '"'"'for (split //, "3 5\n") { ioctl(STDIN, 0x80017472, $_) }'"'"'; "$R/install.sh"' >/dev/null
[ -d "$HOME/.matrix-enabler/state/voice-auto-on" ] && [ -d "$HOME/.matrix-enabler/state/tasks-open" ] &&
  [ ! -d "$HOME/.matrix-enabler/state/terminal-look" ]; ok "menu installs what was picked" $?

# An existing hermes alias, and a linked .zshrc.
fresh alias rich; echo 'alias hermes=foo' > "$HOME/.zshrc"; snap before
"$ROOT/install.sh" --voice-auto-on >/dev/null 2>&1; snap after; same before after; ok "own hermes alias: skipped" $?
fresh link rich; mv "$HOME/.zshrc" "$HOME/real"; ln -s real "$HOME/.zshrc"
"$ROOT/install.sh" --voice-auto-on >/dev/null; [ -L "$HOME/.zshrc" ] && grep -q matrix-enabler "$HOME/real"; ok "linked .zshrc stays a link" $?

# --all leaves out waveform-fix, echo-cancel is a placeholder, bad input fails.
fresh misc bare
"$ROOT/install.sh" --all --dry-run > "$T/out" 2>&1; ! grep -q waveform "$T/out"; ok "--all leaves out waveform-fix" $?
"$ROOT/install.sh" --echo-cancel | grep "coming soon" >/dev/null; ok "echo-cancel says coming soon" $?
! "$ROOT/install.sh" --nope >/dev/null 2>&1; ok "unknown option fails" $?
rm "$T/bin/hermes"; rm -rf "$HOME/.hermes"
! "$ROOT/install.sh" --all >/dev/null 2>&1; ok "stops when Hermes is missing" $?
[ ! -e "$T/blocked" ]; ok "real Terminal settings never addressed" $?

echo "$PASS passed, $BAD failed"
[ "$BAD" -eq 0 ]
