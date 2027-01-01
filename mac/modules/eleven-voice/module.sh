# shellcheck shell=bash
# A voice for spoken replies from ElevenLabs, as a Hermes command provider. It is added, not switched on:
# without a key it would only fall back to the Mac's own voice.

SCRIPT="$HERMES_DIR/scripts/eleven_voice.py"
DATA="$HERMES_DIR/eleven-voice"
NAME=matrix-eleven

eleven_remove() {
  if config_untouched; then
    config_back
  elif grep -q "$NAME" "$CONFIG" 2>/dev/null; then
    if [ "$(hermes config get tts.provider </dev/null 2>/dev/null)" = "$NAME" ]; then
      if [ -s "$MOD_STATE/provider" ]; then
        hermes config set tts.provider "$(cat "$MOD_STATE/provider")" </dev/null >/dev/null || true
      else
        hermes config unset tts.provider </dev/null >/dev/null || true
      fi
    fi
    hermes config unset "tts.providers.$NAME" </dev/null >/dev/null ||
      warn "$MODULE: run this yourself: hermes config unset tts.providers.$NAME"
  fi
  rm -f "$SCRIPT"
  backup "$DATA/settings.json"
  rm -rf "$DATA"
  drop_dirs
  rm -rf "$MOD_STATE"
}

module_install() {
  if installed "$MODULE" && [ -e "$MOD_STATE/done" ] && cmp -s "$MOD_DIR/eleven_voice.py" "$SCRIPT"; then
    say "$MODULE: already installed"; return 0
  fi
  if ! installed "$MODULE" && { [ -e "$SCRIPT" ] || [ -e "$DATA" ] || grep -q "$NAME" "$CONFIG" 2>/dev/null; }; then
    warn "$MODULE: $SCRIPT, $DATA or the provider $NAME already exists and is not ours, so this was skipped."; return 1
  fi
  if dry; then say "$MODULE: would add $SCRIPT and the speech provider $NAME, without switching to it"; return 0; fi
  need_hermes
  if ! xcode-select -p >/dev/null 2>&1; then
    warn "$MODULE: needs Apple's Command Line Tools. Run: xcode-select --install"; return 1
  fi
  config_keep
  make_dir "$HERMES_DIR/scripts"
  cp "$MOD_DIR/eleven_voice.py" "$SCRIPT"
  mkdir -p "$DATA"
  if [ ! -e "$DATA/settings.json" ]; then
    printf '{\n  "voice": "pNInz6obpgDQGcFmaJgB",\n  "louder_db": 0,\n  "max_pace": 0\n}\n' > "$DATA/settings.json"
  fi
  if [ ! -e "$MOD_STATE/done" ]; then
    hermes config get tts.provider </dev/null > "$MOD_STATE/provider" 2>/dev/null || : > "$MOD_STATE/provider"
    if ! hermes config set --force "tts.providers.$NAME.type" command </dev/null >/dev/null ||
       ! hermes config set --force "tts.providers.$NAME.command" "/usr/bin/python3 '$SCRIPT' {input_path} {output_path}" </dev/null >/dev/null; then
      eleven_remove
      warn "$MODULE: Hermes did not add the speech provider."; return 1
    fi
    config_done
  fi
  say "$MODULE: installed, not switched on yet. Two steps, with your own ElevenLabs key:"
  say "  1. Add this line to $HERMES_DIR/.env:  MATRIX_ELEVEN_KEY=your key"
  say "  2. hermes config set tts.provider $NAME"
  say "  Voice, louder and pace are in $DATA/settings.json. Spoken replies use your ElevenLabs credits."
}

module_uninstall() {
  eleven_remove
  say "$MODULE: removed. Your key line in .env stays; take it out yourself."
}
