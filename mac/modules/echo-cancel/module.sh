# shellcheck shell=bash
# Two Hermes plugins for voice in the terminal, and one small program built on this Mac.
# Nothing in the Hermes source is changed.

PLUGINS="$HERMES_DIR/plugins"
CONFIG="$HERMES_DIR/config.yaml"
NAMES="voice-endpoint voice-echo-guard"
MIC="$PLUGINS/voice-endpoint/vpmic"
MIC_SRC="$MOD_DIR/voice-endpoint/vpmic.swift"

files_of() { (cd "$MOD_DIR/$1" && find . -maxdepth 1 -type f); }

echo_current() {
  local n f
  installed "$MODULE" && [ -e "$MOD_STATE/done" ] && built "$MIC" "$MIC_SRC" || return 1
  for n in $NAMES; do
    for f in $(files_of "$n"); do cmp -s "$MOD_DIR/$n/$f" "$PLUGINS/$n/$f" || return 1; done
  done
}

# Switch the plugins off and put config.yaml back, byte for byte if nobody changed it since.
echo_remove() {
  local n same=0
  if [ -f "$MOD_STATE/config.after" ] && cmp -s "$CONFIG" "$MOD_STATE/config.after"; then same=1; fi
  for n in $NAMES; do
    if [ "$same" -eq 0 ] && grep -q "$n" "$CONFIG" 2>/dev/null; then
      hermes plugins remove "$n" </dev/null >/dev/null 2>&1 || warn "$MODULE: run this yourself: hermes plugins disable $n"
    fi
    rm -rf "${PLUGINS:?}/$n"
  done
  if [ "$same" -eq 1 ]; then
    if [ -f "$MOD_STATE/config.before" ]; then cat "$MOD_STATE/config.before" > "$CONFIG"; else rm -f "$CONFIG"; fi
  fi
  drop_dirs
  rm -rf "$MOD_STATE"
}

module_install() {
  local n f out
  if echo_current; then say "$MODULE: already installed"; return 0; fi
  if ! installed "$MODULE"; then
    for n in $NAMES; do
      if [ -e "$PLUGINS/$n" ]; then
        warn "$MODULE: $PLUGINS/$n already exists and is not ours, so this was skipped."; return 1
      fi
    done
  fi
  if dry; then say "$MODULE: would add $PLUGINS/voice-endpoint and voice-echo-guard, build vpmic, and switch both plugins on"; return 0; fi
  need_macos 14
  need_swift
  command -v hermes >/dev/null 2>&1 || { warn "$MODULE: the hermes command is not on your PATH."; return 1; }
  if ! installed "$MODULE"; then
    mkdir -p "$MOD_STATE"
    if [ -f "$CONFIG" ]; then cp -p "$CONFIG" "$MOD_STATE/config.before"; backup "$CONFIG"; fi
  fi
  make_dir "$PLUGINS"
  for n in $NAMES; do
    mkdir -p "$PLUGINS/$n"
    for f in $(files_of "$n"); do cp "$MOD_DIR/$n/$f" "$PLUGINS/$n/$f"; done
  done
  if ! build_swift "$MIC" "$MIC_SRC"; then
    if [ ! -e "$MOD_STATE/done" ]; then echo_remove; fi
    return 1
  fi
  if [ ! -e "$MOD_STATE/done" ]; then
    for n in $NAMES; do
      if ! out="$(hermes plugins enable "$n" --no-allow-tool-override </dev/null 2>&1)"; then
        echo_remove
        warn "$MODULE: Hermes did not switch on $n: $out"; return 1
      fi
    done
    if [ -f "$CONFIG" ]; then cp -p "$CONFIG" "$MOD_STATE/config.after"; fi
    : > "$MOD_STATE/done"
  fi
  say "$MODULE: installed. Start hermes again to use it. Your Terminal needs the Microphone permission."
  say "  For Voice Isolation: while you talk, click the microphone in the menu bar and choose Mic Mode."
}

module_uninstall() {
  echo_remove
  say "$MODULE: removed. Chats that are open keep it until you start hermes again."
}
