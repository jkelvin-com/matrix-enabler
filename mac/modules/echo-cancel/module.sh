# shellcheck shell=bash
# Two Hermes plugins for voice in the terminal, and one small program built on this Mac.
# Nothing in the Hermes source is changed.

NAMES="voice-endpoint voice-echo-guard"
MIC="$PLUGINS/voice-endpoint/vpmic"
MIC_SRC="$MOD_DIR/voice-endpoint/vpmic.swift"
ROAD_KEY=plugins.entries.voice-echo-guard.settings.road_mode

# shellcheck disable=SC2086
echo_remove() { plugins_remove $NAMES; drop_dirs; rm -rf "$MOD_STATE"; }

# Road mode is one setting of voice-echo-guard, off by default. Only --road-mode and --no-road-mode touch it.
road_switch() {
  local now same=0
  [ -n "${ROAD:-}" ] || return 0
  if dry; then say "$MODULE: would switch road mode $ROAD"; return 0; fi
  need_hermes
  now="$(hermes config get "$ROAD_KEY" </dev/null 2>/dev/null || true)"
  if config_untouched; then same=1; fi
  if [ "$ROAD" = on ] && [ "$now" != true ]; then
    hermes config set "$ROAD_KEY" true </dev/null >/dev/null || { warn "$MODULE: Hermes did not switch on road mode."; return 1; }
  elif [ "$ROAD" = off ] && [ -n "$now" ]; then
    hermes config unset "$ROAD_KEY" </dev/null >/dev/null || { warn "$MODULE: Hermes did not switch off road mode."; return 1; }
  fi
  if [ "$same" -eq 1 ]; then cp -p "$CONFIG" "$MOD_STATE/config.after"; fi
  say "$MODULE: road mode is $ROAD."
  if [ "$ROAD" = on ]; then
    say "  Songs and passengers can still cut a reply, and one short word is often missed, so say a few."
    say "  Off again: ./install.sh --no-road-mode"
  fi
}

module_install() {
  echo_install
  road_switch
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
  say "  For Voice Isolation: while you talk, click the microphone in the menu bar and choose Mic Mode."
  if [ -z "${ROAD:-}" ]; then say "  For voice in a car: ./install.sh --road-mode"; fi
}

module_uninstall() {
  echo_remove
  say "$MODULE: removed. Chats that are open keep it until you start hermes again."
}
