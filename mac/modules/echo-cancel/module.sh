# shellcheck shell=bash
# Two Hermes plugins for voice in the terminal, and one small program built on this Mac.
# Nothing in the Hermes source is changed.

NAMES="voice-endpoint voice-echo-guard"
MIC="$PLUGINS/voice-endpoint/vpmic"
MIC_SRC="$MOD_DIR/voice-endpoint/vpmic.swift"

# shellcheck disable=SC2086
echo_remove() { plugins_remove $NAMES; drop_dirs; rm -rf "$MOD_STATE"; }

# shellcheck disable=SC2086
module_install() {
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
  say "  For Voice Isolation: while you talk, click the microphone in the menu bar and choose Mic Mode."
}

module_uninstall() {
  echo_remove
  say "$MODULE: removed. Chats that are open keep it until you start hermes again."
}
