#!/bin/bash
# Tests in a throwaway HOME with fake Terminal settings. Your real setup is never touched:
# launchctl and hermes are stubs, and the defaults stub refuses anything but the fake file.
# Optional: HERMES_SRC=/path/to/hermes-agent, with HERMES_PYTHON, also tests waveform-fix on a copy of one file,
# and the plugins against the real Hermes code. Nothing here makes a sound or opens a microphone.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$(cd "$(mktemp -d)" && pwd -P)"
trap 'rm -rf "$T"' EXIT
PASS=0; BAD=0
PY="${HERMES_PYTHON:-python3}"   # the voice tests need numpy: point this at the Python of Hermes
ok()  { if [ "$2" -eq 0 ]; then PASS=$((PASS + 1)); echo "ok   $1"; else BAD=$((BAD + 1)); echo "FAIL $1"; fi; }

mkdir "$T/bin"
cat > "$T/bin/defaults" <<E
#!/bin/bash
case "\$2" in "$T"/*) exec /usr/bin/defaults "\$@" ;; *) echo "BLOCKED defaults \$*" >> "$T/blocked"; exit 99 ;; esac
E
printf '#!/bin/bash\necho "$*" >> "%s/launchctl.log"\n' "$T" > "$T/bin/launchctl"
cp "$ROOT/tests/fake-hermes" "$T/bin/hermes"
chmod +x "$T"/bin/*
export PATH="$T/bin:/usr/bin:/bin:/usr/sbin:/sbin" SHELL=/bin/zsh
export PYTHONDONTWRITEBYTECODE=1   # the stand-in hermes is Python
unset ZDOTDIR HERMES_HOME MATRIX_ENABLER_HOME MATRIX_ENABLER_NOTIFY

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
    printf '# my settings\nvoice:\n  auto_tts: true' > "$HOME/.hermes/config.yaml"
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

MODS="terminal-look full-screen voice-auto-on echo-cancel tasks-open chrome-bar-close chrome-auto-allow auto-resume passwords-coded auto-handoff mac-alarm eleven-voice subagent-names"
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

# Size, and full-screen only for those who ask. Installs from before v3.6.9.2 have no "asked" file.
fresh size bare
"$ROOT/install.sh" --all > "$T/out"; r=$?
prefs > "$T/now.plist"
[ "$($B -c "Print ':Window Settings:$P:columnCount'" "$T/now.plist") $($B -c "Print ':Window Settings:$P:rowCount'" "$T/now.plist")" = "111 39" ] || r=1
! grep -q full-screen "$T/out" && ! grep -q full-screen "$HOME/.zshrc" && [ ! -e "$HOME/.matrix-enabler/state/full-screen" ] || r=1
ok "--all: 111 x 39, no full screen" $r
fs_on()  { [ -e "$FS" ] && grep -q terminal-fullscreen "$HOME/.zshrc"; }
fs_off() { [ ! -e "$FS" ] && ! grep -q terminal-fullscreen "$HOME/.zshrc" && [ ! -e "$HOME/.matrix-enabler/state/full-screen" ] && [ ! -e "$HOME/.matrix-enabler/terminal-fullscreen.applescript" ]; }
fresh upgrade rich; snap before
FS="$HOME/Library/LaunchAgents/local.matrix-enabler.terminal-fullscreen.plist"
"$ROOT/install.sh" --full-screen --voice-auto-on >/dev/null; rm "$HOME/.matrix-enabler/state/full-screen/asked"; snap old
"$ROOT/install.sh" --all --dry-run | grep 'full-screen: would be removed' >/dev/null; r=$?; snap dry; same old dry && fs_on || r=1
"$ROOT/install.sh" --all >/dev/null || r=1; fs_off || r=1; ok "upgrade: the old automatic full screen is removed" $r
"$ROOT/uninstall.sh" >/dev/null; r=$?; snap after; same before after || r=1; ok "upgrade: uninstall restores everything" $r
"$ROOT/install.sh" --full-screen >/dev/null; rm "$HOME/.matrix-enabler/state/full-screen/asked"
"$ROOT/install.sh" --all --full-screen >/dev/null; fs_on; r=$?
"$ROOT/install.sh" --all >/dev/null; fs_on || r=1; ok "upgrade: full-screen stays when asked for" $r
"$ROOT/uninstall.sh" --full-screen >/dev/null; fs_off; ok "full-screen: can be removed alone" $?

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
# shellcheck disable=SC2016
printf '#!/bin/bash\n[ "$*" != -c ] || exit 1\nread -r -t 2 x; echo "ARGS[$*] TYPED[$x]"\n' > "$T/bin/hermes"
START="$(plutil -extract CommandString raw "$ROOT/modules/terminal-look/Hermes Cyberpunk.terminal")"
say_voice "$START" | grep -F 'ARGS[] TYPED[/voice on]' >/dev/null; ok "profile command: a new chat when there is no earlier one" $?
# shellcheck disable=SC2016
printf '#!/bin/bash\necho "ARGS[$*]"\n' > "$T/bin/hermes"
[ "$(/bin/zsh -fc "$START")" = 'ARGS[-c]' ] && r=0 || r=1; ok "profile command: only continues when there is one" $r
fresh menu bare
# shellcheck disable=SC2016
R="$ROOT" pty /bin/zsh -fc '/usr/bin/perl -e '"'"'for (split //, "3 5\n") { ioctl(STDIN, 0x80017472, $_) }'"'"'; "$R/install.sh"' >/dev/null
[ "$(cd "$HOME/.matrix-enabler/state" && echo ./*/)" = "./tasks-open/ ./voice-auto-on/" ] && r=0 || r=1
ok "menu installs what was picked" $r

