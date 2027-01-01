# shellcheck shell=bash
# An alarm for the Mac: one script, a skill that tells Hermes how to use it, and a small plugin that lets the
# alarm wait while you talk with Hermes. Nothing runs until you set an alarm.
# Set MATRIX_ENABLER_NOTIFY=telegram (or any Hermes delivery target) to get a message too when it rings.

SCRIPT="$HERMES_DIR/scripts/mac_alarm.py"
SKILL="$HERMES_DIR/skills/mac-alarm"
DATA="$HERMES_DIR/mac-alarm"

alarm_skill() { ME_SCRIPT="$SCRIPT" perl -pe 's/__SCRIPT__/$ENV{ME_SCRIPT}/g' "$MOD_DIR/SKILL.md"; }

alarm_remove() {
  # Alarms that are still set have a job in launchd.
  if [ -n "$(ls "$DATA/alarms" 2>/dev/null)" ]; then /usr/bin/python3 "$SCRIPT" cancel all >/dev/null || true; fi
  plugins_remove voice-state
  rm -f "$SCRIPT"
  rm -rf "$SKILL"
  backup "$DATA/settings.json"
  rm -rf "$DATA"
  drop_dirs
  rm -rf "$MOD_STATE"
}

module_install() {
  local p
  if plugins_current voice-state && cmp -s "$MOD_DIR/mac_alarm.py" "$SCRIPT" && alarm_skill | cmp -s - "$SKILL/SKILL.md"; then
    say "$MODULE: already installed"; return 0
  fi
  plugins_free voice-state
  if ! installed "$MODULE"; then
    for p in "$SCRIPT" "$SKILL" "$DATA"; do
      if [ -e "$p" ]; then warn "$MODULE: $p already exists and is not ours, so this was skipped."; return 1; fi
    done
  fi
  if dry; then say "$MODULE: would add $SCRIPT, $SKILL and the plugin voice-state"; return 0; fi
  need_hermes
  if ! xcode-select -p >/dev/null 2>&1; then
    warn "$MODULE: needs Apple's Command Line Tools. Run: xcode-select --install"; return 1
  fi
  config_keep
  make_dir "$HERMES_DIR/scripts"
  make_dir "$HERMES_DIR/skills"
  cp "$MOD_DIR/mac_alarm.py" "$SCRIPT"
  mkdir -p "$SKILL" "$DATA"
  alarm_skill > "$SKILL/SKILL.md"
  if [ -n "${MATRIX_ENABLER_NOTIFY:-}" ] && [ ! -e "$DATA/settings.json" ]; then
    printf '{"notify": "%s"}\n' "$MATRIX_ENABLER_NOTIFY" > "$DATA/settings.json"
  fi
  plugins_copy voice-state
  if ! plugins_enable voice-state; then
    if [ ! -e "$MOD_STATE/done" ]; then alarm_remove; fi
    return 1
  fi
  say "$MODULE: installed. Start hermes again, then say or type: wake me at 7:30."
  say "  Or without Hermes: /usr/bin/python3 \"$SCRIPT\" set 07:30"
  say "  Try it once while you are at the Mac, it makes sound: /usr/bin/python3 \"$SCRIPT\" now --volume 30"
  say "  The Mac has to be on, awake and logged in when it is time."
}

module_uninstall() {
  alarm_remove
  say "$MODULE: removed, with every alarm that was set."
}
