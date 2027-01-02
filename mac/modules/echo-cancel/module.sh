# shellcheck shell=bash
# Two Hermes plugins for voice in the terminal, and one small program built on this Mac.
# Nothing in the Hermes source is changed.

NAMES="voice-endpoint voice-echo-guard"
MIC="$PLUGINS/voice-endpoint/vpmic"
MIC_SRC="$MOD_DIR/voice-endpoint/vpmic.swift"
VOICES=plugins.entries.voice-echo-guard.settings.hermes_voice_isolation
VOICES_OLD=plugins.entries.voice-echo-guard.settings.road_mode   # its first name, still works

# shellcheck disable=SC2086
echo_remove() { plugins_remove $NAMES; drop_dirs; rm -rf "$MOD_STATE"; }

# Hermes voice isolation is one setting of voice-echo-guard, on by default. Only its two flags touch it.
# Off: an explicit false. On again: that false goes, under both names.
voices_switch() {
  local key same=0
  [ -n "${ISOLATION:-}" ] || return 0
  if dry; then say "$MODULE: would switch Hermes voice isolation $ISOLATION"; return 0; fi
  need_hermes
  if config_untouched; then same=1; fi
  if [ "$ISOLATION" = off ]; then
    hermes config set "$VOICES" false </dev/null >/dev/null || { warn "$MODULE: Hermes did not switch off Hermes voice isolation."; return 1; }
  else
    for key in "$VOICES" "$VOICES_OLD"; do
      [ "$(hermes config get "$key" </dev/null 2>/dev/null)" = false ] || continue
      hermes config unset "$key" </dev/null >/dev/null || { warn "$MODULE: Hermes did not switch on Hermes voice isolation."; return 1; }
    done
  fi
  if [ "$same" -eq 1 ]; then cp -p "$CONFIG" "$MOD_STATE/config.after"; fi
  say "$MODULE: Hermes voice isolation is $ISOLATION."
}

module_install() {
  echo_install
  voices_switch
}

# shellcheck disable=SC2086
echo_install() {
  if plugins_current $NAMES && built "$MIC" "$MIC_SRC"; then say "$MODULE: already installed"; return 0; fi
  plugins_free $NAMES
  if dry; then say "$MODULE: would add $PLUGINS/voice-endpoint and voice-echo-guard, build vpmic, and switch both plugins on"; return 0; fi
  need_macos 14
  need_swift
  need_hermes
  config_keep
  plugins_copy $NAMES
  if ! build_swift "$MIC" "$MIC_SRC" || ! plugins_enable $NAMES; then
    if [ ! -e "$MOD_STATE/done" ]; then echo_remove; fi
    return 1
  fi
  say "$MODULE: installed. Start hermes again to use it. Your Terminal needs the Microphone permission."
  say "  For Apple's own Voice Isolation: while you talk, click the microphone in the menu bar and choose Mic Mode."
  if [ "${ISOLATION:-}" != off ]; then
    say "  Hermes voice isolation is on, so only a voice cuts a spoken reply, unless you switched it off before."
    say "  Songs and other people can count as a voice, and a short word like stop can be missed."
    say "  Switch it off: ./install.sh --no-hermes-voice-isolation"
  fi
}

module_uninstall() {
  echo_remove
  say "$MODULE: removed. Chats that are open keep it until you start hermes again."
}