fresh menu2 bare; cp "$ROOT/tests/fake-hermes" "$T/bin/hermes"
# shellcheck disable=SC2016
R="$ROOT" pty /bin/zsh -fc '/usr/bin/perl -e '"'"'for (split //, "12 14\n") { ioctl(STDIN, 0x80017472, $_) }'"'"'; "$R/install.sh"' >/dev/null
[ "$(cd "$HOME/.matrix-enabler/state" && echo ./*/)" = "./mac-alarm/ ./subagent-names/" ] && r=0 || r=1
ok "menu installs the new ones by number" $r

fresh enter bare
# shellcheck disable=SC2016
R="$ROOT" pty /bin/zsh -fc '/usr/bin/perl -e '"'"'ioctl(STDIN, 0x80017472, $_ = "\n")'"'"'; "$R/install.sh" --no-chrome-auto-allow --dry-run' > "$T/out"
grep -q 'chrome-bar-close: would' "$T/out" && ! grep -q 'chrome-auto-allow: would' "$T/out"; ok "menu: Enter picks the default set, --no-chrome-auto-allow is kept" $?

# Chrome helper: matching rules, and one program that only gets the jobs that were installed.
cp "$ROOT/tests/match.swift" "$T/main.swift"   # swiftc wants this name for a file that runs
swiftc -o "$T/match" "$ROOT/lib/chrome-helper/match.swift" "$T/main.swift"
"$T/match"; ok "chrome: matches only the bar's X and the box's Allow, and knows a parked box" $?
# shellcheck disable=SC1003
jobs_are() { [ "$(plutil -extract ProgramArguments json -o - "$HOME/Library/LaunchAgents/local.matrix-enabler.chrome.plist" | tr -d '[]"\\' | cut -d, -f2-)" = "$1" ]; }
fresh chrome bare; snap before
"$ROOT/install.sh" --chrome-bar-close > "$T/out"; jobs_are --close-bar && ! grep -q WARNING "$T/out"; ok "chrome: bar module alone never allows" $?
SUM="$(shasum "$HOME/.matrix-enabler/chrome/matrix-enabler-chrome")"
"$ROOT/install.sh" --chrome-auto-allow > "$T/out"; r=$?
jobs_are --close-bar,--allow || r=1
grep -q 'Any program on this Mac could then control Chrome' "$T/out" && grep -q 'uninstall.sh --chrome-auto-allow' "$T/out" || r=1
[ "$SUM" = "$(shasum "$HOME/.matrix-enabler/chrome/matrix-enabler-chrome")" ] || r=1; ok "chrome: auto-allow warns, is added, no second build" $r
"$ROOT/uninstall.sh" --chrome-auto-allow >/dev/null; jobs_are --close-bar; ok "chrome: removing auto-allow keeps the bar module" $?
"$ROOT/install.sh" --chrome-auto-allow >/dev/null; "$ROOT/uninstall.sh" --chrome-bar-close >/dev/null; jobs_are --allow; ok "chrome: removing the bar module keeps auto-allow" $?
"$ROOT/uninstall.sh" >/dev/null; snap after; same before after && [ ! -e "$HOME/.matrix-enabler/chrome" ]; ok "chrome: nothing is left after both" $?
printf '#!/bin/bash\nexit 2\n' > "$T/bin/xcode-select"; chmod +x "$T/bin/xcode-select"
! "$ROOT/install.sh" --chrome-bar-close >/dev/null 2>&1; r=$?; snap after; same before after || r=1
rm "$T/bin/xcode-select"; ok "chrome: stops cleanly without Command Line Tools" $r

# echo-cancel: refuses what is not ours, cleans up when Hermes refuses, keeps later edits of config.yaml.
cp "$ROOT/tests/fake-hermes" "$T/bin/hermes"
fresh echo rich; VP="$HOME/.hermes/plugins/voice-endpoint"; snap before
FAKE_HERMES_FAIL=1 "$ROOT/install.sh" --echo-cancel >/dev/null 2>&1; r=$?; snap after; [ $r -ne 0 ] && same before after; ok "echo-cancel: nothing is left when Hermes refuses" $?
"$ROOT/install.sh" --echo-cancel >/dev/null; r=$?
[ -x "$VP/vpmic" ] && grep -q 'enabled: voice-echo-guard' "$HOME/.hermes/config.yaml" || r=1
echo 'later: 1' >> "$HOME/.hermes/config.yaml"
"$ROOT/uninstall.sh" --echo-cancel >/dev/null || r=1
grep -q 'later: 1' "$HOME/.hermes/config.yaml" && grep -q 'auto_tts: true' "$HOME/.hermes/config.yaml" && ! grep -q voice-e "$HOME/.hermes/config.yaml" && [ ! -e "$VP" ] || r=1
ok "echo-cancel: later edits of config.yaml survive uninstall" $r
mkdir -p "$VP"; echo mine > "$VP/plugin.yaml"; snap before
! "$ROOT/install.sh" --echo-cancel >/dev/null 2>&1; r=$?; snap after; same before after || r=1; ok "echo-cancel: plugins of the same name are not touched" $r

# Hermes voice isolation: on without any setting, and only its own flags touch it. road_mode is its first name.
CFG() { cat "$HOME/.hermes/config.yaml" 2>/dev/null; }
KEY='# set: plugins.entries.voice-echo-guard.settings'
OFF="$KEY.hermes_voice_isolation=false"
HVI="Hermes voice isolation"
fresh isolation rich; snap before
"$ROOT/install.sh" --no-hermes-voice-isolation > "$T/out"; r=$?; snap after; same before after && grep -q 'not installed' "$T/out" || r=1; ok "$HVI: nothing to switch off without echo-cancel" $r
"$ROOT/install.sh" --echo-cancel --no-hermes-voice-isolation --dry-run > "$T/out"; r=$?; snap after; same before after && grep -q "would switch $HVI off" "$T/out" || r=1; ok "$HVI: dry run changes nothing" $r
"$ROOT/install.sh" --echo-cancel > "$T/out"; r=$?; snap plain; ! CFG | grep -q "$KEY" && grep -q "$HVI is on" "$T/out" && grep -q 'no-hermes-voice-isolation' "$T/out" || r=1; ok "$HVI: on by default, and the installer says how to switch it off" $r
"$ROOT/install.sh" --no-hermes-voice-isolation > "$T/out"; r=$?; CFG | grep -qxF "$OFF" && grep -q "$HVI is off" "$T/out" || r=1; snap off; ok "$HVI: switches off" $r
"$ROOT/install.sh" --no-hermes-voice-isolation >/dev/null; r=$?; "$ROOT/install.sh" --echo-cancel >/dev/null || r=1; snap after; same off after || r=1; ok "$HVI: a second run or an update keeps it off" $r
"$ROOT/install.sh" --hermes-voice-isolation >/dev/null; r=$?; snap after; same plain after || r=1; ok "$HVI: on again leaves no trace" $r
"$ROOT/install.sh" --no-road-mode >/dev/null; r=$?; snap after; same off after || r=1; "$ROOT/install.sh" --road-mode >/dev/null || r=1; snap after; same plain after || r=1; ok "$HVI: the old flags still work" $r
hermes config set plugins.entries.voice-echo-guard.settings.road_mode false; "$ROOT/install.sh" --hermes-voice-isolation >/dev/null; r=$?; ! CFG | grep -q "$KEY" || r=1; ok "$HVI: on again also clears the old key" $r
"$ROOT/install.sh" --no-hermes-voice-isolation >/dev/null; r=$?; "$ROOT/uninstall.sh" >/dev/null || r=1; ! CFG | grep -q voice-e || r=1; ok "$HVI: uninstall takes the setting too" $r
fresh isolation2 rich; snap before
"$ROOT/install.sh" --echo-cancel --no-hermes-voice-isolation > "$T/out"; r=$?; CFG | grep -qxF "$OFF" && [ -e "$HOME/.hermes/plugins/voice-echo-guard/plugin.yaml" ] && ! grep -q "$HVI is on" "$T/out" || r=1; ok "$HVI: installs with it off when asked" $r
"$ROOT/uninstall.sh" >/dev/null; r=$?; snap after; same before after || r=1; ok "$HVI: uninstall restores everything" $r
"$ROOT/install.sh" --echo-cancel --no-hermes-voice-isolation >/dev/null; r=$?
echo 'later: 1' >> "$HOME/.hermes/config.yaml"; "$ROOT/uninstall.sh" --echo-cancel >/dev/null || r=1
[ "$(CFG)" = "$(printf '# my settings\nvoice:\n  auto_tts: true\nlater: 1')" ] || r=1; ok "$HVI: later edits of config.yaml survive uninstall" $r
"$PY" "$ROOT/tests/voice_test.py" > "$T/out" 2>&1; r=$?; [ $r -eq 0 ] || cat "$T/out"
ok "voice: $(grep -Eo 'Ran [0-9]+ tests|skipped.*' "$T/out" | tr '\n' ' ')" $r

# The newer plugin modules: refuse what is not ours, leave nothing when Hermes refuses, keep later edits of config.yaml.
for m in auto-handoff mac-alarm eleven-voice subagent-names; do
  fresh "new-$m" rich; snap before
  FAKE_HERMES_FAIL=1 "$ROOT/install.sh" "--$m" >/dev/null 2>&1; r=$?; snap after; [ $r -ne 0 ] && same before after; ok "$m: nothing is left when Hermes refuses" $?
  "$ROOT/install.sh" "--$m" > "$T/out"; r=$?
  echo 'later: 1' >> "$HOME/.hermes/config.yaml"
  "$ROOT/uninstall.sh" "--$m" >/dev/null || r=1
  [ "$(cat "$HOME/.hermes/config.yaml")" = "$(printf '# my settings\nvoice:\n  auto_tts: true\nlater: 1')" ] || r=1; ok "$m: later edits of config.yaml survive uninstall" $r
done
taken() { mkdir -p "$(dirname "$HOME/.hermes/$2")"; echo mine > "$HOME/.hermes/$2"; snap before
  ! "$ROOT/install.sh" "--$1" >/dev/null 2>&1; r=$?; snap after; same before after || r=1; ok "$1: your own $2 is not touched" $r; }
for p in "auto-handoff plugins/auto-handoff" "subagent-names plugins/subagent-names" "mac-alarm plugins/voice-state" \
         "mac-alarm scripts/mac_alarm.py" "mac-alarm skills/mac-alarm" "eleven-voice scripts/eleven_voice.py"; do
  fresh "taken-${p//[ \/]/-}" rich
  # shellcheck disable=SC2086
  taken $p
done

# auto-handoff: experimental, and off until it is switched on.
fresh handoff bare; "$ROOT/install.sh" --auto-handoff > "$T/out"; r=$?
grep -q 'experimental' "$T/out" && grep -q 'does nothing by itself' "$T/out" || r=1
sed -n '/^  auto:/,/label/p' "$HOME/.hermes/plugins/auto-handoff/plugin.yaml" | grep -q 'default: false' || r=1; ok "auto-handoff: says it is experimental, off by default" $r

# mac-alarm: the script, the skill and the chosen delivery. Nothing is set and launchd is not asked.
fresh alarm bare; : > "$T/launchctl.log"
MATRIX_ENABLER_NOTIFY=telegram "$ROOT/install.sh" --mac-alarm >/dev/null; r=$?
A="$HOME/.hermes/scripts/mac_alarm.py"
grep -qF "\"$A\" set 07:30" "$HOME/.hermes/skills/mac-alarm/SKILL.md" && grep -q '"notify": "telegram"' "$HOME/.hermes/mac-alarm/settings.json" || r=1
[ "$(/usr/bin/python3 "$A" list)" = "No alarms" ] && [ ! -s "$T/launchctl.log" ] || r=1; ok "mac-alarm: script, skill and delivery are in place, no alarm is set" $r
/usr/bin/python3 "$A" test --silent > "$T/out" 2>&1; r=$?; [ $r -eq 0 ] || cat "$T/out"; ok "mac-alarm: its own silent rehearsal" $r
/usr/bin/python3 "$ROOT/tests/alarm_test.py" > "$T/out" 2>&1; r=$?; [ $r -eq 0 ] || cat "$T/out"; ok "mac-alarm: $(grep -Eo 'Ran [0-9]+ tests' "$T/out")" $r

# eleven-voice: added but not switched on, and an uninstall gives the old voice back.
fresh eleven rich; hermes config set tts.provider piper
"$ROOT/install.sh" --eleven-voice > "$T/out"; r=$?
[ "$(hermes config get tts.provider)" = piper ] && grep -q 'not switched on yet' "$T/out" || r=1
hermes config get tts.providers.matrix-eleven.command | grep -qF "$HOME/.hermes/scripts/eleven_voice.py' {input_path} {output_path}" || r=1; ok "eleven-voice: added, your voice stays" $r
hermes config set tts.provider matrix-eleven; "$ROOT/uninstall.sh" --eleven-voice >/dev/null; r=$?
[ "$(hermes config get tts.provider)" = piper ] && ! grep -q matrix-eleven "$HOME/.hermes/config.yaml" || r=1; ok "eleven-voice: uninstall gives the old voice back" $r
/usr/bin/python3 "$ROOT/tests/eleven_test.py" > "$T/out" 2>&1; r=$?; [ $r -eq 0 ] || cat "$T/out"; ok "eleven-voice: $(grep -Eo 'Ran [0-9]+ tests|skipped.*' "$T/out" | tr '\n' ' ')" $r

# The plugins against the real Hermes code, when HERMES_SRC is set.
for t in handoff_test names_test one_listener/run; do
  "$PY" "$ROOT/tests/$t.py" > "$T/out" 2>&1; r=$?; [ $r -eq 0 ] || cat "$T/out"; ok "$t: $(grep -Eo 'Ran [0-9]+ tests?|[0-9]+ of [0-9]+ scenarios pass|skipped.*' "$T/out" | tr '\n' ' ')" $r
done

# passwords-coded: warns, and its text reader works. The pop-up itself needs a person and real windows.
fresh passwords bare
"$ROOT/install.sh" --passwords-coded > "$T/out"; r=$?
grep -q 'WARNING: passwords-coded' "$T/out" && grep -q 'uninstall.sh --passwords-coded' "$T/out" || r=1; ok "passwords-coded: warns and says how to remove it" $r
[ "$("$HOME/.matrix-enabler/passwords-coded/matrix-enabler-passwords" --reader-test)" = textReader=true ] && r=0 || r=1; ok "passwords-coded: the text reader works" $r
"$ROOT/uninstall.sh" >/dev/null; [ ! -e "$HOME/.matrix-enabler/passwords-coded" ] && r=0 || r=1; ok "passwords-coded: nothing is left" $r
# shellcheck disable=SC2016
R="$ROOT" pty /bin/zsh -fc '/usr/bin/perl -e '"'"'for (split //, "10\nn\n") { ioctl(STDIN, 0x80017472, $_) }'"'"'; "$R/install.sh" --dry-run' > "$T/out"
grep -q 'Continue?' "$T/out" && ! grep -q 'would build' "$T/out"; ok "passwords-coded: the menu asks first, and no means no" $?

# auto-resume: its own tests, one job however often it is installed, and clean refusals.
python3 "$ROOT/tests/auto_resume_test.py" > "$T/out" 2>&1; r=$?; [ $r -eq 0 ] || cat "$T/out"; ok "auto-resume: $(grep -Eo 'Ran [0-9]+ tests' "$T/out")" $r
cp "$ROOT/tests/fake-hermes" "$T/bin/hermes"
fresh resume bare; snap before
FAKE_HERMES_FAIL=1 "$ROOT/install.sh" --auto-resume >/dev/null 2>&1; r=$?; snap after; [ $r -ne 0 ] && same before after; ok "auto-resume: nothing is left when Hermes refuses" $?
MATRIX_ENABLER_NOTIFY=telegram:123 "$ROOT/install.sh" --auto-resume > "$T/out"; "$ROOT/install.sh" --auto-resume >/dev/null
[ "$(grep -o '"id"' "$HOME/.hermes/cron/jobs.json" | wc -l)" -eq 1 ] && grep -q '"deliver": "telegram:123"' "$HOME/.hermes/cron/jobs.json" && grep -q 'spend your own Claude usage' "$T/out"; ok "auto-resume: one job, chosen delivery, says it spends usage" $?
"$ROOT/uninstall.sh" >/dev/null; mkdir -p "$HOME/.hermes/scripts"; echo mine > "$HOME/.hermes/scripts/auto_resume.py"; snap before
! "$ROOT/install.sh" --auto-resume >/dev/null 2>&1; r=$?; snap after; same before after || r=1; ok "auto-resume: a script of the same name is not touched" $r

# Report, on a copy. The stand-ins for open and pbcopy write to files, so no draft opens.
mkdir -p "$T/repo"; cp -Rp "$ROOT" "$T/repo/mac"; REPORT="$T/repo/mac/report.sh"
# shellcheck disable=SC2016
printf '#!/bin/bash\n[ ! -e "%s/no-mail-app" ] || exit 1\nprintf "%%s" "$1" > "%s/opened"\n' "$T" "$T" > "$T/bin/open"
printf '#!/bin/bash\ncat > "%s/copied"\n' "$T" > "$T/bin/pbcopy"
chmod +x "$T/bin/open" "$T/bin/pbcopy"
choose() { rm -f "$T/opened" "$T/copied"; printf '%s\n' "$@" | "$REPORT" > "$T/out" 2>&1; }
MAIL='mailto:bug-matrix@jkelvin.com?subject=Matrix%20Enabler%20Mac%20bug%20report&body='
fresh report bare
choose no; r=$?; [ ! -e "$T/opened" ] && [ ! -e "$T/copied" ] || r=1
choose yes q || r=1; [ ! -e "$T/opened" ] && [ ! -e "$T/copied" ] || r=1; ok "report: nothing is opened or copied without a yes and a choice" $r
choose yes 1; r=$?
case "$(cat "$T/opened")" in "$MAIL"*) ;; *) r=1 ;; esac
[ "$(wc -c < "$T/opened")" -le 2000 ] || r=1
sed 's/.*&body=//' "$T/opened" | perl -pe 's/%([0-9A-F]{2})/chr hex $1/ge' | tr -d '\r' > "$T/body"
[ "$(cat "$T/body")" = "$(cat "$T/copied")" ] && grep -q 'End of report' "$T/copied" && tail -n 1 "$T/out" | grep 'Nothing was sent' >/dev/null || r=1
ok "report: a short one goes into the email draft" $r
perl -e 'print "it broke here. " x 6000' > "$HOME/.matrix-enabler/tester-notes.txt"
choose yes 1; r=$?
case "$(cat "$T/opened")" in "$MAIL"*paste%20the%20report*) ;; *) r=1 ;; esac
grep -q 'it broke here' "$T/copied" && ! grep -q broke "$T/opened" && grep -q 'too long.*Cmd+V' "$T/out" || r=1
ok "report: a long one is copied, and the draft says to paste it" $r
choose yes 2; r=$?; [ ! -e "$T/opened" ] && grep -q 'it broke here' "$T/copied" || r=1; ok "report: copy only opens nothing" $r
choose yes 3; r=$?; grep -q '^https://github.com/jkelvin-com/matrix-enabler/issues/new?title=' "$T/opened" && ! grep -q broke "$T/opened" || r=1; ok "report: the GitHub link never holds the report" $r
: > "$T/no-mail-app"; choose yes 1; r=$?; grep -q 'email to bug-matrix@jkelvin.com yourself' "$T/out" || r=1; rm "$T/no-mail-app"; ok "report: without a mail app it gives the address" $r
git -C "$T/repo" init -q; git -C "$T/repo" add -A; git -C "$T/repo" -c user.name=t -c user.email=t -c commit.gpgsign=false commit -qm t
echo '# fixed-by-tester' >> "$T/repo/mac/uninstall.sh"
HEX=a1b2c3d4a1b2c3d4a1b2c3d4a1b2c3d4a1b2c3d4; AT=@; U=Users
printf '%s\n' "/$U/ztest/z" "zoe.t${AT}example.com" "sk-""ant-abc123DEF456ghi789" "ghp""_abcdefghij0123456789" 'OPENAI_API_KEY=hunter2hunter' '"password": "open sesame"' \
  'Authorization: Bearer abc.defghijk' "id $HEX" 'on ZOE-LAPTOP as zoetester' 'call +60 12-345 6789' "https://bob:pw12${AT}host/a?token=qq77" 'at 192.168.1.23' > "$HOME/.matrix-enabler/tester-notes.txt"
USER=zoetester LOGNAME=ZOE-LAPTOP "$REPORT" --no-menu > "$T/out" 2>&1; r=$?
for leak in Zoe ztest example.com abc123DEF ghp_ hunter2 sesame abc.def "$HEX" LAPTOP '345 6789' pw12 qq77 192.168.1; do
  if grep -qiF -- "$leak" "$T/out" "$HOME/.matrix-enabler/report.txt"; then echo "leaked: $leak"; r=1; fi
done
for want in 'macOS: ' 'full-screen: not installed' '+# fixed-by-tester' 'End of report' 'Nothing was sent'; do grep -qF -- "$want" "$T/out" || { echo "missing: $want"; r=1; }; done
ok "report: redacted, complete, shows changes" $r
grep -q "Email  = 'bug-matrix@jkelvin.com'" "$ROOT/../windows/contact.psd1"; ok "report: both versions use the same address" $?

# An existing hermes alias, and a linked .zshrc.
fresh alias rich; echo 'alias hermes=foo' > "$HOME/.zshrc"; snap before
"$ROOT/install.sh" --voice-auto-on >/dev/null 2>&1; snap after; same before after; ok "own hermes alias: skipped" $?
fresh link rich; mv "$HOME/.zshrc" "$HOME/real"; ln -s real "$HOME/.zshrc"
"$ROOT/install.sh" --voice-auto-on >/dev/null; [ -L "$HOME/.zshrc" ] && grep -q matrix-enabler "$HOME/real"; ok "linked .zshrc stays a link" $?

V="$(sed -n 's/^## v\([0-9.]*\).*/\1/p' "$ROOT/../CHANGELOG.md" | sed -n 1p)"
[ -n "$V" ] && grep -q "^VERSION=\"$V\"" "$ROOT/lib/common.sh" && grep -q "^\$Version = '$V'" "$ROOT/../windows/lib/common.ps1"; ok "both installers carry the changelog version" $?

# --all leaves out the optional ones, bad input fails.
fresh misc bare
"$ROOT/install.sh" --all --dry-run > "$T/out" 2>&1; ! grep -Eq "waveform|auto-resume|full-screen|passwords-coded|auto-handoff|mac-alarm|eleven-voice|subagent-names" "$T/out"; ok "--all leaves out the optional ones" $?
grep -q 'chrome-auto-allow: would' "$T/out" && grep -q WARNING "$T/out"; ok "--all has chrome-auto-allow, with its warning" $?
"$ROOT/install.sh" --all --no-chrome-auto-allow --dry-run > "$T/out" 2>&1; grep -q 'chrome-bar-close: would' "$T/out" && ! grep -Eq 'chrome-auto-allow|WARNING' "$T/out"; ok "--no-chrome-auto-allow leaves it out" $?
! "$ROOT/install.sh" --nope >/dev/null 2>&1; ok "unknown option fails" $?
rm "$T/bin/hermes"; rm -rf "$HOME/.hermes"
! "$ROOT/install.sh" --all >/dev/null 2>&1; ok "stops when Hermes is missing" $?
[ ! -e "$T/blocked" ]; ok "real Terminal settings never addressed" $?

echo "$PASS passed, $BAD failed"
[ "$BAD" -eq 0 ]
